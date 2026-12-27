"""Realistic tabletop test bots for solo testing and demo mode.

Zero-dependency Python 3.9+ stdlib module.
Bots strictly obey hidden information rules and act ONLY through
``engine.handle_action`` so every engine invariant is respected.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, List, Optional

from .models import (
    Phase,
    PlayerState,
    Role,
    RoomState,
    Team,
    VoiceCue,
    is_wolf_role,
)

if TYPE_CHECKING:
    from .engine import GameEngine


def _elapsed(room: RoomState, now: float) -> float:
    return max(0.0, now - room.phase_started_at)


def _all_bots(room: RoomState) -> bool:
    seated = room.seated_players()
    return bool(seated) and all(p.is_bot for p in seated)


def _action_delay(room: RoomState, base_fast: float, base_normal: float) -> float:
    if room.rules.fast_mode or _all_bots(room):
        return base_fast
    return base_normal


def step_bots(engine: "GameEngine", room: RoomState, now: float) -> List[VoiceCue]:
    """Drive bot decisions for the current phase without blocking."""
    if room.paused or room.phase in (Phase.LOBBY, Phase.GAME_OVER):
        return []

    cues: List[VoiceCue] = []
    phase = room.phase
    elapsed = _elapsed(room, now)

    if phase == Phase.ROLE_REVEAL:
        for bot in room.seated_players():
            if bot.is_bot and not bot.role_confirmed:
                cues.extend(engine.handle_action(room, bot.player_id, "confirm_role", {}, now=now))
        return cues

    # Night phases: never act during ghost phases!
    if phase == Phase.NIGHT_GUARD:
        if room.is_ghost_phase or room.current_night is None or room.current_night.guard_submitted:
            return cues
        guards = [p for p in room.find_role_players(Role.GUARD, alive_only=True) if p.is_bot]
        if guards and elapsed >= _action_delay(room, 0.2, 1.2):
            bot = guards[0]
            valid = [s for s in room.alive_seats() if s != room.last_guard_target]
            target: Optional[int] = None
            if valid:
                if room.sheriff_seat in valid and engine.rng.random() < 0.45:
                    target = room.sheriff_seat
                elif engine.rng.random() < 0.85:
                    target = engine.rng.choice(valid)
            cues.extend(
                engine.handle_action(
                    room,
                    bot.player_id,
                    "night_action",
                    {"action": "guard", "target_seat": target},
                    now=now,
                )
            )
        return cues

    if phase == Phase.NIGHT_WOLF:
        if room.is_ghost_phase or room.current_night is None:
            return cues
        alive_wolves = [p for p in room.alive_players() if is_wolf_role(p.role)]
        bot_wolves = [p for p in alive_wolves if p.is_bot]
        if not bot_wolves or elapsed < _action_delay(room, 0.2, 1.2):
            return cues

        night = room.current_night
        # If a human wolf has already proposed a target, follow the human's call!
        human_wolves = [p for p in alive_wolves if not p.is_bot]
        chosen_target: Optional[int] = None
        follow_human = False
        for hw in human_wolves:
            if hw.seat in night.wolf_votes:
                chosen_target = night.wolf_votes[hw.seat]
                follow_human = True
                break

        if not follow_human:
            # Reuse an existing bot wolf vote so all wolf bots agree cleanly.
            for bw in bot_wolves:
                if bw.seat in night.wolf_votes:
                    chosen_target = night.wolf_votes[bw.seat]
                    break
            else:
                good_targets = [p.seat for p in room.alive_players() if not is_wolf_role(p.role)]
                if good_targets:
                    if room.sheriff_seat in good_targets and engine.rng.random() < 0.4:
                        chosen_target = room.sheriff_seat
                    else:
                        chosen_target = engine.rng.choice(good_targets)
                else:
                    chosen_target = None

        for bw in bot_wolves:
            seat = int(bw.seat)  # type: ignore[arg-type]
            need_update = (
                seat not in night.wolf_votes
                or night.wolf_votes.get(seat) != chosen_target
                or seat not in night.wolf_locks
            )
            if need_update and room.phase == Phase.NIGHT_WOLF:
                cues.extend(
                    engine.handle_action(
                        room,
                        bw.player_id,
                        "night_action",
                        {"action": "wolf_kill", "target_seat": chosen_target, "lock": True},
                        now=now,
                    )
                )
        return cues

    if phase == Phase.NIGHT_WITCH:
        if room.is_ghost_phase or room.current_night is None or room.current_night.witch_submitted:
            return cues
        witches = [p for p in room.find_role_players(Role.WITCH, alive_only=True) if p.is_bot]
        if witches and elapsed >= _action_delay(room, 0.2, 1.4):
            bot = witches[0]
            night = room.current_night
            save = False
            poison_target: Optional[int] = None

            can_save = engine.can_witch_save(room, bot)
            if can_save and night.wolf_target is not None:
                if room.night_number == 1 or night.wolf_target == bot.seat:
                    save = True
                elif engine.rng.random() < 0.7:
                    save = True

            can_use_poison = room.witch_has_poison and (not save or room.rules.witch_same_night_both)
            if can_use_poison and room.night_number >= 2 and engine.rng.random() < 0.5:
                candidates = [
                    p.seat
                    for p in room.alive_players()
                    if p.seat != bot.seat
                    and not p.idiot_flipped
                    and p.seat != night.wolf_target
                ]
                if not candidates:
                    candidates = [p.seat for p in room.alive_players() if p.seat != bot.seat]
                if candidates:
                    poison_target = engine.rng.choice(candidates)

            cues.extend(
                engine.handle_action(
                    room,
                    bot.player_id,
                    "night_action",
                    {"action": "witch", "save": save, "poison_target": poison_target},
                    now=now,
                )
            )
        return cues

    if phase == Phase.NIGHT_SEER:
        if room.is_ghost_phase or room.current_night is None:
            return cues
        seers = [p for p in room.find_role_players(Role.SEER, alive_only=True) if p.is_bot]
        if seers:
            bot = seers[0]
            night = room.current_night
            if night.seer_result is None and elapsed >= _action_delay(room, 0.2, 1.2):
                checked_seats = {rec.seat for rec in room.seer_history}
                unchecked = [
                    s for s in room.alive_seats() if s != bot.seat and s not in checked_seats
                ]
                pool = unchecked or [s for s in room.alive_seats() if s != bot.seat]
                if pool:
                    target = engine.rng.choice(pool)
                    cues.extend(
                        engine.handle_action(
                            room,
                            bot.player_id,
                            "night_action",
                            {"action": "seer_check", "target_seat": target},
                            now=now,
                        )
                    )
            elif night.seer_result is not None and not night.seer_acked and elapsed >= _action_delay(
                room, 0.4, 2.0
            ):
                cues.extend(
                    engine.handle_action(
                        room,
                        bot.player_id,
                        "night_action",
                        {"action": "seer_ack"},
                        now=now,
                    )
                )
        return cues

    if phase == Phase.NIGHT_HUNTER_STATUS:
        if room.is_ghost_phase or room.current_night is None or room.current_night.hunter_acked:
            return cues
        hunters = [p for p in room.find_role_players(Role.HUNTER, alive_only=True) if p.is_bot]
        if hunters and elapsed >= _action_delay(room, 0.2, 1.0):
            cues.extend(
                engine.handle_action(
                    room,
                    hunters[0].player_id,
                    "night_action",
                    {"action": "hunter_ack"},
                    now=now,
                )
            )
        return cues

    if phase == Phase.SHERIFF_SIGNUP:
        if elapsed < _action_delay(room, 0.2, 1.2):
            return cues
        for bot in room.alive_players():
            if not bot.is_bot or bot.seat in room.sheriff_signup_choices:
                continue
            if room.phase != Phase.SHERIFF_SIGNUP:
                break
            if bot.role == Role.SEER:
                run = True
            elif is_wolf_role(bot.role):
                run = engine.rng.random() < 0.35
            else:
                run = engine.rng.random() < 0.25
            cues.extend(
                engine.handle_action(
                    room,
                    bot.player_id,
                    "sheriff_signup",
                    {"run": run},
                    now=now,
                )
            )
        return cues

    if phase in (
        Phase.SHERIFF_SPEECH,
        Phase.SHERIFF_PK_SPEECH,
        Phase.DAY_SPEECH,
        Phase.DAY_PK_SPEECH,
    ):
        if room.current_speaker is None:
            return cues
        speaker = room.player_by_seat(room.current_speaker)
        if speaker and speaker.is_bot and elapsed >= _action_delay(room, 0.25, 2.5):
            # In SHERIFF_SPEECH, non-seer bots with >=2 candidates occasionally withdraw
            if (
                phase == Phase.SHERIFF_SPEECH
                and speaker.role != Role.SEER
                and len(room.sheriff_candidates) >= 3
                and engine.rng.random() < 0.25
            ):
                cues.extend(
                    engine.handle_action(
                        room, speaker.player_id, "sheriff_withdraw", {}, now=now
                    )
                )
            else:
                cues.extend(
                    engine.handle_action(room, speaker.player_id, "end_speech", {}, now=now)
                )
        return cues

    if phase in (Phase.SHERIFF_VOTE, Phase.SHERIFF_PK_VOTE):
        if elapsed < _action_delay(room, 0.2, 1.2):
            return cues
        targets = (
            list(room.sheriff_candidates)
            if phase == Phase.SHERIFF_VOTE
            else list(room.sheriff_pk_candidates)
        )
        for bot in room.alive_players():
            if room.phase != phase:
                break
            if not bot.is_bot or bot.seat in room.sheriff_ever_ran or bot.seat in room.current_votes:
                continue
            choice: Optional[int] = engine.rng.choice(targets) if targets else None
            cues.extend(
                engine.handle_action(
                    room,
                    bot.player_id,
                    "sheriff_vote",
                    {"target_seat": choice},
                    now=now,
                )
            )
        return cues

    if phase == Phase.DAY_ORDER_SELECT:
        if room.sheriff_seat is None:
            return cues
        sheriff = room.player_by_seat(room.sheriff_seat)
        if sheriff and sheriff.is_bot and elapsed >= _action_delay(room, 0.2, 1.2):
            direction = engine.rng.choice(["clockwise", "counterclockwise"])
            cues.extend(
                engine.handle_action(
                    room,
                    sheriff.player_id,
                    "choose_order",
                    {"direction": direction},
                    now=now,
                )
            )
        return cues

    if phase in (Phase.DAY_VOTE, Phase.DAY_PK_VOTE):
        if elapsed < _action_delay(room, 0.2, 1.2):
            return cues
        eligible_targets = (
            [p.seat for p in room.alive_players() if not p.idiot_flipped]
            if phase == Phase.DAY_VOTE
            else list(room.day_pk_candidates)
        )
        for bot in room.alive_players():
            if room.phase != phase:
                break
            if not bot.is_bot or not bot.can_vote or bot.seat in room.current_votes:
                continue
            if phase == Phase.DAY_PK_VOTE and bot.seat in room.day_pk_candidates:
                continue
            target = _choose_day_vote_target(engine, room, bot, eligible_targets)
            cues.extend(
                engine.handle_action(
                    room,
                    bot.player_id,
                    "day_vote",
                    {"target_seat": target},
                    now=now,
                )
            )
        return cues

    if phase == Phase.BADGE_TRANSFER and room.active_trigger is not None:
        actor = room.player_by_seat(room.active_trigger.actor_seat)
        if actor and actor.is_bot and elapsed >= _action_delay(room, 0.2, 1.5):
            valid = [p.seat for p in room.alive_players() if p.can_vote]
            target = _choose_badge_target(engine, room, actor, valid)
            cues.extend(
                engine.handle_action(
                    room,
                    actor.player_id,
                    "trigger_action",
                    {"action": "badge_transfer", "target_seat": target},
                    now=now,
                )
            )
        return cues

    if phase == Phase.HUNTER_SHOOT and room.active_trigger is not None:
        actor = room.player_by_seat(room.active_trigger.actor_seat)
        if actor and actor.is_bot and elapsed >= _action_delay(room, 0.2, 1.5):
            alive = room.alive_seats()
            target = None
            if alive:
                if room.active_trigger.actor_role == Role.WOLF_KING:
                    non_wolves = [
                        p.seat for p in room.alive_players() if not is_wolf_role(p.role)
                    ]
                    target = engine.rng.choice(non_wolves or alive)
                else:
                    non_idiot = [p.seat for p in room.alive_players() if not p.idiot_flipped]
                    target = engine.rng.choice(non_idiot or alive)
            cues.extend(
                engine.handle_action(
                    room,
                    actor.player_id,
                    "trigger_action",
                    {"action": "shoot", "target_seat": target},
                    now=now,
                )
            )
        return cues

    if phase == Phase.WHITE_WOLF_DRAG and room.active_trigger is not None:
        actor = room.player_by_seat(room.active_trigger.actor_seat)
        if actor and actor.is_bot and elapsed >= _action_delay(room, 0.2, 1.5):
            non_wolves = [p.seat for p in room.alive_players() if not is_wolf_role(p.role)]
            pool = non_wolves or room.alive_seats()
            target = engine.rng.choice(pool) if pool else None
            cues.extend(
                engine.handle_action(
                    room,
                    actor.player_id,
                    "trigger_action",
                    {"action": "white_wolf_drag", "target_seat": target},
                    now=now,
                )
            )
        return cues

    if phase == Phase.LAST_WORDS and room.active_trigger is not None:
        actor = room.player_by_seat(room.active_trigger.actor_seat)
        if actor and actor.is_bot and elapsed >= _action_delay(room, 0.25, 2.0):
            cues.extend(engine.handle_action(room, actor.player_id, "end_speech", {}, now=now))
        return cues

    if phase == Phase.IDIOT_REVEAL and room.last_idiot_reveal_seat is not None:
        idiot = room.player_by_seat(room.last_idiot_reveal_seat)
        if idiot and idiot.is_bot and elapsed >= _action_delay(room, 0.25, 1.5):
            cues.extend(
                engine.handle_action(
                    room,
                    idiot.player_id,
                    "trigger_action",
                    {"action": "ack"},
                    now=now,
                )
            )
        return cues

    return cues


def _choose_day_vote_target(
    engine: "GameEngine",
    room: RoomState,
    bot: PlayerState,
    eligible_targets: List[int],
) -> Optional[int]:
    if not eligible_targets:
        return None
    others = [s for s in eligible_targets if s != bot.seat]
    pool = others or eligible_targets

    if bot.role == Role.SEER:
        known_wolves = [
            rec.seat
            for rec in room.seer_history
            if rec.team == Team.WOLF and rec.seat in pool
        ]
        if known_wolves:
            return known_wolves[0]

    if is_wolf_role(bot.role):
        non_wolves = [
            s
            for s in pool
            if (p := room.player_by_seat(s)) is not None and not is_wolf_role(p.role)
        ]
        if non_wolves:
            return engine.rng.choice(non_wolves)

    return engine.rng.choice(pool)


def _choose_badge_target(
    engine: "GameEngine",
    room: RoomState,
    bot: PlayerState,
    valid: List[int],
) -> Optional[int]:
    if not valid:
        return None
    if bot.role == Role.SEER:
        known_good = [
            rec.seat
            for rec in room.seer_history
            if rec.team == Team.GOOD and rec.seat in valid
        ]
        if known_good:
            return known_good[-1]
    if is_wolf_role(bot.role):
        wolf_mates = [
            s
            for s in valid
            if (p := room.player_by_seat(s)) is not None and is_wolf_role(p.role)
        ]
        if wolf_mates:
            return engine.rng.choice(wolf_mates)
    return engine.rng.choice(valid)
