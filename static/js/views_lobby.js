/**
 * Landing & Lobby Views for offline Chinese Werewolf Judge.
 * Reuses tokens.css / base.css / components.css, icons.js, and qr.js.
 * ZERO emojis, strictly escaped user text, 44px+ touch targets.
 */

import { icon, ROLE_META, HERO_BG_URL, cardArtUrl } from './icons.js';
import { renderQrSvg } from './qr.js';

const FALLBACK_PRESETS = [
  { preset_id: '6p_starter', name_zh: '6人新手局', subtitle_zh: '2狼 2民 预言家 猎人', player_count: 6, roles: { werewolf: 2, villager: 2, seer: 1, hunter: 1 } },
  { preset_id: '9p_standard', name_zh: '9人标准预女猎', subtitle_zh: '3狼 3民 预女猎', player_count: 9, roles: { werewolf: 3, villager: 3, seer: 1, witch: 1, hunter: 1 } },
  { preset_id: '10p_standard', name_zh: '10人标准预女猎', subtitle_zh: '3狼 4民 预女猎', player_count: 10, roles: { werewolf: 3, villager: 4, seer: 1, witch: 1, hunter: 1 } },
  { preset_id: '12p_yu_nv_lie_bai', name_zh: '12人预女猎白', subtitle_zh: '4狼 4民 预女猎白', player_count: 12, roles: { werewolf: 4, villager: 4, seer: 1, witch: 1, hunter: 1, idiot: 1 } },
  { preset_id: '12p_wolf_king_guard', name_zh: '12人狼王守卫', subtitle_zh: '3狼 黑狼王 4民 预女猎守', player_count: 12, roles: { werewolf: 3, wolf_king: 1, villager: 4, seer: 1, witch: 1, hunter: 1, guard: 1 } },
  { preset_id: '12p_white_wolf_guard', name_zh: '12人白狼王守卫', subtitle_zh: '3狼 白狼王 4民 预女猎守', player_count: 12, roles: { werewolf: 3, white_wolf_king: 1, villager: 4, seer: 1, witch: 1, hunter: 1, guard: 1 } },
];

const ROLE_ORDER = [
  'werewolf',
  'wolf_king',
  'white_wolf_king',
  'seer',
  'witch',
  'hunter',
  'guard',
  'idiot',
  'villager',
];

const UNIQUE_ROLES = new Set([
  'wolf_king',
  'white_wolf_king',
  'seer',
  'witch',
  'hunter',
  'guard',
  'idiot',
]);

function esc(val) {
  return String(val ?? '').replace(/[&<>"']/g, (ch) => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;',
  }[ch]));
}

function getPresets(ctx) {
  const list = ctx.serverInfo && Array.isArray(ctx.serverInfo.presets) && ctx.serverInfo.presets.length > 0
    ? ctx.serverInfo.presets
    : FALLBACK_PRESETS;
  return list;
}

function getRoleSummaryText(roleCounts) {
  const parts = [];
  for (const r of ROLE_ORDER) {
    const cnt = Number((roleCounts && roleCounts[r]) || 0);
    if (cnt > 0 && ROLE_META[r]) {
      parts.push(`${ROLE_META[r].name}${cnt > 1 ? cnt : ''}`);
    }
  }
  return parts.join(' · ') || '未配置';
}

function validateCustomRoles(counts) {
  let total = 0;
  let wolves = 0;
  let goods = 0;
  for (const r of ROLE_ORDER) {
    const c = Number(counts[r] || 0);
    if (c < 0 || !Number.isInteger(c)) return { ok: false, error: '角色数量必须为非负整数', total: 0, wolves: 0, goods: 0 };
    if (UNIQUE_ROLES.has(r) && c > 1) return { ok: false, error: `${ROLE_META[r].name}最多 1 名`, total: 0, wolves: 0, goods: 0 };
    total += c;
    if (ROLE_META[r].team === 'wolf') wolves += c;
    else goods += c;
  }
  if (total < 6 || total > 16) return { ok: false, error: `总人数需在 6~16 人之间（当前 ${total} 人）`, total, wolves, goods };
  if (wolves < 1) return { ok: false, error: '至少需要 1 名狼人阵营角色', total, wolves, goods };
  if (goods < 1) return { ok: false, error: '至少需要 1 名好人阵营角色', total, wolves, goods };
  return { ok: true, error: '', total, wolves, goods };
}

function safeQrSvg(url, size = 188) {
  try {
    return renderQrSvg(url, { size, margin: 4, dark: '#0F172A', light: '#FFFFFF' });
  } catch {
    return `<div class="empty-state" style="padding:16px;">${icon('qr', 'icon-xl')}<small>${esc(url)}</small></div>`;
  }
}

/* =========================================================================
 * LANDING VIEW
 * ========================================================================= */
export function renderLanding(container, ctx) {
  const presets = getPresets(ctx);
  const ui = ctx.localUi;
  const activeTab = ui.landingTab || (ui.prefillRoom ? 'join' : 'create');
  const selectedPreset = ui.selectedPreset || '9p_standard';
  const fastMode = Boolean(ui.createFastMode);
  const nickname = ui.nickname || '';
  const roomCodeInput = ui.roomCodeInput !== undefined ? ui.roomCodeInput : (ui.prefillRoom || '');
  const host = String(window.location.hostname || '').toLowerCase();
  const isLoopback = host === 'localhost' || host === '127.0.0.1' || host === '::1' || host === '[::1]';
  const lanUrl = !isLoopback && window.location.origin
    ? window.location.origin.replace(/\/$/, '')
    : ((ctx.serverInfo && ctx.serverInfo.primary_url) || window.location.origin);

  const isConnBusy = Boolean(ui.busy);
  const presetCardsHtml = presets
    .map((p) => {
      const sel = p.preset_id === selectedPreset;
      return `
        <button type="button" class="preset-card ${sel ? 'is-selected' : ''}" data-pick-preset="${esc(p.preset_id)}" aria-pressed="${sel}">
          <div class="row-between w-full">
            <strong style="font-size:var(--text-sm);color:var(--color-text);">${esc(p.name_zh)}</strong>
            <span class="badge ${sel ? 'badge-gold' : ''}">${esc(p.player_count)}人</span>
          </div>
          <span style="font-size:var(--text-xs);color:var(--color-text-muted);">${esc(p.subtitle_zh || getRoleSummaryText(p.roles))}</span>
        </button>`;
    })
    .join('');

  container.innerHTML = `
    <header class="topbar">
      <div class="topbar-brand">
        <span class="text-accent">${icon('moon', 'icon-md')}</span>
        <span class="topbar-title">月帷法官</span>
        <span class="badge badge-primary">离线局域网</span>
      </div>
      <div class="topbar-actions">
        <button type="button" class="btn btn-ghost btn-sm" id="btn-unlock-audio-top" title="测试/启用音频">
          ${icon(ctx.audioUnlocked ? 'volume' : 'volume_off', 'icon-sm')}
          <span>${ctx.audioUnlocked ? '已就绪' : '音频'}</span>
        </button>
      </div>
    </header>

    <main class="app-main stack-lg">
      <section class="hero-stage">
        <img class="hero-stage-bg" src="${HERO_BG_URL}" alt="" aria-hidden="true" loading="eager">
        <span class="hero-eyebrow">MOONVEIL TABLETOP</span>
        <h1 class="hero-title">月帷法官</h1>
        <p class="hero-subtitle">暗夜天鹅绒与黄铜塔罗的线下狼人杀智能法官</p>
        <div class="hero-fan" aria-hidden="true">
          <div class="hero-fan-card hero-fan-card--left">
            <img src="${cardArtUrl('witch')}" alt="">
          </div>
          <div class="hero-fan-card hero-fan-card--center">
            <img src="${cardArtUrl('werewolf')}" alt="">
          </div>
          <div class="hero-fan-card hero-fan-card--right">
            <img src="${cardArtUrl('seer')}" alt="">
          </div>
        </div>
      </section>

      <section class="card stack">
        <div class="segmented" role="tablist" aria-label="创建或加入房间">
          <button type="button" role="tab" aria-selected="${activeTab === 'create'}" class="${activeTab === 'create' ? 'is-active' : ''}" data-landing-tab="create">
            ${icon('sparkles', 'icon-sm')} 创建房间
          </button>
          <button type="button" role="tab" aria-selected="${activeTab === 'join'}" class="${activeTab === 'join' ? 'is-active' : ''}" data-landing-tab="join">
            ${icon('users', 'icon-sm')} 加入房间
          </button>
        </div>

        ${activeTab === 'create' ? `
          <form id="form-create" class="stack">
            <div class="stack-sm">
              <label for="input-create-name" class="text-secondary" style="font-size:var(--text-sm);font-weight:600;">你的昵称（房主）</label>
              <input id="input-create-name" type="text" maxlength="16" placeholder="例如：房主小明" value="${esc(nickname)}" autocomplete="nickname">
            </div>

            <div class="stack-sm">
              <div class="row-between">
                <span class="text-secondary" style="font-size:var(--text-sm);font-weight:600;">选择初始板子</span>
                <small>进入大厅后可自定义</small>
              </div>
              <div class="preset-grid">${presetCardsHtml}</div>
            </div>

            <label class="setting-row" style="cursor:pointer;">
              <div class="setting-label">
                <strong>极速演示 / 测试模式</strong>
                <span>缩短夜间与发言倒计时，适合配合机器人快速试玩</span>
              </div>
              <span class="switch">
                <input id="input-fast-mode" type="checkbox" ${fastMode ? 'checked' : ''}>
                <span class="switch-track"></span>
              </span>
            </label>

            <button type="submit" class="btn btn-gold btn-lg btn-block" ${isConnBusy ? 'disabled' : ''}>
              ${icon('sparkles', 'icon-sm')}
              <span>${isConnBusy ? '正在创建房间…' : '创建房间并进入大厅'}</span>
            </button>
          </form>
        ` : `
          <form id="form-join" class="stack">
            <div class="stack-sm">
              <label for="input-room-code" class="text-secondary" style="font-size:var(--text-sm);font-weight:600;">房间号（4位字母或数字）</label>
              <input id="input-room-code" type="text" maxlength="6" placeholder="例如：ABCD" value="${esc(roomCodeInput)}" class="mono" style="text-transform:uppercase;letter-spacing:0.18em;font-size:var(--text-xl);font-weight:700;text-align:center;">
            </div>

            <div class="stack-sm">
              <label for="input-join-name" class="text-secondary" style="font-size:var(--text-sm);font-weight:600;">你的昵称</label>
              <input id="input-join-name" type="text" maxlength="16" placeholder="输入桌上大家熟悉的称呼" value="${esc(nickname)}" autocomplete="nickname">
            </div>

            <label class="setting-row" style="cursor:pointer;">
              <div class="setting-label">
                <strong>认领已掉线座位（换手机重连）</strong>
                <span>仅当房主为你开启该座位的「允许认领」时勾选</span>
              </div>
              <span class="switch">
                <input id="input-reclaim-mode" type="checkbox" ${ui.reclaimMode ? 'checked' : ''}>
                <span class="switch-track"></span>
              </span>
            </label>

            ${ui.reclaimMode ? `
              <div class="stack-sm">
                <label for="input-reclaim-seat" class="text-secondary" style="font-size:var(--text-sm);font-weight:600;">要认领的座位号（1~16）</label>
                <input id="input-reclaim-seat" type="number" min="1" max="16" step="1" inputmode="numeric" placeholder="输入掉线座位号，如 3" value="${esc(ui.reclaimSeat || '')}" class="mono" style="text-align:center;font-size:var(--text-lg);font-weight:700;">
              </div>
            ` : ''}

            <div class="stack-sm">
              <button type="submit" class="btn btn-primary btn-lg btn-block" ${isConnBusy ? 'disabled' : ''}>
                ${icon('users', 'icon-sm')}
                <span>${isConnBusy ? '正在进入房间…' : '进入房间选座'}</span>
              </button>
              <button type="button" id="btn-open-display-join" class="btn btn-outline btn-block">
                ${icon('tv', 'icon-sm')}
                <span>打开桌中公放大屏</span>
              </button>
            </div>
          </form>
        `}
      </section>

      <section class="card card-muted stack-sm">
        <div class="row" style="gap:var(--space-2);color:var(--color-accent-text);">
          ${icon('alert', 'icon-sm')}
          <strong style="font-size:var(--text-sm);">局域网 / 热点开局提示</strong>
        </div>
        <p style="font-size:var(--text-xs);line-height:1.55;">
          无 Wi-Fi 时一人开启手机热点即可局域网开局。所有玩家连接同一热点或 Wi-Fi 后，访问或扫码：
          <span class="mono" style="color:var(--color-text);">${esc(lanUrl)}</span>
        </p>
      </section>

      <section class="card pwa-card stack-sm">
        <div class="row-between">
          <div class="row" style="gap:var(--space-2);color:var(--color-primary-text);">
            ${icon('sparkles', 'icon-sm')}
            <strong style="font-size:var(--text-sm);">手机纯玩指南 / 安装到桌面</strong>
          </div>
          <span class="badge badge-primary">免电脑</span>
        </div>
        <p style="font-size:var(--text-xs);line-height:1.55;">
          无需带电脑！房主或备用手机可开启「本机法官语音公放」，系统自动保持屏幕常亮并扣放桌面播报。
        </p>
        ${ctx.canInstallPwa ? `
          <button type="button" class="btn btn-primary btn-sm btn-block" data-install-pwa>
            ${icon('sparkles', 'icon-sm')}
            <span>添加到主屏幕（全屏更稳定）</span>
          </button>
        ` : ctx.isIosInstallHint ? `
          <div class="pwa-ios-hint">
            ${icon('share', 'icon-xs')}
            <span>iPhone 安装：点击底部浏览器「分享」→「添加到主屏幕」</span>
          </div>
        ` : ''}
      </section>
    </main>
  `;

  // Bind events
  container.querySelectorAll('[data-install-pwa]').forEach((btn) => {
    btn.addEventListener('click', () => {
      if (typeof ctx.installPwa === 'function') ctx.installPwa();
    });
  });
  const unlockBtn = container.querySelector('#btn-unlock-audio-top');
  if (unlockBtn) {
    unlockBtn.addEventListener('click', () => {
      ctx.unlockAudio();
      ctx.notify('音频已激活', 'success');
    });
  }

  container.querySelectorAll('[data-landing-tab]').forEach((btn) => {
    btn.addEventListener('click', () => {
      ctx.setLocalUi({ landingTab: btn.dataset.landingTab });
    });
  });

  container.querySelectorAll('[data-pick-preset]').forEach((btn) => {
    btn.addEventListener('click', () => {
      ctx.setLocalUi({ selectedPreset: btn.dataset.pickPreset });
    });
  });

  const createForm = container.querySelector('#form-create');
  if (createForm) {
    const nameInput = createForm.querySelector('#input-create-name');
    const fastInput = createForm.querySelector('#input-fast-mode');
    nameInput.addEventListener('input', () => ctx.setLocalUi({ nickname: nameInput.value }, false));
    fastInput.addEventListener('change', () => ctx.setLocalUi({ createFastMode: fastInput.checked }, false));

    createForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      ctx.unlockAudio();
      const name = (nameInput.value || '').trim() || '房主';
      const fast = Boolean(fastInput.checked);
      await ctx.createRoom({
        preset_id: selectedPreset,
        host_name: name,
        rules: fast ? { fast_mode: true } : undefined,
      });
    });
  }

  const joinForm = container.querySelector('#form-join');
  if (joinForm) {
    const codeInput = joinForm.querySelector('#input-room-code');
    const nameInput = joinForm.querySelector('#input-join-name');
    const reclaimInput = joinForm.querySelector('#input-reclaim-mode');
    const reclaimSeatInput = joinForm.querySelector('#input-reclaim-seat');
    const displayBtn = joinForm.querySelector('#btn-open-display-join');

    codeInput.addEventListener('input', () => {
      const norm = codeInput.value.toUpperCase().replace(/[^A-Z0-9]/g, '').slice(0, 6);
      if (codeInput.value !== norm) codeInput.value = norm;
      ctx.setLocalUi({ roomCodeInput: norm }, false);
    });
    nameInput.addEventListener('input', () => ctx.setLocalUi({ nickname: nameInput.value }, false));
    reclaimInput.addEventListener('change', () => ctx.setLocalUi({ reclaimMode: reclaimInput.checked }, true));
    if (reclaimSeatInput) {
      reclaimSeatInput.addEventListener('input', () => {
        ctx.setLocalUi({ reclaimSeat: reclaimSeatInput.value }, false);
      });
    }

    joinForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      ctx.unlockAudio();
      const code = (codeInput.value || '').trim().toUpperCase();
      if (!code) {
        ctx.notify('请输入 4 位房间号', 'error');
        codeInput.focus();
        return;
      }
      const reclaim = Boolean(reclaimInput.checked);
      let seat = null;
      if (reclaim) {
        const rawSeat = Number(reclaimSeatInput ? reclaimSeatInput.value : ctx.localUi.reclaimSeat);
        if (!Number.isInteger(rawSeat) || rawSeat < 1 || rawSeat > 16) {
          ctx.notify('请输入有效的认领座位号（1~16）', 'error');
          reclaimSeatInput?.focus();
          return;
        }
        seat = rawSeat;
      }
      const name = (nameInput.value || '').trim() || '玩家';
      await ctx.joinRoom(code, name, { reclaim, seat });
    });

    displayBtn.addEventListener('click', () => {
      const code = (codeInput.value || '').trim().toUpperCase();
      if (!code) {
        ctx.notify('请先输入房间号再打开桌中大屏', 'error');
        codeInput.focus();
        return;
      }
      ctx.openDisplayTab(code);
    });
  }
}

/* =========================================================================
 * LOBBY VIEW
 * ========================================================================= */
function renderRulesDrawer(state, ctx) {
  const rules = state.rules || {};
  const winMode = rules.win_mode || 'side';
  const witchSelf = rules.witch_self_save || 'first_night';
  const bombRule = rules.wolf_bomb_badge_rule || 'double_swallow';
  const ambient = rules.ambient_noise || 'rain';
  const speechSec = Number(rules.speech_seconds ?? 120);
  const nightSec = Number(rules.night_action_seconds ?? 20);

  return `
    <div class="drawer-backdrop" id="rules-drawer-backdrop">
      <div class="drawer" role="dialog" aria-modal="true" aria-label="房规配置">
        <div class="modal-header">
          <div class="row" style="gap:var(--space-2);">
            <span class="text-accent">${icon('settings', 'icon-md')}</span>
            <h3>房规配置</h3>
          </div>
          <button type="button" class="btn btn-ghost btn-icon" id="btn-close-rules" aria-label="关闭">
            ${icon('x', 'icon-md')}
          </button>
        </div>

        <div class="stack">
          <div class="stack-sm">
            <strong style="font-size:var(--text-sm);">胜利条件（屠边 / 屠城）</strong>
            <div class="segmented">
              <button type="button" class="${winMode === 'side' ? 'is-active' : ''}" data-rule-key="win_mode" data-rule-val="side">屠边</button>
              <button type="button" class="${winMode === 'city' ? 'is-active' : ''}" data-rule-key="win_mode" data-rule-val="city">屠城</button>
            </div>
          </div>

          <div class="stack-sm">
            <strong style="font-size:var(--text-sm);">女巫自救规则</strong>
            <div class="segmented">
              <button type="button" class="${witchSelf === 'first_night' ? 'is-active' : ''}" data-rule-key="witch_self_save" data-rule-val="first_night">仅首夜</button>
              <button type="button" class="${witchSelf === 'never' ? 'is-active' : ''}" data-rule-key="witch_self_save" data-rule-val="never">不可自救</button>
              <button type="button" class="${witchSelf === 'always' ? 'is-active' : ''}" data-rule-key="witch_self_save" data-rule-val="always">全程可救</button>
            </div>
          </div>

          <div class="stack-sm">
            <strong style="font-size:var(--text-sm);">自爆吞警徽规则</strong>
            <div class="segmented">
              <button type="button" class="${bombRule === 'double_swallow' ? 'is-active' : ''}" data-rule-key="wolf_bomb_badge_rule" data-rule-val="double_swallow">双爆吞警徽</button>
              <button type="button" class="${bombRule === 'single_swallow' ? 'is-active' : ''}" data-rule-key="wolf_bomb_badge_rule" data-rule-val="single_swallow">单爆吞警徽</button>
            </div>
          </div>

          <div class="stack-sm">
            <strong style="font-size:var(--text-sm);">夜间掩护环境音</strong>
            <div class="segmented">
              <button type="button" class="${ambient === 'rain' ? 'is-active' : ''}" data-rule-key="ambient_noise" data-rule-val="rain">雨声</button>
              <button type="button" class="${ambient === 'fireplace' ? 'is-active' : ''}" data-rule-key="ambient_noise" data-rule-val="fireplace">壁炉</button>
              <button type="button" class="${ambient === 'wind' ? 'is-active' : ''}" data-rule-key="ambient_noise" data-rule-val="wind">夜风</button>
              <button type="button" class="${ambient === 'off' ? 'is-active' : ''}" data-rule-key="ambient_noise" data-rule-val="off">关闭</button>
            </div>
          </div>

          <div class="divider"></div>

          <label class="setting-row">
            <div class="setting-label">
              <strong>同夜双药</strong>
              <span>允许女巫在同一夜同时使用解药与毒药</span>
            </div>
            <span class="switch">
              <input type="checkbox" data-rule-bool="witch_same_night_both" ${rules.witch_same_night_both ? 'checked' : ''}>
              <span class="switch-track"></span>
            </span>
          </label>

          <label class="setting-row">
            <div class="setting-label">
              <strong>无解药看刀口</strong>
              <span>女巫解药用尽后仍可得知当晚狼刀目标</span>
            </div>
            <span class="switch">
              <input type="checkbox" data-rule-bool="witch_see_kill_without_antidote" ${rules.witch_see_kill_without_antidote ? 'checked' : ''}>
              <span class="switch-track"></span>
            </span>
          </label>

          <label class="setting-row">
            <div class="setting-label">
              <strong>同守同救奶穿死亡</strong>
              <span>守卫与女巫救同一目标时奶穿死亡（且猎人不可开枪）</span>
            </div>
            <span class="switch">
              <input type="checkbox" data-rule-bool="guard_witch_conflict_kills" ${rules.guard_witch_conflict_kills !== false ? 'checked' : ''}>
              <span class="switch-track"></span>
            </span>
          </label>

          <label class="setting-row">
            <div class="setting-label">
              <strong>开启警长竞选（上警）</strong>
              <span>第一天先上警选举，警长拥有 1.5 票放逐权重</span>
            </div>
            <span class="switch">
              <input type="checkbox" data-rule-bool="sheriff_enabled" ${rules.sheriff_enabled ? 'checked' : ''}>
              <span class="switch-track"></span>
            </span>
          </label>

          <label class="setting-row">
            <div class="setting-label">
              <strong>首夜遗言</strong>
              <span>第一夜出局的玩家白天公告后可发表遗言</span>
            </div>
            <span class="switch">
              <input type="checkbox" data-rule-bool="first_night_last_words" ${rules.first_night_last_words !== false ? 'checked' : ''}>
              <span class="switch-track"></span>
            </span>
          </label>

          <label class="setting-row">
            <div class="setting-label">
              <strong>亡灵空转防泄露</strong>
              <span>神职死亡后仍播报并随机等待 8~14 秒，防止听时差推断死活</span>
            </div>
            <span class="switch">
              <input type="checkbox" data-rule-bool="ghost_phase_mask" ${rules.ghost_phase_mask !== false ? 'checked' : ''}>
              <span class="switch-track"></span>
            </span>
          </label>

          <label class="setting-row">
            <div class="setting-label">
              <strong>测试极速模式</strong>
              <span>缩短夜间、公告与发言计时，方便单人加机器人快速验证</span>
            </div>
            <span class="switch">
              <input type="checkbox" data-rule-bool="fast_mode" ${rules.fast_mode ? 'checked' : ''}>
              <span class="switch-track"></span>
            </span>
          </label>

          <div class="divider"></div>

          <div class="stack-sm">
            <div class="row-between">
              <strong style="font-size:var(--text-sm);">发言时长（秒）</strong>
              <span class="mono text-accent">${speechSec === 0 ? '不限时' : `${speechSec}s`}</span>
            </div>
            <div class="row" style="gap:var(--space-2);">
              <button type="button" class="btn btn-sm ${speechSec === 0 ? 'btn-gold' : 'btn-outline'}" data-rule-num-key="speech_seconds" data-rule-num-val="0">不限时</button>
              <button type="button" class="btn btn-sm ${speechSec === 60 ? 'btn-gold' : 'btn-outline'}" data-rule-num-key="speech_seconds" data-rule-num-val="60">60s</button>
              <button type="button" class="btn btn-sm ${speechSec === 120 ? 'btn-gold' : 'btn-outline'}" data-rule-num-key="speech_seconds" data-rule-num-val="120">120s</button>
              <button type="button" class="btn btn-sm ${speechSec === 180 ? 'btn-gold' : 'btn-outline'}" data-rule-num-key="speech_seconds" data-rule-num-val="180">180s</button>
            </div>
          </div>

          <div class="stack-sm">
            <div class="row-between">
              <strong style="font-size:var(--text-sm);">夜间行动时长（秒）</strong>
              <span class="mono text-accent">${nightSec}s</span>
            </div>
            <div class="row" style="gap:var(--space-2);">
              <button type="button" class="btn btn-sm ${nightSec === 15 ? 'btn-gold' : 'btn-outline'}" data-rule-num-key="night_action_seconds" data-rule-num-val="15">15s</button>
              <button type="button" class="btn btn-sm ${nightSec === 20 ? 'btn-gold' : 'btn-outline'}" data-rule-num-key="night_action_seconds" data-rule-num-val="20">20s</button>
              <button type="button" class="btn btn-sm ${nightSec === 30 ? 'btn-gold' : 'btn-outline'}" data-rule-num-key="night_action_seconds" data-rule-num-val="30">30s</button>
              <button type="button" class="btn btn-sm ${nightSec === 45 ? 'btn-gold' : 'btn-outline'}" data-rule-num-key="night_action_seconds" data-rule-num-val="45">45s</button>
            </div>
          </div>
        </div>

        <button type="button" class="btn btn-primary btn-block" id="btn-done-rules">完成</button>
      </div>
    </div>
  `;
}

function renderCustomBoardModal(state, ctx) {
  const counts = ctx.localUi.customDraft || { ...(state.role_counts || {}) };
  const check = validateCustomRoles(counts);

  const rowsHtml = ROLE_ORDER.map((r) => {
    const meta = ROLE_META[r];
    const c = Number(counts[r] || 0);
    const max = UNIQUE_ROLES.has(r) ? 1 : 12;
    return `
      <div class="setting-row">
        <div class="row" style="gap:var(--space-2);min-width:0;">
          <span style="color:${meta.accent};">${icon(meta.icon, 'icon-md')}</span>
          <div class="setting-label">
            <strong>${esc(meta.name)}</strong>
            <span>${esc(meta.teamLabel)}${UNIQUE_ROLES.has(r) ? ' · 最多1名' : ''}</span>
          </div>
        </div>
        <div class="row" style="gap:6px;flex-shrink:0;">
          <button type="button" class="btn btn-outline btn-icon" data-custom-step="${r}" data-delta="-1" ${c <= 0 ? 'disabled' : ''} aria-label="减少${esc(meta.name)}">−</button>
          <span class="mono" style="width:26px;text-align:center;font-weight:700;">${c}</span>
          <button type="button" class="btn btn-outline btn-icon" data-custom-step="${r}" data-delta="1" ${c >= max ? 'disabled' : ''} aria-label="增加${esc(meta.name)}">+</button>
        </div>
      </div>`;
  }).join('');

  return `
    <div class="overlay" id="custom-board-overlay">
      <div class="modal" role="dialog" aria-modal="true" aria-label="自定义板子">
        <div class="modal-header">
          <div class="row" style="gap:var(--space-2);">
            <span class="text-accent">${icon('sparkles', 'icon-md')}</span>
            <h3>自定义板子配置</h3>
          </div>
          <button type="button" class="btn btn-ghost btn-icon" id="btn-close-custom" aria-label="关闭">
            ${icon('x', 'icon-md')}
          </button>
        </div>

        <div class="row-wrap">
          <span class="badge ${check.ok ? 'badge-primary' : 'badge-danger'}">总计 ${check.total} 人（6~16）</span>
          <span class="badge badge-danger">狼人 ${check.wolves}</span>
          <span class="badge badge-gold">好人 ${check.goods}</span>
        </div>

        ${check.error ? `<div class="card-muted text-danger" style="font-size:var(--text-xs);">${esc(check.error)}</div>` : ''}

        <div style="max-height:48dvh;overflow-y:auto;padding-right:4px;">${rowsHtml}</div>

        <div class="modal-footer">
          <button type="button" class="btn btn-outline" id="btn-cancel-custom">取消</button>
          <button type="button" class="btn btn-gold" id="btn-apply-custom" ${check.ok ? '' : 'disabled'}>应用板子</button>
        </div>
      </div>
    </div>
  `;
}

export function renderLobby(container, ctx) {
  const state = ctx.state;
  const self = state.self || {};
  const isHost = Boolean(self.is_host);
  const code = state.room_code;
  const playerCount = Number(state.player_count || 0);
  const players = Array.isArray(state.players) ? state.players : [];
  const seatedPlayers = players.filter((p) => p.seat != null);
  const bySeat = new Map(seatedPlayers.map((p) => [p.seat, p]));
  const occupiedCount = seatedPlayers.length;
  const botCount = seatedPlayers.filter((p) => p.is_bot).length;
  const emptyCount = Math.max(0, playerCount - occupiedCount);
  const allSeated = occupiedCount === playerCount && playerCount >= 6;
  const presets = getPresets(ctx);
  const joinUrl = ctx.getJoinUrl(code);
  const rules = state.rules || {};

  const connClass = ctx.connectionStatus === 'connected'
    ? ''
    : (ctx.connectionStatus === 'connecting' ? 'is-connecting' : 'is-offline');

  // Seat grid 1..N
  let seatTilesHtml = '';
  for (let s = 1; s <= playerCount; s++) {
    const p = bySeat.get(s);
    const isSelf = p && self.seat === s;
    const classes = ['seat-tile'];
    if (isSelf) classes.push('is-self');
    if (p && p.is_bot) classes.push('is-bot');
    if (p && !p.connected && !p.is_bot) classes.push('is-disconnected');

    let leftBadge = '';
    let rightBadge = '';
    if (p) {
      if (p.is_host) leftBadge += `<span class="text-accent" title="房主">${icon('crown', 'icon-xs')}</span>`;
      if (p.is_bot) rightBadge += `<span class="text-muted" title="机器人">${icon('bot', 'icon-xs')}</span>`;
      else if (!p.connected) rightBadge += `<span class="text-danger" title="离线">${icon('alert', 'icon-xs')}</span>`;
    }

    const label = p ? esc(p.name) : '空位';
    seatTilesHtml += `
      <button type="button" class="${classes.join(' ')}" data-seat-btn="${s}" aria-label="${s}号座位 ${p ? p.name : '空位'}">
        <div class="seat-tile-badges-left">${leftBadge}</div>
        <div class="seat-tile-badges">${rightBadge}</div>
        <span class="seat-tile-num">${s}</span>
        <span class="seat-tile-label">${label}</span>
      </button>`;
  }

  // Host preset cards
  const presetCardsHtml = isHost ? presets.map((p) => {
    const sel = state.preset_id === p.preset_id;
    return `
      <button type="button" class="preset-card ${sel ? 'is-selected' : ''}" data-host-preset="${esc(p.preset_id)}">
        <div class="row-between w-full">
          <strong style="font-size:var(--text-xs);color:var(--color-text);">${esc(p.name_zh)}</strong>
          <span class="badge ${sel ? 'badge-gold' : ''}">${esc(p.player_count)}人</span>
        </div>
        <span style="font-size:0.7rem;color:var(--color-text-muted);">${esc(p.subtitle_zh || '')}</span>
      </button>`;
  }).join('') : '';

  container.innerHTML = `
    <header class="topbar">
      <div class="topbar-brand">
        <span class="conn-dot ${connClass}" title="连接状态：${esc(ctx.connectionStatus)}"></span>
        <span class="topbar-room-code">${esc(code)}</span>
        <span class="badge">${occupiedCount}/${playerCount}</span>
      </div>
      <div class="topbar-actions">
        <button type="button" class="btn btn-ghost btn-icon" id="btn-copy-url" title="复制邀请链接" aria-label="复制邀请链接">
          ${icon('copy', 'icon-sm')}
        </button>
        <button type="button" class="btn btn-ghost btn-icon" id="btn-open-display" title="打开桌中大屏" aria-label="打开桌中大屏">
          ${icon('tv', 'icon-sm')}
        </button>
        <button type="button" class="btn btn-ghost btn-icon" id="btn-leave-room" title="退出房间" aria-label="退出房间">
          ${icon('x', 'icon-sm')}
        </button>
      </div>
    </header>

    <main class="app-main stack">
      <!-- Room QR & Join Card -->
      <section class="card stack-sm" style="align-items:center;text-align:center;">
        <div class="row-between w-full">
          <span class="card-title">${icon('qr', 'icon-sm')} 扫码入座</span>
          <span class="badge ${state.preset_id === 'custom' ? 'badge-purple' : 'badge-gold'}">${esc(state.preset_id === 'custom' ? '自定义板子' : (presets.find((x) => x.preset_id === state.preset_id)?.name_zh || state.preset_id))}</span>
        </div>
        <div class="qr-frame">${safeQrSvg(joinUrl, 176)}</div>
        <div class="room-code-display">${esc(code)}</div>
        <div class="qr-url">${esc(joinUrl)}</div>
        <div class="btn-group w-full">
          <button type="button" class="btn btn-outline btn-sm" id="btn-copy-url-main">
            ${icon('copy', 'icon-sm')} <span>复制链接</span>
          </button>
          <button type="button" class="btn btn-outline btn-sm" id="btn-open-display-main">
            ${icon('tv', 'icon-sm')} <span>打开桌中公放大屏</span>
          </button>
        </div>
      </section>

      <!-- Current Board Composition -->
      <section class="card card-compact stack-sm">
        <div class="row-between">
          <span class="card-title" style="font-size:var(--text-sm);">${icon('users', 'icon-sm')} 当前板子</span>
          <div class="row-wrap" style="gap:4px;">
            <span class="badge badge-info">${rules.win_mode === 'city' ? '屠城' : '屠边'}</span>
            <span class="badge ${rules.sheriff_enabled ? 'badge-gold' : ''}">${rules.sheriff_enabled ? '有警长' : '无警长'}</span>
            ${rules.fast_mode ? '<span class="badge badge-purple">极速测试</span>' : ''}
          </div>
        </div>
        <p style="font-size:var(--text-xs);">${esc(getRoleSummaryText(state.role_counts))}</p>
      </section>

      <!-- Physical Seat Picker -->
      <section class="card stack-sm">
        <div class="row-between">
          <span class="card-title">${icon('users', 'icon-sm')} 选择物理座位（1~${playerCount}）</span>
          <small>${self.seat ? `你已坐 ${self.seat} 号（点自己可起身）` : '点击空位入座'}</small>
        </div>
        <div class="seat-grid">${seatTilesHtml}</div>
      </section>

      <!-- Voice Studio (Phone-Only Host Voice + Persona Selector) -->
      <section class="card card-compact voice-studio">
        <label class="setting-row" style="padding:0;border:0;cursor:pointer;">
          <div class="setting-label">
            <strong>在本机开启法官语音公放</strong>
            <span>默认关闭以免多台手机回声；无电脑时由房主或备用机开启</span>
          </div>
          <span class="switch">
            <input type="checkbox" id="toggle-voice-host" ${ctx.voiceHostEnabled ? 'checked' : ''}>
            <span class="switch-track"></span>
          </span>
        </label>

        ${Array.isArray(ctx.ttsPersonas) && ctx.ttsPersonas.length > 0 ? `
          <div class="divider" style="margin:2px 0;"></div>
          <div class="row-between">
            <strong style="font-size:var(--text-xs);color:var(--color-accent-light);">法官音色工作室</strong>
            <span class="badge badge-gold">${icon('sparkles', 'icon-xs')} 神经语音</span>
          </div>
          <div class="voice-persona-grid">
            ${ctx.ttsPersonas.map((p) => {
              const active = ctx.selectedVoice === p.id;
              return `
                <button type="button" class="voice-persona-btn ${active ? 'is-active' : ''}" data-voice-persona="${esc(p.id)}" aria-pressed="${active}">
                  <span class="voice-persona-name">${esc(p.label || p.id)}</span>
                  <span class="voice-persona-style">${esc(p.style || '')}</span>
                </button>`;
            }).join('')}
          </div>
        ` : ''}

        ${isHost ? `
          <div class="stack-sm" style="padding-top:4px;">
            <small class="text-muted">夜间掩护环境音</small>
            <div class="segmented">
              ${[['rain', '雨声'], ['fireplace', '壁炉'], ['wind', '夜风'], ['off', '关闭']].map(([k, lbl]) => {
                const act = (rules.ambient_noise || 'rain') === k;
                return `<button type="button" class="${act ? 'is-active' : ''}" data-lobby-ambient="${k}" aria-pressed="${act}">${lbl}</button>`;
              }).join('')}
            </div>
          </div>
        ` : ''}

        <div class="row-between row-wrap" style="gap:var(--space-2);padding-top:4px;">
          <button type="button" class="btn btn-gold btn-sm" id="btn-test-voice">
            ${icon('volume', 'icon-sm')} <span>试听法官语音</span>
          </button>
          ${ctx.wakeLockActive ? `
            <span class="wakelock-pill">${icon('sun', 'icon-xs')} 屏幕常亮已激活</span>
          ` : `
            <small class="text-muted">开启公放后自动防熄屏</small>
          `}
        </div>
      </section>

      ${(ctx.canInstallPwa || ctx.isIosInstallHint) ? `
        <section class="card pwa-card card-compact stack-sm">
          <div class="row-between">
            <strong style="font-size:var(--text-xs);color:var(--color-text);">手机纯玩 · 安装到桌面</strong>
            <span class="badge badge-primary">PWA</span>
          </div>
          ${ctx.canInstallPwa ? `
            <button type="button" class="btn btn-primary btn-sm btn-block" data-install-pwa>
              ${icon('sparkles', 'icon-sm')} <span>添加到主屏幕</span>
            </button>
          ` : `
            <div class="pwa-ios-hint">
              <span>iPhone Safari：点底部分享按钮 →「添加到主屏幕」</span>
            </div>
          `}
        </section>
      ` : ''}

      <!-- Host Controls -->
      ${isHost ? `
        <section class="card card-accent-gold stack">
          <div class="row-between">
            <span class="card-title">${icon('crown', 'icon-sm')} 房主配置</span>
            <button type="button" class="btn btn-outline btn-sm" id="btn-open-rules">
              ${icon('settings', 'icon-sm')} <span>房规配置</span>
            </button>
          </div>

          <div class="stack-sm">
            <div class="row-between">
              <strong style="font-size:var(--text-xs);color:var(--color-text-secondary);">切换板子预设</strong>
              <button type="button" class="btn btn-ghost btn-sm" id="btn-open-custom" style="min-height:36px;padding:0 10px;">
                ${icon('sparkles', 'icon-xs')} <span>自定义板子</span>
              </button>
            </div>
            <div class="preset-grid">${presetCardsHtml}</div>
          </div>

          <div class="btn-group">
            <button type="button" class="btn btn-outline btn-sm" id="btn-add-bots" ${emptyCount === 0 ? 'disabled' : ''}>
              ${icon('bot', 'icon-sm')} <span>一键补齐机器人${emptyCount > 0 ? ` (${emptyCount})` : ''}</span>
            </button>
            <button type="button" class="btn btn-outline btn-sm" id="btn-clear-bots" ${botCount === 0 ? 'disabled' : ''}>
              ${icon('x', 'icon-sm')} <span>清空机器人${botCount > 0 ? ` (${botCount})` : ''}</span>
            </button>
          </div>

          <button type="button" class="btn btn-gold btn-lg btn-block" id="btn-start-game" ${allSeated ? '' : 'disabled'}>
            ${icon('play', 'icon-sm')}
            <span>${allSeated ? '发牌开局' : `还差 ${emptyCount} 人入座`}</span>
          </button>
        </section>
      ` : `
        <section class="card card-muted text-center" style="padding:var(--space-4);">
          <p style="font-size:var(--text-sm);">等待房主确认板子并点击「发牌开局」…</p>
        </section>
      `}
    </main>

    ${isHost && ctx.localUi.rulesOpen ? renderRulesDrawer(state, ctx) : ''}
    ${isHost && ctx.localUi.customOpen ? renderCustomBoardModal(state, ctx) : ''}
  `;

  // Bind common actions
  const copyHandler = () => ctx.copyText(joinUrl, '已复制局域网入座链接');
  container.querySelector('#btn-copy-url')?.addEventListener('click', copyHandler);
  container.querySelector('#btn-copy-url-main')?.addEventListener('click', copyHandler);

  const displayHandler = () => ctx.openDisplayTab(code);
  container.querySelector('#btn-open-display')?.addEventListener('click', displayHandler);
  container.querySelector('#btn-open-display-main')?.addEventListener('click', displayHandler);

  container.querySelector('#btn-leave-room')?.addEventListener('click', () => {
    if (confirm('确定退出当前房间吗？')) {
      ctx.leaveRoom();
    }
  });

  container.querySelector('#toggle-voice-host')?.addEventListener('change', (e) => {
    ctx.setVoiceHostEnabled(e.target.checked);
  });

  container.querySelector('#btn-test-voice')?.addEventListener('click', () => {
    if (typeof ctx.testVoice === 'function') {
      ctx.testVoice();
      ctx.notify('正在试听法官语音…', 'gold');
    }
  });

  container.querySelectorAll('[data-voice-persona]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const vid = btn.dataset.voicePersona;
      if (typeof ctx.setSelectedVoice === 'function') {
        ctx.setSelectedVoice(vid);
      }
      if (typeof ctx.testVoice === 'function') {
        ctx.testVoice();
      }
    });
  });

  container.querySelectorAll('[data-lobby-ambient]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const amb = btn.dataset.lobbyAmbient;
      ctx.send('update_config', { rules: { ambient_noise: amb } });
      if (ctx.voiceHostEnabled) {
        ctx.audio.setAmbient(amb);
      }
    });
  });

  container.querySelectorAll('[data-install-pwa]').forEach((btn) => {
    btn.addEventListener('click', () => {
      if (typeof ctx.installPwa === 'function') ctx.installPwa();
    });
  });

  // Seat selection
  container.querySelectorAll('[data-seat-btn]').forEach((btn) => {
    btn.addEventListener('click', () => {
      ctx.unlockAudio();
      const seat = Number(btn.dataset.seatBtn);
      const occupant = bySeat.get(seat);
      if (occupant && self.seat === seat) {
        ctx.send('select_seat', { seat: null });
      } else if (!occupant) {
        ctx.send('select_seat', { seat });
      } else if (isHost && occupant.is_bot) {
        if (confirm(`移除 ${seat} 号位的测试机器人「${occupant.name}」？`)) {
          ctx.send('host_control', { command: 'kick_seat', seat });
        }
      } else {
        ctx.notify(`${seat} 号位已被「${occupant.name}」占用`, 'error');
      }
    });
  });

  if (!isHost) return;

  // Host preset selection
  container.querySelectorAll('[data-host-preset]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const pid = btn.dataset.hostPreset;
      ctx.send('update_config', { preset_id: pid });
    });
  });

  container.querySelector('#btn-add-bots')?.addEventListener('click', () => {
    ctx.send('add_bots', {});
  });
  container.querySelector('#btn-clear-bots')?.addEventListener('click', () => {
    ctx.send('clear_bots', {});
  });
  container.querySelector('#btn-start-game')?.addEventListener('click', () => {
    ctx.unlockAudio();
    ctx.send('start_game', {});
  });

  // Rules drawer open/close/edit
  container.querySelector('#btn-open-rules')?.addEventListener('click', () => {
    ctx.setLocalUi({ rulesOpen: true });
  });
  const closeRules = () => ctx.setLocalUi({ rulesOpen: false });
  container.querySelector('#btn-close-rules')?.addEventListener('click', closeRules);
  container.querySelector('#btn-done-rules')?.addEventListener('click', closeRules);
  container.querySelector('#rules-drawer-backdrop')?.addEventListener('click', (e) => {
    if (e.target.id === 'rules-drawer-backdrop') closeRules();
  });

  container.querySelectorAll('[data-rule-key]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const key = btn.dataset.ruleKey;
      const val = btn.dataset.ruleVal;
      ctx.send('update_config', { rules: { [key]: val } });
      if (key === 'ambient_noise' && ctx.voiceHostEnabled) {
        ctx.audio.setAmbient(val);
      }
    });
  });

  container.querySelectorAll('[data-rule-bool]').forEach((input) => {
    input.addEventListener('change', () => {
      ctx.send('update_config', { rules: { [input.dataset.ruleBool]: input.checked } });
    });
  });

  container.querySelectorAll('[data-rule-num-key]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const key = btn.dataset.ruleNumKey;
      const val = Number(btn.dataset.ruleNumVal);
      ctx.send('update_config', { rules: { [key]: val } });
    });
  });

  // Custom board modal
  container.querySelector('#btn-open-custom')?.addEventListener('click', () => {
    ctx.setLocalUi({ customOpen: true, customDraft: { ...(state.role_counts || {}) } });
  });
  const closeCustom = () => ctx.setLocalUi({ customOpen: false, customDraft: null });
  container.querySelector('#btn-close-custom')?.addEventListener('click', closeCustom);
  container.querySelector('#btn-cancel-custom')?.addEventListener('click', closeCustom);
  container.querySelector('#custom-board-overlay')?.addEventListener('click', (e) => {
    if (e.target.id === 'custom-board-overlay') closeCustom();
  });

  container.querySelectorAll('[data-custom-step]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const role = btn.dataset.customStep;
      const delta = Number(btn.dataset.delta);
      const draft = { ...(ctx.localUi.customDraft || state.role_counts || {}) };
      const max = UNIQUE_ROLES.has(role) ? 1 : 12;
      draft[role] = Math.max(0, Math.min(max, Number(draft[role] || 0) + delta));
      ctx.setLocalUi({ customDraft: draft });
    });
  });

  container.querySelector('#btn-apply-custom')?.addEventListener('click', () => {
    const draft = ctx.localUi.customDraft || {};
    const check = validateCustomRoles(draft);
    if (!check.ok) {
      ctx.notify(check.error, 'error');
      return;
    }
    const clean = {};
    for (const r of ROLE_ORDER) {
      if (Number(draft[r] || 0) > 0) clean[r] = Number(draft[r]);
    }
    ctx.send('update_config', { preset_id: 'custom', custom_roles: clean });
    closeCustom();
    ctx.notify('已应用自定义板子', 'success');
  });
}
