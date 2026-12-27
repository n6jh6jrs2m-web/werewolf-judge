"""Core domain models, enums, rule configuration, and room state for Werewolf Judge.

Zero-dependency Python 3.9+ stdlib module.
Authoritative specification: docs/CONTRACT.md
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, FrozenSet, List, Optional, Set, Tuple


class Role(str, Enum):
    WEREWOLF = "werewolf"
    WOLF_KING = "wolf_king"
    WHITE_WOLF_KING = "white_wolf_king"
    SEER = "seer"
    WITCH = "witch"
    HUNTER = "hunter"
    GUARD = "guard"
    IDIOT = "idiot"
    VILLAGER = "villager"


class Team(str, Enum):
    WOLF = "wolf"
    GOOD = "good"


class RoleCategory(str, Enum):
    WOLF = "wolf"
    GOD = "god"
    VILLAGER = "villager"


class Phase(str, Enum):
    LOBBY = "LOBBY"
    ROLE_REVEAL = "ROLE_REVEAL"
    NIGHT_START = "NIGHT_START"
    NIGHT_GUARD = "NIGHT_GUARD"
    NIGHT_WOLF = "NIGHT_WOLF"
    NIGHT_WITCH = "NIGHT_WITCH"
    NIGHT_SEER = "NIGHT_SEER"
    NIGHT_HUNTER_STATUS = "NIGHT_HUNTER_STATUS"
    SHERIFF_SIGNUP = "SHERIFF_SIGNUP"
    SHERIFF_SPEECH = "SHERIFF_SPEECH"
    SHERIFF_VOTE = "SHERIFF_VOTE"
    SHERIFF_PK_SPEECH = "SHERIFF_PK_SPEECH"
    SHERIFF_PK_VOTE = "SHERIFF_PK_VOTE"
    DAWN_ANNOUNCE = "DAWN_ANNOUNCE"
    BADGE_TRANSFER = "BADGE_TRANSFER"
    HUNTER_SHOOT = "HUNTER_SHOOT"
    WHITE_WOLF_DRAG = "WHITE_WOLF_DRAG"
    LAST_WORDS = "LAST_WORDS"
    DAY_ORDER_SELECT = "DAY_ORDER_SELECT"
    DAY_SPEECH = "DAY_SPEECH"
    DAY_VOTE = "DAY_VOTE"
    DAY_PK_SPEECH = "DAY_PK_SPEECH"
    DAY_PK_VOTE = "DAY_PK_VOTE"
    IDIOT_REVEAL = "IDIOT_REVEAL"
    GAME_OVER = "GAME_OVER"


class DeathCause(str, Enum):
    WOLF_KILL = "wolf_kill"
    WITCH_POISON = "witch_poison"
    MILK_PIERCE = "milk_pierce"
    EXILE = "exile"
    HUNTER_SHOT = "hunter_shot"
    WOLF_KING_SHOT = "wolf_king_shot"
    WOLF_BOMB = "wolf_bomb"
    WHITE_WOLF_DRAG = "white_wolf_drag"


class TriggerKind(str, Enum):
    WHITE_WOLF_DRAG = "white_wolf_drag"
    HUNTER_SHOOT = "hunter_shoot"
    BADGE_TRANSFER = "badge_transfer"
    LAST_WORDS = "last_words"


class WinMode(str, Enum):
    SIDE = "side"
    CITY = "city"


class WitchSelfSave(str, Enum):
    FIRST_NIGHT = "first_night"
    NEVER = "never"
    ALWAYS = "always"


class WolfBombBadgeRule(str, Enum):
    DOUBLE_SWALLOW = "double_swallow"
    SINGLE_SWALLOW = "single_swallow"


class AmbientNoise(str, Enum):
    RAIN = "rain"
    FIREPLACE = "fireplace"
    WIND = "wind"
    OFF = "off"


class SpeechDirection(str, Enum):
    CLOCKWISE = "clockwise"
    COUNTERCLOCKWISE = "counterclockwise"


WOLF_ROLES: FrozenSet[Role] = frozenset({
    Role.WEREWOLF,
    Role.WOLF_KING,
    Role.WHITE_WOLF_KING,
})

GOD_ROLES: FrozenSet[Role] = frozenset({
    Role.SEER,
    Role.WITCH,
    Role.HUNTER,
    Role.GUARD,
    Role.IDIOT,
})

VILLAGER_ROLES: FrozenSet[Role] = frozenset({
    Role.VILLAGER,
})

UNIQUE_ROLES: FrozenSet[Role] = frozenset({
    Role.WOLF_KING,
    Role.WHITE_WOLF_KING,
    Role.SEER,
    Role.WITCH,
    Role.HUNTER,
    Role.GUARD,
    Role.IDIOT,
})

NIGHT_PHASES: FrozenSet[Phase] = frozenset({
    Phase.NIGHT_START,
    Phase.NIGHT_GUARD,
    Phase.NIGHT_WOLF,
    Phase.NIGHT_WITCH,
    Phase.NIGHT_SEER,
    Phase.NIGHT_HUNTER_STATUS,
})

SHERIFF_PHASES: FrozenSet[Phase] = frozenset({
    Phase.SHERIFF_SIGNUP,
    Phase.SHERIFF_SPEECH,
    Phase.SHERIFF_VOTE,
    Phase.SHERIFF_PK_SPEECH,
    Phase.SHERIFF_PK_VOTE,
})

BOMBABLE_DAY_PHASES: FrozenSet[Phase] = frozenset({
    Phase.SHERIFF_SIGNUP,
    Phase.SHERIFF_SPEECH,
    Phase.SHERIFF_VOTE,
    Phase.SHERIFF_PK_SPEECH,
    Phase.SHERIFF_PK_VOTE,
    Phase.DAY_ORDER_SELECT,
    Phase.DAY_SPEECH,
    Phase.DAY_VOTE,
    Phase.DAY_PK_SPEECH,
    Phase.DAY_PK_VOTE,
})

TRIGGER_PRIORITY: Dict[TriggerKind, int] = {
    TriggerKind.WHITE_WOLF_DRAG: 1,
    TriggerKind.HUNTER_SHOOT: 2,
    TriggerKind.BADGE_TRANSFER: 3,
    TriggerKind.LAST_WORDS: 4,
}

LETHAL_TRIGGER_KINDS: FrozenSet[TriggerKind] = frozenset({
    TriggerKind.WHITE_WOLF_DRAG,
    TriggerKind.HUNTER_SHOOT,
})

HUNTER_SHOOTABLE_CAUSES: FrozenSet[DeathCause] = frozenset({
    DeathCause.WOLF_KILL,
    DeathCause.EXILE,
    DeathCause.WHITE_WOLF_DRAG,
    DeathCause.WOLF_KING_SHOT,
})

WOLF_KING_SHOOTABLE_CAUSES: FrozenSet[DeathCause] = frozenset({
    DeathCause.EXILE,
    DeathCause.HUNTER_SHOT,
})

ROLE_METADATA: Dict[str, Dict[str, Any]] = {
    Role.WEREWOLF.value: {
        "role": Role.WEREWOLF.value,
        "name_zh": "狼人",
        "team": Team.WOLF.value,
        "category": RoleCategory.WOLF.value,
        "has_night_action": True,
        "unique": False,
        "description_zh": "每晚与狼同伴共同商议并击杀一名玩家，白天可随时自爆结束当天。",
    },
    Role.WOLF_KING.value: {
        "role": Role.WOLF_KING.value,
        "name_zh": "黑狼王",
        "team": Team.WOLF.value,
        "category": RoleCategory.WOLF.value,
        "has_night_action": True,
        "unique": True,
        "description_zh": "被投票放逐或被猎人枪杀出局时可开枪带走一名存活玩家；被毒杀或自爆不可开枪。",
    },
    Role.WHITE_WOLF_KING.value: {
        "role": Role.WHITE_WOLF_KING.value,
        "name_zh": "白狼王",
        "team": Team.WOLF.value,
        "category": RoleCategory.WOLF.value,
        "has_night_action": True,
        "unique": True,
        "description_zh": "仅在白天主动自爆时可立刻带走一名存活玩家；正常放逐出局不能发动技能。",
    },
    Role.SEER.value: {
        "role": Role.SEER.value,
        "name_zh": "预言家",
        "team": Team.GOOD.value,
        "category": RoleCategory.GOD.value,
        "has_night_action": True,
        "unique": True,
        "description_zh": "每晚可查验一名存活玩家的阵营（好人或狼人）。",
    },
    Role.WITCH.value: {
        "role": Role.WITCH.value,
        "name_zh": "女巫",
        "team": Team.GOOD.value,
        "category": RoleCategory.GOD.value,
        "has_night_action": True,
        "unique": True,
        "description_zh": "拥有一瓶解药和一瓶毒药。解药可救当晚被狼杀的玩家，毒药可毒杀一名玩家。",
    },
    Role.HUNTER.value: {
        "role": Role.HUNTER.value,
        "name_zh": "猎人",
        "team": Team.GOOD.value,
        "category": RoleCategory.GOD.value,
        "has_night_action": True,
        "unique": True,
        "description_zh": "被狼刀、放逐或白狼王带走时可开枪带走一名存活玩家；被毒杀或同守同救奶穿不可开枪。",
    },
    Role.GUARD.value: {
        "role": Role.GUARD.value,
        "name_zh": "守卫",
        "team": Team.GOOD.value,
        "category": RoleCategory.GOD.value,
        "has_night_action": True,
        "unique": True,
        "description_zh": "每晚可守护一名存活玩家（含自己或空守）免受狼刀，不能连续两晚守护同一目标，无法挡毒。",
    },
    Role.IDIOT.value: {
        "role": Role.IDIOT.value,
        "name_zh": "白痴",
        "team": Team.GOOD.value,
        "category": RoleCategory.GOD.value,
        "has_night_action": False,
        "unique": True,
        "description_zh": "被投票放逐时翻牌免于出局，永久失去投票权但仍计入屠边存活神职数量。",
    },
    Role.VILLAGER.value: {
        "role": Role.VILLAGER.value,
        "name_zh": "平民",
        "team": Team.GOOD.value,
        "category": RoleCategory.VILLAGER.value,
        "has_night_action": False,
        "unique": False,
        "description_zh": "无夜间技能，通过白天发言与投票找出所有狼人。",
    },
}


def role_team(role: Role) -> Team:
    return Team.WOLF if role in WOLF_ROLES else Team.GOOD


def role_category(role: Role) -> RoleCategory:
    if role in WOLF_ROLES:
        return RoleCategory.WOLF
    if role in GOD_ROLES:
        return RoleCategory.GOD
    return RoleCategory.VILLAGER


def is_wolf_role(role: Optional[Role]) -> bool:
    return role in WOLF_ROLES


def is_god_role(role: Optional[Role]) -> bool:
    return role in GOD_ROLES


def can_hunter_shoot_for_cause(cause: DeathCause) -> bool:
    return cause in HUNTER_SHOOTABLE_CAUSES


def can_wolf_king_shoot_for_cause(cause: DeathCause) -> bool:
    return cause in WOLF_KING_SHOOTABLE_CAUSES


def parse_role(value: Any) -> Role:
    if isinstance(value, Role):
        return value
    if isinstance(value, str):
        try:
            return Role(value)
        except ValueError as exc:
            raise ValueError(f"未知角色: {value}") from exc
    raise ValueError(f"无效角色类型: {value!r}")


@dataclass
class RuleConfig:
    win_mode: str = WinMode.SIDE.value
    witch_self_save: str = WitchSelfSave.FIRST_NIGHT.value
    witch_same_night_both: bool = False
    witch_see_kill_without_antidote: bool = False
    guard_witch_conflict_kills: bool = True
    sheriff_enabled: bool = True
    wolf_bomb_badge_rule: str = WolfBombBadgeRule.DOUBLE_SWALLOW.value
    first_night_last_words: bool = True
    speech_seconds: int = 120
    night_action_seconds: int = 20
    fast_mode: bool = False
    ghost_phase_mask: bool = True
    ambient_noise: str = AmbientNoise.RAIN.value

    def __post_init__(self) -> None:
        self.validate()

    def validate(self) -> None:
        if self.win_mode not in {m.value for m in WinMode}:
            raise ValueError(f"无效的胜利模式 win_mode: {self.win_mode}")
        if self.witch_self_save not in {m.value for m in WitchSelfSave}:
            raise ValueError(f"无效的女巫自救规则 witch_self_save: {self.witch_self_save}")
        if self.wolf_bomb_badge_rule not in {m.value for m in WolfBombBadgeRule}:
            raise ValueError(
                f"无效的自爆警徽规则 wolf_bomb_badge_rule: {self.wolf_bomb_badge_rule}"
            )
        if self.ambient_noise not in {m.value for m in AmbientNoise}:
            raise ValueError(f"无效的环境掩蔽音 ambient_noise: {self.ambient_noise}")
        for bool_field in (
            "witch_same_night_both",
            "witch_see_kill_without_antidote",
            "guard_witch_conflict_kills",
            "sheriff_enabled",
            "first_night_last_words",
            "fast_mode",
            "ghost_phase_mask",
        ):
            if not isinstance(getattr(self, bool_field), bool):
                raise ValueError(f"规则字段 {bool_field} 必须为布尔值")
        if (
            isinstance(self.speech_seconds, bool)
            or not isinstance(self.speech_seconds, int)
            or (self.speech_seconds != 0 and not (5 <= self.speech_seconds <= 600))
        ):
            raise ValueError("speech_seconds 必须为 0（不限时）或 5~600 之间的整数")
        if (
            isinstance(self.night_action_seconds, bool)
            or not isinstance(self.night_action_seconds, int)
            or not (5 <= self.night_action_seconds <= 120)
        ):
            raise ValueError("night_action_seconds 必须为 5~120 之间的整数")

    def to_dict(self) -> Dict[str, Any]:
        return {
            "win_mode": self.win_mode,
            "witch_self_save": self.witch_self_save,
            "witch_same_night_both": self.witch_same_night_both,
            "witch_see_kill_without_antidote": self.witch_see_kill_without_antidote,
            "guard_witch_conflict_kills": self.guard_witch_conflict_kills,
            "sheriff_enabled": self.sheriff_enabled,
            "wolf_bomb_badge_rule": self.wolf_bomb_badge_rule,
            "first_night_last_words": self.first_night_last_words,
            "speech_seconds": self.speech_seconds,
            "night_action_seconds": self.night_action_seconds,
            "fast_mode": self.fast_mode,
            "ghost_phase_mask": self.ghost_phase_mask,
            "ambient_noise": self.ambient_noise,
        }

    @classmethod
    def from_dict(cls, data: Optional[Dict[str, Any]]) -> "RuleConfig":
        if not data:
            return cls()
        defaults = cls().to_dict()
        merged = dict(defaults)
        for key, value in data.items():
            if key not in defaults:
                raise ValueError(f"未知的规则配置项: {key}")
            merged[key] = value
        return cls(**merged)

    def apply_patch(self, patch: Dict[str, Any]) -> "RuleConfig":
        merged = self.to_dict()
        for key, value in patch.items():
            if key not in merged:
                raise ValueError(f"未知的规则配置项: {key}")
            merged[key] = value
        return RuleConfig(**merged)


@dataclass
class PlayerState:
    player_id: str
    session_token: str
    name: str
    seat: Optional[int] = None
    is_bot: bool = False
    is_host: bool = False
    connected: bool = True
    reclaimable: bool = False
    role: Optional[Role] = None
    alive: bool = True
    can_vote: bool = True
    idiot_flipped: bool = False
    revealed_role: Optional[Role] = None
    role_confirmed: bool = False
    death_day: Optional[int] = None
    death_cause: Optional[DeathCause] = None
    death_phase: Optional[Phase] = None


@dataclass
class DeathRecord:
    seat: int
    cause: DeathCause
    night_or_day: int
    phase: Phase
    source_seat: Optional[int] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "seat": self.seat,
            "cause": self.cause.value,
            "night_or_day": self.night_or_day,
            "phase": self.phase.value,
            "source_seat": self.source_seat,
        }


@dataclass
class PendingTrigger:
    trigger_id: str
    kind: TriggerKind
    actor_seat: int
    actor_role: Role
    source_cause: DeathCause
    priority: int = 0
    created_seq: int = 0

    def __post_init__(self) -> None:
        if self.priority == 0:
            self.priority = TRIGGER_PRIORITY[self.kind]

    def sort_key(self) -> Tuple[int, int]:
        return (self.priority, self.created_seq)


@dataclass
class SeerCheckRecord:
    night: int
    seat: int
    team: Team

    def to_dict(self) -> Dict[str, Any]:
        return {
            "night": self.night,
            "seat": self.seat,
            "team": self.team.value,
        }


@dataclass
class NightState:
    night_number: int
    guard_target: Optional[int] = None
    guard_submitted: bool = False
    wolf_votes: Dict[int, Optional[int]] = field(default_factory=dict)
    wolf_locks: Set[int] = field(default_factory=set)
    wolf_target: Optional[int] = None
    witch_save: bool = False
    witch_saved_seat: Optional[int] = None
    witch_poison_target: Optional[int] = None
    witch_submitted: bool = False
    seer_target: Optional[int] = None
    seer_result: Optional[SeerCheckRecord] = None
    seer_acked: bool = False
    hunter_can_shoot: Optional[bool] = None
    hunter_acked: bool = False
    resolved_deaths: List[DeathRecord] = field(default_factory=list)


@dataclass
class VoteRecord:
    day: int
    phase: Phase
    round_label: str
    votes: Dict[int, Optional[int]] = field(default_factory=dict)
    weights: Dict[int, float] = field(default_factory=dict)
    tallies: Dict[int, float] = field(default_factory=dict)
    outcome: str = ""
    winner_seats: List[int] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "day": self.day,
            "phase": self.phase.value,
            "round_label": self.round_label,
            "votes": {str(k): v for k, v in sorted(self.votes.items())},
            "weights": {str(k): v for k, v in sorted(self.weights.items())},
            "tallies": {str(k): v for k, v in sorted(self.tallies.items())},
            "outcome": self.outcome,
            "winner_seats": list(self.winner_seats),
        }


@dataclass
class PublicLogEntry:
    seq: int
    day: int
    phase: Phase
    kind: str
    text: str
    seats: List[int] = field(default_factory=list)
    ts: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "seq": self.seq,
            "day": self.day,
            "phase": self.phase.value,
            "kind": self.kind,
            "text": self.text,
            "seats": list(self.seats),
            "ts": self.ts,
        }


@dataclass
class ReplayEvent:
    seq: int
    day: int
    night: int
    phase: Phase
    kind: str
    summary: str
    data: Dict[str, Any] = field(default_factory=dict)
    ts: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "seq": self.seq,
            "day": self.day,
            "night": self.night,
            "phase": self.phase.value,
            "kind": self.kind,
            "summary": self.summary,
            "data": dict(self.data),
            "ts": self.ts,
        }


@dataclass
class VoiceCue:
    cue_id: int
    text: str
    sfx: Optional[str] = None
    phase: Phase = Phase.LOBBY
    priority: str = "normal"
    replay: bool = False

    def to_envelope(self, *, replay: Optional[bool] = None) -> Dict[str, Any]:
        return {
            "type": "voice_cue",
            "cue_id": self.cue_id,
            "text": self.text,
            "sfx": self.sfx,
            "phase": self.phase.value,
            "priority": self.priority,
            "replay": self.replay if replay is None else replay,
        }


@dataclass
class RoomState:
    room_code: str
    preset_id: str
    role_counts: Dict[str, int]
    rules: RuleConfig = field(default_factory=RuleConfig)
    created_at: float = 0.0

    players: Dict[str, PlayerState] = field(default_factory=dict)
    host_player_id: Optional[str] = None

    phase: Phase = Phase.LOBBY
    day_number: int = 0
    night_number: int = 0
    phase_started_at: float = 0.0
    phase_deadline: Optional[float] = None
    phase_min_until: Optional[float] = None
    paused: bool = False
    paused_remaining: Optional[float] = None
    # INTERNAL ONLY: never serialize to PlayerViewState or DisplayViewState
    is_ghost_phase: bool = False

    # Night persistent state
    witch_has_antidote: bool = True
    witch_has_poison: bool = True
    last_guard_target: Optional[int] = None
    seer_history: List[SeerCheckRecord] = field(default_factory=list)
    current_night: Optional[NightState] = None
    pending_night_deaths: List[DeathRecord] = field(default_factory=list)
    deferred_dawn_deaths: List[DeathRecord] = field(default_factory=list)
    last_dawn_deaths: List[int] = field(default_factory=list)

    # Sheriff election & badge state
    sheriff_seat: Optional[int] = None
    badge_swallowed: bool = False
    sheriff_bomb_count: int = 0
    sheriff_resume_next_day: bool = False
    sheriff_candidates: List[int] = field(default_factory=list)
    sheriff_ever_ran: Set[int] = field(default_factory=set)
    sheriff_signup_choices: Dict[int, bool] = field(default_factory=dict)
    sheriff_pk_candidates: List[int] = field(default_factory=list)

    # Day speech & vote state
    speech_direction: Optional[SpeechDirection] = None
    speech_queue: List[int] = field(default_factory=list)
    current_speaker: Optional[int] = None
    current_votes: Dict[int, Optional[int]] = field(default_factory=dict)
    day_pk_candidates: List[int] = field(default_factory=list)
    vote_history: List[VoteRecord] = field(default_factory=list)

    # Death-chain trigger state
    pending_triggers: List[PendingTrigger] = field(default_factory=list)
    active_trigger: Optional[PendingTrigger] = None
    after_triggers_phase: Optional[Phase] = None
    trigger_seq: int = 0

    # Idiot / Outcome / Logs / Audio
    last_idiot_reveal_seat: Optional[int] = None
    winner: Optional[Team] = None
    win_reason: Optional[str] = None
    public_log: List[PublicLogEntry] = field(default_factory=list)
    replay_log: List[ReplayEvent] = field(default_factory=list)
    log_seq: int = 0
    voice_cue_seq: int = 0
    last_voice_cue: Optional[VoiceCue] = None

    @property
    def total_players(self) -> int:
        return sum(self.role_counts.values())

    def player_by_seat(self, seat: int) -> Optional[PlayerState]:
        for player in self.players.values():
            if player.seat == seat:
                return player
        return None

    def seated_players(self) -> List[PlayerState]:
        seated = [p for p in self.players.values() if p.seat is not None]
        seated.sort(key=lambda p: int(p.seat))  # type: ignore[arg-type]
        return seated

    def alive_players(self) -> List[PlayerState]:
        return [p for p in self.seated_players() if p.alive]

    def alive_seats(self) -> List[int]:
        return [int(p.seat) for p in self.alive_players() if p.seat is not None]

    def find_role_players(self, role: Role, alive_only: bool = False) -> List[PlayerState]:
        result = [p for p in self.seated_players() if p.role == role]
        if alive_only:
            result = [p for p in result if p.alive]
        return result

    def has_role_in_board(self, role: Role) -> bool:
        return self.role_counts.get(role.value, 0) > 0

    def has_any_wolf_in_board(self) -> bool:
        return any(self.role_counts.get(r.value, 0) > 0 for r in WOLF_ROLES)

    def initial_category_counts(self) -> Tuple[int, int, int]:
        wolves = sum(self.role_counts.get(r.value, 0) for r in WOLF_ROLES)
        gods = sum(self.role_counts.get(r.value, 0) for r in GOD_ROLES)
        villagers = sum(self.role_counts.get(r.value, 0) for r in VILLAGER_ROLES)
        return (wolves, gods, villagers)

    def alive_category_counts(self) -> Tuple[int, int, int]:
        wolves = 0
        gods = 0
        villagers = 0
        for p in self.alive_players():
            if p.role is None:
                continue
            cat = role_category(p.role)
            if cat == RoleCategory.WOLF:
                wolves += 1
            elif cat == RoleCategory.GOD:
                gods += 1
            else:
                villagers += 1
        return (wolves, gods, villagers)
