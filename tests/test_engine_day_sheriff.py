"""Daytime, Sheriff Election, Wolf Bomb, Idiot, Cascading Triggers & Host Controls tests.

Run: /usr/bin/python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import random
import unittest
from typing import Dict, List, Optional, Tuple

from backend.engine import EngineError, GameEngine
from backend.models import DeathCause, Phase, PlayerState, Role, RoomState, Team, VoiceCue
from tests.test_engine_core import advance_to_next_phase, make_custom_started_room


def finish_night_with_wolf_kill(
    engine: GameEngine,
    room: RoomState,
    p: Dict[int, PlayerState],
    wolf_target: Optional[int],
    now: float,
    *,
    witch_save: bool = False,
    witch_poison: Optional[int] = None,
    guard_target: Optional[int] = None,
) -> float:
    """Walk cleanly through a full night from NIGHT_START to first daytime phase."""
    assert room.phase == Phase.NIGHT_START
    now, _ = advance_to_next_phase(engine, room, now)
    while room.phase in (
        Phase.NIGHT_GUARD,
        Phase.NIGHT_WOLF,
        Phase.NIGHT_WITCH,
        Phase.NIGHT_SEER,
        Phase.NIGHT_HUNTER_STATUS,
    ):
        if not room.is_ghost_phase:
            if room.phase == Phase.NIGHT_GUARD:
                guards = [x for x in p.values() if x.role == Role.GUARD and x.alive]
                if guards:
                    engine.handle_action(
                        room,
                        guards[0].player_id,
                        "night_action",
                        {"action": "guard", "target_seat": guard_target},
                        now=now,
                    )
            elif room.phase == Phase.NIGHT_WOLF:
                wolves = [
                    x
                    for x in p.values()
                    if x.role in (Role.WEREWOLF, Role.WOLF_KING, Role.WHITE_WOLF_KING) and x.alive
                ]
                for w in wolves:
                    engine.handle_action(
                        room,
                        w.player_id,
                        "night_action",
                        {"action": "wolf_kill", "target_seat": wolf_target, "lock": True},
                        now=now,
                    )
            elif room.phase == Phase.NIGHT_WITCH:
                witches = [x for x in p.values() if x.role == Role.WITCH and x.alive]
                if witches:
                    engine.handle_action(
                        room,
                        witches[0].player_id,
                        "night_action",
                        {"action": "witch", "save": witch_save, "poison_target": witch_poison},
                        now=now,
                    )
            elif room.phase == Phase.NIGHT_SEER:
                seers = [x for x in p.values() if x.role == Role.SEER and x.alive]
                if seers:
                    engine.handle_action(room, seers[0].player_id, "night_action", {"action": "seer_ack"}, now=now)
            elif room.phase == Phase.NIGHT_HUNTER_STATUS:
                hunters = [x for x in p.values() if x.role == Role.HUNTER and x.alive]
                if hunters:
                    engine.handle_action(room, hunters[0].player_id, "night_action", {"action": "hunter_ack"}, now=now)
        now, _ = advance_to_next_phase(engine, room, now)
    return now


class TestSheriffElection(unittest.TestCase):
    def _base_9p(self, rules: Optional[dict] = None) -> Tuple[GameEngine, RoomState, Dict[int, PlayerState]]:
        roles = {
            1: Role.WEREWOLF,
            2: Role.WEREWOLF,
            3: Role.WEREWOLF,
            4: Role.SEER,
            5: Role.WITCH,
            6: Role.HUNTER,
            7: Role.VILLAGER,
            8: Role.VILLAGER,
            9: Role.VILLAGER,
        }
        merged = {"sheriff_enabled": True, "first_night_last_words": True}
        if rules:
            merged.update(rules)
        return make_custom_started_room(roles, rules=merged)

    def test_day1_sheriff_before_dawn_and_n1_victim_stays_alive_publicly(self) -> None:
        engine, room, p = self._base_9p()
        now = finish_night_with_wolf_kill(engine, room, p, wolf_target=7, now=1000.0)

        # Must enter SHERIFF_SIGNUP BEFORE DAWN_ANNOUNCE!
        self.assertEqual(room.phase, Phase.SHERIFF_SIGNUP)
        disp = engine.project_display(room, now=now)
        p7_pub = next(x for x in disp["players"] if x["seat"] == 7)
        self.assertTrue(p7_pub["alive"], "Night 1 victim MUST remain alive=True publicly during Day 1 Sheriff Election")
        self.assertIsNone(p7_pub["death_day"])

        # Even seat 7 (the Night 1 victim) can run and win Sheriff!
        for seat in range(1, 10):
            engine.handle_action(room, p[seat].player_id, "sheriff_signup", {"run": seat == 7}, now=now)
        # Single candidate -> auto-elected -> proceeds to DAWN_ANNOUNCE
        self.assertEqual(room.sheriff_seat, 7)
        self.assertEqual(room.phase, Phase.DAWN_ANNOUNCE)
        self.assertEqual(room.last_dawn_deaths, [7])
        self.assertFalse(p[7].alive)

        # Drain DAWN_ANNOUNCE -> BADGE_TRANSFER first, then LAST_WORDS!
        now, _ = advance_to_next_phase(engine, room, now)
        self.assertEqual(room.phase, Phase.BADGE_TRANSFER)
        engine.handle_action(room, p[7].player_id, "trigger_action", {"action": "badge_transfer", "target_seat": 4}, now=now)
        self.assertEqual(room.sheriff_seat, 4)
        self.assertEqual(room.phase, Phase.LAST_WORDS)
        engine.handle_action(room, p[7].player_id, "end_speech", {}, now=now)
        self.assertEqual(room.phase, Phase.DAY_ORDER_SELECT)

    def test_zero_candidates_badge_lost(self) -> None:
        engine, room, p = self._base_9p()
        now = finish_night_with_wolf_kill(engine, room, p, wolf_target=None, now=1000.0)
        self.assertEqual(room.phase, Phase.SHERIFF_SIGNUP)
        for seat in range(1, 10):
            engine.handle_action(room, p[seat].player_id, "sheriff_signup", {"run": False}, now=now)
        self.assertTrue(room.badge_swallowed)
        self.assertIsNone(room.sheriff_seat)
        self.assertEqual(room.phase, Phase.DAWN_ANNOUNCE)

    def test_all_players_run_badge_lost_immediately(self) -> None:
        engine, room, p = self._base_9p()
        now = finish_night_with_wolf_kill(engine, room, p, wolf_target=None, now=1000.0)
        self.assertEqual(room.phase, Phase.SHERIFF_SIGNUP)
        for seat in range(1, 10):
            engine.handle_action(room, p[seat].player_id, "sheriff_signup", {"run": True}, now=now)
        # Authentic rule: all players ran -> 0 under-badge voters -> badge lost immediately (no pointless 9 speeches!)
        self.assertTrue(room.badge_swallowed)
        self.assertIsNone(room.sheriff_seat)
        self.assertEqual(room.phase, Phase.DAWN_ANNOUNCE)

    def test_withdraw_preserves_ever_ran_and_pk_second_tie_loses_badge(self) -> None:
        engine, room, p = self._base_9p()
        now = finish_night_with_wolf_kill(engine, room, p, wolf_target=None, now=1000.0)
        # Seats 4, 5, 6 run; seats 1,2,3,7,8,9 do not run
        for seat in range(1, 10):
            engine.handle_action(room, p[seat].player_id, "sheriff_signup", {"run": seat in (4, 5, 6)}, now=now)
        self.assertEqual(room.phase, Phase.SHERIFF_SPEECH)
        self.assertEqual(room.sheriff_ever_ran, {4, 5, 6})

        # Seat 6 withdraws (退水)!
        engine.handle_action(room, p[6].player_id, "sheriff_withdraw", {}, now=now)
        self.assertNotIn(6, room.sheriff_candidates)
        self.assertIn(6, room.sheriff_ever_ran)

        # Finish remaining sheriff speeches
        while room.phase == Phase.SHERIFF_SPEECH:
            cur = room.current_speaker
            assert cur is not None
            engine.handle_action(room, p[cur].player_id, "end_speech", {}, now=now)

        self.assertEqual(room.phase, Phase.SHERIFF_VOTE)
        # Withdrawn player 6 MUST NOT be allowed to vote!
        p6_view = engine.project_player(room, p[6].player_id, now=now)["self"]["private"]
        self.assertFalse(p6_view["can_act"])
        with self.assertRaises(EngineError) as ctx:
            engine.handle_action(room, p[6].player_id, "sheriff_vote", {"target_seat": 4}, now=now)
        self.assertEqual(ctx.exception.code, "no_vote_right")

        # Tie vote: 1,2,3 -> 4; 7,8,9 -> 5 (3 vs 3) -> SHERIFF_PK_SPEECH!
        for s in (1, 2, 3):
            engine.handle_action(room, p[s].player_id, "sheriff_vote", {"target_seat": 4}, now=now)
        for s in (7, 8, 9):
            engine.handle_action(room, p[s].player_id, "sheriff_vote", {"target_seat": 5}, now=now)

        self.assertEqual(room.phase, Phase.SHERIFF_PK_SPEECH)
        self.assertEqual(room.sheriff_pk_candidates, [4, 5])

        # Finish PK speeches -> SHERIFF_PK_VOTE
        while room.phase == Phase.SHERIFF_PK_SPEECH:
            cur = room.current_speaker
            assert cur is not None
            engine.handle_action(room, p[cur].player_id, "end_speech", {}, now=now)
        self.assertEqual(room.phase, Phase.SHERIFF_PK_VOTE)

        # Withdrawn player 6 STILL cannot vote in SHERIFF_PK_VOTE!
        with self.assertRaises(EngineError) as ctx:
            engine.handle_action(room, p[6].player_id, "sheriff_vote", {"target_seat": 4}, now=now)
        self.assertEqual(ctx.exception.code, "no_vote_right")

        # 2nd tie -> badge lost!
        for s in (1, 2, 3):
            engine.handle_action(room, p[s].player_id, "sheriff_vote", {"target_seat": 4}, now=now)
        for s in (7, 8, 9):
            engine.handle_action(room, p[s].player_id, "sheriff_vote", {"target_seat": 5}, now=now)
        self.assertTrue(room.badge_swallowed)
        self.assertIsNone(room.sheriff_seat)
        self.assertEqual(room.phase, Phase.DAWN_ANNOUNCE)


class TestDawnOrderVoteAndIdiot(unittest.TestCase):
    def test_dawn_ascending_order_no_cause_hints_and_day1_vs_day2_last_words(self) -> None:
        roles = {
            1: Role.WEREWOLF,
            2: Role.WEREWOLF,
            3: Role.WEREWOLF,
            4: Role.SEER,
            5: Role.WITCH,
            6: Role.HUNTER,
            7: Role.VILLAGER,
            8: Role.VILLAGER,
            9: Role.VILLAGER,
        }
        engine, room, p = make_custom_started_room(
            roles, rules={"sheriff_enabled": False, "first_night_last_words": True}
        )
        # Night 1: Wolf kills seat 9, Witch poisons seat 4 -> deaths MUST be [4, 9] ascending!
        now = finish_night_with_wolf_kill(engine, room, p, wolf_target=9, witch_poison=4, now=1000.0)
        self.assertEqual(room.phase, Phase.DAWN_ANNOUNCE)
        self.assertEqual(room.last_dawn_deaths, [4, 9])

        # Verify zero cause-of-death hints in public log and voice cue
        disp = engine.project_display(room, now=now)
        cue_text = disp["last_voice_cue"]["text"]
        self.assertIn("4 号、9 号", cue_text)
        for forbidden_hint in ("毒", "狼刀", "奶穿", "poison", "wolf_kill"):
            self.assertNotIn(forbidden_hint, cue_text)
            for entry in disp["public_log"]:
                self.assertNotIn(forbidden_hint, entry["text"])

        # Day 1 -> both dead players get LAST_WORDS in ascending seat order (4 then 9)
        now, _ = advance_to_next_phase(engine, room, now)
        self.assertEqual(room.phase, Phase.LAST_WORDS)
        self.assertEqual(room.active_trigger.actor_seat, 4)  # type: ignore[union-attr]
        engine.handle_action(room, p[4].player_id, "end_speech", {}, now=now)
        self.assertEqual(room.phase, Phase.LAST_WORDS)
        self.assertEqual(room.active_trigger.actor_seat, 9)  # type: ignore[union-attr]
        engine.handle_action(room, p[9].player_id, "end_speech", {}, now=now)
        self.assertEqual(room.phase, Phase.DAY_SPEECH)

        # Skip Day 1 -> Night 2: Wolf kills seat 7 -> Day 2 DAWN has NO LAST_WORDS!
        engine.handle_action(room, p[1].player_id, "host_control", {"command": "next_phase"}, now=now)
        engine.handle_action(room, p[1].player_id, "host_control", {"command": "next_phase"}, now=now)
        now = finish_night_with_wolf_kill(engine, room, p, wolf_target=7, now=now)
        self.assertEqual(room.phase, Phase.DAWN_ANNOUNCE)
        self.assertEqual(room.day_number, 2)
        now, _ = advance_to_next_phase(engine, room, now)
        self.assertEqual(room.phase, Phase.DAY_SPEECH)

    def test_day_order_select_anchors_and_sheriff_always_last(self) -> None:
        roles = {
            1: Role.WEREWOLF,
            2: Role.WEREWOLF,
            3: Role.WEREWOLF,
            4: Role.SEER,
            5: Role.WITCH,
            6: Role.HUNTER,
            7: Role.VILLAGER,
            8: Role.VILLAGER,
            9: Role.VILLAGER,
        }
        # Case A: 1 dawn death (seat 3) -> anchor on dead seat 3; Sheriff is seat 5 -> Sheriff ALWAYS last!
        engine, room, p = make_custom_started_room(
            roles, rules={"sheriff_enabled": True, "first_night_last_words": False}
        )
        now = finish_night_with_wolf_kill(engine, room, p, wolf_target=3, now=1000.0)
        for s in range(1, 10):
            engine.handle_action(room, p[s].player_id, "sheriff_signup", {"run": s == 5}, now=now)
        now, _ = advance_to_next_phase(engine, room, now)  # DAWN -> DAY_ORDER_SELECT
        self.assertEqual(room.phase, Phase.DAY_ORDER_SELECT)
        engine.handle_action(room, p[5].player_id, "choose_order", {"direction": "clockwise"}, now=now)
        self.assertEqual(room.phase, Phase.DAY_SPEECH)
        # Alive excluding 3: clockwise after 3 is 4, (5 moved last), 6, 7, 8, 9, 1, 2, 5
        self.assertEqual(room.speech_queue, [4, 6, 7, 8, 9, 1, 2, 5])
        self.assertEqual(room.speech_queue[-1], 5)

        # Case B: 0 dawn deaths -> anchor on Sheriff 5 (counterclockwise: 4, 3, 2, 1, 9, 8, 7, 6, 5)
        engine, room, p = make_custom_started_room(
            roles, rules={"sheriff_enabled": True, "first_night_last_words": False}
        )
        now = finish_night_with_wolf_kill(engine, room, p, wolf_target=None, now=1000.0)
        for s in range(1, 10):
            engine.handle_action(room, p[s].player_id, "sheriff_signup", {"run": s == 5}, now=now)
        now, _ = advance_to_next_phase(engine, room, now)
        engine.handle_action(room, p[5].player_id, "choose_order", {"direction": "counterclockwise"}, now=now)
        self.assertEqual(room.speech_queue, [4, 3, 2, 1, 9, 8, 7, 6, 5])
        self.assertEqual(room.speech_queue[-1], 5)

        # Case C: 2 dawn deaths (seats 3 & 8) -> anchor on Sheriff 5!
        engine, room, p = make_custom_started_room(
            roles, rules={"sheriff_enabled": True, "first_night_last_words": False}
        )
        now = finish_night_with_wolf_kill(engine, room, p, wolf_target=3, witch_poison=8, now=1000.0)
        for s in range(1, 10):
            engine.handle_action(room, p[s].player_id, "sheriff_signup", {"run": s == 5}, now=now)
        now, _ = advance_to_next_phase(engine, room, now)
        engine.handle_action(room, p[5].player_id, "choose_order", {"direction": "clockwise"}, now=now)
        # Clockwise from Sheriff 5 (3 and 8 dead): 6, 7, 9, 1, 2, 4, 5
        self.assertEqual(room.speech_queue, [6, 7, 9, 1, 2, 4, 5])
        self.assertEqual(room.speech_queue[-1], 5)

    def test_sheriff_1_5x_vote_breaks_tie_and_flipped_idiot_rules(self) -> None:
        # 8p board where Idiot is the ONLY God to prove flipped Idiot keeps Gods alive for 屠边!
        roles = {
            1: Role.WEREWOLF,
            2: Role.WEREWOLF,
            3: Role.IDIOT,
            4: Role.VILLAGER,
            5: Role.VILLAGER,
            6: Role.VILLAGER,
            7: Role.VILLAGER,
            8: Role.VILLAGER,
        }
        engine, room, p = make_custom_started_room(
            roles, rules={"sheriff_enabled": True, "win_mode": "side", "first_night_last_words": False}
        )
        now = finish_night_with_wolf_kill(engine, room, p, wolf_target=None, now=1000.0)
        # Elect Seat 3 (Idiot) as Sheriff!
        for s in range(1, 9):
            engine.handle_action(room, p[s].player_id, "sheriff_signup", {"run": s == 3}, now=now)
        now, _ = advance_to_next_phase(engine, room, now)  # DAWN -> DAY_ORDER_SELECT
        engine.handle_action(room, p[3].player_id, "choose_order", {"direction": "clockwise"}, now=now)
        engine.handle_action(room, p[1].player_id, "host_control", {"command": "next_phase"}, now=now)  # DAY_VOTE

        # Day 1 Vote: Sheriff 3 + 4 + 5 vote for seat 1 (3.5 votes); seats 1,2,6 vote for seat 7 (3.0 votes); 7,8 abstain -> 3.5 vs 3.0 breaks tie!
        engine.handle_action(room, p[3].player_id, "day_vote", {"target_seat": 1}, now=now)
        engine.handle_action(room, p[4].player_id, "day_vote", {"target_seat": 1}, now=now)
        engine.handle_action(room, p[5].player_id, "day_vote", {"target_seat": 1}, now=now)
        engine.handle_action(room, p[1].player_id, "day_vote", {"target_seat": 7}, now=now)
        engine.handle_action(room, p[2].player_id, "day_vote", {"target_seat": 7}, now=now)
        engine.handle_action(room, p[6].player_id, "day_vote", {"target_seat": 7}, now=now)
        engine.handle_action(room, p[7].player_id, "day_vote", {"target_seat": None}, now=now)
        engine.handle_action(room, p[8].player_id, "day_vote", {"target_seat": None}, now=now)

        # Seat 1 exiled by Sheriff's 1.5x tiebreak!
        self.assertFalse(p[1].alive)
        self.assertEqual(room.vote_history[-1].tallies[1], 3.5)
        self.assertEqual(room.vote_history[-1].tallies[7], 3.0)
        self.assertEqual(room.phase, Phase.LAST_WORDS)
        engine.handle_action(room, p[1].player_id, "end_speech", {}, now=now)

        # Night 2: peace -> Day 2 -> exile Sheriff Idiot (seat 3)!
        now = finish_night_with_wolf_kill(engine, room, p, wolf_target=None, now=now)
        now, _ = advance_to_next_phase(engine, room, now)  # DAY_ORDER_SELECT
        engine.handle_action(room, p[3].player_id, "choose_order", {"direction": "clockwise"}, now=now)
        engine.handle_action(room, p[1].player_id, "host_control", {"command": "next_phase"}, now=now)  # DAY_VOTE
        for s in (2, 4, 5, 6, 7, 8):
            engine.handle_action(room, p[s].player_id, "day_vote", {"target_seat": 3}, now=now)
        engine.handle_action(room, p[3].player_id, "day_vote", {"target_seat": 2}, now=now)

        # Idiot flips! Stays alive (still counts as alive God for 屠边!), loses vote, loses Sheriff badge!
        self.assertEqual(room.phase, Phase.IDIOT_REVEAL)
        self.assertTrue(p[3].alive)
        self.assertTrue(p[3].idiot_flipped)
        self.assertEqual(p[3].revealed_role, Role.IDIOT)
        self.assertFalse(p[3].can_vote)
        self.assertIsNone(room.sheriff_seat)
        self.assertTrue(room.badge_swallowed)
        self.assertIsNone(room.winner)  # Still counts as alive God!

        engine.handle_action(room, p[3].player_id, "trigger_action", {"action": "ack"}, now=now)
        self.assertEqual(room.phase, Phase.NIGHT_START)

        # Night 3 -> Day 3 Vote: flipped Idiot CANNOT vote AND CANNOT be targeted!
        now = finish_night_with_wolf_kill(engine, room, p, wolf_target=None, now=now)
        now, _ = advance_to_next_phase(engine, room, now)  # DAY_SPEECH
        engine.handle_action(room, p[1].player_id, "host_control", {"command": "next_phase"}, now=now)  # DAY_VOTE
        with self.assertRaises(EngineError) as ctx:
            engine.handle_action(room, p[3].player_id, "day_vote", {"target_seat": 2}, now=now)
        self.assertEqual(ctx.exception.code, "no_vote_right")
        with self.assertRaises(EngineError) as ctx:
            engine.handle_action(room, p[2].player_id, "day_vote", {"target_seat": 3}, now=now)
        self.assertEqual(ctx.exception.code, "invalid_target")

        # Wolf kills flipped Idiot on Night 4 -> all Gods now dead -> Wolf wins 屠边!
        engine.handle_action(room, p[1].player_id, "host_control", {"command": "next_phase"}, now=now)  # NIGHT_START
        now = finish_night_with_wolf_kill(engine, room, p, wolf_target=3, now=now)
        now, _ = advance_to_next_phase(engine, room, now)
        self.assertEqual(room.phase, Phase.GAME_OVER)
        self.assertEqual(room.winner, Team.WOLF)


class TestWolfBombAndCascadingTriggers(unittest.TestCase):
    def test_wolf_bomb_during_sheriff_single_swallow(self) -> None:
        roles = {
            1: Role.WEREWOLF,
            2: Role.WEREWOLF,
            3: Role.WEREWOLF,
            4: Role.SEER,
            5: Role.WITCH,
            6: Role.HUNTER,
            7: Role.VILLAGER,
            8: Role.VILLAGER,
            9: Role.VILLAGER,
        }
        engine, room, p = make_custom_started_room(
            roles,
            rules={
                "sheriff_enabled": True,
                "wolf_bomb_badge_rule": "single_swallow",
                "first_night_last_words": True,
            },
        )
        # Night 1: Wolf kills seat 7
        now = finish_night_with_wolf_kill(engine, room, p, wolf_target=7, now=1000.0)
        self.assertEqual(room.phase, Phase.SHERIFF_SIGNUP)

        # Wolf 1 bombs during Sheriff Election -> single_swallow permanently swallows badge!
        engine.handle_action(room, p[1].player_id, "wolf_bomb", {}, now=now)
        self.assertTrue(room.badge_swallowed)
        self.assertFalse(room.sheriff_resume_next_day)
        self.assertEqual(room.phase, Phase.NIGHT_START)
        self.assertEqual(room.night_number, 2)

        # During Night 2, deferred N1 death (seat 7) MUST NOT leak publicly as alive=False!
        disp_n2 = engine.project_display(room, now=now)
        p7_pub = next(x for x in disp_n2["players"] if x["seat"] == 7)
        self.assertTrue(p7_pub["alive"], "Deferred N1 victim must NOT leak alive=False before Day 2 dawn!")
        self.assertIsNone(p7_pub["death_day"])

        # Night 2: Wolf kills seat 8 -> Day 2 DAWN announces BOTH 7 and 8, skips Sheriff, no last words!
        now = finish_night_with_wolf_kill(engine, room, p, wolf_target=8, now=now)
        self.assertEqual(room.phase, Phase.DAWN_ANNOUNCE)
        self.assertEqual(room.last_dawn_deaths, [7, 8])
        now, _ = advance_to_next_phase(engine, room, now)
        self.assertEqual(room.phase, Phase.DAY_SPEECH)

    def test_wolf_bomb_during_sheriff_double_swallow(self) -> None:
        roles = {
            1: Role.WEREWOLF,
            2: Role.WEREWOLF,
            3: Role.WEREWOLF,
            4: Role.SEER,
            5: Role.WITCH,
            6: Role.HUNTER,
            7: Role.VILLAGER,
            8: Role.VILLAGER,
            9: Role.VILLAGER,
        }
        engine, room, p = make_custom_started_room(
            roles,
            rules={
                "sheriff_enabled": True,
                "wolf_bomb_badge_rule": "double_swallow",
                "first_night_last_words": True,
            },
        )
        # Night 1: Wolf kills Hunter (seat 6)!
        now = finish_night_with_wolf_kill(engine, room, p, wolf_target=6, now=1000.0)
        self.assertEqual(room.phase, Phase.SHERIFF_SIGNUP)

        # 1st bomb during Day 1 Sheriff -> defers N1 deaths silently & sets sheriff_resume_next_day=True
        engine.handle_action(room, p[1].player_id, "wolf_bomb", {}, now=now)
        self.assertFalse(room.badge_swallowed)
        self.assertTrue(room.sheriff_resume_next_day)
        self.assertEqual(room.sheriff_bomb_count, 1)
        self.assertEqual(room.phase, Phase.NIGHT_START)
        self.assertEqual(room.night_number, 2)

        # During Night 2, deferred N1 death (seat 6) MUST NOT leak publicly as alive=False!
        disp_n2 = engine.project_display(room, now=now)
        p6_pub = next(x for x in disp_n2["players"] if x["seat"] == 6)
        self.assertTrue(p6_pub["alive"], "Deferred N1 victim must NOT leak alive=False during Night 2!")

        # Night 2: Wolf kills seat 7 -> Day 2 DAWN announces [6, 7], Hunter 6 shoots (e.g. skips), no last words -> resumes SHERIFF_SIGNUP!
        now = finish_night_with_wolf_kill(engine, room, p, wolf_target=7, now=now)
        self.assertEqual(room.phase, Phase.DAWN_ANNOUNCE)
        self.assertEqual(room.last_dawn_deaths, [6, 7])
        now, _ = advance_to_next_phase(engine, room, now)
        self.assertEqual(room.phase, Phase.HUNTER_SHOOT)
        self.assertEqual(room.active_trigger.actor_seat, 6)  # type: ignore[union-attr]
        engine.handle_action(room, p[6].player_id, "trigger_action", {"action": "shoot", "target_seat": None}, now=now)
        # Resumes Sheriff Election on Day 2!
        self.assertEqual(room.phase, Phase.SHERIFF_SIGNUP)

        # 2nd bomb during Day 2 Sheriff -> permanently swallows badge!
        engine.handle_action(room, p[2].player_id, "wolf_bomb", {}, now=now)
        self.assertTrue(room.badge_swallowed)
        self.assertFalse(room.sheriff_resume_next_day)
        self.assertEqual(room.sheriff_bomb_count, 2)
        self.assertEqual(room.phase, Phase.NIGHT_START)

    def test_cascading_chain_wwk_drag_hunter_wolf_king_sheriff_badge(self) -> None:
        roles = {
            1: Role.WHITE_WOLF_KING,
            2: Role.WOLF_KING,
            3: Role.WEREWOLF,
            4: Role.WEREWOLF,
            5: Role.HUNTER,
            6: Role.SEER,
            7: Role.WITCH,
            8: Role.GUARD,
            9: Role.VILLAGER,
            10: Role.VILLAGER,
            11: Role.VILLAGER,
            12: Role.VILLAGER,
        }
        engine, room, p = make_custom_started_room(
            roles, rules={"sheriff_enabled": True, "first_night_last_words": False}
        )
        now = finish_night_with_wolf_kill(engine, room, p, wolf_target=None, now=1000.0)
        # Elect Seat 9 (Villager) as Sheriff
        for s in range(1, 13):
            engine.handle_action(room, p[s].player_id, "sheriff_signup", {"run": s == 9}, now=now)
        now, _ = advance_to_next_phase(engine, room, now)  # DAWN -> DAY_ORDER_SELECT
        engine.handle_action(room, p[9].player_id, "choose_order", {"direction": "clockwise"}, now=now)
        self.assertEqual(room.phase, Phase.DAY_SPEECH)

        # 1. White Wolf King (1) daytime wolf_bomb -> WHITE_WOLF_DRAG
        engine.handle_action(room, p[1].player_id, "wolf_bomb", {}, now=now)
        self.assertEqual(room.phase, Phase.WHITE_WOLF_DRAG)
        self.assertEqual(room.active_trigger.actor_seat, 1)  # type: ignore[union-attr]

        # 2. WWK drags Hunter (5) -> HUNTER_SHOOT (actor=5, Hunter)
        engine.handle_action(room, p[1].player_id, "trigger_action", {"action": "white_wolf_drag", "target_seat": 5}, now=now)
        self.assertFalse(p[5].alive)
        self.assertEqual(p[5].death_cause, DeathCause.WHITE_WOLF_DRAG)
        self.assertEqual(room.phase, Phase.HUNTER_SHOOT)
        self.assertEqual(room.active_trigger.actor_seat, 5)  # type: ignore[union-attr]

        # 3. Hunter shoots Wolf King (2) -> HUNTER_SHOOT (actor=2, Wolf King)
        engine.handle_action(room, p[5].player_id, "trigger_action", {"action": "shoot", "target_seat": 2}, now=now)
        self.assertFalse(p[2].alive)
        self.assertEqual(p[2].death_cause, DeathCause.HUNTER_SHOT)
        self.assertEqual(room.phase, Phase.HUNTER_SHOOT)
        self.assertEqual(room.active_trigger.actor_seat, 2)  # type: ignore[union-attr]
        self.assertEqual(room.active_trigger.actor_role, Role.WOLF_KING)  # type: ignore[union-attr]

        # 4. Wolf King shoots Sheriff (9) -> BADGE_TRANSFER (actor=9)
        engine.handle_action(room, p[2].player_id, "trigger_action", {"action": "shoot", "target_seat": 9}, now=now)
        self.assertFalse(p[9].alive)
        self.assertEqual(p[9].death_cause, DeathCause.WOLF_KING_SHOT)
        self.assertEqual(room.phase, Phase.BADGE_TRANSFER)
        self.assertEqual(room.active_trigger.actor_seat, 9)  # type: ignore[union-attr]

        # 5. Sheriff transfers badge to Seat 10 -> NIGHT_START!
        engine.handle_action(room, p[9].player_id, "trigger_action", {"action": "badge_transfer", "target_seat": 10}, now=now)
        self.assertEqual(room.sheriff_seat, 10)
        self.assertEqual(room.phase, Phase.NIGHT_START)

    def test_wolf_king_no_shoot_on_bomb_or_poison_and_wwk_no_drag_on_exile(self) -> None:
        roles = {
            1: Role.WOLF_KING,
            2: Role.WHITE_WOLF_KING,
            3: Role.WEREWOLF,
            4: Role.WITCH,
            5: Role.VILLAGER,
            6: Role.VILLAGER,
            7: Role.VILLAGER,
            8: Role.SEER,
        }
        # A) Wolf King poisoned -> NO shoot!
        engine, room, p = make_custom_started_room(
            roles, rules={"sheriff_enabled": False, "first_night_last_words": False}
        )
        now = finish_night_with_wolf_kill(engine, room, p, wolf_target=None, witch_poison=1, now=1000.0)
        now, _ = advance_to_next_phase(engine, room, now)
        self.assertFalse(p[1].alive)
        self.assertEqual(p[1].death_cause, DeathCause.WITCH_POISON)
        self.assertEqual(room.phase, Phase.DAY_SPEECH)

        # B) White Wolf King exiled normally -> NO WHITE_WOLF_DRAG (goes directly to LAST_WORDS)!
        engine.handle_action(room, p[1].player_id, "host_control", {"command": "next_phase"}, now=now)  # DAY_VOTE
        for s in (4, 5, 6, 7, 8):
            engine.handle_action(room, p[s].player_id, "day_vote", {"target_seat": 2}, now=now)
        for s in (2, 3):
            engine.handle_action(room, p[s].player_id, "day_vote", {"target_seat": None}, now=now)
        self.assertFalse(p[2].alive)
        self.assertEqual(p[2].death_cause, DeathCause.EXILE)
        self.assertEqual(room.phase, Phase.LAST_WORDS)

        # C) Wolf King bombs -> NO shoot (goes straight to NIGHT_START)!
        engine2, room2, p2 = make_custom_started_room(
            roles, rules={"sheriff_enabled": False, "first_night_last_words": False}
        )
        now = finish_night_with_wolf_kill(engine2, room2, p2, wolf_target=None, now=1000.0)
        now, _ = advance_to_next_phase(engine2, room2, now)
        self.assertEqual(room2.phase, Phase.DAY_SPEECH)
        engine2.handle_action(room2, p2[1].player_id, "wolf_bomb", {}, now=now)
        self.assertFalse(p2[1].alive)
        self.assertEqual(p2[1].death_cause, DeathCause.WOLF_BOMB)
        self.assertEqual(room2.phase, Phase.NIGHT_START)


class TestHostControls(unittest.TestCase):
    def test_pause_resume_next_speaker_next_phase_reclaim_ambient_restart(self) -> None:
        roles = {
            1: Role.WEREWOLF,
            2: Role.WEREWOLF,
            3: Role.SEER,
            4: Role.HUNTER,
            5: Role.VILLAGER,
            6: Role.VILLAGER,
        }
        engine, room, p = make_custom_started_room(
            roles, rules={"sheriff_enabled": False, "first_night_last_words": False}
        )
        host = p[1]
        now = finish_night_with_wolf_kill(engine, room, p, wolf_target=None, now=1000.0)
        now, _ = advance_to_next_phase(engine, room, now)
        self.assertEqual(room.phase, Phase.DAY_SPEECH)
        first_speaker = room.current_speaker

        # Pause freezes timer & tick()
        engine.handle_action(room, host.player_id, "host_control", {"command": "pause"}, now=now + 5.0)
        self.assertTrue(room.paused)
        self.assertIsNone(room.phase_deadline)
        saved_rem = room.paused_remaining
        assert saved_rem is not None and saved_rem > 0
        changed, cues = engine.tick(room, now=now + 500.0)
        self.assertFalse(changed)
        self.assertEqual(cues, [])

        # Resume restores remaining deadline
        engine.handle_action(room, host.player_id, "host_control", {"command": "resume"}, now=now + 500.0)
        self.assertFalse(room.paused)
        self.assertAlmostEqual(room.phase_deadline or 0.0, now + 500.0 + saved_rem, places=2)

        # next_speaker advances speaker
        engine.handle_action(room, host.player_id, "host_control", {"command": "next_speaker"}, now=now + 501.0)
        self.assertNotEqual(room.current_speaker, first_speaker)

        # set_ambient updates rule
        engine.handle_action(
            room, host.player_id, "host_control", {"command": "set_ambient", "ambient_noise": "fireplace"}, now=now + 501.0
        )
        self.assertEqual(room.rules.ambient_noise, "fireplace")

        # replay_voice re-emits last cue with replay=True
        replay_cues = engine.handle_action(
            room, host.player_id, "host_control", {"command": "replay_voice"}, now=now + 501.0
        )
        self.assertEqual(len(replay_cues), 1)
        self.assertTrue(replay_cues[0].replay)

        # reclaim_seat hands seat 2 to a new phone and invalidates old token
        old_token = p[2].session_token
        engine.handle_action(
            room, host.player_id, "host_control", {"command": "reclaim_seat", "seat": 2}, now=now + 502.0
        )
        self.assertTrue(p[2].reclaimable)
        reclaimed, _ = engine.add_or_reconnect_player(
            room, name="P2-NewPhone", seat=2, reclaim=True, now=now + 503.0
        )
        self.assertEqual(reclaimed.player_id, p[2].player_id)
        self.assertNotEqual(reclaimed.session_token, old_token)
        self.assertFalse(reclaimed.reclaimable)
        with self.assertRaises(EngineError) as ctx:
            engine.add_or_reconnect_player(room, session_token=old_token, now=now + 504.0)
        self.assertEqual(ctx.exception.code, "session_not_found")

        # next_phase skips DAY_SPEECH -> DAY_VOTE
        engine.handle_action(room, host.player_id, "host_control", {"command": "next_phase"}, now=now + 505.0)
        self.assertEqual(room.phase, Phase.DAY_VOTE)

        # Non-host cannot call host_control
        with self.assertRaises(EngineError) as ctx:
            engine.handle_action(room, p[3].player_id, "host_control", {"command": "pause"}, now=now + 505.0)
        self.assertEqual(ctx.exception.code, "host_only")

        # restart_lobby cleanly resets to LOBBY & clears stale last_voice_cue!
        engine.handle_action(room, host.player_id, "host_control", {"command": "restart_lobby"}, now=now + 506.0)
        self.assertEqual(room.phase, Phase.LOBBY)
        self.assertEqual(room.day_number, 0)
        self.assertEqual(room.night_number, 0)
        self.assertIsNone(room.winner)
        self.assertIsNone(room.last_voice_cue)
        for pl in room.seated_players():
            self.assertIsNone(pl.role)
            self.assertTrue(pl.alive)
            self.assertTrue(pl.can_vote)


if __name__ == "__main__":
    unittest.main()
