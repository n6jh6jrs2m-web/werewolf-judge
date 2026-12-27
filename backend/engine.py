"""Deterministic Chinese Werewolf Judge game engine & zero-leak projections.

Zero-dependency Python 3.9+ stdlib module.
Authoritative specification: docs/CONTRACT.md (Sections 2-7).
"""

from __future__ import annotations

import random
import secrets
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

from . import voice_script as vs
from .bots import step_bots
from .models import (
    BOMBABLE_DAY_PHASES,
    LETHAL_TRIGGER_KINDS,
    NIGHT_PHASES,
    ROLE_METADATA,
    SHERIFF_PHASES,
    DeathCause,
    DeathRecord,
    NightState,
    PendingTrigger,
    Phase,
    PlayerState,
    PublicLogEntry,
    ReplayEvent,
    Role,
    RoomState,
    RuleConfig,
    SeerCheckRecord,
    SpeechDirection,
    Team,
    TriggerKind,
    VoiceCue,
    VoteRecord,
    WinMode,
    WitchSelfSave,
    WolfBombBadgeRule,
    can_hunter_shoot_for_cause,
    can_wolf_king_shoot_for_cause,
    is_wolf_role,
    role_team,
)
from .presets import (
    CUSTOM_PRESET_ID,
    DEFAULT_PRESET_ID,
    PRESETS,
    default_rules_for_preset,
    expand_role_pool,
    get_preset,
    validate_role_counts,
)


class EngineError(Exception):
    """Domain validation error returned to offending client as an ``error`` frame."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


_NIGHT_SEQUENCE: Tuple[Tuple[Phase, Optional[Role]], ...] = (
    (Phase.NIGHT_GUARD, Role.GUARD),
    (Phase.NIGHT_WOLF, None),
    (Phase.NIGHT_WITCH, Role.WITCH),
    (Phase.NIGHT_SEER, Role.SEER),
    (Phase.NIGHT_HUNTER_STATUS, Role.HUNTER),
)

_NIGHT_PHASE_TITLES: Dict[Phase, Tuple[str, str]] = {
    Phase.NIGHT_START: ("天黑请闭眼", "夜晚即将开始，请所有玩家闭眼"),
    Phase.NIGHT_GUARD: ("守卫行动中", "请守卫确认今晚守护目标"),
    Phase.NIGHT_WOLF: ("狼人行动中", "请狼人确认今晚击杀目标"),
    Phase.NIGHT_WITCH: ("女巫行动中", "请女巫决定是否使用药水"),
    Phase.NIGHT_SEER: ("预言家行动中", "请预言家查验一名玩家身份"),
    Phase.NIGHT_HUNTER_STATUS: ("猎人确认状态", "请猎人确认今晚开枪状态"),
}


class GameEngine:
    """Authoritative, deterministic Werewolf Judge engine with injectable clock & RNG."""

    def __init__(self, rng: Optional[random.Random] = None) -> None:
        self.rng: random.Random = rng if rng is not None else random.Random()

    def _now(self, now: Optional[float]) -> float:
        return time.time() if now is None else float(now)

    def _new_id(self, prefix: str) -> str:
        return f"{prefix}_{secrets.token_hex(6)}"

    # ------------------------------------------------------------------
    # Room lifecycle & player join / reconnect
    # ------------------------------------------------------------------

    def create_room(
        self,
        room_code: str,
        preset_id: str = DEFAULT_PRESET_ID,
        host_name: str = "房主",
        rules: Optional[dict] = None,
        now: Optional[float] = None,
    ) -> RoomState:
        ts = self._now(now)
        code = str(room_code).strip().upper()
        if not code:
            raise EngineError("invalid_room_code", "房间号不能为空")

        try:
            preset = get_preset(preset_id)
            rule_cfg = default_rules_for_preset(preset_id)
            if rules:
                rule_cfg = rule_cfg.apply_patch(rules)
        except ValueError as exc:
            raise EngineError("invalid_config", str(exc)) from exc

        room = RoomState(
            room_code=code,
            preset_id=preset.preset_id,
            role_counts=dict(preset.roles),
            rules=rule_cfg,
            created_at=ts,
            phase=Phase.LOBBY,
            phase_started_at=ts,
        )
        # Keep host_name referenced harmlessly; human creator joins over WS.
        _ = host_name
        return room

    def add_or_reconnect_player(
        self,
        room: RoomState,
        *,
        name: str = "",
        seat: Optional[int] = None,
        session_token: Optional[str] = None,
        reclaim: bool = False,
        now: Optional[float] = None,
    ) -> Tuple[PlayerState, List[VoiceCue]]:
        _ = self._now(now)
        clean_name = (name or "").strip()[:16]

        # 1. Existing session_token lookup
        if session_token:
            for existing in room.players.values():
                if existing.session_token == session_token and not existing.is_bot:
                    existing.connected = True
                    existing.reclaimable = False
                    if clean_name and room.phase == Phase.LOBBY:
                        existing.name = clean_name
                    return existing, []
            # Explicit reconnect with empty name and no reclaim fails cleanly
            if not clean_name and not reclaim:
                raise EngineError("session_not_found", "会话已失效或房间已重置，请重新加入")

        # 2. Mid-game reclaim of a host-authorized seat
        if reclaim:
            if seat is None:
                raise EngineError("invalid_seat", "接管座位必须指定有效座位号")
            target = room.player_by_seat(int(seat))
            if target is None or target.is_bot:
                raise EngineError("seat_not_found", f"{seat} 号座位不存在可接管的真人玩家")
            if not target.reclaimable:
                raise EngineError(
                    "reclaim_not_allowed",
                    f"{seat} 号座位尚未开启接管，请先让房主在房主面板开启接管",
                )
            target.session_token = self._new_id("tok")
            target.connected = True
            target.reclaimable = False
            if clean_name:
                target.name = clean_name
            return target, []

        # 3. Fresh join (only allowed in LOBBY)
        if room.phase != Phase.LOBBY:
            raise EngineError(
                "game_already_started",
                "对局已开始，无法新加入；断线请刷新自动重连，或联系房主开启接管座位",
            )

        if not clean_name:
            human_idx = sum(1 for p in room.players.values() if not p.is_bot) + 1
            clean_name = f"玩家{human_idx}"

        chosen_seat: Optional[int] = None
        if seat is not None:
            s_int = int(seat)
            if not (1 <= s_int <= room.total_players):
                raise EngineError("invalid_seat", f"座位号必须在 1~{room.total_players} 之间")
            if room.player_by_seat(s_int) is not None:
                raise EngineError("seat_taken", f"{s_int} 号座位已被占用")
            chosen_seat = s_int
        else:
            for candidate in range(1, room.total_players + 1):
                if room.player_by_seat(candidate) is None:
                    chosen_seat = candidate
                    break

        is_host = room.host_player_id is None
        player = PlayerState(
            player_id=self._new_id("p"),
            session_token=self._new_id("tok"),
            name=clean_name,
            seat=chosen_seat,
            is_bot=False,
            is_host=is_host,
            connected=True,
        )
        room.players[player.player_id] = player
        if is_host:
            room.host_player_id = player.player_id
        return player, []

    def mark_connected(
        self,
        room: RoomState,
        player_id: str,
        connected: bool,
        now: Optional[float] = None,
    ) -> bool:
        _ = now
        player = room.players.get(player_id)
        if player is None or player.is_bot:
            return False
        if player.connected == connected:
            return False
        player.connected = connected
        return True

    # ------------------------------------------------------------------
    # Action dispatcher
    # ------------------------------------------------------------------

    def handle_action(
        self,
        room: RoomState,
        player_id: str,
        action_type: str,
        payload: dict,
        now: Optional[float] = None,
    ) -> List[VoiceCue]:
        ts = self._now(now)
        player = room.players.get(player_id)
        if player is None:
            raise EngineError("player_not_found", "未找到对应玩家，请重新加入房间")

        data = payload if isinstance(payload, dict) else {}
        cues: List[VoiceCue] = []

        if action_type == "select_seat":
            self._act_select_seat(room, player, data)
        elif action_type == "update_config":
            self._act_update_config(room, player, data)
        elif action_type == "add_bots":
            self._act_add_bots(room, player, data)
        elif action_type == "clear_bots":
            self._act_clear_bots(room, player)
        elif action_type == "start_game":
            self._act_start_game(room, player, ts, cues)
        elif action_type == "confirm_role":
            self._act_confirm_role(room, player, ts, cues)
        elif action_type == "night_action":
            self._act_night_action(room, player, data, ts, cues)
        elif action_type == "sheriff_signup":
            self._act_sheriff_signup(room, player, data, ts, cues)
        elif action_type == "sheriff_withdraw":
            self._act_sheriff_withdraw(room, player, ts, cues)
        elif action_type == "sheriff_vote":
            self._act_sheriff_vote(room, player, data, ts, cues)
        elif action_type == "choose_order":
            self._act_choose_order(room, player, data, ts, cues)
        elif action_type == "end_speech":
            self._act_end_speech(room, player, ts, cues)
        elif action_type == "day_vote":
            self._act_day_vote(room, player, data, ts, cues)
        elif action_type == "wolf_bomb":
            self._act_wolf_bomb(room, player, ts, cues)
        elif action_type == "trigger_action":
            self._act_trigger_action(room, player, data, ts, cues)
        elif action_type == "host_control":
            self._act_host_control(room, player, data, ts, cues)
        else:
            raise EngineError("unknown_action", f"不支持的操作类型: {action_type}")

        return cues

    # ------------------------------------------------------------------
    # Timer & bot tick loop
    # ------------------------------------------------------------------

    def tick(
        self,
        room: RoomState,
        now: Optional[float] = None,
    ) -> Tuple[bool, List[VoiceCue]]:
        ts = self._now(now)
        if room.paused or room.phase in (Phase.LOBBY, Phase.GAME_OVER):
            return False, []

        before_sig = self._state_signature(room)
        cues: List[VoiceCue] = []

        # 1. Step bots first so bot submissions register before deadline fallback
        cues.extend(step_bots(self, room, ts))

        # 2. Check phase deadlines & night anti-leak min-hold completion
        if room.phase == Phase.ROLE_REVEAL:
            if self._all_seated_confirmed(room) and (
                room.phase_deadline is None or ts >= room.phase_deadline
            ):
                self._enter_night_start(room, ts, cues)
        elif room.phase == Phase.NIGHT_START:
            if room.phase_deadline is not None and ts >= room.phase_deadline:
                self._advance_after_night_phase(room, Phase.NIGHT_START, ts, cues)
        elif room.phase in (
            Phase.NIGHT_GUARD,
            Phase.NIGHT_WOLF,
            Phase.NIGHT_WITCH,
            Phase.NIGHT_SEER,
            Phase.NIGHT_HUNTER_STATUS,
        ):
            timed_out = room.phase_deadline is not None and ts >= room.phase_deadline
            early_done = (
                not room.is_ghost_phase
                and self._is_night_phase_submitted(room)
                and (room.phase_min_until is None or ts >= room.phase_min_until)
            )
            if timed_out or early_done:
                self._close_night_role_phase(room, ts, cues)
        elif room.phase == Phase.SHERIFF_SIGNUP:
            if room.phase_deadline is not None and ts >= room.phase_deadline:
                self._close_sheriff_signup(room, ts, cues)
        elif room.phase in (
            Phase.SHERIFF_SPEECH,
            Phase.SHERIFF_PK_SPEECH,
            Phase.DAY_SPEECH,
            Phase.DAY_PK_SPEECH,
        ):
            if room.phase_deadline is not None and ts >= room.phase_deadline:
                self._advance_speaker(room, ts, cues)
        elif room.phase in (Phase.SHERIFF_VOTE, Phase.SHERIFF_PK_VOTE):
            if room.phase_deadline is not None and ts >= room.phase_deadline:
                self._close_sheriff_vote(room, ts, cues)
        elif room.phase == Phase.DAWN_ANNOUNCE:
            if room.phase_deadline is not None and ts >= room.phase_deadline:
                self._advance_triggers(room, ts, cues)
        elif room.phase == Phase.DAY_ORDER_SELECT:
            if room.phase_deadline is not None and ts >= room.phase_deadline:
                self._start_day_speech(room, SpeechDirection.CLOCKWISE, ts, cues)
        elif room.phase in (Phase.DAY_VOTE, Phase.DAY_PK_VOTE):
            if room.phase_deadline is not None and ts >= room.phase_deadline:
                self._close_day_vote(room, ts, cues)
        elif room.phase == Phase.BADGE_TRANSFER:
            if room.phase_deadline is not None and ts >= room.phase_deadline:
                self._resolve_badge_transfer(room, None, ts, cues)
        elif room.phase == Phase.HUNTER_SHOOT:
            if room.phase_deadline is not None and ts >= room.phase_deadline:
                self._resolve_shoot(room, None, ts, cues)
        elif room.phase == Phase.WHITE_WOLF_DRAG:
            if room.phase_deadline is not None and ts >= room.phase_deadline:
                self._resolve_white_wolf_drag(room, None, ts, cues)
        elif room.phase == Phase.LAST_WORDS:
            if room.phase_deadline is not None and ts >= room.phase_deadline:
                self._advance_triggers(room, ts, cues)
        elif room.phase == Phase.IDIOT_REVEAL:
            if room.phase_deadline is not None and ts >= room.phase_deadline:
                self._enter_night_start(room, ts, cues)

        changed = bool(cues) or (self._state_signature(room) != before_sig)
        return changed, cues

    def _state_signature(self, room: RoomState) -> Tuple[Any, ...]:
        night = room.current_night
        night_sig = (
            None
            if night is None
            else (
                night.guard_submitted,
                night.guard_target,
                tuple(sorted(night.wolf_votes.items())),
                tuple(sorted(night.wolf_locks)),
                night.witch_submitted,
                night.seer_target,
                night.seer_acked,
                night.hunter_acked,
            )
        )
        return (
            room.phase,
            room.day_number,
            room.night_number,
            room.paused,
            room.current_speaker,
            tuple(room.speech_queue),
            room.sheriff_seat,
            room.badge_swallowed,
            tuple(sorted(room.sheriff_signup_choices.items())),
            tuple(room.sheriff_candidates),
            tuple(sorted(room.current_votes.items())),
            room.active_trigger.trigger_id if room.active_trigger else None,
            len(room.public_log),
            room.voice_cue_seq,
            night_sig,
            tuple((p.seat, p.alive, p.role_confirmed) for p in room.seated_players()),
        )

    # ------------------------------------------------------------------
    # Lobby actions
    # ------------------------------------------------------------------

    def _require_host(self, room: RoomState, player: PlayerState) -> None:
        if not player.is_host or room.host_player_id != player.player_id:
            raise EngineError("host_only", "仅房主可执行此操作")

    def _act_select_seat(self, room: RoomState, player: PlayerState, data: dict) -> None:
        if room.phase != Phase.LOBBY:
            raise EngineError("invalid_phase", "仅在大厅阶段可以更换座位")
        raw_seat = data.get("seat")
        if raw_seat is None:
            player.seat = None
            return
        try:
            seat = int(raw_seat)
        except (TypeError, ValueError) as exc:
            raise EngineError("invalid_seat", "座位号必须为整数") from exc
        if not (1 <= seat <= room.total_players):
            raise EngineError("invalid_seat", f"座位号必须在 1~{room.total_players} 之间")
        occupant = room.player_by_seat(seat)
        if occupant is not None and occupant.player_id != player.player_id:
            raise EngineError("seat_taken", f"{seat} 号座位已被 {occupant.name} 占用")
        player.seat = seat

    def _act_update_config(self, room: RoomState, player: PlayerState, data: dict) -> None:
        self._require_host(room, player)
        if room.phase != Phase.LOBBY:
            raise EngineError("invalid_phase", "仅在大厅阶段可修改板子和规则")

        rules_patch = data.get("rules")
        if rules_patch is not None and not isinstance(rules_patch, dict):
            raise EngineError("invalid_config", "rules 必须为对象")

        new_preset_id = room.preset_id
        new_role_counts = dict(room.role_counts)
        new_rules = room.rules

        if "preset_id" in data and data["preset_id"] is not None:
            pid = str(data["preset_id"])
            if pid == CUSTOM_PRESET_ID:
                new_preset_id = CUSTOM_PRESET_ID
            else:
                try:
                    preset = get_preset(pid)
                except ValueError as exc:
                    raise EngineError("invalid_config", str(exc)) from exc
                new_preset_id = preset.preset_id
                new_role_counts = dict(preset.roles)
                # Apply preset's recommended rules unless explicitly overridden in patch
                rec_patch = {
                    k: v
                    for k, v in preset.recommended_rules.items()
                    if not (rules_patch and k in rules_patch)
                }
                if rec_patch:
                    try:
                        new_rules = new_rules.apply_patch(rec_patch)
                    except ValueError as exc:
                        raise EngineError("invalid_config", str(exc)) from exc

        if "custom_roles" in data and data["custom_roles"] is not None:
            ok, err, normalized = validate_role_counts(data["custom_roles"])
            if not ok:
                raise EngineError("invalid_config", err or "自定义板子配置无效")
            new_preset_id = CUSTOM_PRESET_ID
            new_role_counts = normalized

        if rules_patch:
            try:
                new_rules = new_rules.apply_patch(rules_patch)
            except ValueError as exc:
                raise EngineError("invalid_config", str(exc)) from exc

        ok, err, normalized = validate_role_counts(new_role_counts)
        if not ok:
            raise EngineError("invalid_config", err or "板子配置无效")

        room.preset_id = new_preset_id
        room.role_counts = normalized
        room.rules = new_rules

        # Clean up seats exceeding the new player count
        new_total = room.total_players
        to_remove = []
        for pid_key, p in room.players.items():
            if p.seat is not None and p.seat > new_total:
                if p.is_bot:
                    to_remove.append(pid_key)
                else:
                    p.seat = None
        for pid_key in to_remove:
            room.players.pop(pid_key, None)

    def _act_add_bots(self, room: RoomState, player: PlayerState, data: dict) -> None:
        self._require_host(room, player)
        if room.phase != Phase.LOBBY:
            raise EngineError("invalid_phase", "仅在大厅阶段可添加测试机器人")

        empty_seats = [
            s for s in range(1, room.total_players + 1) if room.player_by_seat(s) is None
        ]
        if not empty_seats:
            return

        raw_count = data.get("count")
        if raw_count is None:
            limit = len(empty_seats)
        else:
            try:
                limit = int(raw_count)
            except (TypeError, ValueError) as exc:
                raise EngineError("invalid_param", "机器人数量必须为整数") from exc
            if limit <= 0:
                limit = len(empty_seats)

        for seat in empty_seats[:limit]:
            bot = PlayerState(
                player_id=self._new_id("bot"),
                session_token=self._new_id("btok"),
                name=f"AI-{seat}号",
                seat=seat,
                is_bot=True,
                is_host=False,
                connected=True,
            )
            room.players[bot.player_id] = bot

    def _act_clear_bots(self, room: RoomState, player: PlayerState) -> None:
        self._require_host(room, player)
        if room.phase != Phase.LOBBY:
            raise EngineError("invalid_phase", "仅在大厅阶段可清空机器人")
        for pid in [k for k, p in room.players.items() if p.is_bot]:
            room.players.pop(pid, None)

    def _act_start_game(
        self,
        room: RoomState,
        player: PlayerState,
        now: float,
        cues: List[VoiceCue],
    ) -> None:
        self._require_host(room, player)
        if room.phase != Phase.LOBBY:
            raise EngineError("invalid_phase", "游戏已经开始")

        ok, err, normalized = validate_role_counts(room.role_counts)
        if not ok:
            raise EngineError("invalid_config", err or "板子配置无效")
        room.role_counts = normalized

        seated = room.seated_players()
        expected_seats = list(range(1, room.total_players + 1))
        actual_seats = [int(p.seat) for p in seated if p.seat is not None]
        if actual_seats != expected_seats:
            missing = room.total_players - len(actual_seats)
            raise EngineError(
                "seats_incomplete",
                f"还有 {missing} 个空座位，请全部入座或补齐测试机器人后再开局",
            )

        pool = expand_role_pool(room.role_counts)
        self.rng.shuffle(pool)

        self._reset_match_state(room, now)
        for seated_player, role in zip(seated, pool):
            seated_player.role = role
            seated_player.alive = True
            seated_player.can_vote = True
            seated_player.idiot_flipped = False
            seated_player.revealed_role = None
            seated_player.role_confirmed = seated_player.is_bot
            seated_player.death_day = None
            seated_player.death_cause = None
            seated_player.death_phase = None
            seated_player.reclaimable = False

        # Non-seated spectators hold no role
        for other in room.players.values():
            if other.seat is None:
                other.role = None
                other.alive = False

        self._record_replay(
            room,
            "role_assigned",
            "发牌完成",
            {
                "seats": {
                    str(p.seat): p.role.value for p in seated if p.seat is not None and p.role
                }
            },
            now,
        )
        self._add_public_log(
            room,
            "system",
            f"对局开始（{room.total_players} 人局），请查看底牌并确认身份。",
            now=now,
        )

        room.phase = Phase.ROLE_REVEAL
        room.phase_started_at = now
        # If all players are bots, advance quickly via tick; otherwise wait for humans
        if self._all_seated_confirmed(room):
            room.phase_deadline = now + (0.5 if room.rules.fast_mode else 1.5)
        else:
            room.phase_deadline = None
        cues.append(vs.cue_role_reveal(room))

    def _reset_match_state(self, room: RoomState, now: float) -> None:
        room.day_number = 0
        room.night_number = 0
        room.phase_started_at = now
        room.phase_deadline = None
        room.phase_min_until = None
        room.paused = False
        room.paused_remaining = None
        room.is_ghost_phase = False

        room.witch_has_antidote = True
        room.witch_has_poison = True
        room.last_guard_target = None
        room.seer_history = []
        room.current_night = None
        room.pending_night_deaths = []
        room.deferred_dawn_deaths = []
        room.last_dawn_deaths = []

        room.sheriff_seat = None
        room.badge_swallowed = False
        room.sheriff_bomb_count = 0
        room.sheriff_resume_next_day = False
        room.sheriff_candidates = []
        room.sheriff_ever_ran = set()
        room.sheriff_signup_choices = {}
        room.sheriff_pk_candidates = []

        room.speech_direction = None
        room.speech_queue = []
        room.current_speaker = None
        room.current_votes = {}
        room.day_pk_candidates = []
        room.vote_history = []

        room.pending_triggers = []
        room.active_trigger = None
        room.after_triggers_phase = None
        room.trigger_seq = 0

        room.last_idiot_reveal_seat = None
        room.winner = None
        room.win_reason = None
        room.public_log = []
        room.replay_log = []
        room.log_seq = 0
        room.last_voice_cue = None

    # ------------------------------------------------------------------
    # ROLE_REVEAL
    # ------------------------------------------------------------------

    def _all_seated_confirmed(self, room: RoomState) -> bool:
        seated = room.seated_players()
        return bool(seated) and all(p.role_confirmed for p in seated)

    def _act_confirm_role(
        self,
        room: RoomState,
        player: PlayerState,
        now: float,
        cues: List[VoiceCue],
    ) -> None:
        if room.phase != Phase.ROLE_REVEAL:
            raise EngineError("invalid_phase", "当前不在查看底牌阶段")
        if player.seat is None:
            raise EngineError("not_seated", "旁观者无需确认身份")
        player.role_confirmed = True
        if self._all_seated_confirmed(room):
            self._enter_night_start(room, now, cues)

    # ------------------------------------------------------------------
    # Night cycle & Ghost-Phase Masking
    # ------------------------------------------------------------------

    def _enter_night_start(
        self,
        room: RoomState,
        now: float,
        cues: List[VoiceCue],
    ) -> None:
        room.night_number += 1
        room.day_number = room.night_number
        room.current_night = NightState(night_number=room.night_number)
        room.is_ghost_phase = False
        room.phase = Phase.NIGHT_START
        room.phase_started_at = now
        room.phase_min_until = None
        room.phase_deadline = now + (1.5 if room.rules.fast_mode else 4.0)
        room.current_speaker = None
        room.speech_queue = []
        room.current_votes = {}
        room.last_idiot_reveal_seat = None

        self._add_public_log(room, "system", f"第 {room.night_number} 夜降临，天黑请闭眼。", now=now)
        cues.append(vs.cue_night_start(room))

    def _find_next_night_phase(
        self, room: RoomState, after_phase: Phase
    ) -> Optional[Tuple[Phase, bool]]:
        """Return ``(next_phase, is_ghost_phase)`` or ``None`` if night ends."""
        started = after_phase == Phase.NIGHT_START
        for cand_phase, cand_role in _NIGHT_SEQUENCE:
            if not started:
                if cand_phase == after_phase:
                    started = True
                continue

            if cand_role is None:
                # NIGHT_WOLF
                if not room.has_any_wolf_in_board():
                    continue
                alive_actors = [p for p in room.alive_players() if is_wolf_role(p.role)]
            else:
                if not room.has_role_in_board(cand_role):
                    continue
                alive_actors = room.find_role_players(cand_role, alive_only=True)

            if alive_actors:
                return cand_phase, False
            if room.rules.ghost_phase_mask:
                return cand_phase, True
            # ghost_phase_mask disabled -> skip dead role phase
        return None

    def _advance_after_night_phase(
        self,
        room: RoomState,
        completed_phase: Phase,
        now: float,
        cues: List[VoiceCue],
    ) -> None:
        nxt = self._find_next_night_phase(room, completed_phase)
        if nxt is None:
            self._finish_night(room, now, cues)
            return
        next_phase, is_ghost = nxt
        self._enter_night_role_phase(room, next_phase, is_ghost, now, cues)

    def _enter_night_role_phase(
        self,
        room: RoomState,
        phase: Phase,
        is_ghost: bool,
        now: float,
        cues: List[VoiceCue],
    ) -> None:
        room.phase = phase
        room.is_ghost_phase = is_ghost
        room.phase_started_at = now

        if is_ghost:
            wait = (
                self.rng.uniform(2.0, 3.0)
                if room.rules.fast_mode
                else self.rng.uniform(8.0, 14.0)
            )
            room.phase_deadline = now + wait
            room.phase_min_until = room.phase_deadline
        else:
            if room.rules.fast_mode:
                timeout = 2.0 if phase == Phase.NIGHT_HUNTER_STATUS else 4.0
                min_hold = 0.5
            else:
                if phase == Phase.NIGHT_HUNTER_STATUS:
                    timeout = float(min(8, room.rules.night_action_seconds))
                    min_hold = 3.0 if room.rules.ghost_phase_mask else 1.0
                else:
                    timeout = float(room.rules.night_action_seconds)
                    min_hold = 6.0 if room.rules.ghost_phase_mask else 1.0
            room.phase_deadline = now + timeout
            room.phase_min_until = now + min(min_hold, timeout)

            if phase == Phase.NIGHT_HUNTER_STATUS and room.current_night is not None:
                hunters = room.find_role_players(Role.HUNTER, alive_only=True)
                if hunters:
                    room.current_night.hunter_can_shoot = self._compute_tonight_hunter_can_shoot(
                        room, int(hunters[0].seat)  # type: ignore[arg-type]
                    )

        cues.append(vs.cue_night_wake(room, phase))

    def _compute_tonight_hunter_can_shoot(self, room: RoomState, hunter_seat: int) -> bool:
        night = room.current_night
        if night is None:
            return True
        poisoned = night.witch_poison_target == hunter_seat
        milk_pierced = (
            room.rules.guard_witch_conflict_kills
            and night.wolf_target == hunter_seat
            and night.guard_target == hunter_seat
            and night.witch_save
        )
        return not (poisoned or milk_pierced)

    def can_witch_save(self, room: RoomState, witch: PlayerState) -> bool:
        night = room.current_night
        if night is None or not room.witch_has_antidote or night.wolf_target is None:
            return False
        if night.wolf_target != witch.seat:
            return True
        if room.rules.witch_self_save == WitchSelfSave.ALWAYS.value:
            return True
        if room.rules.witch_self_save == WitchSelfSave.FIRST_NIGHT.value:
            return room.night_number == 1
        return False

    def _is_night_phase_submitted(self, room: RoomState) -> bool:
        night = room.current_night
        if night is None or room.is_ghost_phase:
            return False
        if room.phase == Phase.NIGHT_GUARD:
            return night.guard_submitted
        if room.phase == Phase.NIGHT_WOLF:
            alive_wolves = [p for p in room.alive_players() if is_wolf_role(p.role)]
            if not alive_wolves:
                return True
            if not all(int(w.seat) in night.wolf_locks for w in alive_wolves):  # type: ignore[arg-type]
                return False
            targets = {night.wolf_votes.get(int(w.seat)) for w in alive_wolves}  # type: ignore[arg-type]
            return len(targets) == 1
        if room.phase == Phase.NIGHT_WITCH:
            return night.witch_submitted
        if room.phase == Phase.NIGHT_SEER:
            return night.seer_acked
        if room.phase == Phase.NIGHT_HUNTER_STATUS:
            return night.hunter_acked
        return False

    def _act_night_action(
        self,
        room: RoomState,
        player: PlayerState,
        data: dict,
        now: float,
        cues: List[VoiceCue],
    ) -> None:
        if room.phase not in NIGHT_PHASES or room.phase == Phase.NIGHT_START:
            raise EngineError("invalid_phase", "当前不在夜间行动阶段")
        if room.is_ghost_phase:
            raise EngineError("not_your_turn", "当前无法执行夜间行动")
        if not player.alive or player.seat is None or player.role is None:
            raise EngineError("not_alive", "已出局玩家不能执行夜间行动")
        night = room.current_night
        if night is None:
            raise EngineError("invalid_state", "夜晚状态异常")

        action = str(data.get("action", ""))
        alive_seats = set(self._publicly_alive_seats(room))

        if room.phase == Phase.NIGHT_GUARD:
            if player.role != Role.GUARD or action != "guard":
                raise EngineError("not_your_turn", "当前仅守卫可执行守护行动")
            if night.guard_submitted:
                raise EngineError("already_submitted", "今晚已完成守护选择")
            raw_target = data.get("target_seat")
            if raw_target is None:
                night.guard_target = None
            else:
                target = self._parse_seat_int(raw_target)
                if target not in alive_seats:
                    raise EngineError("invalid_target", "只能守护存活玩家")
                if room.last_guard_target is not None and target == room.last_guard_target:
                    raise EngineError("consecutive_guard", "守卫不能连续两晚守护同一名玩家")
                night.guard_target = target
            night.guard_submitted = True

        elif room.phase == Phase.NIGHT_WOLF:
            if not is_wolf_role(player.role) or action != "wolf_kill":
                raise EngineError("not_your_turn", "当前仅存活狼人可执行击杀行动")
            raw_target = data.get("target_seat")
            target: Optional[int]
            if raw_target is None:
                target = None
            else:
                target = self._parse_seat_int(raw_target)
                if target not in alive_seats:
                    raise EngineError("invalid_target", "只能击杀存活玩家")
            seat = int(player.seat)
            night.wolf_votes[seat] = target
            if bool(data.get("lock", False)):
                night.wolf_locks.add(seat)
            else:
                night.wolf_locks.discard(seat)

        elif room.phase == Phase.NIGHT_WITCH:
            if player.role != Role.WITCH or action != "witch":
                raise EngineError("not_your_turn", "当前仅女巫可执行用药行动")
            if night.witch_submitted:
                raise EngineError("already_submitted", "今晚已完成用药选择")
            save = bool(data.get("save", False))
            raw_poison = data.get("poison_target")
            poison_target: Optional[int] = None
            if raw_poison is not None:
                poison_target = self._parse_seat_int(raw_poison)

            if save:
                if not room.witch_has_antidote:
                    raise EngineError("no_antidote", "解药已用完")
                if night.wolf_target is None:
                    raise EngineError("no_wolf_target", "今晚无人被刀，无法使用解药")
                if not self.can_witch_save(room, player):
                    if room.rules.witch_self_save == WitchSelfSave.NEVER.value:
                        raise EngineError("self_save_forbidden", "当前房规禁止女巫自救")
                    raise EngineError("self_save_forbidden", "女巫仅可在首夜自救")

            if poison_target is not None:
                if not room.witch_has_poison:
                    raise EngineError("no_poison", "毒药已用完")
                if poison_target not in alive_seats:
                    raise EngineError("invalid_target", "毒药只能对存活玩家使用")
                if poison_target == player.seat:
                    raise EngineError("invalid_target", "女巫不能毒杀自己")

            if save and poison_target is not None and not room.rules.witch_same_night_both:
                raise EngineError("double_potion_forbidden", "当前房规禁止女巫同一夜同时使用双药")

            night.witch_save = save
            night.witch_poison_target = poison_target
            night.witch_submitted = True

        elif room.phase == Phase.NIGHT_SEER:
            if player.role != Role.SEER or action not in ("seer_check", "seer_ack"):
                raise EngineError("not_your_turn", "当前仅预言家可执行查验行动")
            if action == "seer_check":
                if night.seer_result is not None:
                    raise EngineError("already_checked", "今晚已完成查验，不可重复查验")
                target = self._parse_seat_int(data.get("target_seat"))
                if target not in alive_seats:
                    raise EngineError("invalid_target", "只能查验存活玩家")
                if target == player.seat:
                    raise EngineError("invalid_target", "预言家不能查验自己")
                target_player = room.player_by_seat(target)
                assert target_player is not None and target_player.role is not None
                checked_team = role_team(target_player.role)
                rec = SeerCheckRecord(
                    night=room.night_number,
                    seat=target,
                    team=checked_team,
                )
                night.seer_target = target
                night.seer_result = rec
                room.seer_history.append(rec)
                self._record_replay(
                    room,
                    "seer_check",
                    f"预言家查验 {target} 号 -> {'狼人' if checked_team == Team.WOLF else '好人'}",
                    {"seat": target, "team": checked_team.value},
                    now,
                )
            else:
                night.seer_acked = True

        elif room.phase == Phase.NIGHT_HUNTER_STATUS:
            if player.role != Role.HUNTER or action != "hunter_ack":
                raise EngineError("not_your_turn", "当前仅猎人可确认状态")
            night.hunter_acked = True

        # Close early if anti-leak min hold already passed
        if self._is_night_phase_submitted(room) and (
            room.phase_min_until is None or now >= room.phase_min_until
        ):
            self._close_night_role_phase(room, now, cues)

    def _close_night_role_phase(
        self,
        room: RoomState,
        now: float,
        cues: List[VoiceCue],
    ) -> None:
        closed_phase = room.phase
        night = room.current_night

        if not room.is_ghost_phase and night is not None:
            if closed_phase == Phase.NIGHT_GUARD:
                room.last_guard_target = night.guard_target
                self._record_replay(
                    room,
                    "guard",
                    f"守卫守护 {night.guard_target} 号"
                    if night.guard_target is not None
                    else "守卫选择空守",
                    {"target_seat": night.guard_target},
                    now,
                )
            elif closed_phase == Phase.NIGHT_WOLF:
                night.wolf_target = self._resolve_wolf_target(room, night)
                self._record_replay(
                    room,
                    "wolf_kill",
                    f"狼人击杀 {night.wolf_target} 号"
                    if night.wolf_target is not None
                    else "狼人选择空刀",
                    {
                        "target_seat": night.wolf_target,
                        "votes": {str(k): v for k, v in sorted(night.wolf_votes.items())},
                    },
                    now,
                )
            elif closed_phase == Phase.NIGHT_WITCH:
                if night.witch_save and night.wolf_target is not None and room.witch_has_antidote:
                    room.witch_has_antidote = False
                    night.witch_saved_seat = night.wolf_target
                    self._record_replay(
                        room,
                        "witch_save",
                        f"女巫使用解药救了 {night.wolf_target} 号",
                        {"target_seat": night.wolf_target},
                        now,
                    )
                if night.witch_poison_target is not None and room.witch_has_poison:
                    room.witch_has_poison = False
                    self._record_replay(
                        room,
                        "witch_poison",
                        f"女巫使用毒药毒杀了 {night.witch_poison_target} 号",
                        {"target_seat": night.witch_poison_target},
                        now,
                    )

        cues.append(vs.cue_night_sleep(room, closed_phase))
        room.is_ghost_phase = False
        self._advance_after_night_phase(room, closed_phase, now, cues)

    def _resolve_wolf_target(self, room: RoomState, night: NightState) -> Optional[int]:
        alive_wolf_seats = [int(p.seat) for p in room.alive_players() if is_wolf_role(p.role)]
        valid_votes = [
            (seat, night.wolf_votes[seat])
            for seat in sorted(alive_wolf_seats)
            if seat in night.wolf_votes
        ]
        if not valid_votes:
            return None

        counts: Dict[Optional[int], int] = {}
        first_voter: Dict[Optional[int], int] = {}
        for voter_seat, target in valid_votes:
            counts[target] = counts.get(target, 0) + 1
            if target not in first_voter:
                first_voter[target] = voter_seat

        max_count = max(counts.values())
        tied = [target for target, cnt in counts.items() if cnt == max_count]
        tied.sort(key=lambda t: first_voter[t])
        return tied[0]

    def resolve_night_deaths(self, room: RoomState) -> List[DeathRecord]:
        """Pure night resolution implementing all 12 cases of CONTRACT.md Section 5.3."""
        night = room.current_night
        if night is None:
            return []

        deaths: List[DeathRecord] = []
        for player in room.alive_players():
            seat = int(player.seat)  # type: ignore[arg-type]
            w = night.wolf_target == seat
            g = night.guard_target == seat
            s = night.witch_save and night.wolf_target == seat
            p = night.witch_poison_target == seat

            cause: Optional[DeathCause] = None
            if p:
                cause = DeathCause.WITCH_POISON
            elif w:
                if g and s:
                    if room.rules.guard_witch_conflict_kills:
                        cause = DeathCause.MILK_PIERCE
                elif not g and not s:
                    cause = DeathCause.WOLF_KILL

            if cause is not None:
                deaths.append(
                    DeathRecord(
                        seat=seat,
                        cause=cause,
                        night_or_day=room.night_number,
                        phase=Phase.DAWN_ANNOUNCE,
                    )
                )
        return deaths

    def _finish_night(self, room: RoomState, now: float, cues: List[VoiceCue]) -> None:
        deaths = self.resolve_night_deaths(room)
        if room.current_night is not None:
            room.current_night.resolved_deaths = list(deaths)

        self._record_replay(
            room,
            "night_resolve",
            f"第 {room.night_number} 夜结算："
            + (
                "、".join(f"{d.seat}号({d.cause.value})" for d in deaths)
                if deaths
                else "平安夜"
            ),
            {"deaths": [d.to_dict() for d in deaths]},
            now,
        )

        # Day 1 Sheriff Election runs BEFORE DAWN_ANNOUNCE!
        if (
            room.day_number == 1
            and room.rules.sheriff_enabled
            and not room.badge_swallowed
            and room.sheriff_seat is None
        ):
            room.pending_night_deaths = list(deaths)
            self._enter_sheriff_signup(room, now, cues, resumed=False)
            return

        # Day 2+ or Sheriff disabled -> merge deferred + tonight's deaths into DAWN_ANNOUNCE
        merged = self._merge_death_records(room.deferred_dawn_deaths, deaths)
        room.deferred_dawn_deaths = []
        self._enter_dawn_announce(room, merged, now, cues, already_morning=False)

    def _merge_death_records(
        self, first: Sequence[DeathRecord], second: Sequence[DeathRecord]
    ) -> List[DeathRecord]:
        by_seat: Dict[int, DeathRecord] = {}
        for rec in list(first) + list(second):
            if rec.seat not in by_seat:
                by_seat[rec.seat] = rec
        return [by_seat[s] for s in sorted(by_seat.keys())]

    # ------------------------------------------------------------------
    # Sheriff Election (Day 1 pre-dawn OR Day 2 resumed after 1st bomb)
    # ------------------------------------------------------------------

    def _enter_sheriff_signup(
        self,
        room: RoomState,
        now: float,
        cues: List[VoiceCue],
        *,
        resumed: bool,
    ) -> None:
        room.phase = Phase.SHERIFF_SIGNUP
        room.phase_started_at = now
        room.phase_min_until = None
        room.phase_deadline = now + (4.0 if room.rules.fast_mode else 15.0)
        room.sheriff_candidates = []
        room.sheriff_ever_ran = set()
        room.sheriff_signup_choices = {}
        room.sheriff_pk_candidates = []
        room.current_votes = {}
        room.speech_queue = []
        room.current_speaker = None

        self._add_public_log(
            room,
            "sheriff",
            "继续警长竞选上警阶段。" if resumed else "第 1 天警长竞选上警开始。",
            now=now,
        )
        cues.append(vs.cue_sheriff_signup(room, resumed=resumed))

    def _act_sheriff_signup(
        self,
        room: RoomState,
        player: PlayerState,
        data: dict,
        now: float,
        cues: List[VoiceCue],
    ) -> None:
        if room.phase != Phase.SHERIFF_SIGNUP:
            raise EngineError("invalid_phase", "当前不在上警报名阶段")
        if not player.alive or player.seat is None:
            raise EngineError("not_alive", "已出局玩家不能参与上警")
        run = bool(data.get("run", True))
        room.sheriff_signup_choices[int(player.seat)] = run
        room.sheriff_candidates = sorted(
            s for s, flag in room.sheriff_signup_choices.items() if flag
        )
        alive_seats = room.alive_seats()
        if all(s in room.sheriff_signup_choices for s in alive_seats):
            self._close_sheriff_signup(room, now, cues)

    def _close_sheriff_signup(
        self, room: RoomState, now: float, cues: List[VoiceCue]
    ) -> None:
        alive_set = set(room.alive_seats())
        candidates = sorted(
            s for s, flag in room.sheriff_signup_choices.items() if flag and s in alive_set
        )
        room.sheriff_candidates = candidates
        room.sheriff_ever_ran = set(candidates)

        if len(candidates) == 0:
            room.badge_swallowed = True
            self._add_public_log(room, "sheriff", "无人上警，本局警徽流失。", now=now)
            cues.append(vs.cue_sheriff_no_candidates(room))
            self._finish_sheriff_election(room, now, cues)
            return

        if len(candidates) == 1:
            winner = candidates[0]
            room.sheriff_seat = winner
            self._add_public_log(
                room, "sheriff", f"仅 {winner} 号上警，直接当选警长。", seats=[winner], now=now
            )
            self._record_replay(
                room, "sheriff_elected", f"{winner} 号直接当选警长", {"seat": winner}, now
            )
            cues.append(vs.cue_sheriff_auto_elected(room, winner))
            self._finish_sheriff_election(room, now, cues)
            return

        if len(candidates) >= len(alive_set):
            room.badge_swallowed = True
            self._add_public_log(
                room, "sheriff", "所有玩家均上警，警下无人投票，本局警徽流失。", now=now
            )
            cues.append(vs.cue_sheriff_all_ran(room))
            self._finish_sheriff_election(room, now, cues)
            return

        # Random starting seat clockwise order through candidates
        n = room.total_players
        start = self.rng.randint(1, n)
        ordered = sorted(candidates, key=lambda s: (s - start) % n)
        room.speech_queue = ordered
        room.current_speaker = ordered[0]
        room.phase = Phase.SHERIFF_SPEECH
        room.phase_started_at = now
        room.phase_deadline = self._speech_deadline(room, now)

        self._add_public_log(
            room,
            "sheriff",
            f"上警玩家：{vs.format_seats_zh(candidates)}；发言顺序由 {ordered[0]} 号开始。",
            seats=candidates,
            now=now,
        )
        cues.append(vs.cue_sheriff_speech_start(room, candidates, ordered[0]))

    def _act_sheriff_withdraw(
        self,
        room: RoomState,
        player: PlayerState,
        now: float,
        cues: List[VoiceCue],
    ) -> None:
        if room.phase != Phase.SHERIFF_SPEECH:
            raise EngineError("invalid_phase", "仅可在警上发言阶段退水")
        if player.seat is None or player.seat not in room.sheriff_candidates:
            raise EngineError("not_candidate", "你不是当前在竞选的警上玩家")

        seat = int(player.seat)
        was_current = room.current_speaker == seat
        room.sheriff_candidates = [s for s in room.sheriff_candidates if s != seat]
        # CRITICAL: seat REMAINS in room.sheriff_ever_ran so they cannot vote!
        if seat in room.speech_queue:
            idx = room.speech_queue.index(seat)
            room.speech_queue.pop(idx)
        else:
            idx = -1

        self._add_public_log(
            room, "sheriff", f"{seat} 号玩家退水（放弃竞选且本轮无投票权）。", seats=[seat], now=now
        )
        cues.append(vs.cue_sheriff_withdraw(room, seat))

        if len(room.sheriff_candidates) == 0:
            room.badge_swallowed = True
            self._add_public_log(room, "sheriff", "警上全部退水，本局警徽流失。", now=now)
            cues.append(vs.cue_sheriff_badge_lost(room, "警上全部退水"))
            self._finish_sheriff_election(room, now, cues)
            return

        if len(room.sheriff_candidates) == 1:
            winner = room.sheriff_candidates[0]
            room.sheriff_seat = winner
            self._add_public_log(
                room, "sheriff", f"其余候选人退水，{winner} 号自动当选警长。", seats=[winner], now=now
            )
            self._record_replay(
                room, "sheriff_elected", f"{winner} 号自动当选警长", {"seat": winner}, now
            )
            cues.append(vs.cue_sheriff_auto_elected(room, winner))
            self._finish_sheriff_election(room, now, cues)
            return

        if was_current:
            if idx < len(room.speech_queue):
                room.current_speaker = room.speech_queue[idx]
                room.phase_started_at = now
                room.phase_deadline = self._speech_deadline(room, now)
                cues.append(vs.cue_speaker_turn(room, room.current_speaker))
            else:
                self._enter_sheriff_vote(room, now, cues, is_pk=False)

    def _enter_sheriff_vote(
        self, room: RoomState, now: float, cues: List[VoiceCue], *, is_pk: bool
    ) -> None:
        candidates = room.sheriff_pk_candidates if is_pk else room.sheriff_candidates
        if not is_pk:
            if len(candidates) == 0:
                room.badge_swallowed = True
                cues.append(vs.cue_sheriff_badge_lost(room, "无警长候选人"))
                self._finish_sheriff_election(room, now, cues)
                return
            if len(candidates) == 1:
                winner = candidates[0]
                room.sheriff_seat = winner
                self._add_public_log(
                    room, "sheriff", f"{winner} 号直接当选警长。", seats=[winner], now=now
                )
                self._record_replay(
                    room, "sheriff_elected", f"{winner} 号当选警长", {"seat": winner}, now
                )
                cues.append(vs.cue_sheriff_auto_elected(room, winner))
                self._finish_sheriff_election(room, now, cues)
                return

        eligible_voters = [s for s in room.alive_seats() if s not in room.sheriff_ever_ran]
        if not eligible_voters:
            room.badge_swallowed = True
            self._add_public_log(
                room, "sheriff", "所有玩家均上警，警下无人投票，本局警徽流失。", now=now
            )
            cues.append(vs.cue_sheriff_all_ran(room))
            self._finish_sheriff_election(room, now, cues)
            return

        room.phase = Phase.SHERIFF_PK_VOTE if is_pk else Phase.SHERIFF_VOTE
        room.phase_started_at = now
        room.phase_deadline = now + (4.0 if room.rules.fast_mode else 20.0)
        room.current_speaker = None
        room.speech_queue = []
        room.current_votes = {}
        cues.append(vs.cue_sheriff_vote(room, is_pk=is_pk))

    def _act_sheriff_vote(
        self,
        room: RoomState,
        player: PlayerState,
        data: dict,
        now: float,
        cues: List[VoiceCue],
    ) -> None:
        if room.phase not in (Phase.SHERIFF_VOTE, Phase.SHERIFF_PK_VOTE):
            raise EngineError("invalid_phase", "当前不在警长投票阶段")
        if not player.alive or player.seat is None:
            raise EngineError("not_alive", "已出局玩家不能投票")
        seat = int(player.seat)
        if seat in room.sheriff_ever_ran:
            raise EngineError("no_vote_right", "上警及退水玩家本轮没有投票权")

        valid_targets = (
            set(room.sheriff_candidates)
            if room.phase == Phase.SHERIFF_VOTE
            else set(room.sheriff_pk_candidates)
        )
        raw_target = data.get("target_seat")
        target: Optional[int]
        if raw_target is None:
            target = None
        else:
            target = self._parse_seat_int(raw_target)
            if target not in valid_targets:
                raise EngineError("invalid_target", "只能投票给当前警长候选人或弃票")

        room.current_votes[seat] = target
        eligible_voters = [s for s in room.alive_seats() if s not in room.sheriff_ever_ran]
        if all(s in room.current_votes for s in eligible_voters):
            self._close_sheriff_vote(room, now, cues)

    def _close_sheriff_vote(
        self, room: RoomState, now: float, cues: List[VoiceCue]
    ) -> None:
        is_pk = room.phase == Phase.SHERIFF_PK_VOTE
        eligible_voters = [s for s in room.alive_seats() if s not in room.sheriff_ever_ran]
        votes: Dict[int, Optional[int]] = {
            s: room.current_votes.get(s, None) for s in eligible_voters
        }
        weights: Dict[int, float] = {s: 1.0 for s in eligible_voters}
        tallies: Dict[int, float] = {}
        for voter, target in votes.items():
            if target is not None:
                tallies[target] = round(tallies.get(target, 0.0) + weights[voter], 2)

        if not tallies:
            outcome = "badge_lost"
            winners: List[int] = []
        else:
            max_v = max(tallies.values())
            winners = sorted(t for t, v in tallies.items() if abs(v - max_v) < 1e-6)
            if len(winners) == 1:
                outcome = "elected"
            else:
                outcome = "badge_lost" if is_pk else "tie_pk"

        rec = VoteRecord(
            day=room.day_number,
            phase=room.phase,
            round_label="警长PK投票" if is_pk else "警长投票",
            votes=votes,
            weights=weights,
            tallies=tallies,
            outcome=outcome,
            winner_seats=winners,
        )
        room.vote_history.append(rec)
        self._record_replay(room, "vote", rec.round_label, rec.to_dict(), now)
        room.current_votes = {}

        if outcome == "elected":
            winner = winners[0]
            room.sheriff_seat = winner
            self._add_public_log(
                room, "sheriff", f"{winner} 号玩家当选警长！", seats=[winner], now=now
            )
            self._record_replay(
                room, "sheriff_elected", f"{winner} 号当选警长", {"seat": winner}, now
            )
            cues.append(vs.cue_sheriff_elected(room, winner))
            self._finish_sheriff_election(room, now, cues)
            return

        if outcome == "tie_pk":
            room.sheriff_pk_candidates = list(winners)
            room.speech_queue = list(winners)
            room.current_speaker = winners[0]
            room.phase = Phase.SHERIFF_PK_SPEECH
            room.phase_started_at = now
            room.phase_deadline = self._speech_deadline(room, now)
            self._add_public_log(
                room,
                "sheriff",
                f"{vs.format_seats_zh(winners)} 平票，进入警长 PK 发言。",
                seats=winners,
                now=now,
            )
            cues.append(vs.cue_sheriff_pk(room, winners, winners[0]))
            return

        reason = "警长PK再次平票" if (is_pk and tallies) else "全部弃票"
        room.badge_swallowed = True
        self._add_public_log(room, "sheriff", f"{reason}，本局警徽流失。", now=now)
        cues.append(vs.cue_sheriff_badge_lost(room, reason))
        self._finish_sheriff_election(room, now, cues)

    def _finish_sheriff_election(
        self, room: RoomState, now: float, cues: List[VoiceCue]
    ) -> None:
        room.sheriff_candidates = []
        room.sheriff_pk_candidates = []
        room.sheriff_signup_choices = {}
        room.speech_queue = []
        room.current_speaker = None
        room.current_votes = {}

        if room.day_number == 1:
            # Day 1 Sheriff Election ran BEFORE DAWN_ANNOUNCE -> announce Night 1 now!
            pending = list(room.pending_night_deaths)
            room.pending_night_deaths = []
            self._enter_dawn_announce(room, pending, now, cues, already_morning=True)
        else:
            # Day 2 resumed Sheriff Election ran AFTER DAWN_ANNOUNCE -> go to Day speech!
            self._enter_day_order_select(room, now, cues)

    # ------------------------------------------------------------------
    # DAWN_ANNOUNCE & FIFO Trigger Queue
    # ------------------------------------------------------------------

    def _enter_dawn_announce(
        self,
        room: RoomState,
        deaths: List[DeathRecord],
        now: float,
        cues: List[VoiceCue],
        *,
        already_morning: bool,
    ) -> None:
        ordered_deaths = sorted(deaths, key=lambda d: d.seat)
        dead_seats: List[int] = []

        for rec in ordered_deaths:
            player = room.player_by_seat(rec.seat)
            if player is None:
                continue
            if player.alive:
                player.alive = False
                player.death_cause = rec.cause
                player.death_phase = Phase.DAWN_ANNOUNCE
            # Always align death_day to the dawn announcement day so deferred N1
            # and N2 deaths remain indistinguishable publicly before GAME_OVER.
            player.death_day = room.day_number
            dead_seats.append(rec.seat)

        room.last_dawn_deaths = list(dead_seats)
        room.phase = Phase.DAWN_ANNOUNCE
        room.phase_started_at = now
        room.phase_min_until = None
        room.phase_deadline = now + (1.5 if room.rules.fast_mode else 3.5)

        if dead_seats:
            self._add_public_log(
                room,
                "dawn",
                f"第 {room.day_number} 天天亮，昨晚死亡：{vs.format_seats_zh(dead_seats)}。",
                seats=dead_seats,
                now=now,
            )
        else:
            self._add_public_log(
                room,
                "dawn",
                f"第 {room.day_number} 天天亮，昨晚是平安夜。",
                now=now,
            )

        cues.append(vs.cue_dawn_announce(room, dead_seats, already_morning=already_morning))

        # Enqueue triggers for dawn deaths
        for rec in ordered_deaths:
            player = room.player_by_seat(rec.seat)
            if player is None or player.role is None:
                continue
            if player.role == Role.HUNTER and can_hunter_shoot_for_cause(rec.cause):
                self._enqueue_trigger(
                    room, TriggerKind.HUNTER_SHOOT, rec.seat, Role.HUNTER, rec.cause
                )
            elif player.role == Role.WOLF_KING and can_wolf_king_shoot_for_cause(rec.cause):
                self._enqueue_trigger(
                    room, TriggerKind.HUNTER_SHOOT, rec.seat, Role.WOLF_KING, rec.cause
                )
            if room.sheriff_seat == rec.seat:
                self._enqueue_trigger(
                    room, TriggerKind.BADGE_TRANSFER, rec.seat, player.role, rec.cause
                )
            if (
                room.day_number == 1
                and room.rules.first_night_last_words
                and rec.night_or_day == 1
            ):
                self._enqueue_trigger(
                    room, TriggerKind.LAST_WORDS, rec.seat, player.role, rec.cause
                )

        if (
            room.sheriff_resume_next_day
            and not room.badge_swallowed
            and room.sheriff_seat is None
        ):
            room.after_triggers_phase = Phase.SHERIFF_SIGNUP
        else:
            room.after_triggers_phase = Phase.DAY_ORDER_SELECT

    def _enqueue_trigger(
        self,
        room: RoomState,
        kind: TriggerKind,
        actor_seat: int,
        actor_role: Role,
        source_cause: DeathCause,
    ) -> PendingTrigger:
        room.trigger_seq += 1
        trig = PendingTrigger(
            trigger_id=f"trig_{room.trigger_seq}",
            kind=kind,
            actor_seat=actor_seat,
            actor_role=actor_role,
            source_cause=source_cause,
            created_seq=room.trigger_seq,
        )
        room.pending_triggers.append(trig)
        return trig

    def _advance_triggers(
        self, room: RoomState, now: float, cues: List[VoiceCue]
    ) -> None:
        room.pending_triggers.sort(key=lambda t: t.sort_key())

        # Step 1: Drain lethal triggers BEFORE checking victory
        if room.pending_triggers and room.pending_triggers[0].kind in LETHAL_TRIGGER_KINDS:
            trig = room.pending_triggers.pop(0)
            room.active_trigger = trig
            if trig.kind == TriggerKind.WHITE_WOLF_DRAG:
                self._enter_white_wolf_drag(room, trig, now, cues)
            else:
                self._enter_hunter_shoot(room, trig, now, cues)
            return

        # Step 1.5: If bombing during Day 1 Sheriff Election deferred Night 1 deaths,
        # silently apply them now (after WWK drag so valid_targets didn't leak!) before win check.
        if room.after_triggers_phase == Phase.NIGHT_START and room.pending_night_deaths:
            self._apply_and_defer_pending_night_deaths(room)
            # Edge case: in a 1-god custom board where N1 killed Hunter (last god),
            # let Hunter shoot before declaring wolf win!
            if self._would_wolf_win_now(room):
                promoted = self._promote_deferred_hunter_triggers(room)
                if promoted:
                    self._advance_triggers(room, now, cues)
                    return

        # Step 2: Check victory now that no lethal triggers remain
        winner_info = self._check_win(room)
        if winner_info is not None:
            winner, reason = winner_info
            room.pending_triggers.clear()
            room.active_trigger = None
            room.after_triggers_phase = None
            self._enter_game_over(room, winner, reason, now, cues)
            return

        # Step 3: Drain non-lethal triggers (BADGE_TRANSFER -> LAST_WORDS)
        while room.pending_triggers:
            trig = room.pending_triggers.pop(0)
            if trig.kind == TriggerKind.BADGE_TRANSFER:
                if room.sheriff_seat != trig.actor_seat:
                    continue
                room.active_trigger = trig
                self._enter_badge_transfer(room, trig, now, cues)
                return
            if trig.kind == TriggerKind.LAST_WORDS:
                room.active_trigger = trig
                self._enter_last_words(room, trig, now, cues)
                return

        # Step 4: All triggers drained -> transition to after_triggers_phase
        room.active_trigger = None
        next_phase = room.after_triggers_phase or Phase.NIGHT_START
        room.after_triggers_phase = None

        if next_phase == Phase.SHERIFF_SIGNUP:
            room.sheriff_resume_next_day = False
            self._enter_sheriff_signup(room, now, cues, resumed=True)
        elif next_phase == Phase.DAY_ORDER_SELECT:
            self._enter_day_order_select(room, now, cues)
        elif next_phase == Phase.NIGHT_START:
            self._enter_night_start(room, now, cues)
        else:
            room.phase = next_phase

    def _apply_and_defer_pending_night_deaths(self, room: RoomState) -> None:
        for rec in room.pending_night_deaths:
            player = room.player_by_seat(rec.seat)
            if player is not None and player.alive:
                player.alive = False
                player.death_day = rec.night_or_day
                player.death_cause = rec.cause
                player.death_phase = Phase.DAWN_ANNOUNCE
            room.deferred_dawn_deaths.append(rec)
        room.pending_night_deaths = []

    def _would_wolf_win_now(self, room: RoomState) -> bool:
        info = self._check_win(room)
        return info is not None and info[0] == Team.WOLF

    def _promote_deferred_hunter_triggers(self, room: RoomState) -> bool:
        promoted = False
        remaining: List[DeathRecord] = []
        for rec in room.deferred_dawn_deaths:
            player = room.player_by_seat(rec.seat)
            if (
                player is not None
                and player.role == Role.HUNTER
                and can_hunter_shoot_for_cause(rec.cause)
            ):
                self._enqueue_trigger(
                    room, TriggerKind.HUNTER_SHOOT, rec.seat, Role.HUNTER, rec.cause
                )
                promoted = True
            else:
                remaining.append(rec)
        room.deferred_dawn_deaths = remaining
        return promoted

    def _enter_white_wolf_drag(
        self,
        room: RoomState,
        trig: PendingTrigger,
        now: float,
        cues: List[VoiceCue],
    ) -> None:
        if not room.alive_seats():
            self._advance_triggers(room, now, cues)
            return
        room.phase = Phase.WHITE_WOLF_DRAG
        room.phase_started_at = now
        room.phase_deadline = now + (4.0 if room.rules.fast_mode else 15.0)
        # Voice cue was already emitted by _act_wolf_bomb

    def _enter_hunter_shoot(
        self,
        room: RoomState,
        trig: PendingTrigger,
        now: float,
        cues: List[VoiceCue],
    ) -> None:
        actor = room.player_by_seat(trig.actor_seat)
        if actor is not None:
            actor.revealed_role = trig.actor_role
        if not room.alive_seats():
            self._advance_triggers(room, now, cues)
            return
        room.phase = Phase.HUNTER_SHOOT
        room.phase_started_at = now
        room.phase_deadline = now + (4.0 if room.rules.fast_mode else 15.0)
        label = "猎人" if trig.actor_role == Role.HUNTER else "黑狼王"
        self._add_public_log(
            room,
            "skill",
            f"{label} {trig.actor_seat} 号触发开枪技能。",
            seats=[trig.actor_seat],
            now=now,
        )
        cues.append(vs.cue_shoot_prompt(room, trig.actor_seat, trig.actor_role))

    def _enter_badge_transfer(
        self,
        room: RoomState,
        trig: PendingTrigger,
        now: float,
        cues: List[VoiceCue],
    ) -> None:
        valid = [p.seat for p in room.alive_players() if p.can_vote]
        if not valid:
            self._resolve_badge_transfer(room, None, now, cues)
            return
        room.phase = Phase.BADGE_TRANSFER
        room.phase_started_at = now
        room.phase_deadline = now + (4.0 if room.rules.fast_mode else 15.0)
        cues.append(vs.cue_badge_transfer_prompt(room, trig.actor_seat))

    def _enter_last_words(
        self,
        room: RoomState,
        trig: PendingTrigger,
        now: float,
        cues: List[VoiceCue],
    ) -> None:
        room.phase = Phase.LAST_WORDS
        room.phase_started_at = now
        room.current_speaker = trig.actor_seat
        room.phase_deadline = self._speech_deadline(room, now)
        self._add_public_log(
            room,
            "system",
            f"{trig.actor_seat} 号玩家发表遗言。",
            seats=[trig.actor_seat],
            now=now,
        )
        cues.append(vs.cue_last_words(room, trig.actor_seat))

    def _act_trigger_action(
        self,
        room: RoomState,
        player: PlayerState,
        data: dict,
        now: float,
        cues: List[VoiceCue],
    ) -> None:
        action = str(data.get("action", ""))

        if room.phase == Phase.IDIOT_REVEAL:
            if action != "ack":
                raise EngineError("invalid_action", "当前阶段仅支持确认继续")
            if player.seat != room.last_idiot_reveal_seat and not player.is_host:
                raise EngineError("not_your_turn", "仅白痴本人或房主可跳过翻牌提示")
            self._enter_night_start(room, now, cues)
            return

        trig = room.active_trigger
        if trig is None:
            raise EngineError("invalid_phase", "当前没有待处理的触发技能")
        if player.seat != trig.actor_seat:
            raise EngineError("not_your_turn", "当前不是你的技能操作回合")

        if room.phase == Phase.BADGE_TRANSFER:
            if action != "badge_transfer":
                raise EngineError("invalid_action", "当前阶段需要移交或撕毁警徽")
            raw_target = data.get("target_seat")
            target = None if raw_target is None else self._parse_seat_int(raw_target)
            if target is not None:
                valid = {p.seat for p in room.alive_players() if p.can_vote}
                if target not in valid:
                    raise EngineError("invalid_target", "警徽只能移交给存活且有投票权的玩家")
            self._resolve_badge_transfer(room, target, now, cues)
            return

        if room.phase == Phase.HUNTER_SHOOT:
            if action != "shoot":
                raise EngineError("invalid_action", "当前阶段需要选择开枪目标或压枪不开")
            raw_target = data.get("target_seat")
            target = None if raw_target is None else self._parse_seat_int(raw_target)
            if target is not None and target not in set(room.alive_seats()):
                raise EngineError("invalid_target", "只能向存活玩家开枪")
            self._resolve_shoot(room, target, now, cues)
            return

        if room.phase == Phase.WHITE_WOLF_DRAG:
            if action != "white_wolf_drag":
                raise EngineError("invalid_action", "当前阶段需要选择白狼王带人目标")
            raw_target = data.get("target_seat")
            target = None if raw_target is None else self._parse_seat_int(raw_target)
            if target is not None and target not in set(room.alive_seats()):
                raise EngineError("invalid_target", "只能带走存活玩家")
            self._resolve_white_wolf_drag(room, target, now, cues)
            return

        if room.phase == Phase.LAST_WORDS:
            if action != "end_last_words":
                raise EngineError("invalid_action", "当前阶段仅支持结束遗言")
            room.current_speaker = None
            self._advance_triggers(room, now, cues)
            return

        raise EngineError("invalid_phase", "当前阶段不支持该触发操作")

    def _resolve_badge_transfer(
        self,
        room: RoomState,
        target_seat: Optional[int],
        now: float,
        cues: List[VoiceCue],
    ) -> None:
        trig = room.active_trigger
        actor_seat = trig.actor_seat if trig else (room.sheriff_seat or 0)
        if target_seat is None:
            room.sheriff_seat = None
            room.badge_swallowed = True
            self._add_public_log(
                room, "sheriff", f"{actor_seat} 号撕毁了警徽。", seats=[actor_seat], now=now
            )
            self._record_replay(
                room,
                "badge_transfer",
                f"{actor_seat} 号撕毁警徽",
                {"from": actor_seat, "to": None},
                now,
            )
        else:
            room.sheriff_seat = target_seat
            self._add_public_log(
                room,
                "sheriff",
                f"{actor_seat} 号将警徽移交给 {target_seat} 号。",
                seats=[actor_seat, target_seat],
                now=now,
            )
            self._record_replay(
                room,
                "badge_transfer",
                f"{actor_seat} 号将警徽移交给 {target_seat} 号",
                {"from": actor_seat, "to": target_seat},
                now,
            )
        cues.append(vs.cue_badge_transfer_result(room, actor_seat, target_seat))
        self._advance_triggers(room, now, cues)

    def _resolve_shoot(
        self,
        room: RoomState,
        target_seat: Optional[int],
        now: float,
        cues: List[VoiceCue],
    ) -> None:
        trig = room.active_trigger
        assert trig is not None
        actor_seat = trig.actor_seat
        actor_role = trig.actor_role
        cause = (
            DeathCause.HUNTER_SHOT if actor_role == Role.HUNTER else DeathCause.WOLF_KING_SHOT
        )
        replay_kind = "hunter_shoot" if actor_role == Role.HUNTER else "wolf_king_shoot"
        label = "猎人" if actor_role == Role.HUNTER else "黑狼王"

        if target_seat is None:
            self._add_public_log(
                room, "skill", f"{label} {actor_seat} 号选择不开枪。", seats=[actor_seat], now=now
            )
            self._record_replay(
                room,
                replay_kind,
                f"{label} {actor_seat} 号压枪不开",
                {"actor": actor_seat, "target": None},
                now,
            )
            cues.append(vs.cue_shoot_result(room, actor_seat, actor_role, None))
            self._advance_triggers(room, now, cues)
            return

        target = room.player_by_seat(target_seat)
        if target is not None and target.alive:
            target.alive = False
            target.death_day = room.day_number
            target.death_cause = cause
            target.death_phase = Phase.HUNTER_SHOOT
            # Remove from pending_night_deaths if somehow shot during Day 1 pre-dawn chain
            room.pending_night_deaths = [
                r for r in room.pending_night_deaths if r.seat != target_seat
            ]

            self._add_public_log(
                room,
                "skill",
                f"{label} {actor_seat} 号开枪带走了 {target_seat} 号！",
                seats=[actor_seat, target_seat],
                now=now,
            )
            self._record_replay(
                room,
                replay_kind,
                f"{label} {actor_seat} 号开枪带走 {target_seat} 号",
                {"actor": actor_seat, "target": target_seat},
                now,
            )
            cues.append(vs.cue_shoot_result(room, actor_seat, actor_role, target_seat))

            # Cascading triggers (e.g., Hunter shoots Wolf King or Wolf King shoots Hunter!)
            if target.role == Role.WOLF_KING and can_wolf_king_shoot_for_cause(cause):
                self._enqueue_trigger(
                    room, TriggerKind.HUNTER_SHOOT, target_seat, Role.WOLF_KING, cause
                )
            elif target.role == Role.HUNTER and can_hunter_shoot_for_cause(cause):
                self._enqueue_trigger(
                    room, TriggerKind.HUNTER_SHOOT, target_seat, Role.HUNTER, cause
                )
            if room.sheriff_seat == target_seat and target.role is not None:
                self._enqueue_trigger(
                    room, TriggerKind.BADGE_TRANSFER, target_seat, target.role, cause
                )

        self._advance_triggers(room, now, cues)

    def _resolve_white_wolf_drag(
        self,
        room: RoomState,
        target_seat: Optional[int],
        now: float,
        cues: List[VoiceCue],
    ) -> None:
        trig = room.active_trigger
        assert trig is not None
        actor_seat = trig.actor_seat

        if target_seat is None:
            self._add_public_log(
                room, "bomb", f"白狼王 {actor_seat} 号选择不带人。", seats=[actor_seat], now=now
            )
            self._record_replay(
                room,
                "white_wolf_drag",
                f"白狼王 {actor_seat} 号不带人",
                {"actor": actor_seat, "target": None},
                now,
            )
            cues.append(vs.cue_white_wolf_drag_result(room, actor_seat, None))
            self._advance_triggers(room, now, cues)
            return

        target = room.player_by_seat(target_seat)
        if target is not None and target.alive:
            # Check if target was poisoned on N1 (during Day 1 pre-dawn sheriff bomb)
            prior_pending = next(
                (r for r in room.pending_night_deaths if r.seat == target_seat), None
            )
            room.pending_night_deaths = [
                r for r in room.pending_night_deaths if r.seat != target_seat
            ]

            target.alive = False
            target.death_day = room.day_number
            target.death_cause = DeathCause.WHITE_WOLF_DRAG
            target.death_phase = Phase.WHITE_WOLF_DRAG

            self._add_public_log(
                room,
                "bomb",
                f"白狼王 {actor_seat} 号带走了 {target_seat} 号玩家！",
                seats=[actor_seat, target_seat],
                now=now,
            )
            self._record_replay(
                room,
                "white_wolf_drag",
                f"白狼王 {actor_seat} 号带走 {target_seat} 号",
                {"actor": actor_seat, "target": target_seat},
                now,
            )
            cues.append(vs.cue_white_wolf_drag_result(room, actor_seat, target_seat))

            suppressed_by_n1_poison = (
                prior_pending is not None
                and prior_pending.cause in (DeathCause.WITCH_POISON, DeathCause.MILK_PIERCE)
            )
            if (
                target.role == Role.HUNTER
                and can_hunter_shoot_for_cause(DeathCause.WHITE_WOLF_DRAG)
                and not suppressed_by_n1_poison
            ):
                self._enqueue_trigger(
                    room,
                    TriggerKind.HUNTER_SHOOT,
                    target_seat,
                    Role.HUNTER,
                    DeathCause.WHITE_WOLF_DRAG,
                )
            if room.sheriff_seat == target_seat and target.role is not None:
                self._enqueue_trigger(
                    room,
                    TriggerKind.BADGE_TRANSFER,
                    target_seat,
                    target.role,
                    DeathCause.WHITE_WOLF_DRAG,
                )

        self._advance_triggers(room, now, cues)

    # ------------------------------------------------------------------
    # Daytime discussion, speech, voting, wolf_bomb, Idiot
    # ------------------------------------------------------------------

    def _enter_day_order_select(
        self, room: RoomState, now: float, cues: List[VoiceCue]
    ) -> None:
        sheriff = (
            room.player_by_seat(room.sheriff_seat)
            if room.sheriff_seat is not None
            else None
        )
        if sheriff is not None and sheriff.alive:
            room.phase = Phase.DAY_ORDER_SELECT
            room.phase_started_at = now
            room.phase_deadline = now + (4.0 if room.rules.fast_mode else 15.0)
            room.current_speaker = None
            room.speech_queue = []
            cues.append(
                vs.cue_day_order_select(
                    room,
                    int(sheriff.seat),  # type: ignore[arg-type]
                    single_death=(len(room.last_dawn_deaths) == 1),
                )
            )
            return

        # No alive Sheriff -> deterministic clockwise speech order
        self._start_day_speech(room, SpeechDirection.CLOCKWISE, now, cues)

    def _build_day_speech_queue(
        self, room: RoomState, direction: SpeechDirection
    ) -> List[int]:
        alive_set = set(room.alive_seats())
        n = room.total_players
        if len(room.last_dawn_deaths) == 1:
            anchor = room.last_dawn_deaths[0]
        elif room.sheriff_seat is not None and room.sheriff_seat in alive_set:
            anchor = room.sheriff_seat
        else:
            anchor = ((max(room.day_number, 1) - 1) % n) + 1

        if direction == SpeechDirection.CLOCKWISE:
            raw = [((anchor - 1 + offset) % n) + 1 for offset in range(1, n + 1)]
        else:
            raw = [((anchor - 1 - offset) % n) + 1 for offset in range(1, n + 1)]

        queue = [s for s in raw if s in alive_set]
        if room.sheriff_seat is not None and room.sheriff_seat in queue:
            queue.remove(room.sheriff_seat)
            queue.append(room.sheriff_seat)
        return queue

    def _act_choose_order(
        self,
        room: RoomState,
        player: PlayerState,
        data: dict,
        now: float,
        cues: List[VoiceCue],
    ) -> None:
        if room.phase != Phase.DAY_ORDER_SELECT:
            raise EngineError("invalid_phase", "当前不在选择发言顺序阶段")
        if player.seat != room.sheriff_seat or not player.alive:
            raise EngineError("sheriff_only", "仅警长可选择白天发言顺序")
        raw_dir = str(data.get("direction", ""))
        try:
            direction = SpeechDirection(raw_dir)
        except ValueError as exc:
            raise EngineError("invalid_direction", "发言方向必须为 clockwise 或 counterclockwise") from exc
        self._start_day_speech(room, direction, now, cues)

    def _start_day_speech(
        self,
        room: RoomState,
        direction: SpeechDirection,
        now: float,
        cues: List[VoiceCue],
    ) -> None:
        queue = self._build_day_speech_queue(room, direction)
        room.speech_direction = direction
        room.speech_queue = queue
        if not queue:
            self._enter_day_vote(room, now, cues, is_pk=False)
            return
        room.current_speaker = queue[0]
        room.phase = Phase.DAY_SPEECH
        room.phase_started_at = now
        room.phase_deadline = self._speech_deadline(room, now)
        self._add_public_log(
            room,
            "system",
            f"第 {room.day_number} 天发言顺序：{' → '.join(f'{s}号' for s in queue)}。",
            seats=queue,
            now=now,
        )
        cues.append(vs.cue_day_speech_start(room, queue[0], direction))

    def _speech_deadline(self, room: RoomState, now: float) -> Optional[float]:
        secs = room.rules.speech_seconds
        if secs == 0:
            return None
        effective = min(10.0, float(secs)) if room.rules.fast_mode else float(secs)
        return now + effective

    def _act_end_speech(
        self,
        room: RoomState,
        player: PlayerState,
        now: float,
        cues: List[VoiceCue],
    ) -> None:
        if room.phase == Phase.LAST_WORDS:
            if room.active_trigger is None or player.seat != room.active_trigger.actor_seat:
                raise EngineError("not_your_turn", "当前不是你的遗言回合")
            room.current_speaker = None
            self._advance_triggers(room, now, cues)
            return

        if room.phase not in (
            Phase.SHERIFF_SPEECH,
            Phase.SHERIFF_PK_SPEECH,
            Phase.DAY_SPEECH,
            Phase.DAY_PK_SPEECH,
        ):
            raise EngineError("invalid_phase", "当前不在发言阶段")
        if player.seat != room.current_speaker:
            raise EngineError("not_your_turn", "当前不是你的发言回合")
        self._advance_speaker(room, now, cues)

    def _advance_speaker(
        self, room: RoomState, now: float, cues: List[VoiceCue]
    ) -> None:
        if room.phase == Phase.LAST_WORDS:
            room.current_speaker = None
            self._advance_triggers(room, now, cues)
            return

        if room.current_speaker in room.speech_queue:
            idx = room.speech_queue.index(room.current_speaker)
            nxt_idx = idx + 1
        else:
            nxt_idx = len(room.speech_queue)

        if nxt_idx < len(room.speech_queue):
            room.current_speaker = room.speech_queue[nxt_idx]
            room.phase_started_at = now
            room.phase_deadline = self._speech_deadline(room, now)
            is_pk = room.phase in (Phase.SHERIFF_PK_SPEECH, Phase.DAY_PK_SPEECH)
            cues.append(vs.cue_speaker_turn(room, room.current_speaker, is_pk=is_pk))
            return

        # Speech queue finished -> transition to corresponding vote phase
        room.current_speaker = None
        if room.phase == Phase.SHERIFF_SPEECH:
            self._enter_sheriff_vote(room, now, cues, is_pk=False)
        elif room.phase == Phase.SHERIFF_PK_SPEECH:
            self._enter_sheriff_vote(room, now, cues, is_pk=True)
        elif room.phase == Phase.DAY_SPEECH:
            self._enter_day_vote(room, now, cues, is_pk=False)
        elif room.phase == Phase.DAY_PK_SPEECH:
            self._enter_day_vote(room, now, cues, is_pk=True)

    def _enter_day_vote(
        self, room: RoomState, now: float, cues: List[VoiceCue], *, is_pk: bool
    ) -> None:
        eligible = self._day_vote_eligible_voters(room, is_pk=is_pk)
        if not eligible:
            self._add_public_log(room, "vote", "无具备投票权玩家，今天无人出局。", now=now)
            cues.append(vs.cue_day_peace(room, "无人可投票"))
            self._enter_night_start(room, now, cues)
            return

        room.phase = Phase.DAY_PK_VOTE if is_pk else Phase.DAY_VOTE
        room.phase_started_at = now
        room.phase_deadline = now + (4.0 if room.rules.fast_mode else 20.0)
        room.current_speaker = None
        room.speech_queue = []
        room.current_votes = {}
        cues.append(vs.cue_day_vote(room, is_pk=is_pk))

    def _day_vote_eligible_voters(self, room: RoomState, *, is_pk: bool) -> List[int]:
        pk_set = set(room.day_pk_candidates) if is_pk else set()
        return [
            int(p.seat)
            for p in room.alive_players()
            if p.can_vote and p.seat is not None and p.seat not in pk_set
        ]

    def _act_day_vote(
        self,
        room: RoomState,
        player: PlayerState,
        data: dict,
        now: float,
        cues: List[VoiceCue],
    ) -> None:
        if room.phase not in (Phase.DAY_VOTE, Phase.DAY_PK_VOTE):
            raise EngineError("invalid_phase", "当前不在放逐投票阶段")
        if not player.alive or player.seat is None:
            raise EngineError("not_alive", "已出局玩家不能投票")
        if not player.can_vote:
            raise EngineError("no_vote_right", "翻牌白痴已永久失去投票权")
        is_pk = room.phase == Phase.DAY_PK_VOTE
        seat = int(player.seat)
        if is_pk and seat in room.day_pk_candidates:
            raise EngineError("pk_cannot_vote", "PK 玩家本轮不能参与投票")

        valid_targets = (
            set(room.day_pk_candidates)
            if is_pk
            else {
                int(p.seat)
                for p in room.alive_players()
                if p.seat is not None and not p.idiot_flipped
            }
        )
        raw_target = data.get("target_seat")
        target: Optional[int]
        if raw_target is None:
            target = None
        else:
            target = self._parse_seat_int(raw_target)
            if target not in valid_targets:
                raise EngineError("invalid_target", "只能投票给可放逐的存活玩家或弃票")

        room.current_votes[seat] = target
        eligible = self._day_vote_eligible_voters(room, is_pk=is_pk)
        if all(s in room.current_votes for s in eligible):
            self._close_day_vote(room, now, cues)

    def _close_day_vote(self, room: RoomState, now: float, cues: List[VoiceCue]) -> None:
        is_pk = room.phase == Phase.DAY_PK_VOTE
        eligible = self._day_vote_eligible_voters(room, is_pk=is_pk)
        votes: Dict[int, Optional[int]] = {s: room.current_votes.get(s, None) for s in eligible}
        weights: Dict[int, float] = {
            s: (1.5 if s == room.sheriff_seat else 1.0) for s in eligible
        }
        tallies: Dict[int, float] = {}
        for voter, target in votes.items():
            if target is not None:
                tallies[target] = round(tallies.get(target, 0.0) + weights[voter], 2)

        if not tallies:
            outcome = "abstain_peace"
            winners: List[int] = []
        else:
            max_v = max(tallies.values())
            winners = sorted(t for t, v in tallies.items() if abs(v - max_v) < 1e-6)
            if len(winners) == 1:
                target_p = room.player_by_seat(winners[0])
                if (
                    target_p is not None
                    and target_p.role == Role.IDIOT
                    and not target_p.idiot_flipped
                ):
                    outcome = "idiot_reveal"
                else:
                    outcome = "exiled"
            else:
                outcome = "tie_peace" if is_pk else "tie_pk"

        rec = VoteRecord(
            day=room.day_number,
            phase=room.phase,
            round_label="放逐PK投票" if is_pk else "放逐投票",
            votes=votes,
            weights=weights,
            tallies=tallies,
            outcome=outcome,
            winner_seats=winners,
        )
        room.vote_history.append(rec)
        self._record_replay(room, "vote", rec.round_label, rec.to_dict(), now)
        room.current_votes = {}

        if outcome == "abstain_peace":
            room.day_pk_candidates = []
            self._add_public_log(room, "vote", "全员弃票，今天无人被放逐。", now=now)
            cues.append(vs.cue_day_peace(room, "全员弃票"))
            self._enter_night_start(room, now, cues)
            return

        if outcome == "tie_peace":
            room.day_pk_candidates = []
            self._add_public_log(
                room,
                "vote",
                f"{vs.format_seats_zh(winners)} PK 再次平票，今天无人被放逐。",
                seats=winners,
                now=now,
            )
            cues.append(vs.cue_day_peace(room, "PK 再次平票"))
            self._enter_night_start(room, now, cues)
            return

        if outcome == "tie_pk":
            room.day_pk_candidates = list(winners)
            room.speech_queue = list(winners)
            room.current_speaker = winners[0]
            room.phase = Phase.DAY_PK_SPEECH
            room.phase_started_at = now
            room.phase_deadline = self._speech_deadline(room, now)
            self._add_public_log(
                room,
                "vote",
                f"{vs.format_seats_zh(winners)} 平票，进入 PK 发言环节。",
                seats=winners,
                now=now,
            )
            cues.append(vs.cue_day_pk(room, winners, winners[0]))
            return

        exile_seat = winners[0]
        target_p = room.player_by_seat(exile_seat)
        assert target_p is not None and target_p.role is not None
        room.day_pk_candidates = []

        if outcome == "idiot_reveal":
            target_p.idiot_flipped = True
            target_p.revealed_role = Role.IDIOT
            target_p.can_vote = False
            if room.sheriff_seat == exile_seat:
                room.sheriff_seat = None
                room.badge_swallowed = True
            room.last_idiot_reveal_seat = exile_seat
            room.phase = Phase.IDIOT_REVEAL
            room.phase_started_at = now
            room.phase_deadline = now + (2.0 if room.rules.fast_mode else 6.0)
            self._add_public_log(
                room,
                "idiot",
                f"{exile_seat} 号翻牌白痴，免于放逐并永久失去投票权！",
                seats=[exile_seat],
                now=now,
            )
            self._record_replay(
                room, "idiot_reveal", f"{exile_seat} 号翻牌白痴免于放逐", {"seat": exile_seat}, now
            )
            cues.append(vs.cue_idiot_reveal(room, exile_seat))
            return

        # Normal exile
        target_p.alive = False
        target_p.death_day = room.day_number
        target_p.death_cause = DeathCause.EXILE
        target_p.death_phase = rec.phase

        self._add_public_log(
            room, "exile", f"{exile_seat} 号玩家被投票放逐出局。", seats=[exile_seat], now=now
        )
        self._record_replay(
            room,
            "exile",
            f"{exile_seat} 号被放逐出局（{ROLE_METADATA[target_p.role.value]['name_zh']}）",
            {"seat": exile_seat, "role": target_p.role.value},
            now,
        )
        cues.append(vs.cue_day_exile(room, exile_seat))

        if target_p.role == Role.HUNTER and can_hunter_shoot_for_cause(DeathCause.EXILE):
            self._enqueue_trigger(
                room, TriggerKind.HUNTER_SHOOT, exile_seat, Role.HUNTER, DeathCause.EXILE
            )
        elif target_p.role == Role.WOLF_KING and can_wolf_king_shoot_for_cause(DeathCause.EXILE):
            self._enqueue_trigger(
                room, TriggerKind.HUNTER_SHOOT, exile_seat, Role.WOLF_KING, DeathCause.EXILE
            )
        if room.sheriff_seat == exile_seat:
            self._enqueue_trigger(
                room, TriggerKind.BADGE_TRANSFER, exile_seat, target_p.role, DeathCause.EXILE
            )
        self._enqueue_trigger(
            room, TriggerKind.LAST_WORDS, exile_seat, target_p.role, DeathCause.EXILE
        )

        room.after_triggers_phase = Phase.NIGHT_START
        self._advance_triggers(room, now, cues)

    def _act_wolf_bomb(
        self,
        room: RoomState,
        player: PlayerState,
        now: float,
        cues: List[VoiceCue],
    ) -> None:
        if room.phase not in BOMBABLE_DAY_PHASES:
            raise EngineError("invalid_phase", "当前阶段不能自爆")
        if not player.alive or player.seat is None or not is_wolf_role(player.role):
            raise EngineError("not_wolf", "仅存活狼人可以自爆")

        seat = int(player.seat)
        role = player.role
        assert role is not None
        in_sheriff = room.phase in SHERIFF_PHASES

        player.alive = False
        player.death_day = room.day_number
        player.death_cause = DeathCause.WOLF_BOMB
        player.death_phase = room.phase
        player.revealed_role = role

        # Deduplicate against Day 1 pending night deaths
        room.pending_night_deaths = [
            r for r in room.pending_night_deaths if r.seat != seat
        ]

        swallowed = False
        resume_tomorrow = False
        if in_sheriff:
            room.sheriff_bomb_count += 1
            room.sheriff_candidates = []
            room.sheriff_pk_candidates = []
            room.sheriff_signup_choices = {}
            if room.rules.wolf_bomb_badge_rule == WolfBombBadgeRule.SINGLE_SWALLOW.value:
                room.badge_swallowed = True
                room.sheriff_resume_next_day = False
                room.sheriff_seat = None
                swallowed = True
            else:
                if room.sheriff_bomb_count >= 2:
                    room.badge_swallowed = True
                    room.sheriff_resume_next_day = False
                    room.sheriff_seat = None
                    swallowed = True
                else:
                    room.sheriff_resume_next_day = True
                    resume_tomorrow = True

        room.current_speaker = None
        room.speech_queue = []
        room.current_votes = {}
        room.day_pk_candidates = []

        role_zh = ROLE_METADATA[role.value]["name_zh"]
        log_msg = f"{role_zh} {seat} 号自爆！"
        if swallowed:
            log_msg += " 警徽被吞，本局不再有警长。"
        elif resume_tomorrow:
            log_msg += " 警长竞选顺延至次日继续。"
        self._add_public_log(room, "bomb", log_msg, seats=[seat], now=now)
        self._record_replay(
            room,
            "wolf_bomb",
            log_msg,
            {"seat": seat, "role": role.value, "in_sheriff": in_sheriff},
            now,
        )
        cues.append(
            vs.cue_wolf_bomb(
                room,
                seat,
                role,
                swallowed=swallowed,
                resume_tomorrow=resume_tomorrow,
            )
        )

        if role == Role.WHITE_WOLF_KING:
            self._enqueue_trigger(
                room, TriggerKind.WHITE_WOLF_DRAG, seat, role, DeathCause.WOLF_BOMB
            )
        if not in_sheriff and room.sheriff_seat == seat:
            self._enqueue_trigger(
                room, TriggerKind.BADGE_TRANSFER, seat, role, DeathCause.WOLF_BOMB
            )

        room.after_triggers_phase = Phase.NIGHT_START
        self._advance_triggers(room, now, cues)

    # ------------------------------------------------------------------
    # Win check & GAME_OVER
    # ------------------------------------------------------------------

    def _check_win(self, room: RoomState) -> Optional[Tuple[Team, str]]:
        _, init_gods, init_villagers = room.initial_category_counts()
        alive_wolves, alive_gods, alive_villagers = room.alive_category_counts()

        # Check 0 wolves FIRST: mutual annihilation awards victory to Good!
        if alive_wolves == 0:
            return Team.GOOD, "所有狼人已出局，好人阵营获胜！"

        if room.rules.win_mode == WinMode.CITY.value:
            if (alive_gods + alive_villagers) == 0:
                return Team.WOLF, "所有好人已出局（屠城），狼人阵营获胜！"
            return None

        # Side mode (屠边)
        if init_gods > 0 and alive_gods == 0:
            return Team.WOLF, "所有神职已出局（屠边），狼人阵营获胜！"
        if init_villagers > 0 and alive_villagers == 0:
            return Team.WOLF, "所有平民已出局（屠边），狼人阵营获胜！"
        return None

    def _enter_game_over(
        self,
        room: RoomState,
        winner: Team,
        reason: str,
        now: float,
        cues: List[VoiceCue],
    ) -> None:
        room.phase = Phase.GAME_OVER
        room.phase_started_at = now
        room.phase_deadline = None
        room.phase_min_until = None
        room.paused = False
        room.paused_remaining = None
        room.is_ghost_phase = False
        room.current_speaker = None
        room.speech_queue = []
        room.current_votes = {}
        room.winner = winner
        room.win_reason = reason

        self._add_public_log(room, "gameover", f"游戏结束：{reason}", now=now)
        self._record_replay(
            room,
            "gameover",
            reason,
            {"winner": winner.value, "reason": reason},
            now,
        )
        cues.append(vs.cue_game_over(room, winner, reason))

    # ------------------------------------------------------------------
    # Host Controls
    # ------------------------------------------------------------------

    def _act_host_control(
        self,
        room: RoomState,
        player: PlayerState,
        data: dict,
        now: float,
        cues: List[VoiceCue],
    ) -> None:
        self._require_host(room, player)
        cmd = str(data.get("command", ""))

        if cmd == "pause":
            if room.phase in (Phase.LOBBY, Phase.GAME_OVER):
                raise EngineError("invalid_phase", "当前阶段无需暂停")
            if not room.paused:
                room.paused = True
                if room.phase_deadline is not None:
                    room.paused_remaining = max(0.0, room.phase_deadline - now)
                else:
                    room.paused_remaining = None
                room.phase_deadline = None
            return

        if cmd == "resume":
            if room.paused:
                room.paused = False
                if room.paused_remaining is not None:
                    room.phase_deadline = now + room.paused_remaining
                room.paused_remaining = None
            return

        if cmd == "next_speaker":
            if room.phase not in (
                Phase.SHERIFF_SPEECH,
                Phase.SHERIFF_PK_SPEECH,
                Phase.DAY_SPEECH,
                Phase.DAY_PK_SPEECH,
                Phase.LAST_WORDS,
            ):
                raise EngineError("invalid_phase", "当前不在发言阶段")
            self._advance_speaker(room, now, cues)
            return

        if cmd == "next_phase":
            self._force_next_phase(room, now, cues)
            return

        if cmd == "replay_voice":
            if room.last_voice_cue is not None:
                cues.append(
                    VoiceCue(
                        cue_id=room.last_voice_cue.cue_id,
                        text=room.last_voice_cue.text,
                        sfx=room.last_voice_cue.sfx,
                        phase=room.last_voice_cue.phase,
                        priority="high",
                        replay=True,
                    )
                )
            return

        if cmd == "reclaim_seat":
            seat = self._parse_seat_int(data.get("seat"))
            target = room.player_by_seat(seat)
            if target is None or target.is_bot:
                raise EngineError("seat_not_found", f"{seat} 号座位没有真人玩家")
            enabled = data.get("enabled")
            new_flag = (not target.reclaimable) if enabled is None else bool(enabled)
            target.reclaimable = new_flag
            if new_flag:
                target.connected = False
            return

        if cmd == "kick_seat":
            if room.phase != Phase.LOBBY:
                raise EngineError("invalid_phase", "仅在大厅阶段可移出座位玩家")
            seat = self._parse_seat_int(data.get("seat"))
            target = room.player_by_seat(seat)
            if target is None:
                raise EngineError("seat_not_found", f"{seat} 号座位为空")
            if target.player_id == player.player_id:
                raise EngineError("cannot_kick_host", "房主不能移出自己")
            room.players.pop(target.player_id, None)
            return

        if cmd == "set_ambient":
            ambient = str(data.get("ambient_noise", ""))
            try:
                room.rules = room.rules.apply_patch({"ambient_noise": ambient})
            except ValueError as exc:
                raise EngineError("invalid_config", str(exc)) from exc
            return

        if cmd == "restart_lobby":
            self._reset_match_state(room, now)
            room.phase = Phase.LOBBY
            for p in room.players.values():
                p.role = None
                p.alive = True
                p.can_vote = True
                p.idiot_flipped = False
                p.revealed_role = None
                p.role_confirmed = False
                p.death_day = None
                p.death_cause = None
                p.death_phase = None
                p.reclaimable = False
            return

        raise EngineError("unknown_command", f"未知房主控制指令: {cmd}")

    def _force_next_phase(
        self, room: RoomState, now: float, cues: List[VoiceCue]
    ) -> None:
        if room.phase in (Phase.LOBBY, Phase.GAME_OVER):
            raise EngineError("invalid_phase", "当前阶段无法强制推进")
        room.paused = False
        room.paused_remaining = None

        if room.phase == Phase.ROLE_REVEAL:
            for p in room.seated_players():
                p.role_confirmed = True
            self._enter_night_start(room, now, cues)
        elif room.phase == Phase.NIGHT_START:
            self._advance_after_night_phase(room, Phase.NIGHT_START, now, cues)
        elif room.phase in (
            Phase.NIGHT_GUARD,
            Phase.NIGHT_WOLF,
            Phase.NIGHT_WITCH,
            Phase.NIGHT_SEER,
            Phase.NIGHT_HUNTER_STATUS,
        ):
            self._close_night_role_phase(room, now, cues)
        elif room.phase == Phase.SHERIFF_SIGNUP:
            self._close_sheriff_signup(room, now, cues)
        elif room.phase == Phase.SHERIFF_SPEECH:
            self._enter_sheriff_vote(room, now, cues, is_pk=False)
        elif room.phase == Phase.SHERIFF_PK_SPEECH:
            self._enter_sheriff_vote(room, now, cues, is_pk=True)
        elif room.phase in (Phase.SHERIFF_VOTE, Phase.SHERIFF_PK_VOTE):
            self._close_sheriff_vote(room, now, cues)
        elif room.phase == Phase.DAWN_ANNOUNCE:
            self._advance_triggers(room, now, cues)
        elif room.phase == Phase.DAY_ORDER_SELECT:
            self._start_day_speech(room, SpeechDirection.CLOCKWISE, now, cues)
        elif room.phase == Phase.DAY_SPEECH:
            self._enter_day_vote(room, now, cues, is_pk=False)
        elif room.phase == Phase.DAY_PK_SPEECH:
            self._enter_day_vote(room, now, cues, is_pk=True)
        elif room.phase in (Phase.DAY_VOTE, Phase.DAY_PK_VOTE):
            self._close_day_vote(room, now, cues)
        elif room.phase == Phase.BADGE_TRANSFER:
            self._resolve_badge_transfer(room, None, now, cues)
        elif room.phase == Phase.HUNTER_SHOOT:
            self._resolve_shoot(room, None, now, cues)
        elif room.phase == Phase.WHITE_WOLF_DRAG:
            self._resolve_white_wolf_drag(room, None, now, cues)
        elif room.phase == Phase.LAST_WORDS:
            self._advance_triggers(room, now, cues)
        elif room.phase == Phase.IDIOT_REVEAL:
            self._enter_night_start(room, now, cues)

    # ------------------------------------------------------------------
    # Logging & Parsing Helpers
    # ------------------------------------------------------------------

    def _parse_seat_int(self, raw: Any) -> int:
        if isinstance(raw, bool) or raw is None:
            raise EngineError("invalid_seat", "座位号必须为整数")
        try:
            return int(raw)
        except (TypeError, ValueError) as exc:
            raise EngineError("invalid_seat", "座位号必须为整数") from exc

    def _add_public_log(
        self,
        room: RoomState,
        kind: str,
        text: str,
        *,
        seats: Optional[List[int]] = None,
        now: float = 0.0,
    ) -> None:
        room.log_seq += 1
        room.public_log.append(
            PublicLogEntry(
                seq=room.log_seq,
                day=room.day_number,
                phase=room.phase,
                kind=kind,
                text=text,
                seats=list(seats or []),
                ts=now,
            )
        )

    def _record_replay(
        self,
        room: RoomState,
        kind: str,
        summary: str,
        data: Dict[str, Any],
        now: float,
    ) -> None:
        room.replay_log.append(
            ReplayEvent(
                seq=len(room.replay_log) + 1,
                day=room.day_number,
                night=room.night_number,
                phase=room.phase,
                kind=kind,
                summary=summary,
                data=data,
                ts=now,
            )
        )

    # ------------------------------------------------------------------
    # ZERO-LEAK PROJECTIONS (CONTRACT.md Section 7)
    # ------------------------------------------------------------------

    def _deferred_death_seats(self, room: RoomState) -> set:
        if room.phase == Phase.GAME_OVER:
            return set()
        return {rec.seat for rec in room.deferred_dawn_deaths}

    def _publicly_alive_seats(self, room: RoomState) -> List[int]:
        seats = set(room.alive_seats())
        seats.update(self._deferred_death_seats(room))
        return sorted(seats)

    def project_room_summary(self, room: RoomState) -> dict:
        seated = room.seated_players()
        return {
            "room_code": room.room_code,
            "phase": room.phase.value,
            "preset_id": room.preset_id,
            "player_count": room.total_players,
            "occupied_seats": [int(p.seat) for p in seated if p.seat is not None],
            "players": [
                {
                    "seat": p.seat,
                    "name": p.name,
                    "connected": p.connected,
                    "is_bot": p.is_bot,
                    "is_host": p.is_host,
                    "reclaimable": p.reclaimable,
                }
                for p in seated
            ],
            "rules": room.rules.to_dict(),
        }

    def project_display(self, room: RoomState, now: Optional[float] = None) -> dict:
        """Public-info-only projection (DisplayViewState). ZERO secret leakage."""
        ts = self._now(now)
        is_over = room.phase == Phase.GAME_OVER

        if room.paused:
            remaining = (
                round(room.paused_remaining, 1)
                if room.paused_remaining is not None
                else None
            )
            deadline = None
        elif room.phase_deadline is not None:
            remaining = round(max(0.0, room.phase_deadline - ts), 1)
            deadline = room.phase_deadline
        else:
            remaining = None
            deadline = None

        # Seated players sorted by seat; in LOBBY also include standing players
        display_players = list(room.seated_players())
        if room.phase == Phase.LOBBY:
            standing = [p for p in room.players.values() if p.seat is None]
            display_players.extend(standing)

        deferred_seats = self._deferred_death_seats(room)
        players_json = [
            {
                "seat": p.seat,
                "name": p.name,
                "is_bot": p.is_bot,
                "is_host": p.is_host,
                "connected": p.connected,
                "reclaimable": p.reclaimable,
                "alive": (
                    True
                    if (p.seat is not None and p.seat in deferred_seats)
                    else p.alive
                ),
                "can_vote": p.can_vote,
                "idiot_flipped": p.idiot_flipped,
                "is_sheriff": (p.seat is not None and p.seat == room.sheriff_seat),
                "role_confirmed": p.role_confirmed,
                "revealed_role": p.revealed_role.value if p.revealed_role else None,
                # Strictly None before GAME_OVER!
                "role": (p.role.value if (is_over and p.role) else None),
                "team": (role_team(p.role).value if (is_over and p.role) else None),
                "death_day": (
                    None
                    if (p.seat is not None and p.seat in deferred_seats)
                    else p.death_day
                ),
                "death_cause": (
                    p.death_cause.value if (is_over and p.death_cause) else None
                ),
            }
            for p in display_players
        ]

        vote_progress = self._project_vote_progress(room)
        active_prompt = self._project_active_prompt(room)
        last_cue = (
            {
                "cue_id": room.last_voice_cue.cue_id,
                "text": room.last_voice_cue.text,
                "sfx": room.last_voice_cue.sfx,
                "phase": room.last_voice_cue.phase.value,
            }
            if room.last_voice_cue is not None
            else None
        )

        return {
            "room_code": room.room_code,
            "preset_id": room.preset_id,
            "role_counts": dict(room.role_counts),
            "player_count": room.total_players,
            "rules": room.rules.to_dict(),
            "phase": room.phase.value,
            "day_number": room.day_number,
            "night_number": room.night_number,
            "paused": room.paused,
            "server_ts": ts,
            "phase_deadline": deadline,
            "remaining_seconds": remaining,
            "sheriff_seat": room.sheriff_seat,
            "badge_swallowed": room.badge_swallowed,
            "sheriff_candidates": list(room.sheriff_candidates),
            "sheriff_pk_candidates": list(room.sheriff_pk_candidates),
            "day_pk_candidates": list(room.day_pk_candidates),
            "speech_direction": (
                room.speech_direction.value if room.speech_direction else None
            ),
            "speech_queue": list(room.speech_queue),
            "current_speaker": room.current_speaker,
            "vote_progress": vote_progress,
            "latest_vote": (
                room.vote_history[-1].to_dict() if room.vote_history else None
            ),
            "vote_history": [v.to_dict() for v in room.vote_history],
            "active_prompt": active_prompt,
            "last_dawn_deaths": list(room.last_dawn_deaths),
            "last_voice_cue": last_cue,
            "players": players_json,
            "public_log": [e.to_dict() for e in room.public_log],
            "winner": room.winner.value if room.winner else None,
            "win_reason": room.win_reason,
            # Strictly empty until GAME_OVER!
            "replay_log": [e.to_dict() for e in room.replay_log] if is_over else [],
        }

    def project_player(
        self, room: RoomState, player_id: str, now: Optional[float] = None
    ) -> dict:
        """Player-scoped projection (PlayerViewState). ZERO unauthorized leakage."""
        me = room.players.get(player_id)
        if me is None:
            raise EngineError("player_not_found", "未找到对应玩家")

        view = self.project_display(room, now=now)
        in_game = room.phase != Phase.LOBBY
        my_role = me.role if in_game else None
        my_team = role_team(my_role).value if my_role else None

        private_view = self._project_private_view(room, me)
        available_actions = self._project_available_actions(room, me, private_view)
        deferred_seats = self._deferred_death_seats(room)
        public_self_alive = (
            True if (me.seat is not None and me.seat in deferred_seats) else me.alive
        )

        view["self"] = {
            "player_id": me.player_id,
            "session_token": me.session_token,
            "name": me.name,
            "seat": me.seat,
            "is_host": me.is_host,
            "role": my_role.value if my_role else None,
            "team": my_team,
            "alive": public_self_alive,
            "can_vote": me.can_vote,
            "role_confirmed": me.role_confirmed,
            "available_actions": available_actions,
            "private": private_view,
        }
        return view

    def _project_vote_progress(self, room: RoomState) -> Dict[str, Any]:
        if room.phase in (Phase.SHERIFF_VOTE, Phase.SHERIFF_PK_VOTE):
            eligible = [s for s in room.alive_seats() if s not in room.sheriff_ever_ran]
            voted = sorted(s for s in room.current_votes if s in eligible)
            return {
                "voted_count": len(voted),
                "total_voters": len(eligible),
                "voted_seats": voted,
            }
        if room.phase in (Phase.DAY_VOTE, Phase.DAY_PK_VOTE):
            eligible = self._day_vote_eligible_voters(
                room, is_pk=(room.phase == Phase.DAY_PK_VOTE)
            )
            voted = sorted(s for s in room.current_votes if s in eligible)
            return {
                "voted_count": len(voted),
                "total_voters": len(eligible),
                "voted_seats": voted,
            }
        return {"voted_count": 0, "total_voters": 0, "voted_seats": []}

    def _project_active_prompt(self, room: RoomState) -> Dict[str, Any]:
        phase = room.phase
        if phase in _NIGHT_PHASE_TITLES:
            title, subtitle = _NIGHT_PHASE_TITLES[phase]
            # CRITICAL: identical for alive vs ghost-masked night phases!
            return {"kind": phase.value.lower(), "actor_seat": None, "title": title, "subtitle": subtitle}
        if phase == Phase.LOBBY:
            seated = len(room.seated_players())
            return {
                "kind": "lobby",
                "actor_seat": None,
                "title": "等待玩家入座",
                "subtitle": f"已入座 {seated} / {room.total_players} 人",
            }
        if phase == Phase.ROLE_REVEAL:
            confirmed = sum(1 for p in room.seated_players() if p.role_confirmed)
            return {
                "kind": "role_reveal",
                "actor_seat": None,
                "title": "请查看底牌并确认身份",
                "subtitle": f"已确认 {confirmed} / {room.total_players} 人",
            }
        if phase == Phase.SHERIFF_SIGNUP:
            return {
                "kind": "sheriff_signup",
                "actor_seat": None,
                "title": "警长竞选上警阶段",
                "subtitle": f"当前已上警 {len(room.sheriff_candidates)} 人",
            }
        if phase in (Phase.SHERIFF_SPEECH, Phase.SHERIFF_PK_SPEECH):
            label = "警长 PK 发言" if phase == Phase.SHERIFF_PK_SPEECH else "警上竞选发言"
            return {
                "kind": phase.value.lower(),
                "actor_seat": room.current_speaker,
                "title": f"{room.current_speaker} 号玩家{label}中",
                "subtitle": "警上及退水玩家本轮无投票权",
            }
        if phase in (Phase.SHERIFF_VOTE, Phase.SHERIFF_PK_VOTE):
            return {
                "kind": phase.value.lower(),
                "actor_seat": None,
                "title": "警长 PK 投票中" if phase == Phase.SHERIFF_PK_VOTE else "警长投票中",
                "subtitle": "请警下玩家完成投票",
            }
        if phase == Phase.DAWN_ANNOUNCE:
            title = (
                "昨晚是平安夜"
                if not room.last_dawn_deaths
                else f"昨晚出局：{vs.format_seats_zh(room.last_dawn_deaths)}"
            )
            return {
                "kind": "dawn_announce",
                "actor_seat": None,
                "title": title,
                "subtitle": f"第 {room.day_number} 天白天",
            }
        if phase == Phase.BADGE_TRANSFER and room.active_trigger:
            s = room.active_trigger.actor_seat
            return {
                "kind": "badge_transfer",
                "actor_seat": s,
                "title": f"警长 {s} 号移交警徽",
                "subtitle": "可选择一名存活玩家移交，或撕毁警徽",
            }
        if phase == Phase.HUNTER_SHOOT and room.active_trigger:
            s = room.active_trigger.actor_seat
            label = "猎人" if room.active_trigger.actor_role == Role.HUNTER else "黑狼王"
            return {
                "kind": "hunter_shoot",
                "actor_seat": s,
                "title": f"{label} {s} 号发动开枪技能",
                "subtitle": "选择带走一名存活玩家或压枪不开",
            }
        if phase == Phase.WHITE_WOLF_DRAG and room.active_trigger:
            s = room.active_trigger.actor_seat
            return {
                "kind": "white_wolf_drag",
                "actor_seat": s,
                "title": f"白狼王 {s} 号自爆带人",
                "subtitle": "选择带走一名存活玩家或放弃带人",
            }
        if phase == Phase.LAST_WORDS and room.active_trigger:
            s = room.active_trigger.actor_seat
            return {
                "kind": "last_words",
                "actor_seat": s,
                "title": f"{s} 号玩家发表遗言",
                "subtitle": "遗言结束后进入下一环节",
            }
        if phase == Phase.DAY_ORDER_SELECT:
            return {
                "kind": "day_order_select",
                "actor_seat": room.sheriff_seat,
                "title": f"警长 {room.sheriff_seat} 号选择发言顺序",
                "subtitle": "死左/死右" if len(room.last_dawn_deaths) == 1 else "警左/警右",
            }
        if phase in (Phase.DAY_SPEECH, Phase.DAY_PK_SPEECH):
            sub = (
                f"警长 {room.sheriff_seat} 号将在末置位归票"
                if (phase == Phase.DAY_SPEECH and room.sheriff_seat)
                else "请依次有序发言"
            )
            return {
                "kind": phase.value.lower(),
                "actor_seat": room.current_speaker,
                "title": f"{room.current_speaker} 号玩家{'PK ' if phase == Phase.DAY_PK_SPEECH else ''}发言中",
                "subtitle": sub,
            }
        if phase in (Phase.DAY_VOTE, Phase.DAY_PK_VOTE):
            return {
                "kind": phase.value.lower(),
                "actor_seat": None,
                "title": "PK 放逐投票中" if phase == Phase.DAY_PK_VOTE else "放逐投票中",
                "subtitle": "警长拥有 1.5 票权重" if room.sheriff_seat else "请所有存活玩家投票",
            }
        if phase == Phase.IDIOT_REVEAL:
            return {
                "kind": "idiot_reveal",
                "actor_seat": room.last_idiot_reveal_seat,
                "title": f"{room.last_idiot_reveal_seat} 号翻牌白痴",
                "subtitle": "免于放逐，永久失去投票权",
            }
        return {
            "kind": "game_over",
            "actor_seat": None,
            "title": "好人阵营获胜" if room.winner == Team.GOOD else "狼人阵营获胜",
            "subtitle": room.win_reason or "",
        }

    def _project_private_view(self, room: RoomState, me: PlayerState) -> Dict[str, Any]:
        if room.phase == Phase.LOBBY or me.role is None or me.seat is None:
            return {"can_act": False}

        priv: Dict[str, Any] = {"can_act": False}
        deferred_seats = self._deferred_death_seats(room)
        public_alive_seats = self._publicly_alive_seats(room)

        # Persistent secret info owned strictly by this role
        if is_wolf_role(me.role):
            priv["wolf_teammates"] = [
                {
                    "seat": p.seat,
                    "role": p.role.value,
                    "alive": (
                        True
                        if (p.seat is not None and p.seat in deferred_seats)
                        else p.alive
                    ),
                }
                for p in room.seated_players()
                if p.role is not None and is_wolf_role(p.role)
            ]
        elif me.role == Role.GUARD:
            priv["last_guard_target"] = room.last_guard_target
        elif me.role == Role.WITCH:
            priv["has_antidote"] = room.witch_has_antidote
            priv["has_poison"] = room.witch_has_poison
        elif me.role == Role.SEER:
            priv["seer_history"] = [r.to_dict() for r in room.seer_history]

        # Active night phase panels (STRICTLY ONLY for alive matching role, never ghost!)
        night = room.current_night
        if room.phase in NIGHT_PHASES and night is not None and me.alive and not room.is_ghost_phase:
            if room.phase == Phase.NIGHT_GUARD and me.role == Role.GUARD:
                priv.update(
                    {
                        "can_act": not night.guard_submitted,
                        "role_panel": "guard",
                        "valid_targets": [
                            s for s in public_alive_seats if s != room.last_guard_target
                        ],
                        "submitted": night.guard_submitted,
                        "selected_target": night.guard_target,
                    }
                )
            elif room.phase == Phase.NIGHT_WOLF and is_wolf_role(me.role):
                seat = int(me.seat)
                priv.update(
                    {
                        "can_act": True,
                        "role_panel": "wolf",
                        "wolf_votes": {
                            str(k): v for k, v in sorted(night.wolf_votes.items())
                        },
                        "wolf_locks": sorted(night.wolf_locks),
                        "valid_targets": public_alive_seats,
                        "my_target": night.wolf_votes.get(seat),
                        "my_locked": seat in night.wolf_locks,
                    }
                )
            elif room.phase == Phase.NIGHT_WITCH and me.role == Role.WITCH:
                can_see = (
                    room.witch_has_antidote
                    or room.rules.witch_see_kill_without_antidote
                )
                priv.update(
                    {
                        "can_act": not night.witch_submitted,
                        "role_panel": "witch",
                        "has_antidote": room.witch_has_antidote,
                        "has_poison": room.witch_has_poison,
                        "can_see_wolf_target": can_see,
                        # CRITICAL ZERO-LEAK: wolf_target is STRICTLY None if not can_see!
                        "wolf_target": night.wolf_target if can_see else None,
                        "can_save": self.can_witch_save(room, me),
                        "can_poison": room.witch_has_poison,
                        "can_use_both": room.rules.witch_same_night_both,
                        "poison_valid_targets": [
                            s for s in public_alive_seats if s != me.seat
                        ],
                        "submitted": night.witch_submitted,
                    }
                )
            elif room.phase == Phase.NIGHT_SEER and me.role == Role.SEER:
                priv.update(
                    {
                        "can_act": not night.seer_acked,
                        "role_panel": "seer",
                        "valid_targets": [s for s in public_alive_seats if s != me.seat],
                        "checked_this_night": (
                            night.seer_result.to_dict() if night.seer_result else None
                        ),
                        "acked": night.seer_acked,
                    }
                )
            elif room.phase == Phase.NIGHT_HUNTER_STATUS and me.role == Role.HUNTER:
                priv.update(
                    {
                        "can_act": not night.hunter_acked,
                        "role_panel": "hunter",
                        "hunter_can_shoot": bool(night.hunter_can_shoot),
                        "acked": night.hunter_acked,
                    }
                )
            return priv

        # Trigger panels
        if room.active_trigger is not None and room.active_trigger.actor_seat == me.seat:
            trig = room.active_trigger
            if room.phase == Phase.BADGE_TRANSFER:
                priv.update(
                    {
                        "can_act": True,
                        "trigger_kind": trig.kind.value,
                        "valid_targets": [p.seat for p in room.alive_players() if p.can_vote],
                    }
                )
            elif room.phase in (Phase.HUNTER_SHOOT, Phase.WHITE_WOLF_DRAG):
                priv.update(
                    {
                        "can_act": True,
                        "trigger_kind": trig.kind.value,
                        "actor_role": trig.actor_role.value,
                        "valid_targets": room.alive_seats(),
                    }
                )
            elif room.phase == Phase.LAST_WORDS:
                priv.update({"can_act": True, "trigger_kind": trig.kind.value})
            return priv

        # Publicly derivable personal helpers during Sheriff / Day voting
        seat = int(me.seat)
        if room.phase == Phase.SHERIFF_SIGNUP and me.alive:
            priv["can_act"] = True
            priv["my_sheriff_signup"] = room.sheriff_signup_choices.get(seat)
        elif room.phase in (Phase.SHERIFF_VOTE, Phase.SHERIFF_PK_VOTE):
            eligible = me.alive and (seat not in room.sheriff_ever_ran)
            priv["is_sheriff_eligible_voter"] = eligible
            priv["can_act"] = eligible
            priv["valid_targets"] = (
                list(room.sheriff_candidates)
                if room.phase == Phase.SHERIFF_VOTE
                else list(room.sheriff_pk_candidates)
            )
            priv["has_voted"] = seat in room.current_votes
            priv["my_vote"] = room.current_votes.get(seat)
        elif room.phase in (Phase.DAY_VOTE, Phase.DAY_PK_VOTE):
            is_pk = room.phase == Phase.DAY_PK_VOTE
            eligible = me.alive and me.can_vote and (not is_pk or seat not in room.day_pk_candidates)
            priv["can_act"] = eligible
            priv["vote_weight"] = (
                0.0 if not me.can_vote else (1.5 if seat == room.sheriff_seat else 1.0)
            )
            priv["valid_targets"] = (
                list(room.day_pk_candidates)
                if is_pk
                else [int(p.seat) for p in room.alive_players() if p.seat is not None and not p.idiot_flipped]
            )
            priv["has_voted"] = seat in room.current_votes
            priv["my_vote"] = room.current_votes.get(seat)
        elif room.phase == Phase.DAY_ORDER_SELECT and me.alive and seat == room.sheriff_seat:
            priv["can_act"] = True
            priv["preview_clockwise"] = self._build_day_speech_queue(
                room, SpeechDirection.CLOCKWISE
            )
            priv["preview_counterclockwise"] = self._build_day_speech_queue(
                room, SpeechDirection.COUNTERCLOCKWISE
            )
        elif room.phase == Phase.IDIOT_REVEAL and (seat == room.last_idiot_reveal_seat or me.is_host):
            priv["can_act"] = True

        return priv

    def _project_available_actions(
        self, room: RoomState, me: PlayerState, private_view: Dict[str, Any]
    ) -> List[str]:
        actions: List[str] = []
        phase = room.phase

        if phase == Phase.LOBBY:
            actions.append("select_seat")
            if me.is_host:
                actions.append("host_config")
                if len(room.seated_players()) == room.total_players:
                    actions.append("start_game")
            return actions

        if phase == Phase.ROLE_REVEAL:
            if me.seat is not None and not me.role_confirmed:
                actions.append("confirm_role")
            return actions

        if phase in NIGHT_PHASES:
            if private_view.get("can_act"):
                panel = private_view.get("role_panel")
                mapping = {
                    "guard": "night_guard",
                    "wolf": "night_wolf",
                    "witch": "night_witch",
                    "seer": "night_seer",
                    "hunter": "night_hunter_ack",
                }
                if panel in mapping:
                    actions.append(mapping[panel])
            return actions

        if phase == Phase.SHERIFF_SIGNUP and me.alive and me.seat is not None:
            actions.append("sheriff_signup")
        elif phase == Phase.SHERIFF_SPEECH and me.alive and me.seat is not None:
            if me.seat == room.current_speaker:
                actions.append("end_speech")
            if me.seat in room.sheriff_candidates:
                actions.append("sheriff_withdraw")
        elif phase == Phase.SHERIFF_PK_SPEECH and me.seat == room.current_speaker:
            actions.append("end_speech")
        elif phase in (Phase.SHERIFF_VOTE, Phase.SHERIFF_PK_VOTE):
            if private_view.get("can_act"):
                actions.append("sheriff_vote")
        elif phase == Phase.DAY_ORDER_SELECT and me.alive and me.seat == room.sheriff_seat:
            actions.append("choose_order")
        elif phase in (Phase.DAY_SPEECH, Phase.DAY_PK_SPEECH) and me.seat == room.current_speaker:
            actions.append("end_speech")
        elif phase in (Phase.DAY_VOTE, Phase.DAY_PK_VOTE) and private_view.get("can_act"):
            actions.append("day_vote")
        elif phase == Phase.BADGE_TRANSFER and private_view.get("can_act"):
            actions.append("badge_transfer")
        elif phase == Phase.HUNTER_SHOOT and private_view.get("can_act"):
            actions.append("shoot")
        elif phase == Phase.WHITE_WOLF_DRAG and private_view.get("can_act"):
            actions.append("white_wolf_drag")
        elif phase == Phase.LAST_WORDS and private_view.get("can_act"):
            actions.append("end_last_words")
        elif phase == Phase.IDIOT_REVEAL and private_view.get("can_act"):
            actions.append("idiot_ack")

        if phase in BOMBABLE_DAY_PHASES and me.alive and is_wolf_role(me.role):
            actions.append("wolf_bomb")

        return actions
