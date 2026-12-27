"""Core engine, preset, validator, night resolution, role, and win-condition tests.

Run: /usr/bin/python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import random
import unittest
from typing import Dict, List, Optional, Tuple

from backend.engine import EngineError, GameEngine
from backend.models import (
    DeathCause,
    Phase,
    PlayerState,
    Role,
    RoomState,
    RuleConfig,
    Team,
    VoiceCue,
)
from backend.presets import PRESETS, default_rules_for_preset, validate_role_counts


def make_custom_started_room(
    roles_by_seat: Dict[int, Role],
    rules: Optional[dict] = None,
    seed: int = 42,
    now: float = 1000.0,
) -> Tuple[GameEngine, RoomState, Dict[int, PlayerState]]:
    """Build a deterministic room in ROLE_REVEAL -> NIGHT_START with fixed roles per seat."""
    engine = GameEngine(rng=random.Random(seed))
    role_counts: Dict[str, int] = {}
    for role in roles_by_seat.values():
        role_counts[role.value] = role_counts.get(role.value, 0) + 1

    room = engine.create_room("TEST", preset_id="6p_starter", now=now)
    host, _ = engine.add_or_reconnect_player(room, name="Host", seat=1, now=now)

    merged_rules = {"fast_mode": False, "ghost_phase_mask": True}
    if rules:
        merged_rules.update(rules)

    engine.handle_action(
        room,
        host.player_id,
        "update_config",
        {"preset_id": "custom", "custom_roles": role_counts, "rules": merged_rules},
        now=now,
    )

    players_by_seat: Dict[int, PlayerState] = {1: host}
    for seat in sorted(roles_by_seat.keys()):
        if seat == 1:
            continue
        p, _ = engine.add_or_reconnect_player(room, name=f"P{seat}", seat=seat, now=now)
        players_by_seat[seat] = p

    engine.handle_action(room, host.player_id, "start_game", {}, now=now)
    # Override shuffled roles deterministically for controlled testing
    for seat, role in roles_by_seat.items():
        players_by_seat[seat].role = role

    # Confirm all players -> transitions directly to NIGHT_START
    for seat in sorted(players_by_seat.keys()):
        engine.handle_action(room, players_by_seat[seat].player_id, "confirm_role", {}, now=now)

    assert room.phase == Phase.NIGHT_START
    return engine, room, players_by_seat


def advance_to_next_phase(engine: GameEngine, room: RoomState, now: float) -> Tuple[float, List[VoiceCue]]:
    """Advance clock past current phase_deadline and tick once."""
    if room.phase_deadline is not None:
        now = max(now, room.phase_deadline + 0.05)
    else:
        now += 1.0
    _, cues = engine.tick(room, now=now)
    return now, cues


class TestPresetsAndValidators(unittest.TestCase):
    def test_all_six_presets(self) -> None:
        expected = {
            "6p_starter": (6, False, {"werewolf": 2, "villager": 2, "seer": 1, "hunter": 1}),
            "9p_standard": (9, True, {"werewolf": 3, "villager": 3, "seer": 1, "witch": 1, "hunter": 1}),
            "10p_standard": (10, True, {"werewolf": 3, "villager": 4, "seer": 1, "witch": 1, "hunter": 1}),
            "12p_yu_nv_lie_bai": (
                12,
                True,
                {"werewolf": 4, "villager": 4, "seer": 1, "witch": 1, "hunter": 1, "idiot": 1},
            ),
            "12p_wolf_king_guard": (
                12,
                True,
                {
                    "werewolf": 3,
                    "wolf_king": 1,
                    "villager": 4,
                    "seer": 1,
                    "witch": 1,
                    "hunter": 1,
                    "guard": 1,
                },
            ),
            "12p_white_wolf_guard": (
                12,
                True,
                {
                    "werewolf": 3,
                    "white_wolf_king": 1,
                    "villager": 4,
                    "seer": 1,
                    "witch": 1,
                    "hunter": 1,
                    "guard": 1,
                },
            ),
        }
        self.assertEqual(set(PRESETS.keys()), set(expected.keys()))
        for pid, (count, sheriff_default, roles) in expected.items():
            preset = PRESETS[pid]
            self.assertEqual(preset.player_count, count)
            self.assertEqual(preset.roles, roles)
            ok, err, norm = validate_role_counts(preset.roles)
            self.assertTrue(ok, f"{pid} failed validation: {err}")
            self.assertEqual(norm, roles)
            rules = default_rules_for_preset(pid)
            self.assertEqual(rules.sheriff_enabled, sheriff_default)

    def test_custom_board_validator_edge_cases(self) -> None:
        # 5p rejected
        ok, err, _ = validate_role_counts({"werewolf": 2, "villager": 2, "seer": 1})
        self.assertFalse(ok)
        self.assertIsNotNone(err)

        # 17p rejected
        ok, err, _ = validate_role_counts({"werewolf": 5, "villager": 11, "seer": 1})
        self.assertFalse(ok)
        self.assertIsNotNone(err)

        # 0 wolves rejected
        ok, err, _ = validate_role_counts({"werewolf": 0, "villager": 5, "seer": 1})
        self.assertFalse(ok)
        self.assertIsNotNone(err)

        # 0 good rejected
        ok, err, _ = validate_role_counts({"werewolf": 6})
        self.assertFalse(ok)
        self.assertIsNotNone(err)

        # Duplicate unique roles rejected
        for unique_role in ("wolf_king", "white_wolf_king", "seer", "witch", "hunter", "guard", "idiot"):
            cfg = {"werewolf": 2, "villager": 4, unique_role: 2}
            ok, err, _ = validate_role_counts(cfg)
            self.assertFalse(ok, f"Duplicate {unique_role} should be rejected")
            self.assertIsNotNone(err)

        # Negative & bool & unknown role rejected
        self.assertFalse(validate_role_counts({"werewolf": -1, "villager": 7})[0])
        self.assertFalse(validate_role_counts({"werewolf": True, "villager": 6})[0])
        self.assertFalse(validate_role_counts({"werewolf": 2, "villager": 4, "cupid": 1})[0])

        # Valid 6p and 16p custom boards accepted
        ok6, _, norm6 = validate_role_counts({"wolf_king": 1, "werewolf": 1, "villager": 3, "seer": 1})
        self.assertTrue(ok6)
        self.assertEqual(sum(norm6.values()), 6)

        ok16, _, norm16 = validate_role_counts(
            {
                "werewolf": 3,
                "wolf_king": 1,
                "white_wolf_king": 1,
                "villager": 6,
                "seer": 1,
                "witch": 1,
                "hunter": 1,
                "guard": 1,
                "idiot": 1,
            }
        )
        self.assertTrue(ok16)
        self.assertEqual(sum(norm16.values()), 16)

    def test_rule_config_validation(self) -> None:
        with self.assertRaises(ValueError):
            RuleConfig(win_mode="invalid")
        with self.assertRaises(ValueError):
            RuleConfig(witch_self_save="sometimes")
        with self.assertRaises(ValueError):
            RuleConfig(wolf_bomb_badge_rule="triple")
        with self.assertRaises(ValueError):
            RuleConfig(ambient_noise="thunder")
        with self.assertRaises(ValueError):
            RuleConfig(speech_seconds=3)
        with self.assertRaises(ValueError):
            RuleConfig(night_action_seconds=2)
        with self.assertRaises(ValueError):
            RuleConfig(speech_seconds=True)  # type: ignore[arg-type]
        # 0 speech seconds = unlimited
        cfg = RuleConfig(speech_seconds=0)
        self.assertEqual(cfg.speech_seconds, 0)


class TestNightResolutionTruthTable(unittest.TestCase):
    """Verify all 12 truth-table cases from CONTRACT.md Section 5.3 + conflict_kills=False."""

    def _run_night_scenario(
        self,
        *,
        wolf_hit: bool,
        guarded: bool,
        saved: bool,
        poisoned: bool,
        conflict_kills: bool = True,
        same_night_both: bool = False,
    ) -> Tuple[GameEngine, RoomState, Dict[int, PlayerState], Optional[bool]]:
        # Target under test is seat 5 (Hunter!) so we also verify Hunter eligibility & NIGHT_HUNTER_STATUS!
        roles = {
            1: Role.WEREWOLF,
            2: Role.WEREWOLF,
            3: Role.GUARD,
            4: Role.WITCH,
            5: Role.HUNTER,
            6: Role.SEER,
            7: Role.VILLAGER,
            8: Role.VILLAGER,
        }
        engine, room, p = make_custom_started_room(
            roles,
            rules={
                "sheriff_enabled": False,
                "guard_witch_conflict_kills": conflict_kills,
                "witch_same_night_both": same_night_both,
                "first_night_last_words": False,
            },
        )
        now = 1000.0
        # NIGHT_START -> NIGHT_GUARD
        now, _ = advance_to_next_phase(engine, room, now)
        self.assertEqual(room.phase, Phase.NIGHT_GUARD)

        engine.handle_action(
            room,
            p[3].player_id,
            "night_action",
            {"action": "guard", "target_seat": 5 if guarded else None},
            now=now,
        )
        now, _ = advance_to_next_phase(engine, room, now)
        self.assertEqual(room.phase, Phase.NIGHT_WOLF)

        wolf_target = 5 if wolf_hit else None
        for ws in (1, 2):
            engine.handle_action(
                room,
                p[ws].player_id,
                "night_action",
                {"action": "wolf_kill", "target_seat": wolf_target, "lock": True},
                now=now,
            )
        now, _ = advance_to_next_phase(engine, room, now)
        self.assertEqual(room.phase, Phase.NIGHT_WITCH)

        engine.handle_action(
            room,
            p[4].player_id,
            "night_action",
            {"action": "witch", "save": saved, "poison_target": 5 if poisoned else None},
            now=now,
        )
        now, _ = advance_to_next_phase(engine, room, now)
        self.assertEqual(room.phase, Phase.NIGHT_SEER)

        engine.handle_action(
            room,
            p[6].player_id,
            "night_action",
            {"action": "seer_check", "target_seat": 1},
            now=now,
        )
        engine.handle_action(room, p[6].player_id, "night_action", {"action": "seer_ack"}, now=now)
        now, _ = advance_to_next_phase(engine, room, now)
        self.assertEqual(room.phase, Phase.NIGHT_HUNTER_STATUS)

        hunter_view = engine.project_player(room, p[5].player_id, now=now)
        hunter_status_can_shoot = hunter_view["self"]["private"]["hunter_can_shoot"]

        engine.handle_action(room, p[5].player_id, "night_action", {"action": "hunter_ack"}, now=now)
        now, _ = advance_to_next_phase(engine, room, now)
        self.assertEqual(room.phase, Phase.DAWN_ANNOUNCE)

        # Drain DAWN_ANNOUNCE into triggers / DAY_ORDER_SELECT
        now, _ = advance_to_next_phase(engine, room, now)
        return engine, room, p, hunter_status_can_shoot

    def test_all_12_cases_and_conflict_toggle(self) -> None:
        # Case 1: W=0 G=0 S=0 P=0 -> survives
        _, room, p, can_shoot = self._run_night_scenario(wolf_hit=False, guarded=False, saved=False, poisoned=False)
        self.assertTrue(p[5].alive)
        self.assertTrue(can_shoot)
        self.assertEqual(room.last_dawn_deaths, [])

        # Case 2: W=0 G=1 S=0 P=0 -> survives
        _, room, p, can_shoot = self._run_night_scenario(wolf_hit=False, guarded=True, saved=False, poisoned=False)
        self.assertTrue(p[5].alive)
        self.assertTrue(can_shoot)

        # Case 3: W=0 G=0 S=0 P=1 -> dies WITCH_POISON, Hunter CANNOT shoot
        _, room, p, can_shoot = self._run_night_scenario(wolf_hit=False, guarded=False, saved=False, poisoned=True)
        self.assertFalse(p[5].alive)
        self.assertEqual(p[5].death_cause, DeathCause.WITCH_POISON)
        self.assertFalse(can_shoot)
        self.assertNotEqual(room.phase, Phase.HUNTER_SHOOT)

        # Case 4: W=0 G=1 S=0 P=1 -> Guard NEVER blocks poison! Dies WITCH_POISON, Hunter CANNOT shoot
        _, room, p, can_shoot = self._run_night_scenario(wolf_hit=False, guarded=True, saved=False, poisoned=True)
        self.assertFalse(p[5].alive)
        self.assertEqual(p[5].death_cause, DeathCause.WITCH_POISON)
        self.assertFalse(can_shoot)
        self.assertNotEqual(room.phase, Phase.HUNTER_SHOOT)

        # Case 5: W=1 G=0 S=0 P=0 -> dies WOLF_KILL, Hunter CAN shoot -> enters HUNTER_SHOOT!
        _, room, p, can_shoot = self._run_night_scenario(wolf_hit=True, guarded=False, saved=False, poisoned=False)
        self.assertFalse(p[5].alive)
        self.assertEqual(p[5].death_cause, DeathCause.WOLF_KILL)
        self.assertTrue(can_shoot)
        self.assertEqual(room.phase, Phase.HUNTER_SHOOT)

        # Case 6: W=1 G=1 S=0 P=0 -> survives (Guarded)
        _, room, p, can_shoot = self._run_night_scenario(wolf_hit=True, guarded=True, saved=False, poisoned=False)
        self.assertTrue(p[5].alive)
        self.assertTrue(can_shoot)

        # Case 7: W=1 G=0 S=1 P=0 -> survives (Saved)
        _, room, p, can_shoot = self._run_night_scenario(wolf_hit=True, guarded=False, saved=True, poisoned=False)
        self.assertTrue(p[5].alive)
        self.assertTrue(can_shoot)

        # Case 8a: W=1 G=1 S=1 P=0 with conflict_kills=True -> 同守同救奶穿 dies MILK_PIERCE, Hunter CANNOT shoot
        _, room, p, can_shoot = self._run_night_scenario(
            wolf_hit=True, guarded=True, saved=True, poisoned=False, conflict_kills=True
        )
        self.assertFalse(p[5].alive)
        self.assertEqual(p[5].death_cause, DeathCause.MILK_PIERCE)
        self.assertFalse(can_shoot)
        self.assertNotEqual(room.phase, Phase.HUNTER_SHOOT)

        # Case 8b: W=1 G=1 S=1 P=0 with conflict_kills=False -> survives!
        _, room, p, can_shoot = self._run_night_scenario(
            wolf_hit=True, guarded=True, saved=True, poisoned=False, conflict_kills=False
        )
        self.assertTrue(p[5].alive)
        self.assertTrue(can_shoot)

        # Case 9: W=1 G=0 S=0 P=1 -> poison priority suppresses Hunter even if wolf-killed!
        _, room, p, can_shoot = self._run_night_scenario(wolf_hit=True, guarded=False, saved=False, poisoned=True)
        self.assertFalse(p[5].alive)
        self.assertEqual(p[5].death_cause, DeathCause.WITCH_POISON)
        self.assertFalse(can_shoot)
        self.assertNotEqual(room.phase, Phase.HUNTER_SHOOT)

        # Case 10: W=1 G=1 S=0 P=1 -> dies WITCH_POISON, Hunter CANNOT shoot
        _, room, p, can_shoot = self._run_night_scenario(wolf_hit=True, guarded=True, saved=False, poisoned=True)
        self.assertFalse(p[5].alive)
        self.assertEqual(p[5].death_cause, DeathCause.WITCH_POISON)
        self.assertFalse(can_shoot)
        self.assertNotEqual(room.phase, Phase.HUNTER_SHOOT)

        # Case 11: W=1 G=0 S=1 P=1 (same_night_both=True) -> dies WITCH_POISON, Hunter CANNOT shoot
        _, room, p, can_shoot = self._run_night_scenario(
            wolf_hit=True, guarded=False, saved=True, poisoned=True, same_night_both=True
        )
        self.assertFalse(p[5].alive)
        self.assertEqual(p[5].death_cause, DeathCause.WITCH_POISON)
        self.assertFalse(can_shoot)
        self.assertNotEqual(room.phase, Phase.HUNTER_SHOOT)

        # Case 12: W=1 G=1 S=1 P=1 (same_night_both=True) -> dies WITCH_POISON, Hunter CANNOT shoot
        _, room, p, can_shoot = self._run_night_scenario(
            wolf_hit=True, guarded=True, saved=True, poisoned=True, same_night_both=True
        )
        self.assertFalse(p[5].alive)
        self.assertEqual(p[5].death_cause, DeathCause.WITCH_POISON)
        self.assertFalse(can_shoot)
        self.assertNotEqual(room.phase, Phase.HUNTER_SHOOT)


class TestRoleMechanics(unittest.TestCase):
    def test_guard_consecutive_self_and_empty_reset(self) -> None:
        roles = {
            1: Role.WEREWOLF,
            2: Role.WEREWOLF,
            3: Role.GUARD,
            4: Role.VILLAGER,
            5: Role.VILLAGER,
            6: Role.VILLAGER,
        }
        engine, room, p = make_custom_started_room(
            roles, rules={"sheriff_enabled": False, "first_night_last_words": False}
        )
        now = 1000.0
        # Night 1: Guard self-guards seat 3
        now, _ = advance_to_next_phase(engine, room, now)
        self.assertEqual(room.phase, Phase.NIGHT_GUARD)
        engine.handle_action(room, p[3].player_id, "night_action", {"action": "guard", "target_seat": 3}, now=now)
        # Finish Night 1 (wolves empty knife -> peace -> skip day via host next_phase)
        now, _ = advance_to_next_phase(engine, room, now)  # NIGHT_WOLF
        now, _ = advance_to_next_phase(engine, room, now)  # DAWN_ANNOUNCE
        now, _ = advance_to_next_phase(engine, room, now)  # DAY_SPEECH
        engine.handle_action(room, p[1].player_id, "host_control", {"command": "next_phase"}, now=now)  # DAY_VOTE
        engine.handle_action(room, p[1].player_id, "host_control", {"command": "next_phase"}, now=now)  # NIGHT_START (N2)
        self.assertEqual(room.night_number, 2)
        self.assertEqual(room.last_guard_target, 3)

        # Night 2: Guard CANNOT guard seat 3 again!
        now, _ = advance_to_next_phase(engine, room, now)
        self.assertEqual(room.phase, Phase.NIGHT_GUARD)
        guard_view = engine.project_player(room, p[3].player_id, now=now)
        self.assertNotIn(3, guard_view["self"]["private"]["valid_targets"])
        with self.assertRaises(EngineError) as ctx:
            engine.handle_action(room, p[3].player_id, "night_action", {"action": "guard", "target_seat": 3}, now=now)
        self.assertEqual(ctx.exception.code, "consecutive_guard")

        # Empty guard resets last_guard_target!
        engine.handle_action(room, p[3].player_id, "night_action", {"action": "guard", "target_seat": None}, now=now)
        now, _ = advance_to_next_phase(engine, room, now)  # NIGHT_WOLF
        self.assertIsNone(room.last_guard_target)
        now, _ = advance_to_next_phase(engine, room, now)  # DAWN
        now, _ = advance_to_next_phase(engine, room, now)  # DAY_SPEECH
        engine.handle_action(room, p[1].player_id, "host_control", {"command": "next_phase"}, now=now)
        engine.handle_action(room, p[1].player_id, "host_control", {"command": "next_phase"}, now=now)
        self.assertEqual(room.night_number, 3)

        # Night 3: Guard CAN self-guard seat 3 again!
        now, _ = advance_to_next_phase(engine, room, now)
        self.assertEqual(room.phase, Phase.NIGHT_GUARD)
        engine.handle_action(room, p[3].player_id, "night_action", {"action": "guard", "target_seat": 3}, now=now)
        self.assertEqual(room.current_night.guard_target, 3)  # type: ignore[union-attr]

    def test_wolf_unanimous_lock_early_close_split_plurality_tiebreak_empty(self) -> None:
        roles = {
            1: Role.WEREWOLF,
            2: Role.WEREWOLF,
            3: Role.WEREWOLF,
            4: Role.VILLAGER,
            5: Role.VILLAGER,
            6: Role.VILLAGER,
            7: Role.SEER,
        }
        # 1) Unanimous lock waits for phase_min_until, then closes early before phase_deadline!
        engine, room, p = make_custom_started_room(roles, rules={"sheriff_enabled": False})
        now = 1000.0
        now, _ = advance_to_next_phase(engine, room, now)
        self.assertEqual(room.phase, Phase.NIGHT_WOLF)
        assert room.phase_min_until is not None and room.phase_deadline is not None
        self.assertLess(room.phase_min_until, room.phase_deadline)

        for ws in (1, 2, 3):
            engine.handle_action(
                room, p[ws].player_id, "night_action", {"action": "wolf_kill", "target_seat": 4, "lock": True}, now=now
            )
        # Before phase_min_until -> must NOT close yet!
        engine.tick(room, now=room.phase_min_until - 0.5)
        self.assertEqual(room.phase, Phase.NIGHT_WOLF)
        # Right after phase_min_until (still well before phase_deadline!) -> closes early!
        engine.tick(room, now=room.phase_min_until + 0.05)
        self.assertEqual(room.phase, Phase.NIGHT_SEER)
        self.assertEqual(room.current_night.wolf_target, 4)  # type: ignore[union-attr]

        # 2) Split vote plurality (2 votes for seat 5 vs 1 vote for seat 4 -> seat 5)
        engine, room, p = make_custom_started_room(roles, rules={"sheriff_enabled": False})
        now = 1000.0
        now, _ = advance_to_next_phase(engine, room, now)
        engine.handle_action(room, p[1].player_id, "night_action", {"action": "wolf_kill", "target_seat": 4, "lock": True}, now=now)
        engine.handle_action(room, p[2].player_id, "night_action", {"action": "wolf_kill", "target_seat": 5, "lock": True}, now=now)
        engine.handle_action(room, p[3].player_id, "night_action", {"action": "wolf_kill", "target_seat": 5, "lock": True}, now=now)
        # Disagreed -> does NOT close early at min_until
        engine.tick(room, now=room.phase_min_until + 0.1)  # type: ignore[operator]
        self.assertEqual(room.phase, Phase.NIGHT_WOLF)
        # At deadline -> plurality wins (5)
        now, _ = advance_to_next_phase(engine, room, now)
        self.assertEqual(room.phase, Phase.NIGHT_SEER)
        self.assertEqual(room.current_night.wolf_target, 5)  # type: ignore[union-attr]

        # 3) Tiebreak -> lowest-seat wolf's target wins (seat 1 votes 6, seat 2 votes 5, seat 3 votes 4 -> 6!)
        engine, room, p = make_custom_started_room(roles, rules={"sheriff_enabled": False})
        now = 1000.0
        now, _ = advance_to_next_phase(engine, room, now)
        engine.handle_action(room, p[3].player_id, "night_action", {"action": "wolf_kill", "target_seat": 4, "lock": False}, now=now)
        engine.handle_action(room, p[2].player_id, "night_action", {"action": "wolf_kill", "target_seat": 5, "lock": False}, now=now)
        engine.handle_action(room, p[1].player_id, "night_action", {"action": "wolf_kill", "target_seat": 6, "lock": False}, now=now)
        now, _ = advance_to_next_phase(engine, room, now)
        self.assertEqual(room.current_night.wolf_target, 6)  # type: ignore[union-attr]

        # 4) Empty knife (explicit None or no votes)
        engine, room, p = make_custom_started_room(roles, rules={"sheriff_enabled": False})
        now = 1000.0
        now, _ = advance_to_next_phase(engine, room, now)
        for ws in (1, 2, 3):
            engine.handle_action(room, p[ws].player_id, "night_action", {"action": "wolf_kill", "target_seat": None, "lock": True}, now=now)
        now, _ = advance_to_next_phase(engine, room, now)
        self.assertIsNone(room.current_night.wolf_target)  # type: ignore[union-attr]

    def test_witch_self_save_rules_dual_potion_and_antidote_visibility(self) -> None:
        roles = {
            1: Role.WEREWOLF,
            2: Role.WEREWOLF,
            3: Role.WITCH,
            4: Role.VILLAGER,
            5: Role.VILLAGER,
            6: Role.VILLAGER,
        }

        # 1) witch_self_save = "never": cannot self-save even on Night 1
        engine, room, p = make_custom_started_room(
            roles, rules={"sheriff_enabled": False, "witch_self_save": "never"}
        )
        now = 1000.0
        now, _ = advance_to_next_phase(engine, room, now)  # NIGHT_WOLF
        for ws in (1, 2):
            engine.handle_action(room, p[ws].player_id, "night_action", {"action": "wolf_kill", "target_seat": 3, "lock": True}, now=now)
        now, _ = advance_to_next_phase(engine, room, now)  # NIGHT_WITCH
        wview = engine.project_player(room, p[3].player_id, now=now)
        self.assertFalse(wview["self"]["private"]["can_save"])
        with self.assertRaises(EngineError) as ctx:
            engine.handle_action(room, p[3].player_id, "night_action", {"action": "witch", "save": True, "poison_target": None}, now=now)
        self.assertEqual(ctx.exception.code, "self_save_forbidden")

        # Cannot poison self
        with self.assertRaises(EngineError) as ctx:
            engine.handle_action(room, p[3].player_id, "night_action", {"action": "witch", "save": False, "poison_target": 3}, now=now)
        self.assertEqual(ctx.exception.code, "invalid_target")

        # 2) witch_self_save = "first_night": allowed on N1; rejected on N2; also test witch_same_night_both=False
        engine, room, p = make_custom_started_room(
            roles, rules={"sheriff_enabled": False, "witch_self_save": "first_night", "witch_same_night_both": False}
        )
        now = 1000.0
        now, _ = advance_to_next_phase(engine, room, now)  # NIGHT_WOLF
        for ws in (1, 2):
            engine.handle_action(room, p[ws].player_id, "night_action", {"action": "wolf_kill", "target_seat": 3, "lock": True}, now=now)
        now, _ = advance_to_next_phase(engine, room, now)  # NIGHT_WITCH
        # Dual potion rejected when witch_same_night_both=False
        with self.assertRaises(EngineError) as ctx:
            engine.handle_action(room, p[3].player_id, "night_action", {"action": "witch", "save": True, "poison_target": 1}, now=now)
        self.assertEqual(ctx.exception.code, "double_potion_forbidden")
        # Self-save allowed on Night 1!
        engine.handle_action(room, p[3].player_id, "night_action", {"action": "witch", "save": True, "poison_target": None}, now=now)
        now, _ = advance_to_next_phase(engine, room, now)  # DAWN (peace!)
        self.assertFalse(room.witch_has_antidote)
        self.assertTrue(p[3].alive)

        # Skip Day 1 -> Night 2: antidote spent -> wolf_target MUST be None & can_see_wolf_target=False!
        now, _ = advance_to_next_phase(engine, room, now)  # DAY_SPEECH
        engine.handle_action(room, p[1].player_id, "host_control", {"command": "next_phase"}, now=now)  # DAY_VOTE
        engine.handle_action(room, p[1].player_id, "host_control", {"command": "next_phase"}, now=now)  # NIGHT_START (N2)
        now, _ = advance_to_next_phase(engine, room, now)  # NIGHT_WOLF
        for ws in (1, 2):
            engine.handle_action(room, p[ws].player_id, "night_action", {"action": "wolf_kill", "target_seat": 4, "lock": True}, now=now)
        now, _ = advance_to_next_phase(engine, room, now)  # NIGHT_WITCH
        wview = engine.project_player(room, p[3].player_id, now=now)["self"]["private"]
        self.assertFalse(wview["can_see_wolf_target"])
        self.assertIsNone(wview["wolf_target"])

        # Same check with witch_see_kill_without_antidote=True -> wolf_target visible, can_save=False!
        room.rules = room.rules.apply_patch({"witch_see_kill_without_antidote": True})
        wview2 = engine.project_player(room, p[3].player_id, now=now)["self"]["private"]
        self.assertTrue(wview2["can_see_wolf_target"])
        self.assertEqual(wview2["wolf_target"], 4)
        self.assertFalse(wview2["can_save"])

        # 3) first_night rejects N2 self-save vs always allows N2 self-save
        for mode, should_allow in (("first_night", False), ("always", True)):
            engine, room, p = make_custom_started_room(
                roles, rules={"sheriff_enabled": False, "witch_self_save": mode}
            )
            now = 1000.0
            # Night 1: empty knife, no potion used -> keep antidote for Night 2
            now, _ = advance_to_next_phase(engine, room, now)  # NIGHT_WOLF
            now, _ = advance_to_next_phase(engine, room, now)  # NIGHT_WITCH
            now, _ = advance_to_next_phase(engine, room, now)  # DAWN
            now, _ = advance_to_next_phase(engine, room, now)  # DAY_SPEECH
            engine.handle_action(room, p[1].player_id, "host_control", {"command": "next_phase"}, now=now)
            engine.handle_action(room, p[1].player_id, "host_control", {"command": "next_phase"}, now=now)
            self.assertEqual(room.night_number, 2)
            now, _ = advance_to_next_phase(engine, room, now)  # NIGHT_WOLF
            for ws in (1, 2):
                engine.handle_action(room, p[ws].player_id, "night_action", {"action": "wolf_kill", "target_seat": 3, "lock": True}, now=now)
            now, _ = advance_to_next_phase(engine, room, now)  # NIGHT_WITCH
            if should_allow:
                engine.handle_action(room, p[3].player_id, "night_action", {"action": "witch", "save": True, "poison_target": None}, now=now)
                self.assertTrue(room.current_night.witch_save)  # type: ignore[union-attr]
            else:
                with self.assertRaises(EngineError) as ctx:
                    engine.handle_action(room, p[3].player_id, "night_action", {"action": "witch", "save": True, "poison_target": None}, now=now)
                self.assertEqual(ctx.exception.code, "self_save_forbidden")

    def test_seer_checks_all_wolf_variants_and_good_roles(self) -> None:
        roles = {
            1: Role.WEREWOLF,
            2: Role.WOLF_KING,
            3: Role.WHITE_WOLF_KING,
            4: Role.SEER,
            5: Role.WITCH,
            6: Role.HUNTER,
            7: Role.GUARD,
            8: Role.IDIOT,
            9: Role.VILLAGER,
        }
        expected_teams = {
            1: "wolf",
            2: "wolf",
            3: "wolf",
            5: "good",
            6: "good",
            7: "good",
            8: "good",
            9: "good",
        }
        for target_seat, expected_team in expected_teams.items():
            engine, room, p = make_custom_started_room(roles, rules={"sheriff_enabled": False})
            now = 1000.0
            # Advance to NIGHT_SEER
            while room.phase != Phase.NIGHT_SEER:
                now, _ = advance_to_next_phase(engine, room, now)
            # Seer cannot check self
            with self.assertRaises(EngineError) as ctx:
                engine.handle_action(room, p[4].player_id, "night_action", {"action": "seer_check", "target_seat": 4}, now=now)
            self.assertEqual(ctx.exception.code, "invalid_target")

            engine.handle_action(room, p[4].player_id, "night_action", {"action": "seer_check", "target_seat": target_seat}, now=now)
            sview = engine.project_player(room, p[4].player_id, now=now)["self"]["private"]
            self.assertEqual(sview["checked_this_night"]["seat"], target_seat)
            self.assertEqual(sview["checked_this_night"]["team"], expected_team)
            # Cannot check twice in same night
            with self.assertRaises(EngineError) as ctx:
                other = 9 if target_seat != 9 else 8
                engine.handle_action(room, p[4].player_id, "night_action", {"action": "seer_check", "target_seat": other}, now=now)
            self.assertEqual(ctx.exception.code, "already_checked")


class TestWinConditions(unittest.TestCase):
    def test_side_vs_city_win_conditions(self) -> None:
        roles = {
            1: Role.WEREWOLF,
            2: Role.WEREWOLF,
            3: Role.SEER,
            4: Role.VILLAGER,
            5: Role.VILLAGER,
            6: Role.VILLAGER,
        }
        # SIDE (屠边): killing the only God (Seer) -> Wolf wins immediately!
        engine, room, p = make_custom_started_room(
            roles, rules={"sheriff_enabled": False, "win_mode": "side", "first_night_last_words": False}
        )
        now = 1000.0
        now, _ = advance_to_next_phase(engine, room, now)  # NIGHT_WOLF
        for ws in (1, 2):
            engine.handle_action(room, p[ws].player_id, "night_action", {"action": "wolf_kill", "target_seat": 3, "lock": True}, now=now)
        now, _ = advance_to_next_phase(engine, room, now)  # NIGHT_SEER
        now, _ = advance_to_next_phase(engine, room, now)  # DAWN
        now, _ = advance_to_next_phase(engine, room, now)  # triggers -> win check
        self.assertEqual(room.phase, Phase.GAME_OVER)
        self.assertEqual(room.winner, Team.WOLF)

        # CITY (屠城): killing the only God (Seer) while Villagers live -> game CONTINUES!
        engine2, room2, p2 = make_custom_started_room(
            roles, rules={"sheriff_enabled": False, "win_mode": "city", "first_night_last_words": False}
        )
        now = 1000.0
        now, _ = advance_to_next_phase(engine2, room2, now)
        for ws in (1, 2):
            engine2.handle_action(room2, p2[ws].player_id, "night_action", {"action": "wolf_kill", "target_seat": 3, "lock": True}, now=now)
        now, _ = advance_to_next_phase(engine2, room2, now)  # NIGHT_SEER
        now, _ = advance_to_next_phase(engine2, room2, now)  # DAWN
        now, _ = advance_to_next_phase(engine2, room2, now)  # DAY_SPEECH
        self.assertNotEqual(room2.phase, Phase.GAME_OVER)
        self.assertIsNone(room2.winner)

        # Killing ALL villagers while Gods live: SIDE -> Wolf wins; CITY -> continues!
        roles_vill = {
            1: Role.WEREWOLF,
            2: Role.WEREWOLF,
            3: Role.SEER,
            4: Role.GUARD,
            5: Role.HUNTER,
            6: Role.VILLAGER,
        }
        engine3, room3, p3 = make_custom_started_room(
            roles_vill, rules={"sheriff_enabled": False, "win_mode": "side", "first_night_last_words": False}
        )
        now = 1000.0
        now, _ = advance_to_next_phase(engine3, room3, now)  # NIGHT_GUARD
        now, _ = advance_to_next_phase(engine3, room3, now)  # NIGHT_WOLF
        for ws in (1, 2):
            engine3.handle_action(room3, p3[ws].player_id, "night_action", {"action": "wolf_kill", "target_seat": 6, "lock": True}, now=now)
        while room3.phase != Phase.DAWN_ANNOUNCE:
            now, _ = advance_to_next_phase(engine3, room3, now)
        now, _ = advance_to_next_phase(engine3, room3, now)
        self.assertEqual(room3.phase, Phase.GAME_OVER)
        self.assertEqual(room3.winner, Team.WOLF)

        # In CITY mode, when last good dies -> Wolf wins!
        p2[4].alive = False
        p2[5].alive = False
        p2[6].alive = False
        self.assertEqual(engine2._check_win(room2)[0], Team.WOLF)  # type: ignore[index]

    def test_mutual_annihilation_hunter_last_god_shoots_last_wolf_good_wins(self) -> None:
        # 1 Wolf vs 1 God (Hunter) + 4 Villagers (side mode)
        roles = {
            1: Role.WEREWOLF,
            2: Role.HUNTER,
            3: Role.VILLAGER,
            4: Role.VILLAGER,
            5: Role.VILLAGER,
            6: Role.VILLAGER,
        }
        engine, room, p = make_custom_started_room(
            roles, rules={"sheriff_enabled": False, "win_mode": "side", "first_night_last_words": False}
        )
        now = 1000.0
        now, _ = advance_to_next_phase(engine, room, now)  # NIGHT_WOLF
        engine.handle_action(room, p[1].player_id, "night_action", {"action": "wolf_kill", "target_seat": 2, "lock": True}, now=now)
        now, _ = advance_to_next_phase(engine, room, now)  # NIGHT_HUNTER_STATUS
        engine.handle_action(room, p[2].player_id, "night_action", {"action": "hunter_ack"}, now=now)
        now, _ = advance_to_next_phase(engine, room, now)  # DAWN_ANNOUNCE
        now, _ = advance_to_next_phase(engine, room, now)  # MUST enter HUNTER_SHOOT before declaring Wolf win!
        self.assertEqual(room.phase, Phase.HUNTER_SHOOT)
        self.assertIsNone(room.winner)

        # Hunter shoots last Wolf (seat 1) -> 0 wolves & 0 gods -> GOOD WINS!
        engine.handle_action(room, p[2].player_id, "trigger_action", {"action": "shoot", "target_seat": 1}, now=now)
        self.assertEqual(room.phase, Phase.GAME_OVER)
        self.assertEqual(room.winner, Team.GOOD)


if __name__ == "__main__":
    unittest.main()
