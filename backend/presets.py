"""Standard Chinese Werewolf board presets and custom board validator.

Zero-dependency Python 3.9+ stdlib module.
Authoritative specification: docs/CONTRACT.md
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from .models import (
    GOD_ROLES,
    ROLE_METADATA,
    UNIQUE_ROLES,
    VILLAGER_ROLES,
    WOLF_ROLES,
    Role,
    RuleConfig,
    WinMode,
    WolfBombBadgeRule,
    parse_role,
)

MIN_PLAYERS = 6
MAX_PLAYERS = 16
DEFAULT_PRESET_ID = "9p_standard"
CUSTOM_PRESET_ID = "custom"


@dataclass(frozen=True)
class PresetDefinition:
    preset_id: str
    name_zh: str
    subtitle_zh: str
    description_zh: str
    player_count: int
    roles: Dict[str, int]
    recommended_rules: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "preset_id": self.preset_id,
            "name_zh": self.name_zh,
            "subtitle_zh": self.subtitle_zh,
            "description_zh": self.description_zh,
            "player_count": self.player_count,
            "roles": dict(self.roles),
            "recommended_rules": dict(self.recommended_rules),
        }


PRESETS: Dict[str, PresetDefinition] = {
    "6p_starter": PresetDefinition(
        preset_id="6p_starter",
        name_zh="6人新手局",
        subtitle_zh="2狼 2民 预言家 猎人",
        description_zh="节奏明快的入门板子，默认不开警长竞选，适合快速开局体验。",
        player_count=6,
        roles={
            Role.WEREWOLF.value: 2,
            Role.VILLAGER.value: 2,
            Role.SEER.value: 1,
            Role.HUNTER.value: 1,
        },
        recommended_rules={
            "win_mode": WinMode.SIDE.value,
            "sheriff_enabled": False,
        },
    ),
    "9p_standard": PresetDefinition(
        preset_id="9p_standard",
        name_zh="9人标准预女猎",
        subtitle_zh="3狼 3民 预女猎",
        description_zh="经典9人屠边局，逻辑紧凑、容错适中，线下聚会最常用板子。",
        player_count=9,
        roles={
            Role.WEREWOLF.value: 3,
            Role.VILLAGER.value: 3,
            Role.SEER.value: 1,
            Role.WITCH.value: 1,
            Role.HUNTER.value: 1,
        },
        recommended_rules={
            "win_mode": WinMode.SIDE.value,
            "sheriff_enabled": True,
        },
    ),
    "10p_standard": PresetDefinition(
        preset_id="10p_standard",
        name_zh="10人标准预女猎",
        subtitle_zh="3狼 4民 预女猎",
        description_zh="在9人预女猎基础上增加一名平民，好人推坑空间更宽裕。",
        player_count=10,
        roles={
            Role.WEREWOLF.value: 3,
            Role.VILLAGER.value: 4,
            Role.SEER.value: 1,
            Role.WITCH.value: 1,
            Role.HUNTER.value: 1,
        },
        recommended_rules={
            "win_mode": WinMode.SIDE.value,
            "sheriff_enabled": True,
        },
    ),
    "12p_yu_nv_lie_bai": PresetDefinition(
        preset_id="12p_yu_nv_lie_bai",
        name_zh="12人预女猎白",
        subtitle_zh="4狼 4民 预女猎白",
        description_zh="最经典12人标配屠边局，白痴防误推机制拉满发言博弈深度。",
        player_count=12,
        roles={
            Role.WEREWOLF.value: 4,
            Role.VILLAGER.value: 4,
            Role.SEER.value: 1,
            Role.WITCH.value: 1,
            Role.HUNTER.value: 1,
            Role.IDIOT.value: 1,
        },
        recommended_rules={
            "win_mode": WinMode.SIDE.value,
            "sheriff_enabled": True,
            "wolf_bomb_badge_rule": WolfBombBadgeRule.DOUBLE_SWALLOW.value,
        },
    ),
    "12p_wolf_king_guard": PresetDefinition(
        preset_id="12p_wolf_king_guard",
        name_zh="12人狼王守卫",
        subtitle_zh="3狼 黑狼王 4民 预女猎守",
        description_zh="黑狼王与守卫加入战局，双神盾与反击枪法兼备，高阶对抗首选。",
        player_count=12,
        roles={
            Role.WEREWOLF.value: 3,
            Role.WOLF_KING.value: 1,
            Role.VILLAGER.value: 4,
            Role.SEER.value: 1,
            Role.WITCH.value: 1,
            Role.HUNTER.value: 1,
            Role.GUARD.value: 1,
        },
        recommended_rules={
            "win_mode": WinMode.SIDE.value,
            "sheriff_enabled": True,
            "guard_witch_conflict_kills": True,
            "wolf_bomb_badge_rule": WolfBombBadgeRule.DOUBLE_SWALLOW.value,
        },
    ),
    "12p_white_wolf_guard": PresetDefinition(
        preset_id="12p_white_wolf_guard",
        name_zh="12人白狼王守卫",
        subtitle_zh="3狼 白狼王 4民 预女猎守",
        description_zh="白狼王自爆强带神职与守卫平安夜博弈并存，节奏犀利刺激。",
        player_count=12,
        roles={
            Role.WEREWOLF.value: 3,
            Role.WHITE_WOLF_KING.value: 1,
            Role.VILLAGER.value: 4,
            Role.SEER.value: 1,
            Role.WITCH.value: 1,
            Role.HUNTER.value: 1,
            Role.GUARD.value: 1,
        },
        recommended_rules={
            "win_mode": WinMode.SIDE.value,
            "sheriff_enabled": True,
            "guard_witch_conflict_kills": True,
            "wolf_bomb_badge_rule": WolfBombBadgeRule.DOUBLE_SWALLOW.value,
        },
    ),
}


def get_preset(preset_id: str) -> PresetDefinition:
    if preset_id not in PRESETS:
        raise ValueError(f"未知的板子预设: {preset_id}")
    return PRESETS[preset_id]


def list_presets() -> List[Dict[str, Any]]:
    return [preset.to_dict() for preset in PRESETS.values()]


def recommended_sheriff_enabled(player_count: int) -> bool:
    return player_count >= 8


def default_rules_for_preset(preset_id: str) -> RuleConfig:
    preset = get_preset(preset_id)
    return RuleConfig.from_dict(preset.recommended_rules)


def validate_role_counts(
    role_counts: Dict[str, Any],
) -> Tuple[bool, Optional[str], Dict[str, int]]:
    """Validate a custom or preset role configuration.

    Returns ``(ok, error_message_zh, normalized_counts)``.
    Normalized counts omit roles with count 0.
    """
    if not isinstance(role_counts, dict):
        return False, "角色配置必须为字典对象", {}

    normalized: Dict[str, int] = {}
    for raw_key, raw_count in role_counts.items():
        try:
            role = parse_role(raw_key)
        except ValueError:
            return False, f"包含未知角色: {raw_key}", {}

        if isinstance(raw_count, bool) or not isinstance(raw_count, int):
            return False, f"角色 {ROLE_METADATA[role.value]['name_zh']} 数量必须为整数", {}
        if raw_count < 0:
            return False, f"角色 {ROLE_METADATA[role.value]['name_zh']} 数量不能为负数", {}
        if role in UNIQUE_ROLES and raw_count > 1:
            return (
                False,
                f"角色 {ROLE_METADATA[role.value]['name_zh']} 最多配置 1 名",
                {},
            )
        if raw_count > 0:
            normalized[role.value] = raw_count

    total = sum(normalized.values())
    if total < MIN_PLAYERS or total > MAX_PLAYERS:
        return (
            False,
            f"玩家总数必须在 {MIN_PLAYERS}~{MAX_PLAYERS} 人之间（当前 {total} 人）",
            {},
        )

    wolf_count = sum(normalized.get(r.value, 0) for r in WOLF_ROLES)
    god_count = sum(normalized.get(r.value, 0) for r in GOD_ROLES)
    villager_count = sum(normalized.get(r.value, 0) for r in VILLAGER_ROLES)
    good_count = god_count + villager_count

    if wolf_count < 1:
        return False, "至少需要配置 1 名狼人阵营玩家", {}
    if good_count < 1:
        return False, "至少需要配置 1 名好人阵营玩家", {}

    return True, None, normalized


def expand_role_pool(role_counts: Dict[str, int]) -> List[Role]:
    """Expand a validated role_counts mapping into a flat list of Role enums."""
    ok, err, normalized = validate_role_counts(role_counts)
    if not ok:
        raise ValueError(err or "无效的角色配置")
    pool: List[Role] = []
    for role_key, count in normalized.items():
        role = Role(role_key)
        pool.extend([role] * count)
    return pool


def _verify_builtin_presets() -> None:
    for preset_id, preset in PRESETS.items():
        ok, err, normalized = validate_role_counts(preset.roles)
        if not ok:
            raise RuntimeError(f"Built-in preset {preset_id} invalid: {err}")
        if sum(normalized.values()) != preset.player_count:
            raise RuntimeError(
                f"Built-in preset {preset_id} count mismatch: "
                f"{sum(normalized.values())} != {preset.player_count}"
            )


_verify_builtin_presets()
