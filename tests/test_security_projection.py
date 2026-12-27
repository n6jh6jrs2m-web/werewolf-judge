"""Zero-leak projection audit & Ghost-Phase Indistinguishability tests.

Run: /usr/bin/python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import json
import random
import unittest
from typing import Any, Dict, List, Set

from backend.engine import EngineError, GameEngine
from backend.models import NIGHT_PHASES, Phase, Role, RoomState, VoiceCue
from backend.presets import PRESETS
from tests.test_engine_core import advance_to_next_phase, make_custom_started_room
from tests.test_engine_day_sheriff import finish_night_with_wolf_kill

FORBIDDEN_KEYS: Set[str] = {
    "is_ghost_phase",
    "pending_night_deaths",
    "deferred_dawn_deaths",
    "current_night",
}


def collect_all_keys(obj: Any) -> Set[str]:
    keys: Set[str] = set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            keys.add(str(k))
            keys.update(collect_all_keys(v))
    elif isinstance(obj, list):
        for item in obj:
            keys.update(collect_all_keys(item))
    return keys


class TestZeroLeakProjections(unittest.TestCase):
    def _assert_zero_leak_snapshot(self, engine: GameEngine, room: RoomState, now: float) -> None:
        is_over = room.phase == Phase.GAME_OVER
        all_tokens = {p.player_id: p.session_token for p in room.players.values()}

        # 1. Inspect DisplayViewState
        disp = engine.project_display(room, now=now)
        disp_keys = collect_all_keys(disp)
        self.assertTrue(
            FORBIDDEN_KEYS.isdisjoint(disp_keys),
            f"DisplayViewState leaked forbidden keys {FORBIDDEN_KEYS & disp_keys} in phase {room.phase}",
        )
        self.assertNotIn("self", disp)
        self.assertNotIn("wolf_target", disp_keys)
        disp_json = json.dumps(disp, ensure_ascii=False)
        for tok in all_tokens.values():
            self.assertNotIn(tok, disp_json, "DisplayViewState leaked a session_token!")

        if not is_over:
            self.assertEqual(disp["replay_log"], [], f"replay_log non-empty before GAME_OVER ({room.phase})")
            for pl in disp["players"]:
                self.assertIsNone(pl["role"], f"Display leaked role in {room.phase}")
                self.assertIsNone(pl["team"], f"Display leaked team in {room.phase}")
                self.assertIsNone(pl["death_cause"], f"Display leaked death_cause in {room.phase}")
        else:
            self.assertTrue(len(disp["replay_log"]) > 0)
            for pl in disp["players"]:
                self.assertIsNotNone(pl["role"])
                self.assertIsNotNone(pl["team"])

        # 2. Inspect EVERY seated player's PlayerViewState
        for player in room.seated_players():
            pv = engine.project_player(room, player.player_id, now=now)
            pv_keys = collect_all_keys(pv)
            self.assertTrue(
                FORBIDDEN_KEYS.isdisjoint(pv_keys),
                f"PlayerViewState leaked forbidden keys {FORBIDDEN_KEYS & pv_keys} in {room.phase}",
            )
            # No OTHER player's session_token anywhere in pv
            pv_json = json.dumps(pv, ensure_ascii=False)
            for other_pid, other_tok in all_tokens.items():
                if other_pid != player.player_id:
                    self.assertNotIn(other_tok, pv_json, "PlayerViewState leaked another player's session_token!")

            if not is_over:
                self.assertEqual(pv["replay_log"], [])
                for pl in pv["players"]:
                    self.assertIsNone(pl["role"])
                    self.assertIsNone(pl["team"])
                    self.assertIsNone(pl["death_cause"])

            # wolf_target must NEVER leak outside authorized alive Witch in NIGHT_WITCH
            priv = pv["self"]["private"]
            if "wolf_target" in priv:
                self.assertEqual(player.role, Role.WITCH)
                self.assertEqual(room.phase, Phase.NIGHT_WITCH)
                self.assertTrue(player.alive)
                if not priv["can_see_wolf_target"]:
                    self.assertIsNone(priv["wolf_target"])

    def test_full_multi_day_bot_games_across_all_6_presets_zero_leak(self) -> None:
        for idx, preset_id in enumerate(PRESETS.keys()):
            engine = GameEngine(rng=random.Random(100 + idx))
            now = 2000.0
            room = engine.create_room(f"R{idx:03d}", preset_id=preset_id, rules={"fast_mode": True}, now=now)
            host, _ = engine.add_or_reconnect_player(room, name="Host", seat=1, now=now)
            engine.handle_action(room, host.player_id, "add_bots", {}, now=now)
            # Mark host as bot-driven for full automated walkthrough while still projecting every seat
            host.is_bot = True
            self._assert_zero_leak_snapshot(engine, room, now)

            engine.handle_action(room, host.player_id, "start_game", {}, now=now)
            self._assert_zero_leak_snapshot(engine, room, now)

            steps = 0
            while room.phase != Phase.GAME_OVER and steps < 2500:
                now += 0.35
                changed, _ = engine.tick(room, now=now)
                if changed:
                    self._assert_zero_leak_snapshot(engine, room, now)
                steps += 1

            self.assertEqual(
                room.phase,
                Phase.GAME_OVER,
                f"Preset {preset_id} did not reach GAME_OVER within 2500 ticks (stuck in {room.phase})",
            )
            self._assert_zero_leak_snapshot(engine, room, now)


class TestGhostPhaseIndistinguishability(unittest.TestCase):
    def test_dead_night_roles_ghost_phase_mask_identical_cues_and_random_duration(self) -> None:
        roles = {
            1: Role.WEREWOLF,
            2: Role.WEREWOLF,
            3: Role.WOLF_KING,
            4: Role.GUARD,
            5: Role.WITCH,
            6: Role.SEER,
            7: Role.HUNTER,
            8: Role.VILLAGER,
            9: Role.VILLAGER,
            10: Role.VILLAGER,
            11: Role.VILLAGER,
            12: Role.WEREWOLF,
        }
        engine, room, p = make_custom_started_room(
            roles,
            rules={
                "sheriff_enabled": False,
                "first_night_last_words": False,
                "ghost_phase_mask": True,
                "fast_mode": False,
                "win_mode": "city",  # keep game running even after all 4 gods die!
            },
            seed=777,
        )
        now = 1000.0

        # Night 1 (all 4 gods ALIVE): capture exact wake/sleep VoiceCue texts & active_prompts!
        alive_wake: Dict[Phase, str] = {}
        alive_sleep: Dict[Phase, str] = {}
        alive_prompts: Dict[Phase, dict] = {}

        now, _ = advance_to_next_phase(engine, room, now)
        for target_phase in (
            Phase.NIGHT_GUARD,
            Phase.NIGHT_WOLF,
            Phase.NIGHT_WITCH,
            Phase.NIGHT_SEER,
            Phase.NIGHT_HUNTER_STATUS,
        ):
            self.assertEqual(room.phase, target_phase)
            self.assertFalse(room.is_ghost_phase)
            disp = engine.project_display(room, now=now)
            alive_wake[target_phase] = disp["last_voice_cue"]["text"]
            alive_prompts[target_phase] = dict(disp["active_prompt"])
            now, cues = advance_to_next_phase(engine, room, now)
            alive_sleep[target_phase] = cues[0].text

        self.assertEqual(room.phase, Phase.DAWN_ANNOUNCE)
        now, _ = advance_to_next_phase(engine, room, now)  # DAY_SPEECH

        # Kill Guard(4), Witch(5), Seer(6), Hunter(7)!
        for god_seat in (4, 5, 6, 7):
            p[god_seat].alive = False

        # Skip to Night 2!
        engine.handle_action(room, p[1].player_id, "host_control", {"command": "next_phase"}, now=now)
        engine.handle_action(room, p[1].player_id, "host_control", {"command": "next_phase"}, now=now)
        self.assertEqual(room.phase, Phase.NIGHT_START)
        self.assertEqual(room.night_number, 2)

        now, _ = advance_to_next_phase(engine, room, now)
        for dead_phase, dead_seat in (
            (Phase.NIGHT_GUARD, 4),
            (Phase.NIGHT_WOLF, None),
            (Phase.NIGHT_WITCH, 5),
            (Phase.NIGHT_SEER, 6),
            (Phase.NIGHT_HUNTER_STATUS, 7),
        ):
            self.assertEqual(room.phase, dead_phase)
            if dead_seat is not None:
                self.assertTrue(room.is_ghost_phase)
                assert room.phase_deadline is not None
                duration = room.phase_deadline - room.phase_started_at
                # Normal mode ghost wait MUST be randomized in [8.0, 14.0], NOT instant 0s!
                self.assertGreaterEqual(duration, 8.0)
                self.assertLessEqual(duration, 14.0)

                disp = engine.project_display(room, now=now)
                # Identical wake cue & active_prompt!
                self.assertEqual(disp["last_voice_cue"]["text"], alive_wake[dead_phase])
                self.assertEqual(disp["active_prompt"], alive_prompts[dead_phase])
                self.assertTrue(FORBIDDEN_KEYS.isdisjoint(collect_all_keys(disp)))

                # can_act == False for EVERY player (including dead role holder & Host)!
                for pl in room.seated_players():
                    pv = engine.project_player(room, pl.player_id, now=now)
                    self.assertFalse(pv["self"]["private"]["can_act"])
                    self.assertEqual(pv["self"]["available_actions"], [])
                    self.assertTrue(FORBIDDEN_KEYS.isdisjoint(collect_all_keys(pv)))

                # Attempting night_action during ghost phase MUST be rejected!
                with self.assertRaises(EngineError):
                    engine.handle_action(
                        room, p[dead_seat].player_id, "night_action", {"action": "guard", "target_seat": 1}, now=now
                    )

            now, cues = advance_to_next_phase(engine, room, now)
            if dead_seat is not None:
                # Identical sleep cue!
                self.assertEqual(cues[0].text, alive_sleep[dead_phase])

        # Verify ghost_phase_mask=False skips dead role phases cleanly
        room.rules = room.rules.apply_patch({"ghost_phase_mask": False})
        self.assertEqual(room.phase, Phase.DAWN_ANNOUNCE)
        now, _ = advance_to_next_phase(engine, room, now)  # DAY_SPEECH
        engine.handle_action(room, p[1].player_id, "host_control", {"command": "next_phase"}, now=now)
        engine.handle_action(room, p[1].player_id, "host_control", {"command": "next_phase"}, now=now)
        self.assertEqual(room.phase, Phase.NIGHT_START)
        now, _ = advance_to_next_phase(engine, room, now)
        # Skips dead NIGHT_GUARD -> straight to NIGHT_WOLF!
        self.assertEqual(room.phase, Phase.NIGHT_WOLF)
        now, _ = advance_to_next_phase(engine, room, now)
        # Skips dead NIGHT_WITCH, NIGHT_SEER, NIGHT_HUNTER_STATUS -> straight to DAWN_ANNOUNCE!
        self.assertEqual(room.phase, Phase.DAWN_ANNOUNCE)


if __name__ == "__main__":
    unittest.main()
