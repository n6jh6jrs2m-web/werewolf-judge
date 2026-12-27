"""Authentic Chinese tabletop judge voice scripts for Werewolf Judge.

Zero-dependency Python 3.9+ stdlib module.
CRITICAL INVARIANT:
- Night wake/sleep cues MUST be identical whether the role is alive or dead
  (ghost-phase mask).
- Dawn announcements list dead seats in ascending order and NEVER reveal
  cause of death.
"""

from __future__ import annotations

from typing import List, Optional, Sequence

from .models import Phase, Role, RoomState, SpeechDirection, Team, VoiceCue


def format_seats_zh(seats: Sequence[int]) -> str:
    ordered = sorted(int(s) for s in seats)
    if not ordered:
        return ""
    return "、".join(f"{s} 号" for s in ordered)


def emit_cue(
    room: RoomState,
    text: str,
    *,
    sfx: Optional[str] = None,
    phase: Optional[Phase] = None,
    priority: str = "normal",
    replay: bool = False,
) -> VoiceCue:
    room.voice_cue_seq += 1
    cue = VoiceCue(
        cue_id=room.voice_cue_seq,
        text=text,
        sfx=sfx,
        phase=phase if phase is not None else room.phase,
        priority=priority,
        replay=replay,
    )
    room.last_voice_cue = cue
    return cue


def cue_role_reveal(room: RoomState) -> VoiceCue:
    return emit_cue(
        room,
        "发牌完成，请各位玩家秘密查看底牌并点击确认身份。",
        sfx="confirm",
        phase=Phase.ROLE_REVEAL,
        priority="high",
    )


def cue_night_start(room: RoomState) -> VoiceCue:
    return emit_cue(
        room,
        "天黑请闭眼。",
        sfx="nightfall",
        phase=Phase.NIGHT_START,
        priority="high",
    )


NIGHT_WAKE_TEXT = {
    Phase.NIGHT_GUARD: "守卫请睁眼，请选择今晚要守护的玩家。",
    Phase.NIGHT_WOLF: "狼人请睁眼，请确认同伴并统一今晚的击杀目标。",
    Phase.NIGHT_WITCH: "女巫请睁眼，请查看今晚情况并决定是否使用药水。",
    Phase.NIGHT_SEER: "预言家请睁眼，请选择今晚要查验的玩家。",
    Phase.NIGHT_HUNTER_STATUS: "猎人请睁眼，请确认你今晚的开枪状态。",
}

NIGHT_SLEEP_TEXT = {
    Phase.NIGHT_GUARD: "守卫请闭眼。",
    Phase.NIGHT_WOLF: "狼人请闭眼。",
    Phase.NIGHT_WITCH: "女巫请闭眼。",
    Phase.NIGHT_SEER: "预言家请闭眼。",
    Phase.NIGHT_HUNTER_STATUS: "猎人请闭眼。",
}


def cue_night_wake(room: RoomState, phase: Phase) -> VoiceCue:
    return emit_cue(
        room,
        NIGHT_WAKE_TEXT[phase],
        sfx=None,
        phase=phase,
        priority="normal",
    )


def cue_night_sleep(room: RoomState, phase: Phase) -> VoiceCue:
    return emit_cue(
        room,
        NIGHT_SLEEP_TEXT[phase],
        sfx=None,
        phase=phase,
        priority="normal",
    )


def cue_sheriff_signup(room: RoomState, *, resumed: bool = False) -> VoiceCue:
    if resumed:
        text = "现在继续进行警长竞选，想要上警的玩家请点击上警。"
        sfx = "confirm"
    else:
        text = "天亮了，现在进入警长竞选阶段，想要上警的玩家请点击上警。"
        sfx = "dawn"
    return emit_cue(
        room,
        text,
        sfx=sfx,
        phase=Phase.SHERIFF_SIGNUP,
        priority="high",
    )


def cue_sheriff_no_candidates(room: RoomState) -> VoiceCue:
    return emit_cue(
        room,
        "无人上警，本局警徽流失。",
        sfx=None,
        phase=room.phase,
        priority="normal",
    )


def cue_sheriff_all_ran(room: RoomState) -> VoiceCue:
    return emit_cue(
        room,
        "所有玩家均上警，警下无人投票，本局警徽流失。",
        sfx=None,
        phase=room.phase,
        priority="normal",
    )


def cue_sheriff_auto_elected(room: RoomState, seat: int) -> VoiceCue:
    return emit_cue(
        room,
        f"仅 {seat} 号玩家竞选警长，{seat} 号直接当选警长。",
        sfx="confirm",
        phase=room.phase,
        priority="high",
    )


def cue_sheriff_speech_start(
    room: RoomState, candidates: Sequence[int], first_seat: int
) -> VoiceCue:
    return emit_cue(
        room,
        f"上警玩家共 {len(candidates)} 人，请 {first_seat} 号玩家开始竞选发言。",
        sfx=None,
        phase=Phase.SHERIFF_SPEECH,
        priority="normal",
    )


def cue_sheriff_withdraw(room: RoomState, seat: int) -> VoiceCue:
    return emit_cue(
        room,
        f"{seat} 号玩家选择退水。",
        sfx=None,
        phase=Phase.SHERIFF_SPEECH,
        priority="normal",
    )


def cue_speaker_turn(room: RoomState, seat: int, *, is_pk: bool = False) -> VoiceCue:
    label = "PK 发言" if is_pk else "发言"
    return emit_cue(
        room,
        f"请 {seat} 号玩家开始{label}。",
        sfx=None,
        phase=room.phase,
        priority="normal",
    )


def cue_sheriff_vote(room: RoomState, *, is_pk: bool = False) -> VoiceCue:
    text = (
        "PK 发言结束，请警下玩家开始重新投票。"
        if is_pk
        else "竞选发言结束，请警下玩家开始投票选出警长。"
    )
    return emit_cue(
        room,
        text,
        sfx="vote",
        phase=Phase.SHERIFF_PK_VOTE if is_pk else Phase.SHERIFF_VOTE,
        priority="high",
    )


def cue_sheriff_elected(room: RoomState, seat: int) -> VoiceCue:
    return emit_cue(
        room,
        f"{seat} 号玩家当选警长！",
        sfx="confirm",
        phase=room.phase,
        priority="high",
    )


def cue_sheriff_pk(room: RoomState, seats: Sequence[int], first_seat: int) -> VoiceCue:
    return emit_cue(
        room,
        f"{format_seats_zh(seats)} 平票，进入警长 PK 环节，请 {first_seat} 号玩家先发言。",
        sfx="vote",
        phase=Phase.SHERIFF_PK_SPEECH,
        priority="high",
    )


def cue_sheriff_badge_lost(room: RoomState, reason: str) -> VoiceCue:
    return emit_cue(
        room,
        f"{reason}，本局警徽流失。",
        sfx=None,
        phase=room.phase,
        priority="normal",
    )


def cue_dawn_announce(
    room: RoomState,
    dead_seats: List[int],
    *,
    already_morning: bool = False,
) -> VoiceCue:
    prefix = "" if already_morning else "天亮了，"
    if not dead_seats:
        text = f"{prefix}昨晚是平安夜。"
    else:
        text = f"{prefix}昨晚死亡的是 {format_seats_zh(dead_seats)} 玩家。"
    return emit_cue(
        room,
        text,
        sfx="dawn",
        phase=Phase.DAWN_ANNOUNCE,
        priority="high",
    )


def cue_wolf_bomb(
    room: RoomState,
    seat: int,
    role: Role,
    *,
    swallowed: bool = False,
    resume_tomorrow: bool = False,
) -> VoiceCue:
    if role == Role.WHITE_WOLF_KING:
        base = f"白狼王 {seat} 号自爆！请选择带走一名存活玩家。"
    else:
        base = f"{seat} 号狼人自爆！白天立即结束。"
    if swallowed:
        base += " 警徽被吞，本局不再有警长。"
    elif resume_tomorrow:
        base += " 警长竞选顺延至次日继续。"
    return emit_cue(
        room,
        base,
        sfx="bomb",
        phase=room.phase,
        priority="high",
    )


def cue_white_wolf_drag_result(
    room: RoomState, actor_seat: int, target_seat: Optional[int]
) -> VoiceCue:
    if target_seat is None:
        text = f"白狼王 {actor_seat} 号选择不带人。"
        sfx = None
    else:
        text = f"白狼王 {actor_seat} 号带走了 {target_seat} 号玩家！"
        sfx = "bomb"
    return emit_cue(
        room,
        text,
        sfx=sfx,
        phase=Phase.WHITE_WOLF_DRAG,
        priority="high",
    )


def cue_shoot_prompt(room: RoomState, actor_seat: int, actor_role: Role) -> VoiceCue:
    label = "猎人" if actor_role == Role.HUNTER else "黑狼王"
    return emit_cue(
        room,
        f"{label} {actor_seat} 号出局，请选择开枪带走一名存活玩家或选择不开枪。",
        sfx="bomb",
        phase=Phase.HUNTER_SHOOT,
        priority="high",
    )


def cue_shoot_result(
    room: RoomState, actor_seat: int, actor_role: Role, target_seat: Optional[int]
) -> VoiceCue:
    label = "猎人" if actor_role == Role.HUNTER else "黑狼王"
    if target_seat is None:
        text = f"{label} {actor_seat} 号选择压枪不开。"
        sfx = None
    else:
        text = f"{label} {actor_seat} 号开枪带走了 {target_seat} 号玩家！"
        sfx = "bomb"
    return emit_cue(
        room,
        text,
        sfx=sfx,
        phase=Phase.HUNTER_SHOOT,
        priority="high",
    )


def cue_badge_transfer_prompt(room: RoomState, seat: int) -> VoiceCue:
    return emit_cue(
        room,
        f"警长 {seat} 号出局，请选择移交警徽或撕毁警徽。",
        sfx=None,
        phase=Phase.BADGE_TRANSFER,
        priority="high",
    )


def cue_badge_transfer_result(
    room: RoomState, actor_seat: int, target_seat: Optional[int]
) -> VoiceCue:
    if target_seat is None:
        text = f"{actor_seat} 号撕毁了警徽，本局不再有警长。"
        sfx = None
    else:
        text = f"{actor_seat} 号将警徽移交给 {target_seat} 号玩家。"
        sfx = "confirm"
    return emit_cue(
        room,
        text,
        sfx=sfx,
        phase=Phase.BADGE_TRANSFER,
        priority="high",
    )


def cue_last_words(room: RoomState, seat: int) -> VoiceCue:
    return emit_cue(
        room,
        f"请 {seat} 号玩家发表遗言。",
        sfx=None,
        phase=Phase.LAST_WORDS,
        priority="normal",
    )


def cue_day_order_select(
    room: RoomState, sheriff_seat: int, *, single_death: bool
) -> VoiceCue:
    pair = "死左还是死右" if single_death else "警左还是警右"
    return emit_cue(
        room,
        f"请警长 {sheriff_seat} 号选择今天从{pair}开始发言。",
        sfx=None,
        phase=Phase.DAY_ORDER_SELECT,
        priority="normal",
    )


def cue_day_speech_start(
    room: RoomState, first_seat: int, direction: SpeechDirection
) -> VoiceCue:
    dir_zh = "顺时针" if direction == SpeechDirection.CLOCKWISE else "逆时针"
    return emit_cue(
        room,
        f"按{dir_zh}顺序发言，请 {first_seat} 号玩家开始发言。",
        sfx=None,
        phase=Phase.DAY_SPEECH,
        priority="normal",
    )


def cue_day_vote(room: RoomState, *, is_pk: bool = False) -> VoiceCue:
    text = (
        "PK 发言结束，请非 PK 玩家开始最终放逐投票。"
        if is_pk
        else "发言结束，请所有存活玩家开始放逐投票。"
    )
    return emit_cue(
        room,
        text,
        sfx="vote",
        phase=Phase.DAY_PK_VOTE if is_pk else Phase.DAY_VOTE,
        priority="high",
    )


def cue_day_exile(room: RoomState, seat: int) -> VoiceCue:
    return emit_cue(
        room,
        f"{seat} 号玩家被投票放逐出局。",
        sfx="confirm",
        phase=room.phase,
        priority="high",
    )


def cue_day_pk(room: RoomState, seats: Sequence[int], first_seat: int) -> VoiceCue:
    return emit_cue(
        room,
        f"{format_seats_zh(seats)} 平票，进入 PK 发言环节，请 {first_seat} 号玩家先发言。",
        sfx="vote",
        phase=Phase.DAY_PK_SPEECH,
        priority="high",
    )


def cue_day_peace(room: RoomState, reason: str) -> VoiceCue:
    return emit_cue(
        room,
        f"{reason}，今天无人被放逐。",
        sfx=None,
        phase=room.phase,
        priority="normal",
    )


def cue_idiot_reveal(room: RoomState, seat: int) -> VoiceCue:
    return emit_cue(
        room,
        f"{seat} 号玩家翻牌白痴，免于放逐，并永久失去投票权！",
        sfx="confirm",
        phase=Phase.IDIOT_REVEAL,
        priority="high",
    )


def cue_game_over(room: RoomState, winner: Team, reason: str) -> VoiceCue:
    camp = "好人阵营" if winner == Team.GOOD else "狼人阵营"
    return emit_cue(
        room,
        f"游戏结束！{camp}获胜。{reason}",
        sfx="victory",
        phase=Phase.GAME_OVER,
        priority="high",
    )
