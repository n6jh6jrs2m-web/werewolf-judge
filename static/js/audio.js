/**
 * Offline JudgeAudio engine:
 * - Sequential Chinese TTS queue (browser speechSynthesis OR optional /api/tts server audio with automatic fallback)
 * - Pure Web Audio procedural SFX cues (nightfall, dawn, vote, bomb, victory, tick, confirm)
 * - Pure Web Audio ambient masking noise (off, rain, fireplace, wind) with 1.2s smooth gain ramp
 * - iOS Safari unlock() helper
 */

const VALID_AMBIENTS = new Set(['off', 'rain', 'fireplace', 'wind']);
const VOICE_STORAGE_KEY = 'moonveil_voice_persona';

function loadSavedVoice() {
  try {
    if (typeof localStorage === 'undefined') return '';
    return String(localStorage.getItem(VOICE_STORAGE_KEY) || '').trim();
  } catch {
    return '';
  }
}

function saveVoice(voiceId) {
  try {
    if (typeof localStorage === 'undefined') return;
    if (voiceId) localStorage.setItem(VOICE_STORAGE_KEY, voiceId);
  } catch {
    // Ignore private browsing / quota errors
  }
}

function clamp01(v) {
  const n = Number(v);
  if (!Number.isFinite(n)) return 0;
  return Math.max(0, Math.min(1, n));
}

export class JudgeAudio {
  constructor(options = {}) {
    this._ctx = null;
    this._masterGain = null;
    this._sfxGain = null;
    this._ambientBus = null;
    this._ambientStopTimer = null;
    this._ambientNodes = [];
    this._ambientMode = 'off';

    this._enabled = options.enabled !== false;
    this._volume = clamp01(options.volume ?? 0.85);
    this._serverTtsEnabled = Boolean(options.serverTtsEnabled);
    this._serverTtsUserForced = false;
    this._serverEngine = 'browser';
    this._voice = options.voice || loadSavedVoice() || 'yunjian';
    this._personas = [];
    this._ambientDucked = false;
    this._unduckTimer = null;
    this._unlocked = false;

    this._queue = [];
    this._isSpeaking = false;
    this._lastText = '';
    this._lastOpts = {};
    this._currentAudioEl = null;
    this._cachedZhVoice = null;
    this._onStateChange = typeof options.onStateChange === 'function' ? options.onStateChange : null;

    // Phone-only reliability: Screen Wake Lock + iOS Audio Keep-Alive + TTS watchdog
    this._wakeLock = null;
    this._wakeLockPromise = null;
    this._wantWakeLock = false;
    this._wakeLockActive = false;
    this._keepAliveOsc = null;
    this._keepAliveGain = null;
    this._ttsResumeTimer = null;

    if (typeof document !== 'undefined' && typeof document.addEventListener === 'function') {
      document.addEventListener('visibilitychange', () => {
        if (document.visibilityState === 'visible') {
          if (this._wantWakeLock && !this._wakeLock) {
            this.requestWakeLock().catch(() => {});
          }
          if (this._enabled && this._unlocked && this._ctx && this._ctx.state === 'suspended') {
            this._ctx.resume().catch(() => {});
          }
        }
      });
    }

    if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
      this._loadVoice();
      if (typeof window.speechSynthesis.addEventListener === 'function') {
        window.speechSynthesis.addEventListener('voiceschanged', () => this._loadVoice());
      }
    }
  }

  get isSpeaking() {
    return this._isSpeaking;
  }

  get wakeLockSupported() {
    return typeof navigator !== 'undefined' && Boolean(navigator.wakeLock && typeof navigator.wakeLock.request === 'function');
  }

  get wakeLockActive() {
    return this._wakeLockActive;
  }

  getState() {
    return {
      enabled: this._enabled,
      volume: this._volume,
      serverTtsEnabled: this._serverTtsEnabled,
      serverEngine: this._serverEngine,
      voice: this._voice,
      personas: this._personas,
      ambientMode: this._ambientMode,
      isSpeaking: this._isSpeaking,
      unlocked: this._unlocked,
      lastText: this._lastText,
      queueLength: this._queue.length,
      wakeLockActive: this._wakeLockActive,
      wakeLockSupported: this.wakeLockSupported,
    };
  }

  _emitState() {
    if (this._onStateChange) {
      try {
        this._onStateChange(this.getState());
      } catch {
        // Never let listener errors break audio playback
      }
    }
  }

  _ensureContext() {
    if (typeof window === 'undefined') return null;
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return null;

    if (!this._ctx) {
      this._ctx = new AudioCtx();
      this._masterGain = this._ctx.createGain();
      this._masterGain.gain.value = this._enabled ? this._volume : 0;
      this._masterGain.connect(this._ctx.destination);

      this._sfxGain = this._ctx.createGain();
      this._sfxGain.gain.value = 0.8;
      this._sfxGain.connect(this._masterGain);

      this._ambientBus = this._ctx.createGain();
      this._ambientBus.gain.value = 0;
      this._ambientBus.connect(this._masterGain);
    }
    return this._ctx;
  }

  _loadVoice() {
    if (typeof window === 'undefined' || !('speechSynthesis' in window)) return null;
    const voices = window.speechSynthesis.getVoices() || [];
    const zh =
      voices.find((v) => /^zh[-_]CN/i.test(v.lang)) ||
      voices.find((v) => /^zh[-_]Hans/i.test(v.lang)) ||
      voices.find((v) => /^zh/i.test(v.lang)) ||
      null;
    if (zh) this._cachedZhVoice = zh;
    return this._cachedZhVoice;
  }

  /**
   * Unlock Web Audio and prime speechSynthesis inside a user gesture (required on iOS Safari).
   */
  unlock() {
    const ctx = this._ensureContext();
    if (ctx) {
      if (ctx.state === 'suspended') {
        ctx.resume().catch(() => {});
      }
      // Play a 1-sample silent buffer to unlock iOS Web Audio output
      try {
        const buffer = ctx.createBuffer(1, 1, ctx.sampleRate);
        const src = ctx.createBufferSource();
        src.buffer = buffer;
        src.connect(ctx.destination);
        src.start(0);
      } catch {
        // Ignore if context forbids immediate start
      }
    }

    // Prime speechSynthesis with an empty utterance on iOS Safari
    if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
      try {
        this._loadVoice();
        const prime = new SpeechSynthesisUtterance('');
        prime.volume = 0;
        prime.lang = 'zh-CN';
        window.speechSynthesis.speak(prime);
      } catch {
        // Ignore priming failures
      }
    }

    this._unlocked = true;
    this._syncKeepAlive();
    // If an ambient mode was selected before unlock, start it now
    if (this._ambientMode !== 'off' && this._ambientNodes.length === 0) {
      this._startAmbientGraph(this._ambientMode);
    }
    if (this._wantWakeLock && !this._wakeLock) {
      this.requestWakeLock().catch(() => {});
    }
    this._emitState();
    return this._unlocked;
  }

  /**
   * Maintain an ultra-silent oscillator (0.00005 gain) so iOS Safari does not
   * suspend the Web Audio session during long silent gaps between phases.
   */
  _syncKeepAlive() {
    const shouldRun = Boolean(this._enabled && this._unlocked && this._ctx);
    if (shouldRun && !this._keepAliveOsc) {
      try {
        const osc = this._ctx.createOscillator();
        const gain = this._ctx.createGain();
        osc.type = 'sine';
        osc.frequency.value = 110;
        gain.gain.value = 0.00005;
        osc.connect(gain);
        gain.connect(this._ctx.destination);
        osc.start(0);
        this._keepAliveOsc = osc;
        this._keepAliveGain = gain;
      } catch {
        this._keepAliveOsc = null;
        this._keepAliveGain = null;
      }
    } else if (!shouldRun && this._keepAliveOsc) {
      try {
        this._keepAliveOsc.stop();
        this._keepAliveOsc.disconnect();
      } catch {
        // Ignore teardown errors
      }
      try {
        if (this._keepAliveGain) this._keepAliveGain.disconnect();
      } catch {
        // Ignore
      }
      this._keepAliveOsc = null;
      this._keepAliveGain = null;
    }
  }

  /**
   * Screen Wake Lock helpers so phone-only hosts stay awake without locking.
   */
  async requestWakeLock() {
    if (!this.wakeLockSupported) {
      return false;
    }
    if (this._wakeLock) {
      return true;
    }
    if (this._wakeLockPromise) {
      return this._wakeLockPromise;
    }
    if (typeof document !== 'undefined' && document.visibilityState === 'hidden') {
      return false;
    }
    this._wakeLockPromise = (async () => {
      try {
        const sentinel = await navigator.wakeLock.request('screen');
        if (!this._wantWakeLock) {
          // Released desire while awaiting permission/hardware lock
          try {
            await sentinel.release();
          } catch {
            // Already released
          }
          return false;
        }
        this._wakeLock = sentinel;
        this._wakeLockActive = true;
        sentinel.addEventListener('release', () => {
          if (this._wakeLock === sentinel) {
            this._wakeLock = null;
            this._wakeLockActive = false;
            this._emitState();
            if (this._wantWakeLock && typeof document !== 'undefined' && document.visibilityState === 'visible') {
              this.requestWakeLock().catch(() => {});
            }
          }
        });
        this._emitState();
        return true;
      } catch {
        this._wakeLock = null;
        this._wakeLockActive = false;
        this._emitState();
        return false;
      } finally {
        this._wakeLockPromise = null;
      }
    })();
    return this._wakeLockPromise;
  }

  async releaseWakeLock() {
    const sentinel = this._wakeLock;
    this._wakeLock = null;
    this._wakeLockActive = false;
    if (sentinel) {
      try {
        await sentinel.release();
      } catch {
        // Already released
      }
    }
    this._emitState();
  }

  setWakeLockDesired(desired) {
    const next = Boolean(desired);
    if (next === this._wantWakeLock) {
      if (next && !this._wakeLock && !this._wakeLockPromise) {
        this.requestWakeLock().catch(() => {});
      }
      return;
    }
    this._wantWakeLock = next;
    if (next) {
      this.requestWakeLock().catch(() => {});
    } else {
      this.releaseWakeLock().catch(() => {});
    }
  }

  /**
   * One-tap voice check for phone / Bluetooth speaker testing.
   * Plays even if local voice host is currently muted, without changing the persistent mute state.
   */
  testVoice() {
    this.unlock();
    const text = '月帷法官语音测试正常，天黑请闭眼。';
    const ctx = this._ensureContext();
    if (ctx && this._sfxGain) {
      if (ctx.state === 'suspended') ctx.resume().catch(() => {});
      const now = ctx.currentTime;
      const targetGain = this._enabled ? this._volume : 0;
      if (this._masterGain) {
        this._masterGain.gain.cancelScheduledValues(now);
        this._masterGain.gain.setValueAtTime(Math.max(0.3, this._volume), now);
      }
      this.playCue('confirm', true);
      if (this._masterGain && !this._enabled) {
        this._masterGain.gain.setTargetAtTime(targetGain, now + 0.4, 0.08);
      }
    }
    this._playVoiceTest(text);
    return true;
  }

  async _playVoiceTest(text) {
    if (this._serverTtsEnabled) {
      const ok = await this._speakViaServer(text, true);
      if (!ok) await this._speakViaBrowser(text, { interrupt: true }, true);
    } else {
      const ok = await this._speakViaBrowser(text, { interrupt: true }, true);
      if (!ok) await this._speakViaServer(text, true);
    }
  }

  setEnabled(enabled) {
    this._enabled = Boolean(enabled);
    if (this._masterGain && this._ctx) {
      const now = this._ctx.currentTime;
      this._masterGain.gain.cancelScheduledValues(now);
      this._masterGain.gain.setTargetAtTime(this._enabled ? this._volume : 0, now, 0.08);
    }
    if (!this._enabled) {
      this.stopSpeech();
    }
    this._syncKeepAlive();
    this._emitState();
  }

  setVolume(value) {
    this._volume = clamp01(value);
    if (this._masterGain && this._ctx && this._enabled) {
      const now = this._ctx.currentTime;
      this._masterGain.gain.cancelScheduledValues(now);
      this._masterGain.gain.setTargetAtTime(this._volume, now, 0.06);
    }
    if (this._currentAudioEl) {
      this._currentAudioEl.volume = this._volume;
    }
    this._emitState();
  }

  setServerTts(enabled, userInitiated = true) {
    this._serverTtsEnabled = Boolean(enabled);
    if (userInitiated) {
      this._serverTtsUserForced = true;
    }
    this._emitState();
  }

  /**
   * Configure server-side Neural TTS metadata from GET /api/info.
   * Automatically prefers server neural voice when available unless user manually overrode it.
   */
  configureServerTts(ttsInfo) {
    if (!ttsInfo || typeof ttsInfo !== 'object') return;
    this._serverEngine = ttsInfo.engine || (ttsInfo.available ? 'server' : 'browser');
    this._personas = Array.isArray(ttsInfo.personas) ? ttsInfo.personas : [];

    const saved = loadSavedVoice();
    const personaIds = this._personas.map((p) => p && p.id).filter(Boolean);
    const serverVoices = Array.isArray(ttsInfo.voices) ? ttsInfo.voices.filter(Boolean) : [];
    const allowedIds = new Set([...personaIds, ...serverVoices]);
    if (saved && allowedIds.has(saved)) {
      this._voice = saved;
    } else if (ttsInfo.voice) {
      this._voice = String(ttsInfo.voice);
    } else if (allowedIds.size === 0 && saved) {
      this._voice = saved;
    }

    if (ttsInfo.available && !this._serverTtsUserForced) {
      this._serverTtsEnabled = true;
    }
    this._emitState();
  }

  setVoice(voiceId) {
    const clean = String(voiceId || '').trim();
    if (!clean) return;
    this._voice = clean;
    saveVoice(clean);
    this._emitState();
  }

  _setAmbientDucked(ducked) {
    if (this._unduckTimer) {
      clearTimeout(this._unduckTimer);
      this._unduckTimer = null;
    }
    this._ambientDucked = Boolean(ducked);
    if (!this._ctx || !this._ambientBus || this._ambientMode === 'off') return;
    const now = this._ctx.currentTime;
    const target = this._ambientDucked ? 0.35 : 1.0;
    this._ambientBus.gain.cancelScheduledValues(now);
    this._ambientBus.gain.setValueAtTime(this._ambientBus.gain.value, now);
    this._ambientBus.gain.linearRampToValueAtTime(target, now + (ducked ? 0.22 : 0.65));
  }

  /**
   * Queue a Chinese TTS line for sequential playback.
   * @param {string} text Spoken Chinese sentence
   * @param {object} [opts] { rate, pitch, interrupt, cue }
   */
  speak(text, opts = {}) {
    const clean = String(text || '').trim();
    if (!clean) return;

    this._lastText = clean;
    this._lastOpts = { ...opts };

    if (opts.cue) {
      this.playCue(opts.cue);
    }

    if (!this._enabled) {
      this._emitState();
      return;
    }

    if (opts.interrupt) {
      this.stopSpeech();
    }

    this._queue.push({ text: clean, opts });
    this._drainQueue();
  }

  replayLast() {
    if (!this._lastText) return false;
    this.speak(this._lastText, { ...this._lastOpts, interrupt: true });
    return true;
  }

  stopSpeech() {
    this._queue.length = 0;
    if (this._ttsResumeTimer) {
      clearInterval(this._ttsResumeTimer);
      this._ttsResumeTimer = null;
    }
    if (this._currentAudioEl) {
      try {
        this._currentAudioEl.pause();
        this._currentAudioEl.src = '';
      } catch {
        // Ignore teardown issues
      }
      this._currentAudioEl = null;
    }
    if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
      try {
        window.speechSynthesis.cancel();
      } catch {
        // Ignore cancel issues
      }
    }
    this._isSpeaking = false;
    if (this._ambientDucked) {
      this._setAmbientDucked(false);
    }
    this._emitState();
  }

  async _drainQueue() {
    if (this._isSpeaking || this._queue.length === 0) return;

    const item = this._queue.shift();
    if (!item || !this._enabled) {
      this._isSpeaking = false;
      this._emitState();
      return;
    }

    this._isSpeaking = true;
    this._setAmbientDucked(true);
    this._emitState();

    try {
      if (this._serverTtsEnabled) {
        const ok = await this._speakViaServer(item.text);
        if (!ok && this._enabled) {
          await this._speakViaBrowser(item.text, item.opts);
        }
      } else {
        const ok = await this._speakViaBrowser(item.text, item.opts);
        if (!ok && this._enabled) {
          await this._speakViaServer(item.text);
        }
      }
    } catch {
      // Never stall queue on speech failures
    }

    this._isSpeaking = false;
    this._emitState();

    if (this._queue.length > 0 && this._enabled) {
      this._drainQueue();
    } else {
      // Smoothly swell ambient masking noise back up 350ms after speech ends
      if (this._unduckTimer) clearTimeout(this._unduckTimer);
      this._unduckTimer = setTimeout(() => {
        if (!this._isSpeaking) {
          this._setAmbientDucked(false);
        }
      }, 350);
    }
  }

  _speakViaServer(text, force = false) {
    return new Promise((resolve) => {
      if (typeof Audio === 'undefined' || (!this._enabled && !force)) {
        resolve(false);
        return;
      }
      const voiceParam = this._voice ? `&voice=${encodeURIComponent(this._voice)}` : '';
      const url = `/api/tts?text=${encodeURIComponent(text)}${voiceParam}`;
      const audio = new Audio();
      audio.preload = 'auto';
      audio.volume = this._volume;
      this._currentAudioEl = audio;

      let settled = false;
      const done = (ok) => {
        if (settled) return;
        settled = true;
        clearTimeout(timeoutId);
        if (this._currentAudioEl === audio) {
          this._currentAudioEl = null;
        }
        resolve(ok);
      };

      const timeoutId = setTimeout(() => done(false), 18000);
      audio.addEventListener('ended', () => done(true), { once: true });
      audio.addEventListener('error', () => done(false), { once: true });
      audio.src = url;
      const playPromise = audio.play();
      if (playPromise && typeof playPromise.catch === 'function') {
        playPromise.catch(() => done(false));
      }
    });
  }

  _speakViaBrowser(text, opts = {}, force = false) {
    return new Promise((resolve) => {
      if (typeof window === 'undefined' || !('speechSynthesis' in window) || (!this._enabled && !force)) {
        resolve(false);
        return;
      }
      try {
        const synth = window.speechSynthesis;
        const utter = new SpeechSynthesisUtterance(text);
        utter.lang = 'zh-CN';
        utter.rate = Number.isFinite(opts.rate) ? opts.rate : 0.96;
        utter.pitch = Number.isFinite(opts.pitch) ? opts.pitch : 1.0;
        utter.volume = this._volume;

        const voice = this._cachedZhVoice || this._loadVoice();
        if (voice) utter.voice = voice;

        let settled = false;
        if (this._ttsResumeTimer) {
          clearInterval(this._ttsResumeTimer);
          this._ttsResumeTimer = null;
        }
        const done = (ok) => {
          if (settled) return;
          settled = true;
          clearTimeout(timeoutId);
          if (this._ttsResumeTimer) {
            clearInterval(this._ttsResumeTimer);
            this._ttsResumeTimer = null;
          }
          resolve(ok);
        };

        // Keep-alive pulse: resume without pause() to avoid iOS Safari stutter/cancellation
        this._ttsResumeTimer = setInterval(() => {
          try {
            if (synth.speaking) {
              synth.resume();
            }
          } catch {
            // Ignore resume pulse errors
          }
        }, 4000);

        // Safety watchdog in case mobile Safari never fires onend
        const estMs = Math.max(4000, Math.min(24000, text.length * 420 + 2500));
        const timeoutId = setTimeout(() => {
          try {
            synth.cancel();
          } catch {
            // Ignore
          }
          done(true);
        }, estMs);

        utter.onend = () => done(true);
        utter.onerror = () => done(false);
        synth.speak(utter);
      } catch {
        resolve(false);
      }
    });
  }

  /**
   * Procedural Web Audio SFX cues.
   * Supported: nightfall, dawn, vote, bomb, victory, tick, confirm
   */
  playCue(cueName, force = false) {
    if (!this._enabled && !force) return;
    const ctx = this._ensureContext();
    if (!ctx || !this._sfxGain) return;
    if (ctx.state === 'suspended') {
      ctx.resume().catch(() => {});
    }

    const now = ctx.currentTime;
    const out = this._sfxGain;

    switch (cueName) {
      case 'nightfall': {
        // Multi-partial bronze temple gong (110/164/223Hz) + eerie filtered wind howl sweep
        this._playTone(ctx, out, 110, 108, 'sine', now, 2.8, 0.34);
        this._playTone(ctx, out, 164.81, 160, 'triangle', now + 0.02, 2.3, 0.16);
        this._playTone(ctx, out, 223.4, 214, 'sine', now + 0.04, 1.9, 0.1);
        this._playTone(ctx, out, 55, 51.9, 'sine', now, 3.0, 0.24);
        this._playNoiseSweep(ctx, out, now + 0.15, 2.2, 620, 180, 0.14);
        break;
      }
      case 'dawn': {
        // Warm golden rising fifth chimes + bright morning shimmer
        this._playTone(ctx, out, 392.0, 392.0, 'sine', now, 1.5, 0.16);
        this._playTone(ctx, out, 587.33, 587.33, 'triangle', now + 0.14, 1.6, 0.18);
        this._playTone(ctx, out, 783.99, 783.99, 'sine', now + 0.28, 1.9, 0.15);
        this._playTone(ctx, out, 1174.66, 1174.66, 'sine', now + 0.36, 1.6, 0.07);
        break;
      }
      case 'shot': {
        // Dramatic flintlock/gunshot crack + 95Hz body punch + dark reverb tail
        this._playNoiseSweep(ctx, out, now, 0.12, 3600, 900, 0.52);
        this._playTone(ctx, out, 95, 34, 'sawtooth', now, 0.26, 0.38);
        this._playNoiseSweep(ctx, out, now + 0.04, 0.72, 1100, 120, 0.22);
        break;
      }
      case 'bomb': {
        // Cinematic sub-bass explosion sweep (90Hz -> 28Hz) + sharp transient
        this._playNoiseBurst(ctx, out, now, 0.95, 680, 0.52);
        this._playTone(ctx, out, 90, 28, 'sawtooth', now, 0.85, 0.36);
        this._playTone(ctx, out, 64, 24, 'sine', now, 1.05, 0.34);
        break;
      }
      case 'vote': {
        // Heavy mahogany gavel / wax-seal stamp thud
        this._playTone(ctx, out, 195, 76, 'triangle', now, 0.18, 0.36);
        this._playNoiseBurst(ctx, out, now, 0.05, 920, 0.18);
        this._playTone(ctx, out, 165, 62, 'triangle', now + 0.15, 0.22, 0.28);
        break;
      }
      case 'victory': {
        // Rich triumphant brass-bell harmonic swell (D4 - A4 - D5 - F#5)
        const notes = [293.66, 440.0, 587.33, 739.99];
        notes.forEach((freq, i) => {
          this._playTone(ctx, out, freq, freq, 'triangle', now + i * 0.12, 1.4, 0.18);
          this._playTone(ctx, out, freq * 2, freq * 2, 'sine', now + i * 0.12, 1.1, 0.07);
        });
        this._playTone(ctx, out, 146.83, 146.83, 'sine', now, 2.0, 0.22);
        break;
      }
      case 'tick': {
        this._playTone(ctx, out, 980, 720, 'sine', now, 0.04, 0.11);
        break;
      }
      case 'confirm': {
        // Tactile wax-seal click
        this._playNoiseBurst(ctx, out, now, 0.025, 2200, 0.14);
        this._playTone(ctx, out, 460, 620, 'sine', now, 0.09, 0.14);
        this._playTone(ctx, out, 690, 690, 'sine', now + 0.06, 0.14, 0.11);
        break;
      }
      default:
        break;
    }
  }

  _playNoiseSweep(ctx, dest, startTime, duration, startHz, endHz, peakGain) {
    const sampleCount = Math.max(1, Math.floor(ctx.sampleRate * duration));
    const buffer = ctx.createBuffer(1, sampleCount, ctx.sampleRate);
    const data = buffer.getChannelData(0);
    for (let i = 0; i < sampleCount; i++) {
      data[i] = Math.random() * 2 - 1;
    }
    const src = ctx.createBufferSource();
    src.buffer = buffer;

    const filter = ctx.createBiquadFilter();
    filter.type = 'bandpass';
    filter.Q.value = 1.1;
    if (filter.frequency && typeof filter.frequency.setValueAtTime === 'function') {
      filter.frequency.setValueAtTime(Math.max(40, startHz), startTime);
      filter.frequency.exponentialRampToValueAtTime(Math.max(40, endHz), startTime + duration);
    } else if (filter.frequency) {
      filter.frequency.value = Math.max(40, startHz);
    }

    const gain = ctx.createGain();
    gain.gain.setValueAtTime(0.0001, startTime);
    gain.gain.linearRampToValueAtTime(peakGain, startTime + Math.min(0.04, duration * 0.2));
    gain.gain.exponentialRampToValueAtTime(0.0001, startTime + duration);

    src.connect(filter);
    filter.connect(gain);
    gain.connect(dest);
    src.start(startTime);
    src.stop(startTime + duration + 0.03);
  }

  _playTone(ctx, dest, startFreq, endFreq, type, startTime, duration, peakGain) {
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = type;
    osc.frequency.setValueAtTime(startFreq, startTime);
    if (endFreq !== startFreq) {
      osc.frequency.exponentialRampToValueAtTime(Math.max(20, endFreq), startTime + duration);
    }

    gain.gain.setValueAtTime(0.0001, startTime);
    gain.gain.linearRampToValueAtTime(peakGain, startTime + 0.015);
    gain.gain.exponentialRampToValueAtTime(0.0001, startTime + duration);

    osc.connect(gain);
    gain.connect(dest);
    osc.start(startTime);
    osc.stop(startTime + duration + 0.03);
  }

  _playNoiseBurst(ctx, dest, startTime, duration, cutoffHz, peakGain) {
    const sampleCount = Math.max(1, Math.floor(ctx.sampleRate * duration));
    const buffer = ctx.createBuffer(1, sampleCount, ctx.sampleRate);
    const data = buffer.getChannelData(0);
    for (let i = 0; i < sampleCount; i++) {
      data[i] = Math.random() * 2 - 1;
    }
    const src = ctx.createBufferSource();
    src.buffer = buffer;

    const filter = ctx.createBiquadFilter();
    filter.type = 'lowpass';
    if (filter.frequency && typeof filter.frequency.setValueAtTime === 'function') {
      filter.frequency.setValueAtTime(cutoffHz, startTime);
      filter.frequency.exponentialRampToValueAtTime(65, startTime + duration);
    } else if (filter.frequency) {
      filter.frequency.value = cutoffHz;
    }

    const gain = ctx.createGain();
    gain.gain.setValueAtTime(0.0001, startTime);
    gain.gain.linearRampToValueAtTime(peakGain, startTime + 0.02);
    gain.gain.exponentialRampToValueAtTime(0.0001, startTime + duration);

    src.connect(filter);
    filter.connect(gain);
    gain.connect(dest);
    src.start(startTime);
    src.stop(startTime + duration + 0.02);
  }

  /**
   * Procedural ambient masking noise to conceal offline night screen taps.
   * Modes: 'off' | 'rain' | 'fireplace' | 'wind'
   * Smooth 1.2s gain ramp on transitions.
   */
  setAmbient(mode) {
    const next = VALID_AMBIENTS.has(mode) ? mode : 'off';
    if (next === this._ambientMode && (next === 'off' || this._ambientNodes.length > 0)) {
      return;
    }

    this._ambientMode = next;
    if (this._ambientStopTimer) {
      clearTimeout(this._ambientStopTimer);
      this._ambientStopTimer = null;
    }

    const ctx = this._ensureContext();
    if (!ctx || !this._ambientBus) {
      this._emitState();
      return;
    }

    const now = ctx.currentTime;
    const rampSec = 1.2;

    if (next === 'off') {
      this._ambientBus.gain.cancelScheduledValues(now);
      this._ambientBus.gain.setValueAtTime(this._ambientBus.gain.value, now);
      this._ambientBus.gain.linearRampToValueAtTime(0, now + rampSec);
      this._ambientStopTimer = setTimeout(() => {
        this._teardownAmbientNodes();
      }, Math.ceil(rampSec * 1000) + 120);
      this._emitState();
      return;
    }

    if (ctx.state === 'suspended') {
      ctx.resume().catch(() => {});
    }

    // Fade out current texture before swapping if active
    this._teardownAmbientNodes();
    this._startAmbientGraph(next);
    this._emitState();
  }

  _createNoiseBuffer(ctx, kind = 'pink', seconds = 3) {
    const length = Math.floor(ctx.sampleRate * seconds);
    const buffer = ctx.createBuffer(1, length, ctx.sampleRate);
    const out = buffer.getChannelData(0);

    if (kind === 'brown') {
      let last = 0;
      for (let i = 0; i < length; i++) {
        const white = Math.random() * 2 - 1;
        out[i] = (last + 0.02 * white) / 1.02;
        last = out[i];
        out[i] *= 3.2;
      }
    } else {
      // Pink noise (Voss-McCartney approximation)
      let b0 = 0, b1 = 0, b2 = 0, b3 = 0, b4 = 0, b5 = 0, b6 = 0;
      for (let i = 0; i < length; i++) {
        const white = Math.random() * 2 - 1;
        b0 = 0.99886 * b0 + white * 0.0555179;
        b1 = 0.99332 * b1 + white * 0.0750759;
        b2 = 0.96900 * b2 + white * 0.1538520;
        b3 = 0.86650 * b3 + white * 0.3104856;
        b4 = 0.55000 * b4 + white * 0.5329522;
        b5 = -0.7616 * b5 - white * 0.0168980;
        out[i] = (b0 + b1 + b2 + b3 + b4 + b5 + b6 + white * 0.5362) * 0.08;
        b6 = white * 0.115926;
      }
    }
    return buffer;
  }

  _startAmbientGraph(mode) {
    const ctx = this._ctx;
    if (!ctx || !this._ambientBus) return;

    const now = ctx.currentTime;
    const rampSec = 1.2;
    const nodes = [];

    if (mode === 'rain') {
      const src = ctx.createBufferSource();
      src.buffer = this._createNoiseBuffer(ctx, 'pink', 3);
      src.loop = true;

      const hp = ctx.createBiquadFilter();
      hp.type = 'highpass';
      hp.frequency.value = 320;

      const lp = ctx.createBiquadFilter();
      lp.type = 'lowpass';
      lp.frequency.value = 2800;

      const gain = ctx.createGain();
      gain.gain.value = 0.28;

      src.connect(hp);
      hp.connect(lp);
      lp.connect(gain);
      gain.connect(this._ambientBus);
      src.start(now);
      nodes.push(src, hp, lp, gain);
    } else if (mode === 'fireplace') {
      const src = ctx.createBufferSource();
      src.buffer = this._createNoiseBuffer(ctx, 'brown', 4);
      src.loop = true;

      const lp = ctx.createBiquadFilter();
      lp.type = 'lowpass';
      lp.frequency.value = 340;

      const lfo = ctx.createOscillator();
      lfo.type = 'sine';
      lfo.frequency.value = 0.18;
      const lfoGain = ctx.createGain();
      lfoGain.gain.value = 0.06;

      const bedGain = ctx.createGain();
      bedGain.gain.value = 0.24;

      lfo.connect(lfoGain);
      lfoGain.connect(bedGain.gain);

      src.connect(lp);
      lp.connect(bedGain);
      bedGain.connect(this._ambientBus);
      src.start(now);
      lfo.start(now);
      nodes.push(src, lp, lfo, lfoGain, bedGain);

      // Soft crackle texture buffer
      const crackleBuf = ctx.createBuffer(1, ctx.sampleRate * 3, ctx.sampleRate);
      const cData = crackleBuf.getChannelData(0);
      for (let i = 0; i < cData.length; i++) {
        cData[i] = Math.random() < 0.00055 ? (Math.random() * 2 - 1) * 0.65 : 0;
      }
      const cSrc = ctx.createBufferSource();
      cSrc.buffer = crackleBuf;
      cSrc.loop = true;
      const cBp = ctx.createBiquadFilter();
      cBp.type = 'bandpass';
      cBp.frequency.value = 2400;
      cBp.Q.value = 1.6;
      const cGain = ctx.createGain();
      cGain.gain.value = 0.18;
      cSrc.connect(cBp);
      cBp.connect(cGain);
      cGain.connect(this._ambientBus);
      cSrc.start(now);
      nodes.push(cSrc, cBp, cGain);
    } else if (mode === 'wind') {
      const src = ctx.createBufferSource();
      src.buffer = this._createNoiseBuffer(ctx, 'pink', 4);
      src.loop = true;

      const bp = ctx.createBiquadFilter();
      bp.type = 'bandpass';
      bp.frequency.value = 420;
      bp.Q.value = 2.4;

      const lfo = ctx.createOscillator();
      lfo.type = 'sine';
      lfo.frequency.value = 0.11;
      const lfoDepth = ctx.createGain();
      lfoDepth.gain.value = 210;
      lfo.connect(lfoDepth);
      lfoDepth.connect(bp.frequency);

      const gain = ctx.createGain();
      gain.gain.value = 0.22;

      src.connect(bp);
      bp.connect(gain);
      gain.connect(this._ambientBus);
      src.start(now);
      lfo.start(now);
      nodes.push(src, bp, lfo, lfoDepth, gain);
    }

    this._ambientNodes = nodes;
    this._ambientBus.gain.cancelScheduledValues(now);
    this._ambientBus.gain.setValueAtTime(0.0001, now);
    this._ambientBus.gain.linearRampToValueAtTime(1.0, now + rampSec);
  }

  _teardownAmbientNodes() {
    for (const node of this._ambientNodes) {
      try {
        if (typeof node.stop === 'function') node.stop();
      } catch {
        // Already stopped
      }
      try {
        if (typeof node.disconnect === 'function') node.disconnect();
      } catch {
        // Already disconnected
      }
    }
    this._ambientNodes = [];
  }
}
