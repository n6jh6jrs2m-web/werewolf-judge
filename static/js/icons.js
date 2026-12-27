/**
 * Bespoke offline inline SVG icons (24x24, stroke="currentColor", aria-hidden="true")
 * and Chinese Werewolf role metadata. ZERO emojis.
 */

const ICON_PATHS = {
  // === 9 Roles ===
  werewolf:
    '<path d="M5 10 3.5 3.5 9 6.5h6l5.5-3L19 10c1 3.5.2 8-7 11-7.2-3-8-7.5-7-11Z"/>' +
    '<path d="M9 12.5 10.5 11M15 12.5 13.5 11"/>' +
    '<path d="M9.5 16.5l1.2 1.2L12 16l1.3 1.7 1.2-1.2"/>',

  wolf_king:
    '<path d="M7.5 6.5 9 3l3 2.5L15 3l1.5 3.5"/>' +
    '<path d="M5.5 11 4 6l4.5 2.5h7L20 6l-1.5 5c.8 3.2-.2 7.2-6.5 10-6.3-2.8-7.3-6.8-6.5-10Z"/>' +
    '<path d="M9.2 13.2h1.2M13.6 13.2h1.2M10.2 16.8 12 15.5l1.8 1.3"/>',

  white_wolf_king:
    '<path d="M7 6 8.5 2.5 12 5l3.5-2.5L17 6"/>' +
    '<path d="M5 11.2 4 6.8l4.5 2.2h7L20 6.8l-1 4.4c.7 3.2-.5 7.4-7 10.3-6.5-2.9-7.7-7.1-7-10.3Z"/>' +
    '<path d="M12 10v4.5M9.8 12.2h4.4" stroke-width="1.5"/>' +
    '<circle cx="12" cy="18.2" r="0.8" fill="currentColor" stroke="none"/>',

  seer:
    '<path d="M2.5 12s3.8-6.5 9.5-6.5 9.5 6.5 9.5 6.5-3.8 6.5-9.5 6.5S2.5 12 2.5 12Z"/>' +
    '<circle cx="12" cy="12" r="3"/>' +
    '<path d="M12 2.5v1.6M12 19.9v1.6M4.8 4.8l1.1 1.1M18.1 18.1l1.1 1.1"/>',

  witch:
    '<path d="M9 3h6M10 3v5.2L5.3 17a2.8 2.8 0 0 0 2.5 4h8.4a2.8 2.8 0 0 0 2.5-4L14 8.2V3"/>' +
    '<path d="M7.6 14.5c2.2-1.4 4.2 1.2 8.8-.2"/>' +
    '<circle cx="10.5" cy="17.5" r="0.9" fill="currentColor" stroke="none"/>',

  hunter:
    '<circle cx="12" cy="12" r="7.5"/>' +
    '<circle cx="12" cy="12" r="2.2"/>' +
    '<path d="M12 2v4M12 18v4M2 12h4M18 12h4"/>',

  guard:
    '<path d="M12 2.8 19.5 6v6.2c0 4.6-3.2 7.8-7.5 9.3-4.3-1.5-7.5-4.7-7.5-9.3V6L12 2.8Z"/>' +
    '<path d="M12 7v9.5M8.5 10.5h7"/>',

  idiot:
    '<path d="M4 17.5h16l1.5-7-4.5 2.5L12 6l-5 7-4.5-2.5L4 17.5Z"/>' +
    '<circle cx="12" cy="4.2" r="1.4"/>' +
    '<circle cx="2.5" cy="9.2" r="1.2"/>' +
    '<circle cx="21.5" cy="9.2" r="1.2"/>' +
    '<path d="M5 20.5h14"/>',

  villager:
    '<circle cx="12" cy="8.2" r="3.6"/>' +
    '<path d="M5 20a7 7 0 0 1 14 0"/>' +
    '<path d="M8.5 17.5h7"/>',

  // === UI Controls ===
  sheriff:
    '<path d="M12 2.8 14.7 8l5.8.8-4.2 4.1 1 5.8L12 16l-5.3 2.7 1-5.8-4.2-4.1L9.3 8 12 2.8Z"/>' +
    '<circle cx="12" cy="11.2" r="1.8"/>',

  moon:
    '<path d="M20.2 14.8A8.5 8.5 0 0 1 9.2 3.8a8.8 8.8 0 1 0 11 11Z"/>',

  sun:
    '<circle cx="12" cy="12" r="4"/>' +
    '<path d="M12 2.5v2.2M12 19.3v2.2M4.8 4.8l1.6 1.6M17.6 17.6l1.6 1.6M2.5 12h2.2M19.3 12h2.2M4.8 19.2l1.6-1.6M17.6 6.4l1.6-1.6"/>',

  volume:
    '<path d="M11 5 6.5 9H3.5v6h3L11 19V5Z"/>' +
    '<path d="M15.4 8.6a4.8 4.8 0 0 1 0 6.8"/>' +
    '<path d="M18.2 5.8a8.8 8.8 0 0 1 0 12.4"/>',

  volume_off:
    '<path d="M11 5 6.5 9H3.5v6h3L11 19V5Z"/>' +
    '<path d="m16 9 5 6M21 9l-5 6"/>',

  qr:
    '<rect x="3.5" y="3.5" width="6.5" height="6.5" rx="1"/>' +
    '<rect x="14" y="3.5" width="6.5" height="6.5" rx="1"/>' +
    '<rect x="3.5" y="14" width="6.5" height="6.5" rx="1"/>' +
    '<path d="M14 14h2.5v2.5H14zM18.5 14H20v2h-1.5zM14 18.5h2V20h-2zM18 18h2.5v2.5H18z"/>',

  skull:
    '<path d="M12 3a7.5 7.5 0 0 0-7.5 7.5c0 2.7 1.4 5 3.5 6.3V20a1 1 0 0 0 1 1h6a1 1 0 0 0 1-1v-3.2a7.5 7.5 0 0 0-4-13.8Z"/>' +
    '<circle cx="9.2" cy="11.2" r="1.4"/>' +
    '<circle cx="14.8" cy="11.2" r="1.4"/>' +
    '<path d="M10.5 18.2v2.4M13.5 18.2v2.4"/>',

  mic:
    '<rect x="9" y="3" width="6" height="11" rx="3"/>' +
    '<path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21M8.5 21h7"/>',

  bomb:
    '<circle cx="10.5" cy="14" r="6.5"/>' +
    '<path d="M15 9.2 17.2 7"/>' +
    '<path d="M17.5 4.2v1.2M20.5 7h-1.2M19.8 4.2l-.9.9"/>' +
    '<path d="M7.5 12.2a3.4 3.4 0 0 1 2.4-2"/>',

  eye:
    '<path d="M2.5 12s3.8-6.5 9.5-6.5 9.5 6.5 9.5 6.5-3.8 6.5-9.5 6.5S2.5 12 2.5 12Z"/>' +
    '<circle cx="12" cy="12" r="2.8"/>',

  eye_off:
    '<path d="M3 3l18 18"/>' +
    '<path d="M10.6 5.6A9.8 9.8 0 0 1 12 5.5c5.7 0 9.5 6.5 9.5 6.5a16.8 16.8 0 0 1-3.1 3.9"/>' +
    '<path d="M6.4 6.8C4 8.5 2.5 12 2.5 12s3.8 6.5 9.5 6.5a9.4 9.4 0 0 0 4.6-1.2"/>' +
    '<path d="M9.9 9.9a3 3 0 0 0 4.2 4.2"/>',

  check:
    '<path d="M4.5 12.5 9.5 17.5 19.5 6.5"/>',

  x:
    '<path d="M6 6l12 12M18 6 6 18"/>',

  pause:
    '<rect x="6.5" y="4.5" width="4" height="15" rx="1"/>' +
    '<rect x="13.5" y="4.5" width="4" height="15" rx="1"/>',

  play:
    '<path d="M7 4.5 19 12 7 19.5V4.5Z"/>',

  skip:
    '<path d="M5 5.5 14 12 5 18.5V5.5Z"/>' +
    '<path d="M18 5.5v13"/>',

  bot:
    '<rect x="4.5" y="8" width="15" height="11" rx="3"/>' +
    '<path d="M12 4.5V8M9 4.5h6"/>' +
    '<circle cx="9.5" cy="13.5" r="1.2" fill="currentColor" stroke="none"/>' +
    '<circle cx="14.5" cy="13.5" r="1.2" fill="currentColor" stroke="none"/>' +
    '<path d="M2.5 12.5v2M21.5 12.5v2"/>',

  shield:
    '<path d="M12 2.8 19.5 6v6.2c0 4.6-3.2 7.8-7.5 9.3-4.3-1.5-7.5-4.7-7.5-9.3V6L12 2.8Z"/>',

  potion_heal:
    '<path d="M9.5 3h5M10 3v5.5L5.8 16.5a2.6 2.6 0 0 0 2.3 3.8h7.8a2.6 2.6 0 0 0 2.3-3.8L14 8.5V3"/>' +
    '<path d="M12 12.5v4.5M9.8 14.8h4.4"/>',

  potion_poison:
    '<path d="M9.5 3h5M10 3v5.5L5.8 16.5a2.6 2.6 0 0 0 2.3 3.8h7.8a2.6 2.6 0 0 0 2.3-3.8L14 8.5V3"/>' +
    '<path d="m10 13 4 4M14 13l-4 4"/>',

  crosshair:
    '<circle cx="12" cy="12" r="7"/>' +
    '<path d="M12 2.5v3.5M12 18v3.5M2.5 12H6M18 12h3.5"/>' +
    '<circle cx="12" cy="12" r="1.2" fill="currentColor" stroke="none"/>',

  crown:
    '<path d="M3.5 17.5h17l1-9.5-5 3.5L12 5 7.5 11.5l-5-3.5 1 9.5Z"/>' +
    '<path d="M4.5 20.5h15"/>',

  clock:
    '<circle cx="12" cy="12" r="8.5"/>' +
    '<path d="M12 7v5.2l3.4 2"/>',

  log:
    '<path d="M6 4h12a1.5 1.5 0 0 1 1.5 1.5v13A1.5 1.5 0 0 1 18 20H6a1.5 1.5 0 0 1-1.5-1.5v-13A1.5 1.5 0 0 1 6 4Z"/>' +
    '<path d="M8.5 8.5h7M8.5 12h7M8.5 15.5h4.5"/>',

  settings:
    '<circle cx="12" cy="12" r="3"/>' +
    '<path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09a1.65 1.65 0 0 0-1-1.51 1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09a1.65 1.65 0 0 0 1.51-1 1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33h.01a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51h.01a1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82v.01a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1Z"/>',

  refresh:
    '<path d="M20 11a8 8 0 1 0-2.1 5.4"/>' +
    '<path d="M20 5v6h-6"/>',

  copy:
    '<rect x="9" y="9" width="11" height="11" rx="2"/>' +
    '<path d="M6 15H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v1"/>',

  tv:
    '<rect x="2.8" y="4.5" width="18.4" height="12.5" rx="2"/>' +
    '<path d="M8 20h8M12 17v3"/>',

  users:
    '<circle cx="9" cy="8.5" r="3"/>' +
    '<path d="M3.5 19.5a5.5 5.5 0 0 1 11 0"/>' +
    '<circle cx="16.8" cy="9.5" r="2.3"/>' +
    '<path d="M16.5 14a4.5 4.5 0 0 1 4 4.5"/>',

  sparkles:
    '<path d="m12 3 1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8L12 3Z"/>' +
    '<path d="M19 16.5l.8 2 .8.8-.8.8-.8 2-.8-2-.8-.8.8-.8.8-2Z"/>',

  alert:
    '<path d="M12 3.5 21 19.5H3L12 3.5Z"/>' +
    '<path d="M12 9.5v4.5"/>' +
    '<circle cx="12" cy="16.8" r="0.9" fill="currentColor" stroke="none"/>',

  share:
    '<path d="M12 3.5v11"/>' +
    '<path d="m7.5 8 4.5-4.5L16.5 8"/>' +
    '<path d="M5 13.5v5.5a1.5 1.5 0 0 0 1.5 1.5h11a1.5 1.5 0 0 0 1.5-1.5v-5.5"/>',
};

/**
 * Render an inline SVG icon by name.
 * @param {string} name Icon identifier
 * @param {string} [cls=''] Additional CSS classes
 * @returns {string} HTML SVG string
 */
export function icon(name, cls = '') {
  const body = ICON_PATHS[name] || ICON_PATHS.sparkles;
  const className = cls ? `icon ${cls}` : 'icon';
  return `<svg class="${className}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">${body}</svg>`;
}

/**
 * Role metadata registry for all 9 authentic Chinese Werewolf roles.
 */
export const ROLE_META = {
  werewolf: {
    id: 'werewolf',
    name: '狼人',
    team: 'wolf',
    teamLabel: '狼人阵营',
    teamBadge: 'badge-danger',
    accent: 'var(--role-wolf)',
    icon: 'werewolf',
    desc: '每晚与狼队友商议袭击一名玩家；白天可选择自爆直接结束当前阶段并进入黑夜。',
  },
  wolf_king: {
    id: 'wolf_king',
    name: '黑狼王',
    team: 'wolf',
    teamLabel: '狼人阵营',
    teamBadge: 'badge-danger',
    accent: 'var(--role-wolf)',
    icon: 'wolf_king',
    desc: '被放逐或被猎人枪杀出局时，可发动技能带走一名存活玩家；被毒杀或自爆不可开枪。',
  },
  white_wolf_king: {
    id: 'white_wolf_king',
    name: '白狼王',
    team: 'wolf',
    teamLabel: '狼人阵营',
    teamBadge: 'badge-danger',
    accent: 'var(--role-wolf)',
    icon: 'white_wolf_king',
    desc: '仅在白天主动自爆时，可强制带走一名存活玩家；正常放逐出局无法带人。',
  },
  seer: {
    id: 'seer',
    name: '预言家',
    team: 'god',
    teamLabel: '神职阵营',
    teamBadge: 'badge-gold',
    accent: 'var(--role-seer)',
    icon: 'seer',
    desc: '每晚可查验一名存活玩家的阵营，得知其为「好人」或「狼人」。',
  },
  witch: {
    id: 'witch',
    name: '女巫',
    team: 'god',
    teamLabel: '神职阵营',
    teamBadge: 'badge-gold',
    accent: 'var(--role-witch)',
    icon: 'witch',
    desc: '拥有解药与毒药各一瓶，每晚最多使用一瓶；解药可救当晚刀口，毒药可毒杀任意存活玩家。',
  },
  hunter: {
    id: 'hunter',
    name: '猎人',
    team: 'god',
    teamLabel: '神职阵营',
    teamBadge: 'badge-gold',
    accent: 'var(--role-hunter)',
    icon: 'hunter',
    desc: '被狼刀、放逐或白狼王带走时可开枪带走一名玩家；被毒杀或同守同救奶穿不可开枪。',
  },
  guard: {
    id: 'guard',
    name: '守卫',
    team: 'god',
    teamLabel: '神职阵营',
    teamBadge: 'badge-gold',
    accent: 'var(--role-guard)',
    icon: 'guard',
    desc: '每晚可守护一名玩家抵挡狼刀（可空守或自守），不可连续两晚守护同一人；无法挡毒。',
  },
  idiot: {
    id: 'idiot',
    name: '白痴',
    team: 'god',
    teamLabel: '神职阵营',
    teamBadge: 'badge-gold',
    accent: 'var(--role-idiot)',
    icon: 'idiot',
    desc: '白天被放逐时翻牌免死并保留神职存活计入屠边，但永久失去投票权。',
  },
  villager: {
    id: 'villager',
    name: '平民',
    team: 'villager',
    teamLabel: '平民阵营',
    teamBadge: 'badge-info',
    accent: 'var(--role-villager)',
    icon: 'villager',
    desc: '无夜间技能。通过白天发言、逻辑推理与放逐投票协助好人阵营找出所有狼人。',
  },
};

export const ICON_NAMES = Object.freeze(Object.keys(ICON_PATHS));

export const HERO_BG_URL = '/static/img/hero-bg.jpg';

const VALID_CARD_ART = new Set(Object.keys(ROLE_META));

/**
 * Resolve illustrated Tarot artwork path for a role ID, or the sealed card back.
 * @param {string|null|undefined} roleId
 * @returns {string}
 */
export function cardArtUrl(roleId) {
  const key = String(roleId || '').trim();
  if (VALID_CARD_ART.has(key)) {
    return `/static/img/cards/${key}.jpg`;
  }
  return '/static/img/cards/back.jpg';
}
