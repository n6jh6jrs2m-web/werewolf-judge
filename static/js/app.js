/**
 * Main Offline SPA Controller & Router for Werewolf Judge.
 * - Routes /display (or ?mode=display) -> renderDisplayView
 * - Routes / (no room) -> renderLanding
 * - Routes / (LOBBY) -> renderLobby
 * - Routes / (active / GAME_OVER) -> renderPlayerGame
 * - Coordinates JudgeAudio, OLED Night Shield, ambient masking, and 250ms countdown ticker.
 */

import { JudgeAudio } from './audio.js';
import { GameClient, clearSession, loadSession, normalizeRoomCode } from './net.js';
import { renderLanding, renderLobby } from './views_lobby.js';
import { renderPlayerGame } from './views_player.js';
import { renderDisplayView } from './views_display.js';

const NIGHT_PHASES = new Set([
  'NIGHT_START',
  'NIGHT_GUARD',
  'NIGHT_WOLF',
  'NIGHT_WITCH',
  'NIGHT_SEER',
  'NIGHT_HUNTER_STATUS',
]);

const appRoot = document.getElementById('app');
const toastRoot = document.getElementById('toast-root');

const urlParams = new URLSearchParams(window.location.search);
const isDisplayPath = window.location.pathname.startsWith('/display') || urlParams.get('mode') === 'display';
const initialRoomParam = normalizeRoomCode(urlParams.get('room') || '');

const appState = {
  mode: isDisplayPath ? 'display' : 'player',
  roomCode: initialRoomParam,
  state: null,
  serverInfo: null,
  connectionStatus: 'disconnected',
  audioUnlocked: false,
  // CRITICAL tabletop UX: Display is Audio Host ON by default; Player phones are OFF by default
  voiceHostEnabled: isDisplayPath,
  audioState: null,
  localUi: {
    prefillRoom: initialRoomParam,
    landingTab: initialRoomParam ? 'join' : 'create',
    selectedPreset: '9p_standard',
    createFastMode: false,
    nickname: '',
    roomCodeInput: initialRoomParam,
    reclaimMode: false,
    reclaimSeat: '',
    busy: false,
    rulesOpen: false,
    customOpen: false,
    customDraft: null,
  },
  // PWA install prompt & iOS Safari standalone hint
  canInstallPwa: false,
  installPromptEvent: null,
  isIosInstallHint: detectIosInstallHint(),
  serverClockOffsetSec: 0,
  lastCueId: null,
  lastPhase: null,
};

function isStandalonePwa() {
  return (
    (window.matchMedia && window.matchMedia('(display-mode: standalone)').matches) ||
    window.navigator.standalone === true
  );
}

function detectIosInstallHint() {
  if (typeof navigator === 'undefined' || isStandalonePwa()) return false;
  const ua = navigator.userAgent || '';
  const isIos = /iPhone|iPad|iPod/i.test(ua) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  const isSafari = /Safari/i.test(ua) && !/CriOS|FxiOS|EdgiOS|OPiOS|MicroMessenger/i.test(ua);
  return isIos && isSafari;
}

function isLoopbackHost(hostname) {
  const h = String(hostname || '').toLowerCase();
  return h === 'localhost' || h === '127.0.0.1' || h === '::1' || h === '[::1]';
}

async function installPwa() {
  const ev = appState.installPromptEvent;
  if (!ev) return false;
  try {
    ev.prompt();
    const choice = await ev.userChoice;
    appState.installPromptEvent = null;
    appState.canInstallPwa = false;
    scheduleRender();
    return Boolean(choice && choice.outcome === 'accepted');
  } catch {
    appState.installPromptEvent = null;
    appState.canInstallPwa = false;
    scheduleRender();
    return false;
  }
}

let renderScheduled = false;

function scheduleRender() {
  if (renderScheduled) return;
  renderScheduled = true;
  requestAnimationFrame(() => {
    renderScheduled = false;
    render();
  });
}

function notify(message, kind = 'info', durationMs = 2800) {
  if (!toastRoot || !message) return;
  const el = document.createElement('div');
  el.className = `toast ${kind === 'error' ? 'toast--error' : kind === 'success' ? 'toast--success' : kind === 'gold' ? 'toast--gold' : ''}`;
  el.textContent = String(message);
  toastRoot.appendChild(el);
  setTimeout(() => {
    el.style.opacity = '0';
    el.style.transition = 'opacity 180ms ease';
    setTimeout(() => el.remove(), 220);
  }, durationMs);
}

async function copyText(text, successMsg = '已复制到剪贴板') {
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
    } else {
      const ta = document.createElement('textarea');
      ta.value = text;
      ta.setAttribute('readonly', '');
      ta.style.position = 'fixed';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.select();
      document.execCommand('copy');
      ta.remove();
    }
    notify(successMsg, 'success');
    return true;
  } catch {
    notify('复制失败，请手动长按地址复制', 'error');
    return false;
  }
}

function getBaseUrl() {
  const origin = window.location.origin;
  const host = window.location.hostname;
  // CRITICAL cloud/LAN fix: whenever accessed via any real domain or LAN IP (not loopback),
  // ALWAYS use window.location.origin so QR codes never leak a Docker container's 10.x.x.x IP.
  if (origin && !isLoopbackHost(host)) {
    return origin.replace(/\/$/, '');
  }
  if (appState.serverInfo && appState.serverInfo.primary_url) {
    return appState.serverInfo.primary_url.replace(/\/$/, '');
  }
  return origin;
}

function getJoinUrl(code) {
  const norm = normalizeRoomCode(code || appState.roomCode);
  return `${getBaseUrl()}/?room=${encodeURIComponent(norm)}`;
}

function getDisplayUrl(code) {
  const norm = normalizeRoomCode(code || appState.roomCode);
  return `${getBaseUrl()}/display?room=${encodeURIComponent(norm)}`;
}

function openDisplayTab(code) {
  const url = `/display?room=${encodeURIComponent(normalizeRoomCode(code || appState.roomCode))}`;
  window.open(url, '_blank', 'noopener');
}

// Audio Engine
const audio = new JudgeAudio({
  enabled: appState.voiceHostEnabled,
  volume: 0.85,
  serverTtsEnabled: false,
  onStateChange: (st) => {
    appState.audioState = st;
    scheduleRender();
  },
});
appState.audioState = audio.getState();

function syncAmbientAndShield() {
  const phase = appState.state ? appState.state.phase : '';
  const isNight = NIGHT_PHASES.has(phase);

  // OLED Night Shield only activates on player phones during night phases
  document.body.classList.toggle('night-shield', isNight && appState.mode === 'player');

  // Ambient masking noise only runs when this device is the Audio Host
  if (appState.voiceHostEnabled && appState.audioUnlocked) {
    const ruleAmbient = (appState.state && appState.state.rules && appState.state.rules.ambient_noise) || 'rain';
    if (isNight && ruleAmbient !== 'off') {
      audio.setAmbient(ruleAmbient);
    } else if (phase && !isNight) {
      audio.setAmbient('off');
    }
  } else {
    audio.setAmbient('off');
  }

  // Keep screen awake whenever hosting voice OR during an active match
  const inActiveGame = Boolean(phase && phase !== 'LOBBY' && phase !== 'GAME_OVER');
  audio.setWakeLockDesired(Boolean(appState.voiceHostEnabled || inActiveGame));
}

function unlockAudio() {
  const ok = audio.unlock();
  appState.audioUnlocked = ok;
  if (appState.voiceHostEnabled) {
    audio.setEnabled(true);
    if (appState.serverInfo && appState.serverInfo.tts && appState.serverInfo.tts.available && appState.mode === 'display') {
      // Allow display users to toggle server TTS smoothly; keep state synced
      appState.audioState = audio.getState();
    }
  }
  syncAmbientAndShield();
  scheduleRender();
  return ok;
}

function setVoiceHostEnabled(enabled) {
  const next = Boolean(enabled);
  appState.voiceHostEnabled = next;
  if (next && !appState.audioUnlocked) {
    audio.unlock();
    appState.audioUnlocked = true;
  }
  audio.setEnabled(next);
  syncAmbientAndShield();
  notify(next ? '已在本机开启法官语音公放' : '已关闭本机语音公放', next ? 'gold' : 'info');
  scheduleRender();
}

function setLocalUi(patch, rerender = true) {
  Object.assign(appState.localUi, patch || {});
  if (rerender) scheduleRender();
}

// Handle incoming WebSocket envelopes
function handleServerMessage(msg) {
  if (!msg || typeof msg !== 'object') return;

  if (msg.type === 'state') {
    const prevPhase = appState.state ? appState.state.phase : null;
    appState.state = msg.data || null;
    if (appState.state && Number.isFinite(Number(appState.state.server_ts)) && Number(appState.state.server_ts) > 0) {
      appState.serverClockOffsetSec = Number(appState.state.server_ts) - Date.now() / 1000;
    }
    if (appState.state && appState.state.room_code) {
      appState.roomCode = normalizeRoomCode(appState.state.room_code);
      if (appState.mode === 'player') {
        const nextUrl = `/?room=${encodeURIComponent(appState.roomCode)}`;
        if (window.location.pathname + window.location.search !== nextUrl) {
          window.history.replaceState(null, '', nextUrl);
        }
      }
    }
    const nextPhase = appState.state ? appState.state.phase : null;
    if (prevPhase !== nextPhase) {
      appState.lastPhase = nextPhase;
    }
    syncAmbientAndShield();
    scheduleRender();
    return;
  }

  if (msg.type === 'voice_cue') {
    if (appState.state) {
      appState.state.last_voice_cue = {
        cue_id: msg.cue_id,
        text: msg.text,
        sfx: msg.sfx || null,
        phase: msg.phase || appState.state.phase,
      };
    }
    const isDuplicate = msg.cue_id !== undefined && msg.cue_id === appState.lastCueId && !msg.replay;
    if (!isDuplicate) {
      appState.lastCueId = msg.cue_id;
      if (appState.voiceHostEnabled) {
        audio.speak(msg.text, {
          cue: msg.sfx || undefined,
          interrupt: Boolean(msg.replay || msg.priority === 'high'),
        });
      }
    }
    scheduleRender();
    return;
  }

  if (msg.type === 'error') {
    const text = msg.message || msg.code || '操作失败';
    notify(text, 'error', 3600);
    // If room vanished or session token became invalid, clear stale session and return to landing
    if (msg.code === 'room_not_found' || msg.code === 'session_not_found') {
      if (appState.roomCode) clearSession(appState.roomCode);
      client.disconnect();
      appState.state = null;
      appState.roomCode = '';
      appState.lastCueId = null;
      window.history.replaceState(null, '', appState.mode === 'display' ? '/display' : '/');
      scheduleRender();
    }
    return;
  }

  // pong ignored
}

const client = new GameClient({
  onMessage: handleServerMessage,
  onStatus: (status) => {
    appState.connectionStatus = status;
    scheduleRender();
  },
});

async function createRoom(payload) {
  setLocalUi({ busy: true });
  try {
    const res = await client.createRoom(payload);
    const code = normalizeRoomCode(res.room_code);
    appState.roomCode = code;
    appState.mode = 'player';
    appState.localUi.nickname = payload.host_name || '房主';
    client.connectAndJoin({
      roomCode: code,
      mode: 'player',
      name: payload.host_name || '房主',
      preferReconnect: false,
    });
    window.history.replaceState(null, '', `/?room=${encodeURIComponent(code)}`);
    notify(`已创建房间 ${code}`, 'success');
  } catch (err) {
    notify(err.message || '创建房间失败', 'error');
  } finally {
    setLocalUi({ busy: false });
  }
}

async function joinRoom(code, name, opts = {}) {
  const norm = normalizeRoomCode(code);
  if (!norm) {
    notify('请输入有效的房间号', 'error');
    return;
  }
  setLocalUi({ busy: true });
  try {
    await client.fetchRoomSummary(norm);
    appState.roomCode = norm;
    appState.mode = 'player';
    appState.localUi.nickname = name || '玩家';
    client.connectAndJoin({
      roomCode: norm,
      mode: 'player',
      name: name || '玩家',
      seat: opts.seat ?? null,
      reclaim: Boolean(opts.reclaim),
      preferReconnect: !opts.reclaim,
    });
    window.history.replaceState(null, '', `/?room=${encodeURIComponent(norm)}`);
  } catch (err) {
    notify(err.message || '加入房间失败', 'error');
  } finally {
    setLocalUi({ busy: false });
  }
}

function leaveRoom() {
  if (appState.roomCode) {
    clearSession(appState.roomCode);
  }
  client.disconnect();
  audio.setAmbient('off');
  audio.setWakeLockDesired(false);
  document.body.classList.remove('night-shield');
  appState.state = null;
  appState.roomCode = '';
  appState.lastCueId = null;
  appState.localUi.rulesOpen = false;
  appState.localUi.customOpen = false;
  appState.localUi.roomCodeInput = '';
  window.history.replaceState(null, '', '/');
  scheduleRender();
}

function send(type, payload = {}) {
  return client.send(type, payload);
}

function buildCtx() {
  return {
    state: appState.state,
    serverInfo: appState.serverInfo,
    connectionStatus: appState.connectionStatus,
    audio,
    audioState: appState.audioState || audio.getState(),
    audioUnlocked: appState.audioUnlocked,
    unlockAudio,
    voiceHostEnabled: appState.voiceHostEnabled,
    setVoiceHostEnabled,
    send,
    createRoom,
    joinRoom,
    leaveRoom,
    localUi: appState.localUi,
    setLocalUi,
    notify,
    copyText,
    openDisplayTab,
    getJoinUrl,
    getDisplayUrl,
    // Phone-only PWA & keep-alive extensions
    canInstallPwa: appState.canInstallPwa,
    installPwa,
    isIosInstallHint: appState.isIosInstallHint,
    wakeLockActive: Boolean(appState.audioState ? appState.audioState.wakeLockActive : audio.wakeLockActive),
    testVoice: () => audio.testVoice(),
    // Studio-grade Neural Judge Voice personas
    ttsPersonas: (appState.audioState && Array.isArray(appState.audioState.personas) && appState.audioState.personas.length > 0)
      ? appState.audioState.personas
      : ((appState.serverInfo && appState.serverInfo.tts && Array.isArray(appState.serverInfo.tts.personas)) ? appState.serverInfo.tts.personas : []),
    selectedVoice: (appState.audioState && appState.audioState.voice) || 'yunjian',
    setSelectedVoice: (id) => {
      audio.setVoice(id);
      scheduleRender();
    },
  };
}

function render() {
  if (!appRoot) return;
  const ctx = buildCtx();

  if (appState.mode === 'display') {
    if (!appState.state && !appState.roomCode) {
      renderLanding(appRoot, ctx);
      return;
    }
    renderDisplayView(appRoot, ctx);
    return;
  }

  if (!appState.state) {
    renderLanding(appRoot, ctx);
    return;
  }

  if (appState.state.phase === 'LOBBY') {
    renderLobby(appRoot, ctx);
    return;
  }

  renderPlayerGame(appRoot, ctx);
}

// Smooth 250ms in-place countdown updater (avoids re-rendering DOM and breaking gestures/inputs)
setInterval(() => {
  const paused = Boolean(appState.state && appState.state.paused);
  const nowSec = Date.now() / 1000 + appState.serverClockOffsetSec;

  document.querySelectorAll('[data-countdown-deadline]').forEach((el) => {
    const deadline = Number(el.dataset.countdownDeadline);
    if (!Number.isFinite(deadline) || deadline <= 0) return;
    const rem = Math.max(0, Math.ceil(deadline - nowSec));
    if (!paused) {
      el.textContent = `${rem}s`;
    }
    el.classList.toggle('text-danger', rem <= 10 && rem > 0);
  });

  document.querySelectorAll('[data-countdown-bar]').forEach((el) => {
    const deadline = Number(el.dataset.countdownBar);
    const total = Number(el.dataset.countdownTotal || 0);
    if (!Number.isFinite(deadline) || deadline <= 0 || !Number.isFinite(total) || total <= 0) return;
    const rem = Math.max(0, deadline - nowSec);
    const pct = Math.max(0, Math.min(100, (rem / total) * 100));
    if (!paused) {
      el.style.width = `${pct.toFixed(1)}%`;
    }
    el.classList.toggle('is-urgent', rem <= 10 && rem > 0);
  });
}, 250);

// Boot
async function boot() {
  render();
  try {
    appState.serverInfo = await client.fetchInfo();
    // Auto-enable Neural Server TTS when available (edge_tts on Render or macos_say locally)
    if (appState.serverInfo && appState.serverInfo.tts) {
      audio.configureServerTts(appState.serverInfo.tts);
      appState.audioState = audio.getState();
    }
    scheduleRender();
  } catch {
    notify('未能读取服务器信息，请确认本地服务正在运行', 'error', 4000);
  }

  // Auto-connect display mode when ?room=XXXX is present
  if (appState.mode === 'display' && appState.roomCode) {
    client.connectAndJoin({ roomCode: appState.roomCode, mode: 'display' });
    return;
  }

  // Auto-reconnect player session if ?room=XXXX matches saved localStorage session
  if (appState.mode === 'player' && appState.roomCode) {
    const saved = loadSession(appState.roomCode);
    if (saved && saved.session_token) {
      appState.localUi.nickname = saved.name || '';
      client.connectAndJoin({
        roomCode: appState.roomCode,
        mode: 'player',
        name: saved.name || '玩家',
        session_token: saved.session_token,
        preferReconnect: true,
      });
    }
  }
}

// PWA install prompt & Service Worker registration
if (typeof window !== 'undefined') {
  window.addEventListener('beforeinstallprompt', (e) => {
    e.preventDefault();
    appState.installPromptEvent = e;
    appState.canInstallPwa = true;
    scheduleRender();
  });
  window.addEventListener('appinstalled', () => {
    appState.installPromptEvent = null;
    appState.canInstallPwa = false;
    appState.isIosInstallHint = false;
    notify('已添加到主屏幕，下次可直接打开', 'success');
    scheduleRender();
  });
  if ('serviceWorker' in navigator) {
    const registerSw = () => {
      navigator.serviceWorker.register('/sw.js', { scope: '/' }).catch(() => {});
    };
    if (document.readyState === 'complete') {
      registerSw();
    } else {
      window.addEventListener('load', registerSw);
    }
  }
}

boot();
