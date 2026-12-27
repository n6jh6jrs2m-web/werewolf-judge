/**
 * Offline Chinese Werewolf Judge — Dedicated Tabletop Center Display View
 * Strictly public-info-only (DisplayViewState) — NEVER reads secret fields.
 * Designed for iPad / laptop placed center-table (1024px–1440px+ landscape & tablet).
 * Zero external dependencies, zero emojis.
 */

import { icon, ROLE_META } from './icons.js';
import { renderQrSvg } from './qr.js';

const NIGHT_PHASES = new Set([
  'NIGHT_START',
  'NIGHT_GUARD',
  'NIGHT_WOLF',
  'NIGHT_WITCH',
  'NIGHT_SEER',
  'NIGHT_HUNTER_STATUS',
]);

const PHASE_LABELS = {
  LOBBY: '等待玩家入座',
  ROLE_REVEAL: '分发底牌中',
  NIGHT_START: '天黑请闭眼',
  NIGHT_GUARD: '守卫请睁眼',
  NIGHT_WOLF: '狼人请睁眼',
  NIGHT_WITCH: '女巫请睁眼',
  NIGHT_SEER: '预言家请睁眼',
  NIGHT_HUNTER_STATUS: '猎人确认状态',
  SHERIFF_SIGNUP: '警长竞选 · 上警',
  SHERIFF_SPEECH: '警上发言',
  SHERIFF_VOTE: '警长投票',
  SHERIFF_PK_SPEECH: '警长 PK 发言',
  SHERIFF_PK_VOTE: '警长 PK 投票',
  DAWN_ANNOUNCE: '天亮了',
  BADGE_TRANSFER: '移交警徽',
  HUNTER_SHOOT: '猎人/狼王开枪',
  WHITE_WOLF_DRAG: '白狼王带人',
  LAST_WORDS: '发表遗言',
  DAY_ORDER_SELECT: '警长选择发言顺序',
  DAY_SPEECH: '白天发言',
  DAY_VOTE: '放逐投票',
  DAY_PK_SPEECH: '放逐 PK 发言',
  DAY_PK_VOTE: '放逐 PK 投票',
  IDIOT_REVEAL: '白痴翻牌',
  GAME_OVER: '终局复盘',
};

const DEATH_CAUSE_LABELS = {
  wolf_kill: '狼刀',
  witch_poison: '毒杀',
  milk_pierce: '奶穿',
  exile: '放逐',
  hunter_shot: '猎人枪杀',
  wolf_king_shot: '黑狼王带走',
  wolf_bomb: '自爆',
  white_wolf_drag: '白狼王带走',
};

const VOTE_OUTCOME_LABELS = {
  elected: '当选警长',
  badge_lost: '警徽流失',
  tie_pk: '平票 PK',
  exiled: '放逐出局',
  idiot_reveal: '白痴翻牌',
  tie_peace: '平票平安',
  abstain_peace: '全员弃票',
};

function formatVoteOutcome(outcome) {
  if (!outcome) return '';
  return VOTE_OUTCOME_LABELS[outcome] || String(outcome);
}

const AMBIENT_OPTIONS = [
  { id: 'rain', label: '雨声' },
  { id: 'fireplace', label: '壁炉' },
  { id: 'wind', label: '夜风' },
  { id: 'off', label: '关闭' },
];

const WIN_MODE_LABELS = { side: '屠边', city: '屠城' };
const SELF_SAVE_LABELS = { first_night: '仅首夜自救', never: '不可自救', always: '全程可自救' };
const BOMB_RULE_LABELS = { double_swallow: '双爆吞警徽', single_swallow: '单爆吞警徽' };

const HERO_BG_PATH = '/static/img/hero-bg.jpg';

function getCardArt(roleId) {
  if (roleId && ROLE_META[roleId]) {
    return `/static/img/cards/${encodeURIComponent(roleId)}.jpg`;
  }
  return '/static/img/cards/back.jpg';
}

const CURTAIN_META = {
  NIGHT_START: { title: '夜幕降临', subtitle: '天黑请闭眼', tone: '' },
  DAWN_ANNOUNCE: { title: '破晓时分', subtitle: '天亮了，请睁眼', tone: 'is-dawn' },
  WHITE_WOLF_DRAG: { title: '白狼王自爆', subtitle: '猩红獠牙 · 强行带人', tone: 'is-danger' },
  HUNTER_SHOOT: { title: '致命一枪', subtitle: '扳机已扣动', tone: 'is-danger' },
};

function getDisplayUi(container, state) {
  if (!container._dispUi) {
    container._dispUi = {
      roomCode: null,
      lastPhase: null,
      curtain: null,
      curtainTimer: null,
      curtainSeq: 0,
    };
  }
  const ui = container._dispUi;
  if (state?.room_code && ui.roomCode !== state.room_code) {
    ui.roomCode = state.room_code;
    ui.lastPhase = null;
    if (ui.curtainTimer) { clearTimeout(ui.curtainTimer); ui.curtainTimer = null; }
    ui.curtain = null;
  }
  const nextPhase = state?.phase || null;
  if (nextPhase && ui.lastPhase !== nextPhase) {
    const prev = ui.lastPhase;
    ui.lastPhase = nextPhase;
    if (prev) {
      let info = CURTAIN_META[nextPhase] || null;
      if (nextPhase === 'GAME_OVER') {
        const isGood = state?.winner === 'good';
        info = {
          title: isGood ? '黎明长存' : '暗夜降临',
          subtitle: isGood ? '好人阵营胜利' : '狼人阵营胜利',
          tone: isGood ? 'is-victory' : 'is-danger',
        };
      }
      if (info) {
        if (ui.curtainTimer) clearTimeout(ui.curtainTimer);
        ui.curtainSeq += 1;
        ui.curtain = { ...info, seq: ui.curtainSeq };
        ui.curtainTimer = setTimeout(() => {
          ui.curtain = null;
          ui.curtainTimer = null;
          const el = container?.querySelector?.('[data-disp-curtain]');
          if (el && typeof el.remove === 'function') el.remove();
        }, 1750);
      }
    }
  }
  return ui;
}

function renderPhaseCurtain(ui) {
  if (!ui?.curtain) return '';
  const c = ui.curtain;
  const toneCls = c.tone ? ` ${esc(c.tone)}` : '';
  return `
    <div class="phase-curtain${toneCls}" data-disp-curtain="${c.seq}" aria-hidden="true">
      <div class="phase-curtain-title">${esc(c.title)}</div>
      <div class="phase-curtain-rule"></div>
      <div class="phase-curtain-sub">${esc(c.subtitle)}</div>
    </div>`;
}

function esc(value) {
  return String(value ?? '').replace(/[&<>"']/g, (ch) => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;',
  }[ch]));
}

function formatRoleName(roleId) {
  if (!roleId) return '未知';
  return ROLE_META[roleId]?.name || String(roleId);
}

function formatDeathCause(cause) {
  if (!cause) return '出局';
  return DEATH_CAUSE_LABELS[cause] || String(cause);
}

function formatSeconds(sec) {
  if (!Number.isFinite(sec) || sec <= 0) return '0s';
  const s = Math.max(0, Math.ceil(sec));
  if (s >= 60) {
    const m = Math.floor(s / 60);
    const rem = s % 60;
    return `${m}:${String(rem).padStart(2, '0')}`;
  }
  return `${s}s`;
}

function formatWeight(w) {
  const n = Number(w);
  if (!Number.isFinite(n)) return '';
  return Math.abs(n - 1.5) < 0.01 ? '1.5' : String(n);
}

function computeCountdownTotal(state) {
  const phase = state?.phase;
  const rules = state?.rules || {};
  const fast = Boolean(rules.fast_mode);
  if (phase === 'DAY_SPEECH' || phase === 'DAY_PK_SPEECH' || phase === 'SHERIFF_SPEECH' || phase === 'SHERIFF_PK_SPEECH' || phase === 'LAST_WORDS') {
    const sp = Number(rules.speech_seconds || 120);
    return fast ? Math.min(sp || 10, 10) : (sp > 0 ? sp : 120);
  }
  if (NIGHT_PHASES.has(phase)) {
    const n = Number(rules.night_action_seconds || 20);
    if (phase === 'NIGHT_HUNTER_STATUS') return fast ? 4 : Math.min(8, n);
    return fast ? 4 : n;
  }
  return Math.max(15, Math.ceil(Number(state?.remaining_seconds || 0)));
}

function getTimerValues(state) {
  if (state?.paused) {
    return { deadline: null, remaining: Number(state?.remaining_seconds || 0), total: computeCountdownTotal(state), pct: 100 };
  }
  const deadline = Number(state?.phase_deadline);
  const serverTs = Number(state?.server_ts) || Date.now() / 1000;
  if (!Number.isFinite(deadline) || deadline <= 0) {
    return { deadline: null, remaining: 0, total: computeCountdownTotal(state), pct: 0 };
  }
  const remaining = Math.max(0, deadline - serverTs);
  const total = Math.max(computeCountdownTotal(state), remaining, 1);
  const pct = Math.max(0, Math.min(100, (remaining / total) * 100));
  return { deadline, remaining, total, pct };
}

function safeRenderQr(url) {
  if (!url) return '';
  try {
    return renderQrSvg(url, { size: 220, margin: 3 });
  } catch {
    return `<div class="text-muted" style="padding:var(--space-6);font-size:var(--text-xs);">二维码生成失败</div>`;
  }
}

/* =========================================================================
 * Audio Unlock & Judge Voice Control Bar
 * ========================================================================= */

function renderAudioControlBar(ctx) {
  const unlocked = Boolean(ctx.audioUnlocked);
  const audioState = ctx.audioState || {};
  const enabled = audioState.enabled !== false;
  const serverTts = Boolean(audioState.serverTtsEnabled);
  const ttsAvailable = Boolean(ctx.serverInfo?.tts?.available);
  const volume = Number.isFinite(audioState.volume) ? audioState.volume : 0.85;
  const ambient = audioState.ambientMode || 'off';
  const lastText = audioState.lastText || '';
  const wakeActive = Boolean(ctx?.wakeLockActive);
  const canTestVoice = typeof ctx?.testVoice === 'function';
  const personas = Array.isArray(ctx?.ttsPersonas) ? ctx.ttsPersonas : [];
  const selectedVoice = ctx?.selectedVoice || audioState.voice || personas[0]?.id || '';

  if (!unlocked) {
    return `
      <section class="card card-accent-gold row-between" style="flex-wrap:wrap;gap:var(--space-3);padding:var(--space-3) var(--space-4);">
        <div class="row">
          ${icon('volume', 'icon-md text-accent')}
          <div>
            <strong>桌中公放法官语音未解锁</strong>
            <div class="text-muted" style="font-size:var(--text-xs);">点击右侧按钮解锁 iPad/浏览器音频与夜间掩蔽环境音</div>
          </div>
        </div>
        <div class="row-wrap" style="gap:var(--space-2);">
          ${canTestVoice ? `
            <button type="button" class="btn btn-outline btn-lg" data-disp-action="test-voice">
              ${icon('sparkles', 'icon-sm')} 测试播报
            </button>` : ''}
          <button type="button" class="btn btn-gold btn-lg" data-disp-action="unlock-audio">
            ${icon('volume', 'icon-sm')} 点击开启法官语音与环境音
          </button>
        </div>
      </section>`;
  }

  return `
    <section class="card card-compact stack-sm voice-studio" style="gap:var(--space-2);">
      <div class="row-wrap" style="justify-content:space-between;gap:var(--space-3);">
        <div class="row-wrap" style="gap:var(--space-2);">
          <button type="button" class="btn btn-sm ${enabled ? 'btn-primary' : 'btn-outline'}" data-disp-action="toggle-audio">
            ${icon(enabled ? 'volume' : 'volume_off', 'icon-sm')} ${enabled ? '语音开启' : '已静音'}
          </button>
          ${canTestVoice ? `
            <button type="button" class="btn btn-sm btn-outline" data-disp-action="test-voice">
              ${icon('sparkles', 'icon-sm')} 测试播报
            </button>` : ''}
          <button type="button" class="btn btn-sm btn-outline" data-disp-action="replay-voice" ${lastText ? '' : 'disabled'}>
            ${icon('refresh', 'icon-sm')} 重播
          </button>
          ${ttsAvailable ? `
            <button type="button" class="btn btn-sm ${serverTts ? 'btn-gold' : 'btn-outline'}" data-disp-action="toggle-server-tts" title="切换服务端神经语音或浏览器语音">
              ${serverTts ? '神经语音' : '浏览器语音'}
            </button>` : `<span class="badge">浏览器语音</span>`}
          <span class="badge ${wakeActive ? 'badge-primary' : ''}">
            ${icon(wakeActive ? 'sun' : 'alert', 'icon-xs')} ${wakeActive ? '屏幕常亮' : '建议开启防熄屏'}
          </span>
        </div>

        <div class="row" style="min-width:160px;gap:var(--space-2);">
          <small class="text-muted shrink-0">音量</small>
          <input type="range" min="0" max="1" step="0.05" value="${volume.toFixed(2)}" aria-label="法官音量" data-disp-volume style="width:110px;">
        </div>

        <div class="row-wrap" style="gap:6px;">
          <small class="text-muted">环境音：</small>
          ${AMBIENT_OPTIONS.map((opt) => `
            <button type="button" class="btn btn-sm ${ambient === opt.id ? 'btn-gold' : 'btn-ghost'}" style="min-height:36px;padding:0 10px;" data-disp-action="set-ambient" data-ambient="${opt.id}">
              ${esc(opt.label)}
            </button>`).join('')}
        </div>
      </div>

      ${personas.length > 0 ? `
        <div class="row-wrap" style="gap:6px;padding-top:4px;border-top:1px solid var(--color-border);">
          <small class="text-muted shrink-0">法官音色：</small>
          ${personas.map((p) => `
            <button type="button" class="btn btn-sm ${selectedVoice === p.id ? 'btn-gold' : 'btn-outline'}" style="min-height:32px;padding:0 10px;font-size:var(--text-xs);" data-disp-action="select-voice" data-voice="${esc(p.id)}" title="${esc(p.style || '')}">
              ${esc(p.label || p.id)}
            </button>`).join('')}
        </div>` : ''}
    </section>`;
}

/* =========================================================================
 * Judge Subtitle Stage
 * ========================================================================= */

function renderSubtitleStage(state) {
  const phase = state?.phase || 'LOBBY';
  const isNight = NIGHT_PHASES.has(phase);
  const t = getTimerValues(state);
  const radius = 19;
  const circum = 2 * Math.PI * radius;
  const dashOffset = t.deadline ? circum * (1 - t.pct / 100) : 0;
  const urgent = t.deadline && t.remaining > 0 && t.remaining <= 8;
  const cueText = state?.last_voice_cue?.text || state?.active_prompt?.title || PHASE_LABELS[phase] || phase;
  const promptSub = state?.active_prompt?.subtitle || '';

  return `
    <section class="judge-banner ${isNight ? 'is-night' : (phase === 'DAWN_ANNOUNCE' ? 'is-dawn' : 'is-day')}" style="padding:var(--space-4) var(--space-5);gap:var(--space-3);">
      <div class="judge-banner-top">
        <div class="row-wrap">
          <span class="badge ${isNight ? 'badge-purple' : (phase === 'GAME_OVER' ? 'badge-primary' : 'badge-gold')}">
            ${icon(isNight ? 'moon' : (phase === 'GAME_OVER' ? 'crown' : 'sun'), 'icon-xs')}
            ${esc(PHASE_LABELS[phase] || phase)}
          </span>
          ${state?.paused ? `<span class="badge badge-danger">${icon('pause', 'icon-xs')} 已暂停</span>` : ''}
          ${state?.badge_swallowed ? `<span class="badge">警徽已流失</span>` : ''}
        </div>

        ${t.deadline ? `
          <div class="judge-timer-wrap">
            <div class="timer-ring${urgent ? ' is-urgent' : ''}">
              <svg viewBox="0 0 46 46" aria-hidden="true">
                <circle class="timer-ring-track" cx="23" cy="23" r="${radius}"></circle>
                <circle class="timer-ring-progress" cx="23" cy="23" r="${radius}" stroke-dasharray="${circum.toFixed(2)}" stroke-dashoffset="${dashOffset.toFixed(2)}"></circle>
              </svg>
              <span class="timer-ring-text" data-countdown-deadline="${t.deadline.toFixed(3)}">${formatSeconds(t.remaining)}</span>
            </div>
          </div>` : ''}
      </div>

      <div class="judge-subtitle" style="font-size:clamp(1.2rem,2.3vw,1.75rem);font-weight:700;line-height:1.4;">
        ${esc(cueText)}
      </div>
      ${promptSub ? `<div class="text-secondary" style="font-size:var(--text-sm);">${esc(promptSub)}</div>` : ''}

      ${t.deadline ? `
        <div class="timer-bar">
          <div class="timer-bar-fill${urgent ? ' is-urgent' : ''}" style="width:${t.pct.toFixed(1)}%;" data-countdown-bar="${t.deadline.toFixed(3)}" data-countdown-total="${t.total}"></div>
        </div>` : ''}
    </section>`;
}

/* =========================================================================
 * Circular Tabletop Seat Ring (6–16 seats via trigonometry)
 * ========================================================================= */

function renderSeatRing(state) {
  const total = Math.max(6, Number(state?.player_count || state?.players?.length || 6));
  const phase = state?.phase || 'LOBBY';
  const isNight = NIGHT_PHASES.has(phase);
  const isGameOver = phase === 'GAME_OVER';
  const playersMap = new Map((state?.players || []).map((p) => [p.seat, p]));
  const votedSet = new Set(state?.vote_progress?.voted_seats || []);
  const curSpeaker = state?.current_speaker;
  const rx = total >= 13 ? 42.5 : 40.5;
  const ry = total >= 13 ? 40.5 : 38.5;
  const compactSize = total >= 13 ? 'width:clamp(58px,6.4vw,76px);min-height:clamp(58px,6.4vw,76px);' : '';

  const nodes = [];
  for (let i = 0; i < total; i++) {
    const seat = i + 1;
    const p = playersMap.get(seat);
    const angle = -Math.PI / 2 + (i / total) * Math.PI * 2;
    const x = 50 + rx * Math.cos(angle);
    const y = 50 + ry * Math.sin(angle);

    const classes = ['seat-node'];
    let statusHtml = '';
    let artBadgeHtml = '';

    if (p) {
      if (!p.alive) classes.push('is-dead');
      if (p.is_sheriff) classes.push('is-sheriff');
      if (curSpeaker === seat) classes.push('is-speaking');
      if (votedSet.has(seat)) classes.push('is-voted');
      if (p.idiot_flipped) classes.push('is-flipped-idiot');
      if (p.is_bot) classes.push('is-bot');
      if (!p.is_bot && !p.connected) classes.push('is-disconnected');

      const publicArtRole = (isGameOver && p.role) ? p.role : (p.revealed_role || null);
      if (publicArtRole) {
        artBadgeHtml = `<img class="seat-art-badge" src="${esc(getCardArt(publicArtRole))}" alt="${esc(formatRoleName(publicArtRole))}" style="position:absolute;inset:0;width:100%;height:100%;object-fit:cover;border-radius:50%;opacity:0.42;pointer-events:none;">`;
      }

      if (isGameOver && p.role) {
        statusHtml = `<span class="seat-node-status" style="color:${p.team === 'wolf' ? 'var(--color-danger-text)' : 'var(--color-primary-text)'};">${esc(formatRoleName(p.role))}</span>`;
      } else if (p.revealed_role) {
        statusHtml = `<span class="seat-node-status" style="color:var(--color-info-text);">${esc(formatRoleName(p.revealed_role))}</span>`;
      } else if (curSpeaker === seat) {
        statusHtml = `<span class="seat-node-status" style="color:var(--color-accent-text);">${icon('mic', 'icon-xs')} 发言</span>`;
      } else if (votedSet.has(seat)) {
        statusHtml = `<span class="seat-node-status" style="color:var(--color-primary-text);">${icon('check', 'icon-xs')} 已投</span>`;
      } else if (!p.alive) {
        statusHtml = `<span class="seat-node-status" style="color:var(--color-danger-text);">${icon('skull', 'icon-xs')} 出局</span>`;
      } else if (phase === 'LOBBY' && p.is_bot) {
        statusHtml = `<span class="seat-node-status">${icon('bot', 'icon-xs')} 机器人</span>`;
      } else if (!p.is_bot && !p.connected) {
        statusHtml = `<span class="seat-node-status" style="color:var(--color-danger-text);">离线</span>`;
      }
    }

    nodes.push(`
      <div class="${classes.join(' ')}" style="--x:${x.toFixed(2)}%;--y:${y.toFixed(2)}%;${compactSize}">
        ${artBadgeHtml}
        ${p?.is_sheriff ? `<div class="seat-node-sheriff" title="警长">${icon('sheriff', 'icon-xs')}</div>` : ''}
        <span class="seat-node-num" style="position:relative;z-index:2;${!p ? 'opacity:0.35;' : ''}">${seat}</span>
        <span class="seat-node-name" style="position:relative;z-index:2;">${p ? esc(p.name) : '空位'}</span>
        ${statusHtml}
      </div>`);
  }

  const seatedPlayers = (state?.players || []).filter((p) => p.seat != null);
  const aliveCount = seatedPlayers.filter((p) => p.alive).length;
  const centerLabel = phase === 'LOBBY'
    ? `${seatedPlayers.length} / ${total} 已入座`
    : (isNight ? `第 ${Math.max(1, state?.night_number || 1)} 夜` : (phase === 'GAME_OVER' ? (state?.winner === 'good' ? '好人胜' : '狼人胜') : `第 ${Math.max(1, state?.day_number || 1)} 天`));

  return `
    <div class="seat-ring" aria-label="圆桌座位图">
      ${nodes.join('')}
      <div class="seat-ring-center">
        <div class="seat-ring-emblem${isNight ? ' is-night' : ''}">
          ${icon(isNight ? 'moon' : (phase === 'GAME_OVER' ? 'crown' : (phase === 'LOBBY' ? 'users' : 'sun')), 'icon-lg')}
        </div>
        <div style="font-size:clamp(1rem,1.8vw,1.35rem);font-weight:800;">${esc(centerLabel)}</div>
        ${phase !== 'LOBBY' ? `<small class="text-muted">存活 ${aliveCount} / ${total}</small>` : `<small class="text-muted">房号 ${esc(state?.room_code || '')}</small>`}
      </div>
    </div>`;
}

/* =========================================================================
 * Side Panels: Lobby QR, Live Votes / Timeline, Game Over Replay
 * ========================================================================= */

function renderLobbyQrPanel(state, ctx) {
  const code = state?.room_code || '';
  const joinUrl = ctx.getJoinUrl?.(code) || '';
  const rules = state?.rules || {};
  const roleCounts = state?.role_counts || {};
  const roleChips = Object.entries(roleCounts)
    .filter(([, count]) => count > 0)
    .map(([roleId, count]) => `<span class="chip">${esc(formatRoleName(roleId))} × ${count}</span>`)
    .join('');

  return `
    <aside class="qr-panel">
      <div class="display-code-hero">${esc(code)}</div>
      <div class="qr-frame">${safeRenderQr(joinUrl)}</div>
      <div class="qr-url">${esc(joinUrl)}</div>
      <button type="button" class="btn btn-outline btn-sm btn-block" data-disp-action="copy-url" data-url="${esc(joinUrl)}">
        ${icon('copy', 'icon-xs')} 复制入座链接
      </button>
      <div class="divider"></div>
      <div class="row-wrap row-center">${roleChips}</div>
      <div class="row-wrap row-center" style="font-size:var(--text-xs);color:var(--color-text-muted);">
        <span>${esc(WIN_MODE_LABELS[rules.win_mode] || '屠边')}</span>
        <span>·</span>
        <span>${esc(SELF_SAVE_LABELS[rules.witch_self_save] || '仅首夜自救')}</span>
        <span>·</span>
        <span>${rules.sheriff_enabled ? '有警徽' : '无警徽'}</span>
        <span>·</span>
        <span>${esc(BOMB_RULE_LABELS[rules.wolf_bomb_badge_rule] || '双爆吞警徽')}</span>
      </div>
    </aside>`;
}

function renderVoteMatrix(voteRecord, titleOverride = '') {
  if (!voteRecord) return '';
  const votes = voteRecord.votes || {};
  const weights = voteRecord.weights || {};
  const tallies = voteRecord.tallies || {};
  const winners = new Set((voteRecord.winner_seats || []).map((s) => String(s)));
  const isExile = voteRecord.phase === 'DAY_VOTE' || voteRecord.phase === 'DAY_PK_VOTE';

  const groups = new Map();
  const abstainVoters = [];
  for (const [voterStr, targetVal] of Object.entries(votes)) {
    const w = Number(weights[voterStr] ?? 1.0);
    if (targetVal === null || targetVal === undefined) {
      abstainVoters.push({ seat: Number(voterStr), weight: w });
    } else {
      const key = String(targetVal);
      if (!groups.has(key)) groups.set(key, { key, targetSeat: Number(targetVal), voters: [], total: 0 });
      const g = groups.get(key);
      g.voters.push({ seat: Number(voterStr), weight: w });
      g.total += w;
    }
  }
  for (const [key, val] of Object.entries(tallies)) {
    if (!groups.has(key)) groups.set(key, { key, targetSeat: Number(key), voters: [], total: Number(val) });
    else groups.get(key).total = Number(val);
  }

  const rows = Array.from(groups.values()).sort((a, b) => (b.total - a.total) || (a.targetSeat - b.targetSeat));
  const maxTotal = rows.reduce((m, r) => Math.max(m, r.total), 1);

  return `
    <section class="card card-compact stack-sm">
      <div class="row-between">
        <div class="card-title" style="font-size:var(--text-sm);">
          ${icon('users', 'icon-sm')} <span>${esc(titleOverride || voteRecord.round_label || '票型统计')}</span>
        </div>
        ${voteRecord.outcome ? `<span class="badge ${isExile ? 'badge-danger' : 'badge-gold'}">${esc(formatVoteOutcome(voteRecord.outcome))}</span>` : ''}
      </div>
      <div class="vote-matrix">
        ${rows.map((r) => {
          const pct = Math.max(4, Math.min(100, (r.total / maxTotal) * 100));
          const isWin = winners.has(r.key);
          r.voters.sort((a, b) => a.seat - b.seat);
          return `
            <div class="vote-row${isWin ? (isExile ? ' is-exiled' : ' is-leader') : ''}">
              <div class="vote-row-head">
                <div class="vote-target"><span class="mono">${r.targetSeat} 号</span></div>
                <span class="vote-total">${formatWeight(r.total)} 票</span>
              </div>
              <div class="vote-bar"><div class="vote-bar-fill" style="width:${pct.toFixed(1)}%;"></div></div>
              <div class="vote-chips">
                ${r.voters.map((v) => `<span class="chip${Math.abs(v.weight - 1.5) < 0.01 ? ' chip-sheriff' : ''}">${v.seat}号${Math.abs(v.weight - 1.5) < 0.01 ? '(1.5)' : ''}</span>`).join('')}
              </div>
            </div>`;
        }).join('')}
        ${abstainVoters.length > 0 ? `
          <div class="vote-row">
            <div class="vote-row-head">
              <div class="vote-target text-muted"><span>弃票</span></div>
              <span class="vote-total text-muted">${abstainVoters.length} 人</span>
            </div>
            <div class="vote-chips">
              ${abstainVoters.sort((a, b) => a.seat - b.seat).map((v) => `<span class="chip">${v.seat}号</span>`).join('')}
            </div>
          </div>` : ''}
      </div>
    </section>`;
}

function renderTimelineItem(entry, isReplay = false) {
  const kind = String(entry?.kind || '');
  let cls = '';
  let ic = 'log';
  if (kind.includes('death') || kind.includes('kill') || kind.includes('poison') || kind.includes('bomb') || kind.includes('shoot') || kind.includes('drag') || kind.includes('exile') || kind.includes('milk')) {
    cls = ' is-death';
    ic = 'skull';
  } else if (kind.includes('night') || kind.includes('guard') || kind.includes('seer')) {
    cls = ' is-night';
    ic = 'moon';
  } else if (kind.includes('sheriff') || kind.includes('badge') || kind.includes('order')) {
    cls = ' is-sheriff';
    ic = 'sheriff';
  } else if (kind.includes('save') || kind.includes('peace') || kind.includes('win') || kind.includes('idiot')) {
    cls = ' is-good';
    ic = 'sparkles';
  }
  const text = isReplay ? entry.summary : entry.text;
  const stageLabel = isReplay && entry.night > 0 && String(entry.phase || '').startsWith('NIGHT')
    ? `第 ${entry.night} 夜`
    : (entry.day > 0 ? `第 ${entry.day} 天` : '开局');

  return `
    <div class="timeline-item${cls}">
      <div class="timeline-item-icon">${icon(ic, 'icon-sm')}</div>
      <div class="timeline-item-body">
        <div class="timeline-item-meta">
          <span>${esc(stageLabel)}</span>
          ${entry.phase ? `<span>· ${esc(PHASE_LABELS[entry.phase] || entry.phase)}</span>` : ''}
        </div>
        <div class="timeline-item-text">${esc(text)}</div>
      </div>
    </div>`;
}

function renderPublicSidePanel(state) {
  const queue = state?.speech_queue || [];
  const cur = state?.current_speaker;
  const logs = Array.isArray(state?.public_log) ? [...state.public_log].reverse() : [];
  const vp = state?.vote_progress || {};

  return `
    <aside class="display-stage-side">
      ${vp.total_voters > 0 ? `
        <section class="card card-compact row-between">
          <span class="row" style="font-size:var(--text-sm);font-weight:600;">${icon('check', 'icon-sm text-primary')} 投票进度</span>
          <span class="badge badge-gold tabular-nums">${vp.voted_count || 0} / ${vp.total_voters}</span>
        </section>` : ''}

      ${queue.length > 0 ? `
        <section class="card card-compact stack-sm">
          <div class="card-title" style="font-size:var(--text-sm);">${icon('mic', 'icon-sm')} <span>当前麦序</span></div>
          <div class="row-wrap">
            ${queue.map((s) => `
              <span class="chip${s === state?.sheriff_seat ? ' chip-sheriff' : ''}" style="${s === cur ? 'background:var(--color-accent-bright);color:var(--color-text-on-accent);border-color:var(--color-accent-bright);' : ''}">
                ${s === cur ? icon('mic', 'icon-xs') : ''}${s}号
              </span>`).join('')}
          </div>
        </section>` : ''}

      ${state?.latest_vote ? renderVoteMatrix(state.latest_vote, '最新票型') : ''}

      <section class="card card-compact stack-sm">
        <div class="card-title" style="font-size:var(--text-sm);">${icon('log', 'icon-sm')} <span>公开记录</span></div>
        <div class="display-log-scroll">
          <div class="timeline-list">
            ${logs.length === 0 ? `<small class="text-muted">暂无公开记录</small>` : logs.map((e) => renderTimelineItem(e, false)).join('')}
          </div>
        </div>
      </section>
    </aside>`;
}

function renderGameOverPanel(state) {
  const isGoodWin = state?.winner === 'good';
  const players = state?.players || [];
  const replayLog = Array.isArray(state?.replay_log) ? state.replay_log : [];

  return `
    <div class="stack">
      <section class="card ${isGoodWin ? 'card-accent-primary' : 'card-accent-danger'} row-between" style="flex-wrap:wrap;padding:var(--space-5);">
        <div class="row">
          <div style="width:64px;height:64px;border-radius:50%;display:flex;align-items:center;justify-content:center;background:${isGoodWin ? 'var(--color-primary-soft)' : 'var(--color-danger-soft)'};color:${isGoodWin ? 'var(--color-primary-text)' : 'var(--color-danger-text)'};">
            ${icon(isGoodWin ? 'crown' : 'werewolf', 'icon-xl')}
          </div>
          <div>
            <h1>${isGoodWin ? '好人阵营胜利' : '狼人阵营胜利'}</h1>
            ${state?.win_reason ? `<p>${esc(state.win_reason)}</p>` : ''}
          </div>
        </div>
        <span class="badge ${isGoodWin ? 'badge-primary' : 'badge-danger'}" style="font-size:var(--text-sm);padding:6px 14px;">完整复盘已解锁</span>
      </section>

      <div class="display-stage">
        <div class="display-stage-main">
          ${renderSeatRing(state)}
          <section class="card stack-sm">
            <div class="card-title">${icon('users', 'icon-sm')} <span style="font-family:var(--font-display);">全员身份揭晓 · 命运塔罗</span></div>
            <div class="replay-card-grid" style="display:grid;grid-template-columns:repeat(auto-fill,minmax(130px,1fr));gap:var(--space-2);">
              ${players.map((p) => {
                const isWolf = p.team === 'wolf';
                const art = getCardArt(p.role);
                return `
                  <div class="card-muted" style="padding:0;overflow:hidden;position:relative;aspect-ratio:2/3;border-color:${isWolf ? 'rgba(239,68,68,0.48)' : 'rgba(212,175,110,0.38)'};${p.alive ? '' : 'filter:saturate(0.45);'}">
                    <img src="${esc(art)}" alt="${esc(formatRoleName(p.role))}" loading="lazy" style="position:absolute;inset:0;width:100%;height:100%;object-fit:cover;">
                    <div style="position:absolute;inset:0;background:linear-gradient(180deg,rgba(8,9,13,0.62) 0%,transparent 35%,rgba(8,9,13,0.78) 68%,rgba(8,9,13,0.96) 100%);"></div>
                    <div class="row-between" style="position:relative;z-index:2;padding:6px 8px;">
                      <span class="mono" style="font-weight:800;font-size:var(--text-xs);text-shadow:0 1px 4px #000;">${p.seat}号</span>
                      ${p.alive ? `<span class="badge badge-primary" style="font-size:10px;padding:1px 6px;">存活</span>` : `<span class="badge badge-danger" style="font-size:10px;padding:1px 6px;">出局</span>`}
                    </div>
                    <div class="stack-sm" style="position:absolute;left:0;right:0;bottom:0;z-index:2;padding:8px;gap:2px;">
                      <span style="font-family:var(--font-display);font-weight:700;font-size:var(--text-base);color:${isWolf ? 'var(--color-danger-text)' : 'var(--color-accent-text)'};">${esc(formatRoleName(p.role))}</span>
                      <span class="truncate" style="font-size:var(--text-xs);color:#F4EFE6;">${esc(p.name)}</span>
                      <small style="font-size:10px;color:#A39D93;">${p.alive ? '存活至终局' : `${p.death_day != null ? `第${p.death_day}天 · ` : ''}${formatDeathCause(p.death_cause)}`}</small>
                    </div>
                  </div>`;
              }).join('')}
            </div>
          </section>
        </div>

        <aside class="display-stage-side">
          <section class="card card-compact stack-sm">
            <div class="card-title" style="font-size:var(--text-sm);">${icon('log', 'icon-sm')} <span>完整赛后复盘 (${replayLog.length})</span></div>
            <div class="display-log-scroll">
              <div class="timeline-list">
                ${replayLog.length === 0 ? `<small class="text-muted">暂无复盘记录</small>` : replayLog.map((ev) => renderTimelineItem(ev, true)).join('')}
              </div>
            </div>
          </section>
        </aside>
      </div>
    </div>`;
}

/* =========================================================================
 * Event Binding (Delegated once per container)
 * ========================================================================= */

function bindEvents(container) {
  if (container._dispEventsBound) return;
  container._dispEventsBound = true;

  container.addEventListener('click', (e) => {
    if (!container.querySelector('[data-disp-root]')) return;
    const btn = e.target.closest('[data-disp-action]');
    if (!btn || btn.disabled) return;
    const ctx = container._dispCtx;
    if (!ctx) return;

    switch (btn.dataset.dispAction) {
      case 'unlock-audio':
        ctx.unlockAudio?.();
        ctx.audio?.setEnabled?.(true);
        ctx.setVoiceHostEnabled?.(true);
        renderDisplayView(container, ctx);
        break;
      case 'toggle-audio':
        ctx.unlockAudio?.();
        ctx.audio?.setEnabled?.(!(ctx.audioState?.enabled));
        renderDisplayView(container, ctx);
        break;
      case 'replay-voice':
        ctx.unlockAudio?.();
        ctx.audio?.replayLast?.();
        break;
      case 'test-voice':
        ctx.unlockAudio?.();
        if (typeof ctx.testVoice === 'function') ctx.testVoice();
        break;
      case 'select-voice':
        ctx.unlockAudio?.();
        if (typeof ctx.setSelectedVoice === 'function') ctx.setSelectedVoice(btn.dataset.voice || '');
        else ctx.audio?.setVoice?.(btn.dataset.voice || '');
        renderDisplayView(container, ctx);
        break;
      case 'toggle-server-tts':
        ctx.unlockAudio?.();
        ctx.audio?.setServerTts?.(!(ctx.audioState?.serverTtsEnabled));
        renderDisplayView(container, ctx);
        break;
      case 'set-ambient':
        ctx.unlockAudio?.();
        ctx.audio?.setAmbient?.(btn.dataset.ambient || 'off');
        renderDisplayView(container, ctx);
        break;
      case 'copy-url':
        ctx.copyText?.(btn.dataset.url || '', '已复制入座链接');
        break;
      default:
        break;
    }
  });

  container.addEventListener('input', (e) => {
    if (!container.querySelector('[data-disp-root]')) return;
    const slider = e.target.closest('[data-disp-volume]');
    if (!slider) return;
    const ctx = container._dispCtx;
    if (!ctx) return;
    const vol = Number(slider.value);
    if (Number.isFinite(vol)) ctx.audio?.setVolume?.(vol);
  });
}

/* =========================================================================
 * Main Export
 * ========================================================================= */

export function renderDisplayView(container, ctx) {
  if (!container) return;
  container._dispCtx = ctx;
  bindEvents(container);

  const state = ctx?.state;
  const conn = ctx?.connectionStatus || 'offline';
  const dotClass = conn === 'connected' ? '' : (conn === 'connecting' ? ' is-connecting' : ' is-offline');

  if (!state) {
    container.innerHTML = `
      <div class="app-shell" data-disp-root="true">
        <header class="topbar">
          <div class="topbar-brand">
            <span class="conn-dot${dotClass}"></span>
            <span class="topbar-title">月帷法官 · 桌中公放大屏</span>
          </div>
        </header>
        <main class="app-main app-main--wide">
          <section class="card text-center stack" style="padding:var(--space-10) var(--space-4);">
            <div style="margin:0 auto;color:var(--color-accent-text);">${icon('tv', 'icon-2xl')}</div>
            <h2>正在连接房间…</h2>
            <small class="text-muted">请确认地址栏包含 ?room=XXXX，并与房主处于同一 Wi-Fi 或手机热点。</small>
          </section>
        </main>
      </div>`;
    return;
  }

  const phase = state.phase || 'LOBBY';
  const isLobby = phase === 'LOBBY';
  const isGameOver = phase === 'GAME_OVER';
  const isNight = NIGHT_PHASES.has(phase);
  const ui = getDisplayUi(container, state);

  container.innerHTML = `
    <div class="app-shell" data-disp-root="true" style="position:relative;">
      <div aria-hidden="true" style="position:fixed;inset:0;z-index:0;pointer-events:none;background:url('${esc(HERO_BG_PATH)}') center/cover no-repeat;opacity:${isNight ? '0.12' : '0.24'};filter:saturate(0.85);"></div>
      <div aria-hidden="true" style="position:fixed;inset:0;z-index:0;pointer-events:none;background:radial-gradient(ellipse at center,rgba(8,9,13,0.45) 0%,rgba(8,9,13,0.92) 85%);"></div>
      <header class="topbar" style="position:relative;z-index:var(--z-topbar);">
        <div class="topbar-brand">
          <span class="conn-dot${dotClass}"></span>
          <span class="topbar-title">月帷法官 · 公放大屏</span>
          <span class="topbar-room-code">${esc(state.room_code || '----')}</span>
          <span class="badge ${isNight ? 'badge-purple' : (isGameOver ? 'badge-primary' : 'badge-gold')}">
            ${icon(isNight ? 'moon' : (isGameOver ? 'crown' : 'sun'), 'icon-xs')}
            ${esc(PHASE_LABELS[phase] || phase)}
          </span>
        </div>
        <div class="topbar-actions">
          <span class="badge">${icon('users', 'icon-xs')} ${(state.players || []).filter((p) => p.seat != null && (isLobby || p.alive)).length}/${state.player_count || 0}</span>
        </div>
      </header>

      <main class="app-main app-main--wide" style="position:relative;z-index:1;gap:var(--space-4);">
        ${renderAudioControlBar(ctx)}
        ${isGameOver ? renderGameOverPanel(state) : `
          <div class="display-stage${isLobby ? ' display-stage--with-qr' : ''}">
            ${isLobby ? renderLobbyQrPanel(state, ctx) : ''}
            <div class="display-stage-main">
              ${renderSubtitleStage(state)}
              ${renderSeatRing(state)}
            </div>
            ${renderPublicSidePanel(state)}
          </div>`}
      </main>
      ${renderPhaseCurtain(ui)}
    </div>`;
}
