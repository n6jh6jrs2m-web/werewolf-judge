/**
 * Offline Chinese Werewolf Judge — Player & Host Mobile View
 * Pure ES2022 module, zero external dependencies, zero emojis.
 * Strictly adheres to docs/CONTRACT.md Sections 2, 4, 5, 6, and 7.
 */

import { icon, ROLE_META } from './icons.js';

const NIGHT_PHASES = new Set([
  'NIGHT_START',
  'NIGHT_GUARD',
  'NIGHT_WOLF',
  'NIGHT_WITCH',
  'NIGHT_SEER',
  'NIGHT_HUNTER_STATUS',
]);

const SHERIFF_PHASES = new Set([
  'SHERIFF_SIGNUP',
  'SHERIFF_SPEECH',
  'SHERIFF_VOTE',
  'SHERIFF_PK_SPEECH',
  'SHERIFF_PK_VOTE',
]);

const BOMBABLE_DAY_PHASES = new Set([
  'SHERIFF_SIGNUP',
  'SHERIFF_SPEECH',
  'SHERIFF_VOTE',
  'SHERIFF_PK_SPEECH',
  'SHERIFF_PK_VOTE',
  'DAY_ORDER_SELECT',
  'DAY_SPEECH',
  'DAY_VOTE',
  'DAY_PK_SPEECH',
  'DAY_PK_VOTE',
]);

const PHASE_LABELS = {
  LOBBY: '等待开局',
  ROLE_REVEAL: '查验底牌',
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
  GAME_OVER: '游戏结束',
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

const WOLF_ROLES = new Set(['werewolf', 'wolf_king', 'white_wolf_king']);

/** Escape untrusted text to prevent XSS. */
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
  const rem = Number(state?.remaining_seconds || 0);
  return Math.max(15, Math.ceil(rem));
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

function playerBySeat(state, seat) {
  const list = state?.players || [];
  return list.find((p) => p.seat === seat) || null;
}

function getLocalState(container, state) {
  if (!container._pgUi) {
    container._pgUi = {
      roomCode: null,
      phaseKey: null,
      drawer: null, // null | 'log' | 'host' | 'role'
      bombConfirmOpen: false,
      confirmNextPhase: false,
      confirmRestartLobby: false,
      // Role card hold/tap state
      peekHolding: false,
      peekTapOpen: false,
      peekDownAt: 0,
      peekTimer: null,
      // Per-phase draft selections
      guardTarget: undefined, // number | null
      wolfDraft: undefined, // number | null
      witchSave: false,
      witchPoisonTarget: null,
      seerDraft: null,
      voteDraft: undefined, // number | null
      triggerDraft: undefined, // number | null
      voteFilter: 'latest', // 'latest' | 'history'
      // Theatrical non-blocking transition curtain
      curtain: null,
      curtainTimer: null,
      curtainSeq: 0,
    };
  }
  const ui = container._pgUi;

  if (state?.room_code && ui.roomCode !== state.room_code) {
    ui.roomCode = state.room_code;
    ui.drawer = null;
    ui.bombConfirmOpen = false;
    ui.confirmNextPhase = false;
    ui.confirmRestartLobby = false;
    clearPeekTimer(ui);
    clearCurtainTimer(ui);
    ui.curtain = null;
    ui.peekHolding = false;
    ui.peekTapOpen = false;
  }

  const phaseKey = `${state?.phase || ''}:${state?.day_number || 0}:${state?.night_number || 0}:${state?.current_speaker ?? ''}`;
  if (ui.phaseKey !== phaseKey) {
    const prevPhase = (ui.phaseKey || '').split(':')[0];
    ui.phaseKey = phaseKey;
    if (prevPhase !== state?.phase) {
      ui.bombConfirmOpen = false;
      ui.confirmNextPhase = false;
      ui.confirmRestartLobby = false;
      ui.guardTarget = undefined;
      ui.wolfDraft = undefined;
      ui.witchSave = false;
      ui.witchPoisonTarget = null;
      ui.seerDraft = null;
      ui.voteDraft = undefined;
      ui.triggerDraft = undefined;
      if (state?.phase !== 'ROLE_REVEAL') {
        clearPeekTimer(ui);
        ui.peekHolding = false;
        ui.peekTapOpen = false;
      }
      if (state?.phase === 'GAME_OVER') {
        ui.drawer = null;
      }
      if (prevPhase) {
        triggerCurtain(ui, state, container);
      }
    }
  }

  return ui;
}

function clearCurtainTimer(ui) {
  if (ui.curtainTimer) {
    clearTimeout(ui.curtainTimer);
    ui.curtainTimer = null;
  }
}

function triggerCurtain(ui, state, container) {
  const phase = state?.phase;
  let info = CURTAIN_META[phase] || null;
  if (phase === 'GAME_OVER') {
    const isGood = state?.winner === 'good';
    info = {
      title: isGood ? '黎明长存' : '暗夜降临',
      subtitle: isGood ? '好人阵营胜利' : '狼人阵营胜利',
      tone: isGood ? 'is-victory' : 'is-danger',
    };
  }
  if (!info) return;
  clearCurtainTimer(ui);
  ui.curtainSeq += 1;
  ui.curtain = { ...info, seq: ui.curtainSeq };
  ui.curtainTimer = setTimeout(() => {
    ui.curtain = null;
    ui.curtainTimer = null;
    const el = container?.querySelector?.('[data-pg-curtain]');
    if (el && typeof el.remove === 'function') el.remove();
  }, 1750);
}

function renderPhaseCurtain(ui) {
  if (!ui?.curtain) return '';
  const c = ui.curtain;
  const toneCls = c.tone ? ` ${esc(c.tone)}` : '';
  return `
    <div class="phase-curtain${toneCls}" data-pg-curtain="${c.seq}" aria-hidden="true">
      <div class="phase-curtain-title">${esc(c.title)}</div>
      <div class="phase-curtain-rule"></div>
      <div class="phase-curtain-sub">${esc(c.subtitle)}</div>
    </div>`;
}

function clearPeekTimer(ui) {
  if (ui.peekTimer) {
    clearTimeout(ui.peekTimer);
    ui.peekTimer = null;
  }
}

function isNightPhase(phase) {
  return NIGHT_PHASES.has(phase);
}

function hasAction(state, token) {
  return Array.isArray(state?.self?.available_actions) && state.self.available_actions.includes(token);
}

function canWolfBomb(state) {
  const self = state?.self;
  if (!self || !self.alive || !WOLF_ROLES.has(self.role)) return false;
  return BOMBABLE_DAY_PHASES.has(state?.phase) || hasAction(state, 'wolf_bomb');
}

function formatWeight(w) {
  const n = Number(w);
  if (!Number.isFinite(n)) return '';
  if (Math.abs(n - 1.5) < 0.01) return '1.5';
  return String(n);
}

/* =========================================================================
 * Shared UI Fragments
 * ========================================================================= */

function renderTimerBar(state) {
  const t = getTimerValues(state);
  if (state?.paused) {
    return `
      <div class="row-between" style="font-size:var(--text-xs);color:var(--color-accent-text);">
        <span class="row">${icon('pause', 'icon-xs')} 已暂停</span>
        <span class="mono">${formatSeconds(t.remaining)}</span>
      </div>`;
  }
  if (!t.deadline) return '';
  const urgent = t.remaining > 0 && t.remaining <= 8;
  return `
    <div class="stack-sm" style="gap:4px;">
      <div class="row-between" style="font-size:var(--text-xs);color:var(--color-text-muted);">
        <span class="row">${icon('clock', 'icon-xs')} 剩余时间</span>
        <span class="mono${urgent ? ' text-danger' : ''}" data-countdown-deadline="${t.deadline.toFixed(3)}">${formatSeconds(t.remaining)}</span>
      </div>
      <div class="timer-bar">
        <div class="timer-bar-fill${urgent ? ' is-urgent' : ''}" style="width:${t.pct.toFixed(1)}%;" data-countdown-bar="${t.deadline.toFixed(3)}" data-countdown-total="${t.total}"></div>
      </div>
    </div>`;
}

function renderTopBar(state, ctx, ui) {
  const phase = state?.phase || 'LOBBY';
  const isNight = isNightPhase(phase);
  const conn = ctx.connectionStatus || 'offline';
  const dotClass = conn === 'connected' ? '' : (conn === 'connecting' ? ' is-connecting' : ' is-offline');
  const dayNightText = isNight
    ? `第 ${Math.max(1, state?.night_number || 1)} 夜`
    : (phase === 'GAME_OVER' ? '终局复盘' : (phase === 'ROLE_REVEAL' ? '发牌确认' : `第 ${Math.max(1, state?.day_number || 1)} 天`));
  const isHost = Boolean(state?.self?.is_host);
  const canShowAudioToggle = Boolean(ctx.voiceHostEnabled);
  const audioOn = Boolean(ctx.audioState?.enabled);
  const hasRole = Boolean(state?.self?.role);

  return `
    <header class="topbar">
      <div class="topbar-brand">
        <span class="conn-dot${dotClass}" title="${conn === 'connected' ? '已连接' : (conn === 'connecting' ? '连接中' : '已断开')}"></span>
        <span class="topbar-room-code">${esc(state?.room_code || '----')}</span>
        <span class="badge ${isNight ? 'badge-purple' : (phase === 'GAME_OVER' ? 'badge-primary' : 'badge-gold')}">
          ${icon(isNight ? 'moon' : (phase === 'GAME_OVER' ? 'crown' : 'sun'), 'icon-xs')}
          ${esc(dayNightText)}
        </span>
      </div>
      <div class="topbar-actions">
        ${canShowAudioToggle ? `
          <button type="button" class="btn btn-icon ${audioOn ? 'btn-outline' : 'btn-ghost'}" data-pg-action="toggle-audio" title="${audioOn ? '静音本机语音' : '开启本机语音'}" aria-label="语音开关">
            ${icon(audioOn ? 'volume' : 'volume_off', 'icon-sm')}
          </button>` : ''}
        ${hasRole && phase !== 'ROLE_REVEAL' ? `
          <button type="button" class="btn btn-icon btn-ghost" data-pg-action="open-drawer" data-drawer="role" title="查看底牌" aria-label="查看底牌">
            ${icon('eye', 'icon-sm')}
          </button>` : ''}
        <button type="button" class="btn btn-icon btn-ghost" data-pg-action="open-drawer" data-drawer="log" title="公开记录与票型" aria-label="公开记录与票型">
          ${icon('log', 'icon-sm')}
        </button>
        ${isHost ? `
          <button type="button" class="btn btn-icon btn-outline" data-pg-action="open-drawer" data-drawer="host" title="房主面板" aria-label="房主面板">
            ${icon('settings', 'icon-sm')}
          </button>` : ''}
      </div>
    </header>`;
}

function renderVoteMatrix(voteRecord, titleOverride = '') {
  if (!voteRecord) return '';
  const votes = voteRecord.votes || {};
  const weights = voteRecord.weights || {};
  const tallies = voteRecord.tallies || {};
  const winners = new Set((voteRecord.winner_seats || []).map((s) => String(s)));
  const isExile = voteRecord.phase === 'DAY_VOTE' || voteRecord.phase === 'DAY_PK_VOTE';

  const groups = new Map();
  let abstainVoters = [];

  for (const [voterStr, targetVal] of Object.entries(votes)) {
    const w = weights[voterStr] ?? 1.0;
    const chip = { seat: Number(voterStr), weight: Number(w) };
    if (targetVal === null || targetVal === undefined) {
      abstainVoters.push(chip);
    } else {
      const key = String(targetVal);
      if (!groups.has(key)) groups.set(key, { key, targetSeat: Number(targetVal), voters: [], total: 0 });
      const g = groups.get(key);
      g.voters.push(chip);
      g.total += chip.weight;
    }
  }

  for (const [key, val] of Object.entries(tallies)) {
    if (!groups.has(key)) {
      groups.set(key, { key, targetSeat: Number(key), voters: [], total: Number(val) });
    } else {
      groups.get(key).total = Number(val);
    }
  }

  const rows = Array.from(groups.values()).sort((a, b) => {
    if (b.total !== a.total) return b.total - a.total;
    return a.targetSeat - b.targetSeat;
  });
  abstainVoters.sort((a, b) => a.seat - b.seat);

  const maxTotal = rows.reduce((m, r) => Math.max(m, r.total), 1);

  return `
    <section class="card card-compact stack-sm">
      <div class="row-between">
        <div class="card-title" style="font-size:var(--text-sm);">
          ${icon('users', 'icon-sm')}
          <span>${esc(titleOverride || voteRecord.round_label || '投票结果')}</span>
        </div>
        ${voteRecord.outcome ? `<span class="badge ${isExile ? 'badge-danger' : 'badge-gold'}">${esc(formatVoteOutcome(voteRecord.outcome))}</span>` : ''}
      </div>
      <div class="vote-matrix">
        ${rows.length === 0 ? `<div class="text-muted" style="font-size:var(--text-sm);padding:var(--space-2) 0;">无人获得投票</div>` : ''}
        ${rows.map((r) => {
          const pct = Math.max(4, Math.min(100, (r.total / maxTotal) * 100));
          const isWin = winners.has(r.key);
          const rowCls = isWin ? (isExile ? ' is-exiled' : ' is-leader') : '';
          r.voters.sort((a, b) => a.seat - b.seat);
          return `
            <div class="vote-row${rowCls}">
              <div class="vote-row-head">
                <div class="vote-target">
                  <span class="mono">${r.targetSeat} 号</span>
                  ${isWin ? `<span class="badge ${isExile ? 'badge-danger' : 'badge-gold'}">${isExile ? '最高票' : '领先'}</span>` : ''}
                </div>
                <span class="vote-total">${formatWeight(r.total)} 票</span>
              </div>
              <div class="vote-bar"><div class="vote-bar-fill" style="width:${pct.toFixed(1)}%;"></div></div>
              <div class="vote-chips">
                ${r.voters.map((v) => `
                  <span class="chip${Math.abs(v.weight - 1.5) < 0.01 ? ' chip-sheriff' : ''}">
                    ${v.seat}号${Math.abs(v.weight - 1.5) < 0.01 ? ' (1.5)' : ''}
                  </span>`).join('')}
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
              ${abstainVoters.map((v) => `<span class="chip">${v.seat}号</span>`).join('')}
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
  const phaseLabel = PHASE_LABELS[entry.phase] || entry.phase || '';

  return `
    <div class="timeline-item${cls}">
      <div class="timeline-item-icon">${icon(ic, 'icon-sm')}</div>
      <div class="timeline-item-body">
        <div class="timeline-item-meta">
          <span>${esc(stageLabel)}</span>
          ${phaseLabel ? `<span>· ${esc(phaseLabel)}</span>` : ''}
        </div>
        <div class="timeline-item-text">${esc(text)}</div>
      </div>
    </div>`;
}

function renderWolfBombCta(state, ui) {
  if (!canWolfBomb(state)) return '';
  const isWhiteWolf = state?.self?.role === 'white_wolf_king';
  const label = isWhiteWolf ? '白狼王自爆带人' : '狼人自爆';
  const inSheriff = SHERIFF_PHASES.has(state?.phase);
  const badgeRule = state?.rules?.wolf_bomb_badge_rule;

  if (ui.bombConfirmOpen) {
    return `
      <section class="card card-accent-danger stack-sm">
        <div class="row">
          ${icon('bomb', 'icon-md text-danger')}
          <div class="stack-sm" style="gap:2px;">
            <strong class="text-danger">确认发动「${esc(label)}」？</strong>
            <small>
              自爆将立即公开你的狼人身份、跳过今天所有剩余流程并直接进入黑夜。
              ${isWhiteWolf ? '进入黑夜前，你可强制带走一名存活玩家。' : ''}
              ${inSheriff ? (badgeRule === 'single_swallow' ? '警上自爆将直接吞掉警徽。' : '双爆吞警徽规则下，本次若为首爆将在次日继续竞选。') : ''}
            </small>
          </div>
        </div>
        <div class="btn-group">
          <button type="button" class="btn btn-outline" data-pg-action="bomb-cancel">取消</button>
          <button type="button" class="btn btn-danger" data-pg-action="bomb-confirm">
            ${icon('bomb', 'icon-sm')} 确认自爆
          </button>
        </div>
      </section>`;
  }

  return `
    <div style="margin-top:var(--space-2);">
      <button type="button" class="btn btn-outline btn-block" style="border-color:rgba(220,38,38,0.45);color:var(--color-danger-text);" data-pg-action="bomb-open">
        ${icon('bomb', 'icon-sm')} ${esc(label)}
      </button>
    </div>`;
}

function renderSpeechQueue(state) {
  const queue = state?.speech_queue || [];
  const cur = state?.current_speaker;
  const sheriff = state?.sheriff_seat;
  if (!queue.length && cur == null) return '';

  return `
    <div class="stack-sm">
      <div class="row-between" style="font-size:var(--text-xs);color:var(--color-text-muted);">
        <span>麦序</span>
        ${state?.speech_direction ? `<span>${state.speech_direction === 'counterclockwise' ? '逆时针' : '顺时针'}</span>` : ''}
      </div>
      <div class="row-wrap">
        ${queue.map((seat) => {
          const isCur = seat === cur;
          const isSh = seat === sheriff;
          return `
            <span class="chip${isSh ? ' chip-sheriff' : ''}" style="${isCur ? 'background:var(--color-accent-bright);color:var(--color-text-on-accent);border-color:var(--color-accent-bright);' : ''}">
              ${isCur ? icon('mic', 'icon-xs') : (isSh ? icon('sheriff', 'icon-xs') : '')}
              ${seat}号
            </span>`;
        }).join('')}
      </div>
    </div>`;
}

function renderCompactSelfStatus(state) {
  const self = state?.self;
  if (!self) return '';
  const seat = self.seat != null ? `${self.seat} 号` : '未入座';
  const isSheriff = state?.sheriff_seat === self.seat && self.seat != null;
  const alive = Boolean(self.alive);
  return `
    <div class="row-between card-muted" style="padding:var(--space-2) var(--space-3);">
      <div class="row">
        <span class="mono" style="font-weight:800;font-size:var(--text-lg);">${esc(seat)}</span>
        <span class="truncate" style="font-size:var(--text-sm);font-weight:600;max-width:120px;">${esc(self.name || '')}</span>
        ${isSheriff ? `<span class="badge badge-gold">${icon('sheriff', 'icon-xs')} 警长</span>` : ''}
      </div>
      <div class="row">
        ${!alive ? `<span class="badge badge-danger">${icon('skull', 'icon-xs')} 已出局</span>` : (self.can_vote === false ? `<span class="badge badge-info">无投票权</span>` : `<span class="badge badge-primary">存活</span>`)}
      </div>
    </div>`;
}

function renderJudgeBanner(state) {
  const phase = state?.phase || 'LOBBY';
  const isNight = isNightPhase(phase);
  const cueText = state?.last_voice_cue?.text || '';
  const promptTitle = state?.active_prompt?.title || PHASE_LABELS[phase] || phase;
  const promptSub = state?.active_prompt?.subtitle || '';

  return `
    <section class="judge-banner ${isNight ? 'is-night' : (phase === 'DAWN_ANNOUNCE' ? 'is-dawn' : 'is-day')}">
      <div class="judge-banner-top">
        <div class="judge-phase-label">
          ${icon(isNight ? 'moon' : (phase === 'DAWN_ANNOUNCE' ? 'sun' : 'sparkles'), 'icon-sm')}
          <span>${esc(promptTitle)}</span>
        </div>
        <span class="badge ${isNight ? 'badge-purple' : 'badge-gold'}">${esc(PHASE_LABELS[phase] || phase)}</span>
      </div>
      ${promptSub ? `<small>${esc(promptSub)}</small>` : ''}
      ${cueText ? `<div class="judge-subtitle">${esc(cueText)}</div>` : ''}
      ${renderTimerBar(state)}
    </section>`;
}

/* =========================================================================
 * 1. Tarot Card Role Reveal & Private Peek Drawer
 * ========================================================================= */

function renderTarotCardMarkup(state, ui, { compact = false } = {}) {
  const self = state?.self || {};
  const roleId = self.role;
  const meta = ROLE_META[roleId] || {
    name: formatRoleName(roleId),
    team: self.team === 'wolf' ? 'wolf' : 'villager',
    teamLabel: self.team === 'wolf' ? '狼人阵营' : '好人阵营',
    teamBadge: self.team === 'wolf' ? 'badge-danger' : 'badge-info',
    icon: 'sparkles',
    desc: '',
  };
  const priv = self.private || {};
  const revealed = ui.peekHolding || ui.peekTapOpen;
  const teammates = Array.isArray(priv.wolf_teammates) ? priv.wolf_teammates : [];
  const otherMates = teammates.filter((m) => m.seat !== self.seat);
  const backArt = getCardArt(null);
  const frontArt = getCardArt(roleId);

  return `
    <div class="tarot-stage" ${compact ? 'style="padding:0;"' : ''}>
      <div
        class="tarot-card${revealed ? ' is-revealed' : ''}"
        data-pg-tarot="true"
        role="button"
        tabindex="0"
        aria-label="按住或点击查看底牌"
        aria-pressed="${revealed ? 'true' : 'false'}"
        style="aspect-ratio:2/3;${compact ? 'width:min(100%,220px);' : 'width:min(100%,270px);'}"
      >
        <div class="tarot-face tarot-back">
          <img class="tarot-face-art" src="${esc(backArt)}" alt="封印底牌背面" draggable="false">
          <div class="tarot-seat-pill">${self.seat != null ? `${self.seat} 号底牌` : '秘密底牌'}</div>
          <div class="stack-sm text-center" style="align-items:center;">
            <h3 style="font-family:var(--font-display);letter-spacing:0.12em;">身份已封印</h3>
            <div class="tarot-hint">
              ${icon('eye', 'icon-xs')}
              <span>按住翻牌 · 轻点窥看 4 秒</span>
            </div>
          </div>
        </div>
        <div class="tarot-face tarot-front team-${esc(meta.team)}">
          <img class="tarot-face-art" src="${esc(frontArt)}" alt="${esc(meta.name)}塔罗牌面" draggable="false">
          <div class="tarot-seat-pill">${self.seat != null ? `${self.seat} 号玩家` : ''}</div>
          <div class="stack-sm text-center" style="align-items:center;gap:6px;width:100%;">
            <span class="badge ${esc(meta.teamBadge)}">${esc(meta.teamLabel)}</span>
            <div class="tarot-role-name" style="font-family:var(--font-display);font-size:var(--text-2xl);text-shadow:0 2px 12px rgba(0,0,0,0.85);">${esc(meta.name)}</div>
            <div class="tarot-role-desc" style="font-size:var(--text-xs);line-height:1.45;color:rgba(244,239,230,0.92);">${esc(meta.desc)}</div>
            ${otherMates.length > 0 ? `
              <div class="row-wrap row-center" style="gap:4px;margin-top:2px;">
                <small class="text-danger" style="font-weight:700;">狼队友：</small>
                ${otherMates.map((m) => `<span class="chip" style="min-height:22px;padding:1px 7px;background:rgba(185,28,28,0.32);border-color:rgba(239,68,68,0.55);">${m.seat}号${m.alive ? '' : '(出局)'}</span>`).join('')}
              </div>` : ''}
          </div>
        </div>
      </div>
      <div class="text-muted" style="font-size:var(--text-xs);" data-pg-peek-status>
        ${revealed ? '松开手指或再次点击即可盖牌' : '松开即自动隐蔽，防止误露底牌'}
      </div>
    </div>`;
}

function renderRoleRevealView(state, ctx, ui) {
  const self = state?.self || {};
  const confirmed = Boolean(self.role_confirmed);
  const canConfirm = !confirmed && (hasAction(state, 'confirm_role') || state?.phase === 'ROLE_REVEAL');
  const humanPlayers = (state?.players || []).filter((p) => !p.is_bot);
  const confirmedCount = humanPlayers.filter((p) => p.role_confirmed).length;

  return `
    <div class="stack">
      <div class="card card-compact text-center stack-sm">
        <div class="row-center">
          ${icon('sparkles', 'icon-sm text-accent')}
          <strong>分发底牌 · 请秘密查看身份</strong>
        </div>
        <small>已有 ${confirmedCount} / ${humanPlayers.length} 位玩家确认身份，全员确认后自动入夜。</small>
        ${renderTimerBar(state)}
      </div>

      ${renderTarotCardMarkup(state, ui)}

      <div class="card card-compact stack-sm">
        ${confirmed ? `
          <div class="row-center text-primary" style="padding:var(--space-2) 0;font-weight:700;">
            ${icon('check', 'icon-md')} 已记住身份，等待其他玩家确认…
          </div>` : `
          <button type="button" class="btn btn-gold btn-lg btn-block" data-pg-action="confirm-role" ${canConfirm ? '' : 'disabled'}>
            ${icon('check', 'icon-md')} 我已记住身份
          </button>`}
        <div class="row-wrap row-center">
          ${humanPlayers.map((p) => `
            <span class="chip${p.role_confirmed ? '' : ' text-muted'}" style="${p.role_confirmed ? 'border-color:rgba(74,222,128,0.4);color:var(--color-primary-text);' : ''}">
              ${p.role_confirmed ? icon('check', 'icon-xs') : icon('clock', 'icon-xs')}
              ${p.seat}号
            </span>`).join('')}
        </div>
      </div>
    </div>`;
}

/* =========================================================================
 * 2. OLED Night Shield & Role Night Consoles
 * ========================================================================= */

function renderNightSleepShield(state, ctx) {
  const voiceHost = Boolean(ctx?.voiceHostEnabled);
  const wakeActive = Boolean(ctx?.wakeLockActive);
  void state;

  return `
    <section class="night-console text-center" style="min-height:58vh;justify-content:center;align-items:center;gap:var(--space-5);border-color:#10131A;background:#050608;">
      <div style="width:76px;height:76px;border-radius:50%;display:flex;align-items:center;justify-content:center;background:#0A0C10;border:1px solid #191D26;color:#4D5668;">
        ${icon('moon', 'icon-xl')}
      </div>
      <div class="stack-sm text-center" style="max-width:280px;">
        <h2 style="color:#8E97A6;font-weight:600;">闭眼休息中</h2>
        <p style="color:#646E80;font-size:var(--text-sm);">请将手机正面朝下或保持静止，避免屏幕微光照亮面部。</p>
      </div>
      ${voiceHost ? `
        <div class="stack-sm text-center" style="gap:6px;max-width:300px;">
          <div style="font-size:var(--text-xs);color:#768091;display:inline-flex;align-items:center;justify-content:center;gap:6px;">
            ${icon('volume', 'icon-xs')}
            <span>本机正在公放法官语音 · 请保持常亮并扣放桌面</span>
          </div>
          ${wakeActive ? `
            <div style="font-size:11px;color:#4D9E6A;display:inline-flex;align-items:center;justify-content:center;gap:4px;">
              ${icon('sun', 'icon-xs')}
              <span>屏幕常亮</span>
            </div>` : ''}
        </div>` : ''}
      <div class="night-shield-hint">
        ${icon('eye_off', 'icon-xs')}
        <span>OLED 夜间低亮防窥模式已开启</span>
      </div>
    </section>`;
}

function renderNightGuardConsole(state, ui) {
  const priv = state?.self?.private || {};
  const lastGuard = priv.last_guard_target;
  const validSet = new Set(priv.valid_targets || []);
  const submitted = Boolean(priv.submitted);
  const currentSelected = ui.guardTarget !== undefined ? ui.guardTarget : (priv.selected_target ?? undefined);
  const alivePlayers = (state?.players || []).filter((p) => p.alive);

  return `
    <section class="night-console">
      <div class="night-console-header">
        <div class="night-console-icon is-guard">${icon('guard', 'icon-md')}</div>
        <div class="grow">
          <h3>守卫行动</h3>
          <small>选择今晚要守护的玩家（可自守或空守，不可连续两晚守同一人）</small>
        </div>
        ${submitted ? `<span class="badge badge-primary">已提交</span>` : ''}
      </div>

      ${lastGuard != null ? `<div class="card-muted" style="font-size:var(--text-xs);">昨晚守护：<strong>${lastGuard} 号</strong>（今晚不可重复守护）</div>` : ''}

      <div class="seat-grid">
        ${alivePlayers.map((p) => {
          const isLast = p.seat === lastGuard;
          const allowed = validSet.has(p.seat) && !isLast;
          const selected = currentSelected === p.seat;
          const isSelf = p.seat === state?.self?.seat;
          return `
            <button type="button" class="seat-tile${selected ? ' is-selected' : ''}${isSelf ? ' is-self' : ''}" data-pg-action="pick-guard" data-seat="${p.seat}" ${allowed ? '' : 'disabled'}>
              <span class="seat-tile-num">${p.seat}</span>
              <span class="seat-tile-label">${isLast ? '昨晚已守' : (isSelf ? '自己' : esc(p.name))}</span>
            </button>`;
        }).join('')}
      </div>

      <button type="button" class="btn btn-outline btn-block${currentSelected === null ? ' is-selected' : ''}" style="${currentSelected === null ? 'border-color:var(--color-accent-bright);color:var(--color-accent-text);background:var(--color-accent-soft);' : ''}" data-pg-action="pick-guard" data-seat="null">
        ${icon('shield', 'icon-sm')} 今晚空守（不守任何人）
      </button>

      <button type="button" class="btn btn-primary btn-lg btn-block" data-pg-action="submit-guard" ${currentSelected === undefined ? 'disabled' : ''}>
        ${icon('check', 'icon-md')} ${currentSelected === null ? '确认空守' : (currentSelected != null ? `确认守护 ${currentSelected} 号` : '请选择目标')}
      </button>

      ${renderTimerBar(state)}
    </section>`;
}

function resolveWolfTargetSelection(state, ui) {
  if (ui.wolfDraft !== undefined) return ui.wolfDraft;
  const priv = state?.self?.private || {};
  const wolfVotes = priv.wolf_votes || {};
  const mySeat = state?.self?.seat;
  if (mySeat != null && Object.prototype.hasOwnProperty.call(wolfVotes, String(mySeat))) {
    return wolfVotes[String(mySeat)];
  }
  return undefined;
}

function renderNightWolfConsole(state, ui) {
  const priv = state?.self?.private || {};
  const mates = Array.isArray(priv.wolf_teammates) ? priv.wolf_teammates : [];
  const wolfVotes = priv.wolf_votes || {};
  const wolfLocks = new Set(priv.wolf_locks || []);
  const validSet = new Set(priv.valid_targets || []);
  const mySeat = state?.self?.seat;
  const myLocked = Boolean(priv.my_locked);
  const selected = resolveWolfTargetSelection(state, ui);
  const alivePlayers = (state?.players || []).filter((p) => p.alive);

  // Build map target -> [wolf seats]
  const targetVotes = new Map();
  let emptyVotes = [];
  for (const [wSeatStr, tVal] of Object.entries(wolfVotes)) {
    const wSeat = Number(wSeatStr);
    const locked = wolfLocks.has(wSeat);
    if (tVal === null || tVal === undefined) {
      emptyVotes.push({ seat: wSeat, locked });
    } else {
      if (!targetVotes.has(tVal)) targetVotes.set(tVal, []);
      targetVotes.get(tVal).push({ seat: wSeat, locked });
    }
  }

  const mateSet = new Set(mates.map((m) => m.seat));

  return `
    <section class="night-console">
      <div class="night-console-header">
        <div class="night-console-icon is-wolf">${icon('werewolf', 'icon-md')}</div>
        <div class="grow">
          <h3>狼队商议落刀</h3>
          <small>点击座位提出刀口建议，全队锁刀一致即可提前结束</small>
        </div>
        ${myLocked ? `<span class="badge badge-danger">已锁刀</span>` : ''}
      </div>

      ${mates.length > 0 ? `
        <div class="row-wrap" style="gap:6px;">
          <small class="text-muted">狼队成员：</small>
          ${mates.map((m) => `
            <span class="chip" style="border-color:rgba(220,38,38,0.35);color:var(--color-danger-text);">
              ${m.seat}号 ${esc(formatRoleName(m.role))}${m.alive ? '' : '(出局)'}${wolfLocks.has(m.seat) ? ' · 已锁' : ''}
            </span>`).join('')}
        </div>` : ''}

      <div class="seat-grid">
        ${alivePlayers.map((p) => {
          const allowed = validSet.has(p.seat);
          const isSel = selected === p.seat;
          const isMate = mateSet.has(p.seat);
          const voters = targetVotes.get(p.seat) || [];
          return `
            <button type="button" class="seat-tile${isSel ? ' is-wolf-target' : (isMate ? ' is-wolf-mate' : '')}" data-pg-action="pick-wolf" data-seat="${p.seat}" ${allowed ? '' : 'disabled'}>
              ${voters.length > 0 ? `
                <div class="seat-tile-badges">
                  ${voters.map((v) => `<span class="chip" style="min-height:18px;padding:0 4px;font-size:10px;${v.locked ? 'background:var(--color-danger);color:#fff;border-color:var(--color-danger);' : 'border-color:var(--color-danger-text);color:var(--color-danger-text);'}">${v.seat}${v.locked ? '!' : ''}</span>`).join('')}
                </div>` : ''}
              <span class="seat-tile-num">${p.seat}</span>
              <span class="seat-tile-label">${p.seat === mySeat ? '自己' : (isMate ? '狼队友' : esc(p.name))}</span>
            </button>`;
        }).join('')}
      </div>

      <button type="button" class="btn btn-outline btn-block" style="${selected === null ? 'border-color:var(--color-danger);color:var(--color-danger-text);background:var(--color-danger-soft);' : ''}" data-pg-action="pick-wolf" data-seat="null">
        ${icon('moon', 'icon-sm')} 建议空刀
        ${emptyVotes.length > 0 ? ` (${emptyVotes.map((v) => `${v.seat}号${v.locked ? '已锁' : ''}`).join('、')})` : ''}
      </button>

      <div class="btn-group">
        <button type="button" class="btn btn-outline" data-pg-action="wolf-propose" ${selected === undefined ? 'disabled' : ''}>
          暂定建议
        </button>
        <button type="button" class="btn btn-danger btn-lg" data-pg-action="wolf-lock" ${selected === undefined ? 'disabled' : ''}>
          ${icon('crosshair', 'icon-sm')} ${selected === null ? '锁定空刀' : (selected != null ? `锁定落刀 ${selected} 号` : '锁定落刀')}
        </button>
      </div>

      ${renderTimerBar(state)}
    </section>`;
}

function renderNightWitchConsole(state, ui) {
  const priv = state?.self?.private || {};
  const hasAntidote = Boolean(priv.has_antidote);
  const hasPoison = Boolean(priv.has_poison);
  const canSee = Boolean(priv.can_see_wolf_target);
  const wolfTarget = priv.wolf_target;
  const canSave = Boolean(priv.can_save);
  const canPoison = Boolean(priv.can_poison);
  const canBoth = Boolean(priv.can_use_both);
  const poisonValid = new Set(priv.poison_valid_targets || []);
  const submitted = Boolean(priv.submitted);
  const alivePlayers = (state?.players || []).filter((p) => p.alive);

  const saveOn = Boolean(ui.witchSave) && canSave;
  const poisonDisabled = !canPoison || (saveOn && !canBoth);
  const poisonTarget = poisonDisabled ? null : ui.witchPoisonTarget;

  let saveDisabledReason = '';
  if (!canSave) {
    if (!hasAntidote) saveDisabledReason = '解药已用完';
    else if (wolfTarget == null) saveDisabledReason = '今晚无刀口';
    else if (wolfTarget === state?.self?.seat) saveDisabledReason = '本局房规不可自救';
    else saveDisabledReason = '当前无法使用解药';
  }

  let submitLabel = '确认不用药';
  if (saveOn && poisonTarget != null) submitLabel = `救 ${wolfTarget} 号并毒杀 ${poisonTarget} 号`;
  else if (saveOn) submitLabel = `确认使用解药救 ${wolfTarget} 号`;
  else if (poisonTarget != null) submitLabel = `确认毒杀 ${poisonTarget} 号`;

  return `
    <section class="night-console">
      <div class="night-console-header">
        <div class="night-console-icon is-witch">${icon('witch', 'icon-md')}</div>
        <div class="grow">
          <h3>女巫药房</h3>
          <small>${canBoth ? '本局允许同夜使用双药' : '每晚最多使用一瓶药剂'}</small>
        </div>
        ${submitted ? `<span class="badge badge-primary">已提交</span>` : ''}
      </div>

      <div class="row-wrap">
        <span class="badge ${hasAntidote ? 'badge-primary' : ''}">${icon('potion_heal', 'icon-xs')} 解药：${hasAntidote ? '剩余 1' : '已用完'}</span>
        <span class="badge ${hasPoison ? 'badge-purple' : ''}">${icon('potion_poison', 'icon-xs')} 毒药：${hasPoison ? '剩余 1' : '已用完'}</span>
      </div>

      <div class="night-result-box">
        ${!canSee ? `
          <div class="text-muted">${icon('eye_off', 'icon-md')}</div>
          <strong>解药已用完，无法得知刀口</strong>
        ` : (wolfTarget == null ? `
          <div class="text-primary">${icon('sparkles', 'icon-md')}</div>
          <strong>今晚目前是平安夜（无人被刀）</strong>
        ` : `
          <small class="text-danger">今晚狼人刀口</small>
          <div style="font-size:var(--text-2xl);font-weight:800;" class="text-danger mono">今晚被刀玩家：${wolfTarget} 号</div>
        `)}
      </div>

      <div class="card-muted stack-sm">
        <button type="button" class="btn btn-block ${saveOn ? 'btn-primary' : 'btn-outline'}" data-pg-action="witch-toggle-save" ${canSave ? '' : 'disabled'}>
          ${icon('potion_heal', 'icon-sm')}
          ${saveOn ? `已选择使用解药救 ${wolfTarget} 号（点击取消）` : (canSave ? `使用解药救 ${wolfTarget} 号` : `无法使用解药（${saveDisabledReason}）`)}
        </button>
      </div>

      <div class="stack-sm">
        <div class="row-between">
          <span class="row" style="font-size:var(--text-sm);font-weight:600;">${icon('potion_poison', 'icon-sm')} 使用毒药</span>
          ${poisonTarget != null ? `<button type="button" class="btn btn-ghost btn-sm" style="min-height:32px;" data-pg-action="witch-pick-poison" data-seat="null">取消选毒</button>` : ''}
        </div>
        ${!canPoison ? `<small class="text-muted">毒药已用完。</small>` : (saveOn && !canBoth ? `<small class="text-accent">同夜不可同时使用解药与毒药，取消解药后可选择毒药目标。</small>` : `
          <div class="seat-grid">
            ${alivePlayers.map((p) => {
              const allowed = poisonValid.has(p.seat) && !poisonDisabled;
              const isSel = poisonTarget === p.seat;
              return `
                <button type="button" class="seat-tile${isSel ? ' is-wolf-target' : ''}" data-pg-action="witch-pick-poison" data-seat="${p.seat}" ${allowed ? '' : 'disabled'}>
                  <span class="seat-tile-num">${p.seat}</span>
                  <span class="seat-tile-label">${p.seat === state?.self?.seat ? '自己' : esc(p.name)}</span>
                </button>`;
            }).join('')}
          </div>`)}
      </div>

      <button type="button" class="btn btn-gold btn-lg btn-block" data-pg-action="submit-witch">
        ${icon('check', 'icon-md')} ${esc(submitLabel)}
      </button>

      ${renderTimerBar(state)}
    </section>`;
}

function renderNightSeerConsole(state, ui) {
  const priv = state?.self?.private || {};
  const checked = priv.checked_this_night;
  const acked = Boolean(priv.acked);
  const validSet = new Set(priv.valid_targets || []);
  const alivePlayers = (state?.players || []).filter((p) => p.alive);
  const history = Array.isArray(priv.seer_history) ? priv.seer_history : [];

  if (checked) {
    const isWolf = checked.team === 'wolf';
    return `
      <section class="night-console">
        <div class="night-console-header">
          <div class="night-console-icon">${icon('seer', 'icon-md')}</div>
          <div class="grow">
            <h3>预言家查验结果</h3>
            <small>第 ${checked.night} 夜私密验人信息</small>
          </div>
          ${acked ? `<span class="badge badge-primary">已确认</span>` : ''}
        </div>

        <div class="night-result-box" style="border-color:${isWolf ? 'var(--color-danger)' : 'var(--color-primary)'};padding:var(--space-6) var(--space-4);">
          <div class="${isWolf ? 'text-danger' : 'text-primary'}">${icon(isWolf ? 'werewolf' : 'shield', 'icon-xl')}</div>
          <div style="font-size:var(--text-2xl);font-weight:800;" class="${isWolf ? 'text-danger' : 'text-primary'}">
            ${checked.seat} 号是 ${isWolf ? '狼人' : '好人'}
          </div>
        </div>

        <button type="button" class="btn btn-gold btn-lg btn-block" data-pg-action="seer-ack" ${acked ? 'disabled' : ''}>
          ${icon('check', 'icon-md')} ${acked ? '等待天亮…' : '记住了，闭眼'}
        </button>

        ${renderTimerBar(state)}
      </section>`;
  }

  return `
    <section class="night-console">
      <div class="night-console-header">
        <div class="night-console-icon">${icon('seer', 'icon-md')}</div>
        <div class="grow">
          <h3>预言家查验</h3>
          <small>选择一名存活玩家查验其真实阵营（狼人 / 好人）</small>
        </div>
      </div>

      <div class="seat-grid">
        ${alivePlayers.map((p) => {
          const allowed = validSet.has(p.seat) && p.seat !== state?.self?.seat;
          const isSel = ui.seerDraft === p.seat;
          return `
            <button type="button" class="seat-tile${isSel ? ' is-selected' : ''}" data-pg-action="pick-seer" data-seat="${p.seat}" ${allowed ? '' : 'disabled'}>
              <span class="seat-tile-num">${p.seat}</span>
              <span class="seat-tile-label">${p.seat === state?.self?.seat ? '自己' : esc(p.name)}</span>
            </button>`;
        }).join('')}
      </div>

      <button type="button" class="btn btn-gold btn-lg btn-block" data-pg-action="submit-seer" ${ui.seerDraft == null ? 'disabled' : ''}>
        ${icon('eye', 'icon-md')} ${ui.seerDraft != null ? `查验 ${ui.seerDraft} 号` : '请选择查验目标'}
      </button>

      ${history.length > 0 ? `
        <div class="stack-sm">
          <small class="text-muted">历史查验：</small>
          <div class="row-wrap">
            ${history.map((h) => `
              <span class="badge ${h.team === 'wolf' ? 'badge-danger' : 'badge-primary'}">
                第${h.night}夜 ${h.seat}号 · ${h.team === 'wolf' ? '狼人' : '好人'}
              </span>`).join('')}
          </div>
        </div>` : ''}

      ${renderTimerBar(state)}
    </section>`;
}

function renderNightHunterConsole(state) {
  const priv = state?.self?.private || {};
  const canShoot = Boolean(priv.hunter_can_shoot);
  const acked = Boolean(priv.acked);

  return `
    <section class="night-console">
      <div class="night-console-header">
        <div class="night-console-icon">${icon('hunter', 'icon-md')}</div>
        <div class="grow">
          <h3>猎人状态确认</h3>
          <small>今晚若你出局，你的开枪状态如下</small>
        </div>
      </div>

      <div class="night-result-box" style="border-color:${canShoot ? 'var(--color-primary)' : 'var(--color-danger)'};padding:var(--space-6) var(--space-4);">
        <div class="${canShoot ? 'text-primary' : 'text-danger'}">${icon(canShoot ? 'crosshair' : 'alert', 'icon-xl')}</div>
        <div style="font-size:var(--text-xl);font-weight:800;" class="${canShoot ? 'text-primary' : 'text-danger'}">
          ${canShoot ? '今晚开枪状态：可开枪' : '今晚不可开枪（技能被封）'}
        </div>
        <small>${canShoot ? '若明天出局，你可开枪带走一名玩家。' : '被女巫毒杀或同守同救奶穿时无法发动开枪。'}</small>
      </div>

      <button type="button" class="btn btn-gold btn-lg btn-block" data-pg-action="hunter-ack" ${acked ? 'disabled' : ''}>
        ${icon('check', 'icon-md')} ${acked ? '等待天亮…' : '已知晓，闭眼'}
      </button>

      ${renderTimerBar(state)}
    </section>`;
}

function renderNightView(state, ui, ctx) {
  const priv = state?.self?.private || {};
  if (!priv.can_act) {
    return renderNightSleepShield(state, ctx);
  }
  const panel = priv.role_panel;
  if (panel === 'guard' || state?.phase === 'NIGHT_GUARD') return renderNightGuardConsole(state, ui);
  if (panel === 'wolf' || state?.phase === 'NIGHT_WOLF') return renderNightWolfConsole(state, ui);
  if (panel === 'witch' || state?.phase === 'NIGHT_WITCH') return renderNightWitchConsole(state, ui);
  if (panel === 'seer' || state?.phase === 'NIGHT_SEER') return renderNightSeerConsole(state, ui);
  if (panel === 'hunter' || state?.phase === 'NIGHT_HUNTER_STATUS') return renderNightHunterConsole(state);
  return renderNightSleepShield(state, ctx);
}

/* =========================================================================
 * 3. Daytime, Sheriff Election, Triggers & Vote Flows
 * ========================================================================= */

function renderSheriffSignupView(state, ui) {
  const candidates = state?.sheriff_candidates || [];
  const canSignup = hasAction(state, 'sheriff_signup');
  const mySeat = state?.self?.seat;
  const iAmCandidate = candidates.includes(mySeat);

  return `
    <div class="stack">
      <section class="card card-accent-gold stack">
        <div class="row-between">
          <div class="card-title">${icon('sheriff', 'icon-md text-accent')} <span>警长竞选报名</span></div>
          <span class="badge badge-gold">已有 ${candidates.length} 人上警</span>
        </div>
        <small>警长在放逐投票中拥有 <strong>1.5 票</strong>权重，并决定白天发言顺序。注意：上警及退水玩家本轮无投票权。</small>
        ${canSignup ? `
          <div class="btn-group">
            <button type="button" class="btn btn-gold btn-lg" data-pg-action="sheriff-signup" data-run="true">
              ${icon('sheriff', 'icon-sm')} ${iAmCandidate ? '已上警' : '我要上警'}
            </button>
            <button type="button" class="btn btn-outline btn-lg" data-pg-action="sheriff-signup" data-run="false">
              不上警
            </button>
          </div>` : `
          <div class="card-muted text-center text-muted" style="font-size:var(--text-sm);">等待符合条件的玩家完成上警选择…</div>`}
      </section>

      <section class="card card-compact stack-sm">
        <div class="card-title" style="font-size:var(--text-sm);">当前上警候选人</div>
        ${candidates.length === 0 ? `<small class="text-muted">暂无人上警</small>` : `
          <div class="row-wrap">
            ${candidates.map((s) => {
              const p = playerBySeat(state, s);
              return `<span class="chip chip-sheriff">${icon('sheriff', 'icon-xs')} ${s}号 ${p ? esc(p.name) : ''}</span>`;
            }).join('')}
          </div>`}
      </section>

      ${renderWolfBombCta(state, ui)}
    </div>`;
}

function renderSpeechView(state, ui, { isSheriff = false, isPk = false } = {}) {
  const cur = state?.current_speaker;
  const mySeat = state?.self?.seat;
  const isMyTurn = cur === mySeat || hasAction(state, 'end_speech');
  const canWithdraw = isSheriff && !isPk && hasAction(state, 'sheriff_withdraw');
  const curPlayer = cur != null ? playerBySeat(state, cur) : null;

  return `
    <div class="stack">
      <section class="card ${isMyTurn ? 'card-accent-gold' : ''} stack">
        <div class="row-between">
          <div class="row">
            <div style="width:48px;height:48px;border-radius:50%;display:flex;align-items:center;justify-content:center;background:var(--color-accent-soft);color:var(--color-accent-bright);border:1px solid rgba(245,158,11,0.4);">
              ${icon('mic', 'icon-md')}
            </div>
            <div>
              <h3>${cur != null ? `${cur} 号玩家发言中` : '准备发言'}</h3>
              <small>${isMyTurn ? '现在轮到你发言，完毕后请点击过麦' : (curPlayer ? esc(curPlayer.name) : '等待法官点麦')}</small>
            </div>
          </div>
          ${isMyTurn ? `<span class="badge badge-gold">你的回合</span>` : ''}
        </div>

        ${renderSpeechQueue(state)}

        ${isMyTurn ? `
          <button type="button" class="btn btn-gold btn-lg btn-block" data-pg-action="end-speech">
            ${icon('skip', 'icon-md')} 过麦（结束发言）
          </button>` : ''}

        ${canWithdraw ? `
          <button type="button" class="btn btn-outline btn-block" data-pg-action="sheriff-withdraw">
            ${icon('x', 'icon-sm')} 退水（放弃竞选，本轮无投票权）
          </button>` : ''}
      </section>

      ${state?.latest_vote && !isSheriff ? renderVoteMatrix(state.latest_vote, '上一轮票型') : ''}
      ${renderWolfBombCta(state, ui)}
    </div>`;
}

function renderVoteView(state, ui, { isSheriff = false, isPk = false } = {}) {
  const canVote = hasAction(state, isSheriff ? 'sheriff_vote' : 'day_vote');
  const vp = state?.vote_progress || {};
  const mySeat = state?.self?.seat;
  const self = state?.self || {};
  const isMySheriff = state?.sheriff_seat === mySeat && mySeat != null;
  const pkCandidates = isSheriff ? (state?.sheriff_pk_candidates || []) : (state?.day_pk_candidates || []);

  const targetSeats = isSheriff
    ? (isPk && pkCandidates.length > 0 ? pkCandidates : (state?.sheriff_candidates || []))
    : (isPk && pkCandidates.length > 0
      ? pkCandidates
      : (state?.players || []).filter((p) => p.alive && !p.idiot_flipped).map((p) => p.seat));

  const hasVoted = Array.isArray(vp.voted_seats) && vp.voted_seats.includes(mySeat);
  const selected = ui.voteDraft;

  let ineligibleReason = '';
  if (!canVote) {
    if (!self.alive) ineligibleReason = '你已出局，本轮无法投票。';
    else if (isSheriff) ineligibleReason = '你是警上/退水玩家，本轮无投票权。';
    else if (self.can_vote === false) ineligibleReason = '你已翻牌白痴，永久失去投票权。';
    else if (isPk && pkCandidates.includes(mySeat)) ineligibleReason = '你是本轮 PK 玩家，不参与投票。';
    else ineligibleReason = '当前等待其他玩家完成投票。';
  }

  return `
    <div class="stack">
      <section class="card card-accent-gold stack">
        <div class="row-between">
          <div class="card-title">
            ${icon(isSheriff ? 'sheriff' : 'users', 'icon-md text-accent')}
            <span>${isSheriff ? (isPk ? '警长 PK 投票' : '警长投票') : (isPk ? '放逐 PK 投票' : '放逐投票')}</span>
          </div>
          <span class="badge badge-info tabular-nums">已投 ${vp.voted_count || 0} / ${vp.total_voters || 0}</span>
        </div>

        ${!isSheriff && isMySheriff ? `
          <div class="badge badge-gold" style="align-self:flex-start;">
            ${icon('sheriff', 'icon-xs')} 你是警长，本票计为 1.5 票
          </div>` : ''}

        ${canVote ? `
          <div class="seat-grid">
            ${targetSeats.map((s) => {
              const p = playerBySeat(state, s);
              const isSel = selected === s;
              return `
                <button type="button" class="seat-tile${isSel ? ' is-selected' : ''}" data-pg-action="pick-vote" data-seat="${s}">
                  <span class="seat-tile-num">${s}</span>
                  <span class="seat-tile-label">${p ? esc(p.name) : `${s}号`}</span>
                </button>`;
            }).join('')}
          </div>

          <button type="button" class="btn btn-outline btn-block" style="${selected === null ? 'border-color:var(--color-accent-bright);color:var(--color-accent-text);background:var(--color-accent-soft);' : ''}" data-pg-action="pick-vote" data-seat="null">
            弃票
          </button>

          <button type="button" class="btn btn-gold btn-lg btn-block" data-pg-action="submit-vote" data-vote-kind="${isSheriff ? 'sheriff_vote' : 'day_vote'}" ${selected === undefined ? 'disabled' : ''}>
            ${icon('check', 'icon-md')} ${selected === null ? '确认弃票' : (selected != null ? `确认投给 ${selected} 号` : (hasVoted ? '可重新改票' : '请选择投票目标'))}
          </button>
        ` : `
          <div class="card-muted text-center stack-sm" style="padding:var(--space-4);">
            <strong style="font-size:var(--text-sm);">${esc(ineligibleReason)}</strong>
            <small>请耐心等待投票结果公布。</small>
          </div>`}
      </section>

      ${Array.isArray(vp.voted_seats) && vp.voted_seats.length > 0 ? `
        <section class="card card-compact stack-sm">
          <small class="text-muted">已落票玩家：</small>
          <div class="row-wrap">
            ${vp.voted_seats.map((s) => `<span class="chip" style="border-color:rgba(74,222,128,0.4);color:var(--color-primary-text);">${icon('check', 'icon-xs')} ${s}号</span>`).join('')}
          </div>
        </section>` : ''}

      ${state?.latest_vote ? renderVoteMatrix(state.latest_vote, '上一轮票型') : ''}
      ${renderWolfBombCta(state, ui)}
    </div>`;
}

function renderDawnAnnounceView(state) {
  const deaths = Array.isArray(state?.last_dawn_deaths) ? state.last_dawn_deaths : [];
  const isPeace = deaths.length === 0;

  return `
    <section class="card ${isPeace ? 'card-accent-primary' : 'card-accent-danger'} text-center stack" style="padding:var(--space-6) var(--space-4);">
      <div style="width:72px;height:72px;margin:0 auto;border-radius:50%;display:flex;align-items:center;justify-content:center;background:${isPeace ? 'var(--color-primary-soft)' : 'var(--color-danger-soft)'};color:${isPeace ? 'var(--color-primary-text)' : 'var(--color-danger-text)'};">
        ${icon(isPeace ? 'sun' : 'skull', 'icon-xl')}
      </div>
      <div class="stack-sm">
        <h2>${isPeace ? '昨晚是平安夜' : `昨晚出局：${deaths.map((s) => `${s} 号`).join('、')}`}</h2>
        <small>${isPeace ? '黎明安详，所有玩家均平安存活。' : '请勿讨论死因，按法官指引继续流程。'}</small>
      </div>
      ${!isPeace ? `
        <div class="row-wrap row-center">
          ${deaths.map((s) => {
            const p = playerBySeat(state, s);
            return `<span class="badge badge-danger" style="font-size:var(--text-sm);padding:6px 12px;">${s}号 ${p ? esc(p.name) : ''}</span>`;
          }).join('')}
        </div>` : ''}
    </section>`;
}

function computeSpeechOrderPreview(state, direction) {
  const alive = (state?.players || []).filter((p) => p.alive).map((p) => p.seat).sort((a, b) => a - b);
  if (alive.length === 0) return [];
  const total = state?.player_count || Math.max(...alive);
  const deaths = state?.last_dawn_deaths || [];
  const sheriff = state?.sheriff_seat;
  const anchor = deaths.length === 1 ? deaths[0] : (sheriff != null ? sheriff : ((Math.max(1, state?.day_number || 1) - 1) % total) + 1);
  const step = direction === 'counterclockwise' ? -1 : 1;
  const order = [];
  for (let i = 1; i <= total; i++) {
    const s = ((anchor - 1 + step * i) % total + total) % total + 1;
    if (alive.includes(s) && s !== sheriff) order.push(s);
  }
  if (sheriff != null && alive.includes(sheriff)) order.push(sheriff);
  return order;
}

function renderDayOrderSelectView(state, ui) {
  const canChoose = hasAction(state, 'choose_order') || state?.self?.seat === state?.sheriff_seat;
  const deaths = state?.last_dawn_deaths || [];
  const cwLabel = deaths.length === 1 ? '死左发言（顺时针）' : '警左发言（顺时针）';
  const ccwLabel = deaths.length === 1 ? '死右发言（逆时针）' : '警右发言（逆时针）';
  const cwOrder = computeSpeechOrderPreview(state, 'clockwise');
  const ccwOrder = computeSpeechOrderPreview(state, 'counterclockwise');

  return `
    <div class="stack">
      <section class="card card-accent-gold stack">
        <div class="card-title">${icon('sheriff', 'icon-md text-accent')} <span>警长决定发言顺序</span></div>
        <small>警长将在末置位归票发言。${deaths.length === 1 ? `昨晚单死 ${deaths[0]} 号，从死者两侧开始。` : '从警长两侧开始。'}</small>

        ${canChoose ? `
          <div class="stack-sm">
            <button type="button" class="card card-compact stack-sm" style="text-align:left;cursor:pointer;border-color:rgba(245,158,11,0.35);" data-pg-action="choose-order" data-direction="clockwise">
              <strong class="text-accent">${esc(cwLabel)}</strong>
              <div class="row-wrap">${cwOrder.map((s, idx) => `<span class="chip${idx === cwOrder.length - 1 ? ' chip-sheriff' : ''}">${s}号</span>`).join('')}</div>
            </button>
            <button type="button" class="card card-compact stack-sm" style="text-align:left;cursor:pointer;border-color:rgba(245,158,11,0.35);" data-pg-action="choose-order" data-direction="counterclockwise">
              <strong class="text-accent">${esc(ccwLabel)}</strong>
              <div class="row-wrap">${ccwOrder.map((s, idx) => `<span class="chip${idx === ccwOrder.length - 1 ? ' chip-sheriff' : ''}">${s}号</span>`).join('')}</div>
            </button>
          </div>` : `
          <div class="card-muted text-center text-muted" style="font-size:var(--text-sm);">等待警长选择发言顺序…</div>`}
      </section>
      ${renderWolfBombCta(state, ui)}
    </div>`;
}

function renderTriggerView(state, ui) {
  const phase = state?.phase;
  const priv = state?.self?.private || {};
  const prompt = state?.active_prompt || {};
  const isActor = Boolean(priv.can_act) || prompt.actor_seat === state?.self?.seat;
  const validTargets = Array.isArray(priv.valid_targets) && priv.valid_targets.length > 0
    ? priv.valid_targets
    : (state?.players || []).filter((p) => p.alive && (phase !== 'BADGE_TRANSFER' || p.can_vote)).map((p) => p.seat);

  if (phase === 'LAST_WORDS') {
    const canEnd = isActor || hasAction(state, 'end_last_words') || hasAction(state, 'end_speech');
    return `
      <section class="card ${canEnd ? 'card-accent-gold' : ''} stack text-center" style="padding:var(--space-5) var(--space-4);">
        <div style="width:60px;height:60px;margin:0 auto;border-radius:50%;display:flex;align-items:center;justify-content:center;background:var(--color-accent-soft);color:var(--color-accent-bright);">
          ${icon('mic', 'icon-lg')}
        </div>
        <h3>${esc(prompt.title || '发表遗言')}</h3>
        <small>${canEnd ? '请发表你的遗言，结束后点击下方按钮。' : '请安静聆听出局玩家的遗言。'}</small>
        ${canEnd ? `
          <button type="button" class="btn btn-gold btn-lg btn-block" data-pg-action="trigger-end-lw">
            ${icon('check', 'icon-md')} 结束遗言
          </button>` : ''}
      </section>`;
  }

  if (phase === 'IDIOT_REVEAL') {
    const canAck = isActor || hasAction(state, 'idiot_ack') || Boolean(state?.self?.is_host);
    return `
      <section class="card card-accent-primary stack text-center" style="padding:var(--space-5) var(--space-4);">
        <div style="width:64px;height:64px;margin:0 auto;border-radius:50%;display:flex;align-items:center;justify-content:center;background:var(--color-info-soft);color:var(--color-info-text);">
          ${icon('idiot', 'icon-xl')}
        </div>
        <h3>${esc(prompt.title || '白痴翻牌免死')}</h3>
        <small>翻牌白痴免于本次放逐出局，永久失去投票权（仍计入屠边存活神职数）。</small>
        ${canAck ? `
          <button type="button" class="btn btn-primary btn-lg btn-block" data-pg-action="trigger-idiot-ack">
            ${icon('check', 'icon-md')} 确认知晓
          </button>` : ''}
      </section>`;
  }

  let triggerAction = 'shoot';
  let title = '开枪带人';
  let iconName = 'crosshair';
  let skipLabel = '压枪不开';
  let confirmPrefix = '确认开枪带走';
  let tone = 'btn-danger';

  if (phase === 'BADGE_TRANSFER') {
    triggerAction = 'badge_transfer';
    title = '移交警徽';
    iconName = 'sheriff';
    skipLabel = '撕毁警徽';
    confirmPrefix = '确认移交警徽给';
    tone = 'btn-gold';
  } else if (phase === 'WHITE_WOLF_DRAG') {
    triggerAction = 'white_wolf_drag';
    title = '白狼王自爆带人';
    iconName = 'bomb';
    skipLabel = '不带人';
    confirmPrefix = '确认强行带走';
    tone = 'btn-danger';
  }

  const selected = ui.triggerDraft;

  if (!isActor) {
    return `
      <section class="card text-center stack" style="padding:var(--space-6) var(--space-4);">
        <div style="width:60px;height:60px;margin:0 auto;border-radius:50%;display:flex;align-items:center;justify-content:center;background:var(--color-muted);color:var(--color-accent-text);">
          ${icon(iconName, 'icon-lg')}
        </div>
        <h3>${esc(prompt.title || title)}</h3>
        <small>${esc(prompt.subtitle || '等待目标玩家做出决定…')}</small>
      </section>`;
  }

  return `
    <section class="card ${phase === 'BADGE_TRANSFER' ? 'card-accent-gold' : 'card-accent-danger'} stack">
      <div class="card-title">
        ${icon(iconName, 'icon-md')}
        <span>${esc(title)}</span>
      </div>
      <small>${phase === 'BADGE_TRANSFER' ? '请选择一名存活且有投票权的玩家继承警徽，或选择撕毁。' : '请选择一名存活玩家带走，或放弃发动技能。'}</small>

      <div class="seat-grid">
        ${validTargets.map((s) => {
          const p = playerBySeat(state, s);
          const isSel = selected === s;
          return `
            <button type="button" class="seat-tile${isSel ? (phase === 'BADGE_TRANSFER' ? ' is-selected' : ' is-wolf-target') : ''}" data-pg-action="pick-trigger" data-seat="${s}">
              <span class="seat-tile-num">${s}</span>
              <span class="seat-tile-label">${p ? esc(p.name) : `${s}号`}</span>
            </button>`;
        }).join('')}
      </div>

      <button type="button" class="btn btn-outline btn-block" style="${selected === null ? 'border-color:var(--color-accent-bright);color:var(--color-accent-text);background:var(--color-accent-soft);' : ''}" data-pg-action="pick-trigger" data-seat="null">
        ${esc(skipLabel)}
      </button>

      <button type="button" class="btn ${tone} btn-lg btn-block" data-pg-action="submit-trigger" data-trigger-action="${triggerAction}" ${selected === undefined ? 'disabled' : ''}>
        ${icon('check', 'icon-md')} ${selected === null ? `确认${skipLabel}` : (selected != null ? `${confirmPrefix} ${selected} 号` : '请选择目标')}
      </button>
    </section>`;
}

/* =========================================================================
 * 4. Game Over Full Reveal & Chronological Replay
 * ========================================================================= */

function renderGameOverView(state) {
  const isGoodWin = state?.winner === 'good';
  const players = state?.players || [];
  const replayLog = Array.isArray(state?.replay_log) ? state.replay_log : [];
  const isHost = Boolean(state?.self?.is_host);

  return `
    <div class="stack">
      <section class="card ${isGoodWin ? 'card-accent-primary' : 'card-accent-danger'} text-center stack" style="padding:var(--space-6) var(--space-4);">
        <div style="width:76px;height:76px;margin:0 auto;border-radius:50%;display:flex;align-items:center;justify-content:center;background:${isGoodWin ? 'var(--color-primary-soft)' : 'var(--color-danger-soft)'};color:${isGoodWin ? 'var(--color-primary-text)' : 'var(--color-danger-text)'};">
          ${icon(isGoodWin ? 'crown' : 'werewolf', 'icon-xl')}
        </div>
        <div class="stack-sm">
          <h1>${isGoodWin ? '好人阵营胜利' : '狼人阵营胜利'}</h1>
          ${state?.win_reason ? `<p>${esc(state.win_reason)}</p>` : ''}
        </div>
        ${isHost ? `
          <button type="button" class="btn btn-gold btn-lg btn-block" data-pg-action="restart-lobby-direct">
            ${icon('refresh', 'icon-md')} 再来一局（返回大厅）
          </button>` : `<small>等待房主开启下一局…</small>`}
      </section>

      <section class="card stack-sm">
        <div class="card-title">${icon('users', 'icon-sm')} <span style="font-family:var(--font-display);">全员身份揭晓 · 命运塔罗</span></div>
        <div class="replay-card-grid" style="display:grid;grid-template-columns:repeat(auto-fill,minmax(130px,1fr));gap:var(--space-2);">
          ${players.map((p) => {
            const meta = ROLE_META[p.role] || {};
            const isWolf = p.team === 'wolf';
            const art = getCardArt(p.role);
            return `
              <div class="card-muted" style="padding:0;overflow:hidden;position:relative;aspect-ratio:2/3;border-color:${isWolf ? 'rgba(239,68,68,0.48)' : 'rgba(212,175,110,0.38)'};${p.alive ? '' : 'filter:saturate(0.45);'}">
                <img src="${esc(art)}" alt="${esc(formatRoleName(p.role))}" loading="lazy" style="position:absolute;inset:0;width:100%;height:100%;object-fit:cover;">
                <div style="position:absolute;inset:0;background:linear-gradient(180deg,rgba(8,9,13,0.62) 0%,transparent 35%,rgba(8,9,13,0.78) 68%,rgba(8,9,13,0.96) 100%);"></div>
                <div class="row-between" style="position:relative;z-index:2;padding:6px 8px;">
                  <span class="mono" style="font-weight:800;font-size:var(--text-xs);text-shadow:0 1px 4px #000;">${p.seat} 号</span>
                  ${p.alive ? `<span class="badge badge-primary" style="font-size:10px;padding:1px 6px;">存活</span>` : `<span class="badge badge-danger" style="font-size:10px;padding:1px 6px;">出局</span>`}
                </div>
                <div class="stack-sm" style="position:absolute;left:0;right:0;bottom:0;z-index:2;padding:8px;gap:2px;">
                  <span style="font-family:var(--font-display);font-weight:700;font-size:var(--text-base);color:${isWolf ? 'var(--color-danger-text)' : 'var(--color-accent-text)'};">${esc(formatRoleName(p.role))}</span>
                  <span class="truncate" style="font-size:var(--text-xs);color:#F4EFE6;">${esc(p.name)}</span>
                  <small style="font-size:10px;color:#A39D93;">
                    ${p.alive ? '存活至终局' : `${p.death_day != null ? `第${p.death_day}天 · ` : ''}${formatDeathCause(p.death_cause)}`}
                  </small>
                </div>
              </div>`;
          }).join('')}
        </div>
      </section>

      ${state?.vote_history?.length > 0 ? `
        <section class="stack-sm">
          <h3 style="font-size:var(--text-base);">投票记录</h3>
          ${state.vote_history.map((v) => renderVoteMatrix(v)).join('')}
        </section>` : ''}

      <section class="card stack-sm">
        <div class="card-title">${icon('log', 'icon-sm')} <span>完整复盘时间线</span></div>
        ${replayLog.length === 0 ? `<small class="text-muted">暂无复盘事件</small>` : `
          <div class="timeline-list">
            ${replayLog.map((ev) => renderTimelineItem(ev, true)).join('')}
          </div>`}
      </section>
    </div>`;
}

/* =========================================================================
 * 5. Drawers: Private Role, Public Log & Votes, Host Judge Controls
 * ========================================================================= */

function renderRoleDrawer(state, ui) {
  const self = state?.self || {};
  const priv = self.private || {};
  const meta = ROLE_META[self.role] || {};
  const teammates = Array.isArray(priv.wolf_teammates) ? priv.wolf_teammates : [];
  const seerHistory = Array.isArray(priv.seer_history) ? priv.seer_history : [];

  return `
    <div class="drawer-backdrop" data-pg-action="close-drawer">
      <aside class="drawer" role="dialog" aria-modal="true" aria-label="我的底牌与私密记录">
        <div class="row-between">
          <div class="card-title">${icon('eye', 'icon-md')} <span>我的底牌</span></div>
          <button type="button" class="btn btn-icon btn-ghost" data-pg-action="close-drawer" aria-label="关闭">${icon('x', 'icon-md')}</button>
        </div>

        ${renderTarotCardMarkup(state, ui, { compact: true })}

        <div class="card-muted stack-sm">
          <div class="row-between">
            <span class="text-muted" style="font-size:var(--text-xs);">身份</span>
            <span class="badge ${meta.teamBadge || 'badge-gold'}">${esc(formatRoleName(self.role))}</span>
          </div>
          ${teammates.length > 0 ? `
            <div class="stack-sm" style="gap:4px;">
              <small class="text-muted">狼队友</small>
              <div class="row-wrap">
                ${teammates.map((m) => `<span class="chip">${m.seat}号 ${esc(formatRoleName(m.role))}${m.alive ? '' : '(出局)'}</span>`).join('')}
              </div>
            </div>` : ''}
          ${self.role === 'witch' ? `
            <div class="row-wrap">
              <span class="badge ${priv.has_antidote ? 'badge-primary' : ''}">${icon('potion_heal', 'icon-xs')} 解药：${priv.has_antidote ? '有' : '已用'}</span>
              <span class="badge ${priv.has_poison ? 'badge-purple' : ''}">${icon('potion_poison', 'icon-xs')} 毒药：${priv.has_poison ? '有' : '已用'}</span>
            </div>` : ''}
          ${self.role === 'guard' ? `
            <div class="row-between">
              <span class="text-muted" style="font-size:var(--text-xs);">昨晚守护</span>
              <strong>${priv.last_guard_target != null ? `${priv.last_guard_target} 号` : '无 / 空守'}</strong>
            </div>` : ''}
          ${self.role === 'seer' ? `
            <div class="stack-sm" style="gap:4px;">
              <small class="text-muted">查验记录</small>
              ${seerHistory.length === 0 ? `<small class="text-muted">暂无记录</small>` : `
                <div class="row-wrap">
                  ${seerHistory.map((h) => `<span class="badge ${h.team === 'wolf' ? 'badge-danger' : 'badge-primary'}">第${h.night}夜 ${h.seat}号：${h.team === 'wolf' ? '狼人' : '好人'}</span>`).join('')}
                </div>`}
            </div>` : ''}
        </div>
      </aside>
    </div>`;
}

function renderLogDrawer(state, ui) {
  const logs = Array.isArray(state?.public_log) ? [...state.public_log].reverse() : [];
  const voteHistory = Array.isArray(state?.vote_history) ? [...state.vote_history].reverse() : [];

  return `
    <div class="drawer-backdrop" data-pg-action="close-drawer">
      <aside class="drawer" role="dialog" aria-modal="true" aria-label="公开记录与票型">
        <div class="row-between">
          <div class="card-title">${icon('log', 'icon-md')} <span>公开记录与票型</span></div>
          <button type="button" class="btn btn-icon btn-ghost" data-pg-action="close-drawer" aria-label="关闭">${icon('x', 'icon-md')}</button>
        </div>

        <div class="segmented">
          <button type="button" class="${ui.voteFilter === 'latest' ? 'is-active' : ''}" data-pg-action="log-tab" data-tab="latest">公开事件</button>
          <button type="button" class="${ui.voteFilter === 'history' ? 'is-active' : ''}" data-pg-action="log-tab" data-tab="history">历史票型 (${voteHistory.length})</button>
        </div>

        ${ui.voteFilter === 'history' ? `
          <div class="stack-sm">
            ${voteHistory.length === 0 ? `<div class="text-muted text-center" style="padding:var(--space-6) 0;">暂无投票记录</div>` : voteHistory.map((v) => renderVoteMatrix(v)).join('')}
          </div>` : `
          <div class="timeline-list">
            ${logs.length === 0 ? `<div class="text-muted text-center" style="padding:var(--space-6) 0;">暂无公开记录</div>` : logs.map((e) => renderTimelineItem(e, false)).join('')}
          </div>`}
      </aside>
    </div>`;
}

function renderHostDrawer(state, ctx, ui) {
  const paused = Boolean(state?.paused);
  const ambient = state?.rules?.ambient_noise || ctx.audioState?.ambientMode || 'rain';
  const mySeat = state?.self?.seat;
  const reclaimCandidates = (state?.players || [])
    .filter((p) => !p.is_bot && p.seat != null && p.seat !== mySeat)
    .sort((a, b) => {
      const aPri = (a.reclaimable ? 2 : 0) + (!a.connected ? 1 : 0);
      const bPri = (b.reclaimable ? 2 : 0) + (!b.connected ? 1 : 0);
      if (bPri !== aPri) return bPri - aPri;
      return a.seat - b.seat;
    });

  return `
    <div class="drawer-backdrop" data-pg-action="close-drawer">
      <aside class="drawer" role="dialog" aria-modal="true" aria-label="房主法官控制面板">
        <div class="row-between">
          <div class="card-title">${icon('settings', 'icon-md')} <span>房主面板</span></div>
          <button type="button" class="btn btn-icon btn-ghost" data-pg-action="close-drawer" aria-label="关闭">${icon('x', 'icon-md')}</button>
        </div>

        <div class="card-muted stack-sm">
          <small class="text-muted">流程控制（不含任何秘密信息）</small>
          <div class="btn-group">
            <button type="button" class="btn ${paused ? 'btn-primary' : 'btn-outline'}" data-pg-action="host-cmd" data-cmd="${paused ? 'resume' : 'pause'}">
              ${icon(paused ? 'play' : 'pause', 'icon-sm')} ${paused ? '继续流程' : '暂停计时'}
            </button>
            <button type="button" class="btn btn-outline" data-pg-action="host-cmd" data-cmd="replay_voice">
              ${icon('volume', 'icon-sm')} 重播语音
            </button>
          </div>
          <button type="button" class="btn btn-outline btn-block" data-pg-action="host-cmd" data-cmd="next_speaker">
            ${icon('skip', 'icon-sm')} 下一位发言
          </button>
          ${ui.confirmNextPhase ? `
            <div class="btn-group">
              <button type="button" class="btn btn-outline" data-pg-action="host-cancel-next">取消</button>
              <button type="button" class="btn btn-danger" data-pg-action="host-confirm-next">确认跳过本阶段</button>
            </div>` : `
            <button type="button" class="btn btn-outline btn-block" data-pg-action="host-ask-next">
              ${icon('alert', 'icon-sm')} 强制进入下一阶段
            </button>`}
        </div>

        <div class="card-muted stack-sm">
          <small class="text-muted">夜间掩护环境音</small>
          <div class="segmented">
            ${AMBIENT_OPTIONS.map((opt) => `
              <button type="button" class="${ambient === opt.id ? 'is-active' : ''}" data-pg-action="host-ambient" data-ambient="${opt.id}">
                ${esc(opt.label)}
              </button>`).join('')}
          </div>
        </div>

        <div class="card-muted stack-sm">
          <small class="text-muted">座位接管（供朋友换手机或断线重连）</small>
          ${reclaimCandidates.length === 0 ? `<small class="text-muted">暂无其他真人座位。</small>` : reclaimCandidates.map((p) => `
            <div class="row-between" style="padding:4px 0;">
              <span class="row" style="font-size:var(--text-sm);">
                <span>${p.seat}号 ${esc(p.name)}</span>
                ${p.reclaimable ? `<span class="badge badge-gold">待接管</span>` : (!p.connected ? `<span class="badge badge-danger">离线</span>` : `<span class="badge">在线</span>`)}
              </span>
              <button type="button" class="btn btn-sm ${p.reclaimable ? 'btn-gold' : 'btn-outline'}" data-pg-action="host-reclaim" data-seat="${p.seat}">
                ${p.reclaimable ? '已开放接管' : '开放接管'}
              </button>
            </div>`).join('')}
        </div>

        <div class="card-muted stack-sm voice-studio">
          <div class="row-between">
            <small class="text-muted">本机法官公放（无电脑模式）</small>
            <span class="badge ${ctx?.wakeLockActive ? 'badge-primary' : 'badge-gold'}">
              ${icon(ctx?.wakeLockActive ? 'sun' : 'alert', 'icon-xs')}
              ${ctx?.wakeLockActive ? '屏幕常亮已开启' : '请勿手动锁屏，以免中断语音'}
            </span>
          </div>
          <button type="button" class="btn ${ctx?.voiceHostEnabled ? 'btn-primary' : 'btn-outline'} btn-block" data-pg-action="toggle-voice-host">
            ${icon(ctx?.voiceHostEnabled ? 'volume' : 'volume_off', 'icon-sm')}
            ${ctx?.voiceHostEnabled ? '关闭本机法官语音公放' : '在本机开启法官语音公放'}
          </button>
          ${Array.isArray(ctx?.ttsPersonas) && ctx.ttsPersonas.length > 0 ? `
            <div class="stack-sm" style="gap:4px;">
              <small class="text-muted">法官音色</small>
              <div class="row-wrap" style="gap:6px;">
                ${ctx.ttsPersonas.map((p) => {
                  const active = (ctx.selectedVoice || ctx.audioState?.voice || ctx.ttsPersonas[0]?.id) === p.id;
                  return `
                    <button type="button" class="btn btn-sm ${active ? 'btn-gold' : 'btn-outline'}" style="min-height:36px;padding:0 10px;" data-pg-action="select-voice" data-voice="${esc(p.id)}" title="${esc(p.style || '')}">
                      ${esc(p.label || p.id)}
                    </button>`;
                }).join('')}
              </div>
            </div>` : ''}
          <div class="btn-group">
            ${typeof ctx?.testVoice === 'function' ? `
              <button type="button" class="btn btn-outline" data-pg-action="test-voice">
                ${icon('sparkles', 'icon-sm')} 测试播报
              </button>` : ''}
            <button type="button" class="btn btn-outline" data-pg-action="host-cmd" data-cmd="replay_voice">
              ${icon('refresh', 'icon-sm')} 重播上一句语音
            </button>
          </div>
        </div>

        <div class="card-muted stack-sm">
          <small class="text-muted">本机工具</small>
          <button type="button" class="btn btn-outline btn-block" data-pg-action="open-display">
            ${icon('tv', 'icon-sm')} 打开桌中公放大屏
          </button>
        </div>

        <div class="divider"></div>
        ${ui.confirmRestartLobby ? `
          <div class="stack-sm">
            <small class="text-danger text-center">确定提前结束本局并返回大厅吗？</small>
            <div class="btn-group">
              <button type="button" class="btn btn-outline" data-pg-action="host-cancel-restart">取消</button>
              <button type="button" class="btn btn-danger" data-pg-action="host-confirm-restart">确认返回大厅</button>
            </div>
          </div>` : `
          <button type="button" class="btn btn-ghost btn-block text-danger" data-pg-action="host-ask-restart">
            ${icon('refresh', 'icon-sm')} 返回大厅重开
          </button>`}
      </aside>
    </div>`;
}

/* =========================================================================
 * 6. Event Binding (Delegated once per container)
 * ========================================================================= */

function bindEvents(container) {
  if (container._pgEventsBound) return;
  container._pgEventsBound = true;

  const getRef = () => container._pgRef;

  container.addEventListener('pointerdown', (e) => {
    const tarot = e.target.closest('[data-pg-tarot]');
    if (!tarot) return;
    const ref = getRef();
    if (!ref) return;
    const { ui } = ref;
    clearPeekTimer(ui);
    ui.peekHolding = true;
    ui.peekDownAt = Date.now();
    tarot.classList.add('is-revealed');
    tarot.setAttribute('aria-pressed', 'true');
    const hint = container.querySelector('[data-pg-peek-status]');
    if (hint) hint.textContent = '松开手指或再次点击即可盖牌';
  });

  const endTarotHold = (e, isLeave) => {
    const ref = getRef();
    if (!ref) return;
    const { ui } = ref;
    if (!ui.peekHolding) return;
    const elapsed = Date.now() - (ui.peekDownAt || 0);
    ui.peekHolding = false;

    const tarot = container.querySelector('[data-pg-tarot]');
    if (!isLeave && elapsed < 260) {
      // Quick tap toggles accessible 4s peek
      if (ui.peekTapOpen) {
        ui.peekTapOpen = false;
        clearPeekTimer(ui);
      } else {
        ui.peekTapOpen = true;
        clearPeekTimer(ui);
        ui.peekTimer = setTimeout(() => {
          ui.peekTapOpen = false;
          const el = container.querySelector('[data-pg-tarot]');
          if (el && !ui.peekHolding) {
            el.classList.remove('is-revealed');
            el.setAttribute('aria-pressed', 'false');
          }
          const h = container.querySelector('[data-pg-peek-status]');
          if (h) h.textContent = '松开即自动隐蔽，防止误露底牌';
        }, 4000);
      }
    } else {
      ui.peekTapOpen = false;
      clearPeekTimer(ui);
    }

    const revealed = ui.peekHolding || ui.peekTapOpen;
    if (tarot) {
      tarot.classList.toggle('is-revealed', revealed);
      tarot.setAttribute('aria-pressed', revealed ? 'true' : 'false');
    }
    const hint = container.querySelector('[data-pg-peek-status]');
    if (hint) hint.textContent = revealed ? '4 秒后自动盖牌，再次点击立即隐蔽' : '松开即自动隐蔽，防止误露底牌';
    void e;
  };

  container.addEventListener('pointerup', (e) => {
    if (container.querySelector('[data-pg-root]')) endTarotHold(e, false);
  });
  container.addEventListener('pointercancel', (e) => {
    if (container.querySelector('[data-pg-root]')) endTarotHold(e, true);
  });
  container.addEventListener('pointerleave', (e) => {
    if (container.querySelector('[data-pg-root]')) endTarotHold(e, true);
  });

  container.addEventListener('click', (e) => {
    if (!container.querySelector('[data-pg-root]')) return;

    // Clicking backdrop closes drawer
    if (e.target.matches('[data-pg-action="close-drawer"]')) {
      const { ui, rerender } = getRef();
      ui.drawer = null;
      ui.confirmNextPhase = false;
      ui.confirmRestartLobby = false;
      rerender();
      return;
    }

    const btn = e.target.closest('[data-pg-action]');
    if (!btn || btn.disabled) return;
    const ref = getRef();
    if (!ref) return;
    const { ctx, ui, rerender } = ref;
    const action = btn.dataset.pgAction;

    switch (action) {
      case 'open-drawer':
        ui.drawer = btn.dataset.drawer || null;
        ui.confirmNextPhase = false;
        ui.confirmRestartLobby = false;
        rerender();
        break;
      case 'close-drawer':
        ui.drawer = null;
        ui.confirmNextPhase = false;
        ui.confirmRestartLobby = false;
        rerender();
        break;
      case 'log-tab':
        ui.voteFilter = btn.dataset.tab || 'latest';
        rerender();
        break;
      case 'toggle-audio':
        ctx.unlockAudio?.();
        ctx.audio?.setEnabled?.(!(ctx.audioState?.enabled));
        rerender();
        break;
      case 'toggle-voice-host':
        ctx.unlockAudio?.();
        ctx.setVoiceHostEnabled?.(!ctx.voiceHostEnabled);
        rerender();
        break;
      case 'test-voice':
        ctx.unlockAudio?.();
        if (typeof ctx.testVoice === 'function') ctx.testVoice();
        break;
      case 'select-voice':
        ctx.unlockAudio?.();
        if (typeof ctx.setSelectedVoice === 'function') ctx.setSelectedVoice(btn.dataset.voice || '');
        else ctx.audio?.setVoice?.(btn.dataset.voice || '');
        rerender();
        break;
      case 'open-display':
        ctx.openDisplayTab?.(ctx.state?.room_code);
        break;
      case 'confirm-role':
        ctx.send('confirm_role', {});
        break;

      // Guard
      case 'pick-guard': {
        const s = btn.dataset.seat;
        ui.guardTarget = s === 'null' ? null : Number(s);
        rerender();
        break;
      }
      case 'submit-guard':
        if (ui.guardTarget !== undefined) {
          ctx.send('night_action', { action: 'guard', target_seat: ui.guardTarget });
        }
        break;

      // Wolf
      case 'pick-wolf': {
        const s = btn.dataset.seat;
        ui.wolfDraft = s === 'null' ? null : Number(s);
        ctx.send('night_action', { action: 'wolf_kill', target_seat: ui.wolfDraft, lock: false });
        rerender();
        break;
      }
      case 'wolf-propose': {
        const target = resolveWolfTargetSelection(ctx.state, ui);
        if (target !== undefined) {
          ctx.send('night_action', { action: 'wolf_kill', target_seat: target, lock: false });
        }
        break;
      }
      case 'wolf-lock': {
        const target = resolveWolfTargetSelection(ctx.state, ui);
        if (target !== undefined) {
          ctx.send('night_action', { action: 'wolf_kill', target_seat: target, lock: true });
        }
        break;
      }

      // Witch
      case 'witch-toggle-save': {
        const priv = ctx.state?.self?.private || {};
        ui.witchSave = !ui.witchSave;
        if (ui.witchSave && !priv.can_use_both) ui.witchPoisonTarget = null;
        rerender();
        break;
      }
      case 'witch-pick-poison': {
        const s = btn.dataset.seat;
        if (s === 'null') {
          ui.witchPoisonTarget = null;
        } else {
          const seatNum = Number(s);
          ui.witchPoisonTarget = ui.witchPoisonTarget === seatNum ? null : seatNum;
        }
        rerender();
        break;
      }
      case 'submit-witch': {
        const priv = ctx.state?.self?.private || {};
        const save = Boolean(ui.witchSave && priv.can_save);
        const poison = (save && !priv.can_use_both) ? null : (ui.witchPoisonTarget ?? null);
        ctx.send('night_action', { action: 'witch', save, poison_target: poison });
        break;
      }

      // Seer & Hunter
      case 'pick-seer':
        ui.seerDraft = Number(btn.dataset.seat);
        rerender();
        break;
      case 'submit-seer':
        if (ui.seerDraft != null) {
          ctx.send('night_action', { action: 'seer_check', target_seat: ui.seerDraft });
        }
        break;
      case 'seer-ack':
        ctx.send('night_action', { action: 'seer_ack' });
        break;
      case 'hunter-ack':
        ctx.send('night_action', { action: 'hunter_ack' });
        break;

      // Sheriff & Day
      case 'sheriff-signup':
        ctx.send('sheriff_signup', { run: btn.dataset.run === 'true' });
        break;
      case 'sheriff-withdraw':
        ctx.send('sheriff_withdraw', {});
        break;
      case 'end-speech':
        ctx.send('end_speech', {});
        break;
      case 'choose-order':
        ctx.send('choose_order', { direction: btn.dataset.direction });
        break;
      case 'pick-vote': {
        const s = btn.dataset.seat;
        ui.voteDraft = s === 'null' ? null : Number(s);
        rerender();
        break;
      }
      case 'submit-vote':
        if (ui.voteDraft !== undefined) {
          const kind = btn.dataset.voteKind === 'sheriff_vote' ? 'sheriff_vote' : 'day_vote';
          ctx.send(kind, { target_seat: ui.voteDraft });
        }
        break;

      // Wolf Bomb 2-step
      case 'bomb-open':
        ui.bombConfirmOpen = true;
        rerender();
        break;
      case 'bomb-cancel':
        ui.bombConfirmOpen = false;
        rerender();
        break;
      case 'bomb-confirm':
        ui.bombConfirmOpen = false;
        ctx.send('wolf_bomb', {});
        rerender();
        break;

      // Triggers
      case 'pick-trigger': {
        const s = btn.dataset.seat;
        ui.triggerDraft = s === 'null' ? null : Number(s);
        rerender();
        break;
      }
      case 'submit-trigger':
        if (ui.triggerDraft !== undefined) {
          ctx.send('trigger_action', {
            action: btn.dataset.triggerAction,
            target_seat: ui.triggerDraft,
          });
        }
        break;
      case 'trigger-end-lw':
        ctx.send('trigger_action', { action: 'end_last_words' });
        break;
      case 'trigger-idiot-ack':
        ctx.send('trigger_action', { action: 'ack' });
        break;

      // Host controls
      case 'host-cmd':
        ctx.send('host_control', { command: btn.dataset.cmd });
        break;
      case 'host-ambient':
        ctx.send('host_control', { command: 'set_ambient', ambient_noise: btn.dataset.ambient });
        break;
      case 'host-reclaim':
        ctx.send('host_control', { command: 'reclaim_seat', seat: Number(btn.dataset.seat) });
        break;
      case 'host-ask-next':
        ui.confirmNextPhase = true;
        rerender();
        break;
      case 'host-cancel-next':
        ui.confirmNextPhase = false;
        rerender();
        break;
      case 'host-confirm-next':
        ui.confirmNextPhase = false;
        ctx.send('host_control', { command: 'next_phase' });
        rerender();
        break;
      case 'host-ask-restart':
        ui.confirmRestartLobby = true;
        rerender();
        break;
      case 'host-cancel-restart':
        ui.confirmRestartLobby = false;
        rerender();
        break;
      case 'host-confirm-restart':
        ui.confirmRestartLobby = false;
        ui.drawer = null;
        ctx.send('host_control', { command: 'restart_lobby' });
        rerender();
        break;
      case 'restart-lobby-direct':
        ctx.send('host_control', { command: 'restart_lobby' });
        break;
      default:
        break;
    }
  });
}

/* =========================================================================
 * Main Export
 * ========================================================================= */

export function renderPlayerGame(container, ctx) {
  if (!container) return;
  const state = ctx?.state;
  if (!state) return;

  const ui = getLocalState(container, state);
  const rerender = () => renderPlayerGame(container, container._pgRef?.ctx || ctx);
  container._pgRef = { ctx, ui, rerender };
  bindEvents(container);

  const phase = state.phase || 'LOBBY';
  const isNight = isNightPhase(phase);
  let mainHtml = '';

  if (phase === 'ROLE_REVEAL') {
    mainHtml = renderRoleRevealView(state, ctx, ui);
  } else if (isNight) {
    mainHtml = renderNightView(state, ui, ctx);
  } else if (phase === 'SHERIFF_SIGNUP') {
    mainHtml = renderSheriffSignupView(state, ui);
  } else if (phase === 'SHERIFF_SPEECH') {
    mainHtml = renderSpeechView(state, ui, { isSheriff: true, isPk: false });
  } else if (phase === 'SHERIFF_PK_SPEECH') {
    mainHtml = renderSpeechView(state, ui, { isSheriff: true, isPk: true });
  } else if (phase === 'SHERIFF_VOTE') {
    mainHtml = renderVoteView(state, ui, { isSheriff: true, isPk: false });
  } else if (phase === 'SHERIFF_PK_VOTE') {
    mainHtml = renderVoteView(state, ui, { isSheriff: true, isPk: true });
  } else if (phase === 'DAWN_ANNOUNCE') {
    mainHtml = renderDawnAnnounceView(state);
  } else if (phase === 'DAY_ORDER_SELECT') {
    mainHtml = renderDayOrderSelectView(state, ui);
  } else if (phase === 'DAY_SPEECH') {
    mainHtml = renderSpeechView(state, ui, { isSheriff: false, isPk: false });
  } else if (phase === 'DAY_PK_SPEECH') {
    mainHtml = renderSpeechView(state, ui, { isSheriff: false, isPk: true });
  } else if (phase === 'DAY_VOTE') {
    mainHtml = renderVoteView(state, ui, { isSheriff: false, isPk: false });
  } else if (phase === 'DAY_PK_VOTE') {
    mainHtml = renderVoteView(state, ui, { isSheriff: false, isPk: true });
  } else if (phase === 'BADGE_TRANSFER' || phase === 'HUNTER_SHOOT' || phase === 'WHITE_WOLF_DRAG' || phase === 'LAST_WORDS' || phase === 'IDIOT_REVEAL') {
    mainHtml = renderTriggerView(state, ui);
  } else if (phase === 'GAME_OVER') {
    mainHtml = renderGameOverView(state);
  } else {
    mainHtml = `<section class="card text-center">${esc(PHASE_LABELS[phase] || phase)}</section>`;
  }

  let drawerHtml = '';
  if (ui.drawer === 'role' && state?.self?.role) drawerHtml = renderRoleDrawer(state, ui);
  else if (ui.drawer === 'log') drawerHtml = renderLogDrawer(state, ui);
  else if (ui.drawer === 'host' && state?.self?.is_host) drawerHtml = renderHostDrawer(state, ctx, ui);

  container.innerHTML = `
    <div class="app-shell" data-pg-root="true" style="position:relative;">
      ${renderTopBar(state, ctx, ui)}
      <main class="app-main">
        ${!isNight && phase !== 'ROLE_REVEAL' && phase !== 'GAME_OVER' ? renderJudgeBanner(state) : ''}
        ${!isNight && phase !== 'ROLE_REVEAL' && phase !== 'GAME_OVER' ? renderCompactSelfStatus(state) : ''}
        ${mainHtml}
      </main>
      ${drawerHtml}
      ${renderPhaseCurtain(ui)}
    </div>`;
}
