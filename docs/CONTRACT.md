# Werewolf Judge (`线下狼人杀面杀智能法官`) — Authoritative Contract

> **Single Source of Truth** for `engine-dev`, `server-dev`, `frontend-dev`, `ui-assets`, and `verifier`.
> Any field name, enum value, phase transition, API route, or projection rule MUST match this document and `backend/models.py` / `backend/presets.py` verbatim.

---

## 1. Environment & Product Architecture

### 1.1 Hard Environment Constraints
- **Runtime**: macOS with Python `3.9.6` (`/usr/bin/python3`) and `/usr/bin/say`.
- **Zero Dependencies**: NO Node.js, NO npm, NO third-party pip packages, NO external CDNs or web fonts.
- **100% Offline LAN / Hotspot Ready**: Backend uses Python 3.9 stdlib only (`asyncio`, `http`, `json`, `hashlib`, `base64`, `struct`, `socket`, `subprocess`, `dataclasses`, etc.). Frontend uses Vanilla ES2022 JS modules + pure CSS + offline SVG QR code generation (`static/js/qr.js`).
- **Default Bind**: `0.0.0.0:8765` (configurable via CLI `--host`, `--port` or env `WEREWOLF_PORT`).

### 1.2 Three Surfaces, One Server
1. **Player Mobile App (`/` and `/?room=XXXX`)**:
   - Each player scans the offline QR code on their own phone, enters a nickname, and claims physical tabletop seat `1..N`.
   - Hold-to-Peek sealed Tarot card for role reveal; OLED Night Shield (`body.night-shield`) during night phases so phone screens never illuminate faces in a dim room.
   - Reconnects automatically across refresh / Wi-Fi drop via `localStorage` `session_token`.
2. **Tabletop Center Display (`/display?room=XXXX` or `/?mode=display&room=XXXX`)**:
   - Placed on an iPad / laptop / TV in the center of the table.
   - Acts as the **public judge speaker** (Chinese TTS + ambient masking noise + SFX) and live public board (QR join code, seat ring with alive/dead/sheriff/speaking badges, countdown, vote matrix, public log).
   - **STRICTLY public-info-only** (`DisplayViewState`): NEVER receives secret roles, night actions, death causes, ghost-phase hints, or post-game replay until `GAME_OVER`.
3. **Host Player Controls (in-app drawer for `self.is_host == true`)**:
   - The room creator (or first seated human) is a **normal player** with zero extra secret knowledge, plus tabletop judge controls:
     - Lobby: select preset / custom roles, edit `RuleConfig`, `add_bots` (for solo testing/demo), `clear_bots`, `kick_seat`, `start_game`.
     - Mid-game: `pause` / `resume`, `next_speaker`, `next_phase` (escape hatch if someone stalls), `replay_voice`, `reclaim_seat` (hand a disconnected player's seat + role to a new phone), `set_ambient`, `restart_lobby`.

### 1.3 macOS Server TTS Specification (`/api/tts`)
Verified on host macOS machine (`say -v '?' | grep -i zh_`):
- **Default voice**: `Tingting` (`Tingting (中文（中国大陆）)`, `zh_CN`).
- **Other discovered `zh_` voices**:
  - `zh_CN`: `Tingting`, `Eddy (中文（中国大陆）)`, `Flo (中文（中国大陆）)`, `Grandma (中文（中国大陆）)`, `Grandpa (中文（中国大陆）)`, `Reed (中文（中国大陆）)`, `Rocko (中文（中国大陆）)`, `Sandy (中文（中国大陆）)`, `Shelley (中文（中国大陆）)`
  - `zh_TW`: `Meijia`, `Eddy/Flo/Grandma/Grandpa/Reed/Rocko/Sandy/Shelley (中文（台湾）)`
  - `zh_HK`: `Sinji`
- **Verified Synthesis Command** (MUST invoke via `asyncio.create_subprocess_exec` / argv list — NEVER `shell=True`):
  ```text
  /usr/bin/say -v Tingting -r <rate> -o <tmp_file.wav> --data-format=LEI16@22050 <text>
  ```
- **Fallback**: If `Tingting` is missing on another macOS host, fall back to the first `zh_CN` voice from `say -v '?'`, or omit `-v`. If `/usr/bin/say` is unavailable, `GET /api/info` reports `tts.available = false` and `GET /api/tts` returns `503`; frontend `JudgeAudio` automatically falls back to browser `speechSynthesis` (`zh-CN`).
- **Caching & Safety**: Strip control characters, cap `text` at `240` chars, validate `voice` against the discovered allowlist, clamp `rate` to `120..260` (default `185`), cache rendered WAV bytes in an in-memory LRU cache (`max 128 entries`), and always delete temporary files.

---

## 2. Roles (9 Authentic Role IDs)

Defined in `backend/models.py` (`Role`, `Team`, `RoleCategory`, `ROLE_METADATA`):

| Role ID | Chinese | Team | Category | Night Action | Unique (<=1) | Authentic Rule Summary |
|---|---|---|---|---|---|---|
| `werewolf` | 狼人 | `wolf` | `wolf` | Yes (`NIGHT_WOLF`) | No | Coordinates kill with wolf pack each night; may `wolf_bomb` in eligible daytime phases. |
| `wolf_king` | 黑狼王 | `wolf` | `wolf` | Yes (`NIGHT_WOLF`) | Yes | Wolf pack member. On death from **`exile`** or **`hunter_shot`**, enters `HUNTER_SHOOT` to shoot 1 alive player (or skip). **CANNOT shoot** on `witch_poison`, `wolf_bomb`, `wolf_kill`, `milk_pierce`, or `white_wolf_drag`. |
| `white_wolf_king` | 白狼王 | `wolf` | `wolf` | Yes (`NIGHT_WOLF`) | Yes | Wolf pack member. **ONLY** on daytime `wolf_bomb` (self-destruct), enters `WHITE_WOLF_DRAG` to drag & kill 1 alive player (or skip). **CANNOT drag** on normal `exile` or any other death cause. |
| `seer` | 预言家 | `good` | `god` | Yes (`NIGHT_SEER`) | Yes | Checks 1 alive player (not self) per night; receives exact team `"wolf"` (all 3 wolf roles) or `"good"`. |
| `witch` | 女巫 | `good` | `god` | Yes (`NIGHT_WITCH`) | Yes | 1 `antidote` + 1 `poison` per game. Sees `wolf_target` if `has_antidote` OR `rules.witch_see_kill_without_antidote`. Poison targets any alive player except self. Self-save and dual-potion governed by `RuleConfig`. |
| `hunter` | 猎人 | `good` | `god` | Status check (`NIGHT_HUNTER_STATUS`) | Yes | Sees tonight's shooting eligibility at night. On death from **`wolf_kill`**, **`exile`**, **`white_wolf_drag`**, or **`wolf_king_shot`**, enters `HUNTER_SHOOT` to shoot 1 alive player (or skip). **CANNOT shoot** on `witch_poison` or `milk_pierce`. |
| `guard` | 守卫 | `good` | `god` | Yes (`NIGHT_GUARD`) | Yes | Guards 1 alive player (may self-guard) or empty-guard (`null`). Cannot guard the same seat 2 consecutive nights (`target != last_guard_target`; empty-guard resets `last_guard_target = None`). Blocks `wolf_kill`, **NEVER** blocks `witch_poison`. |
| `idiot` | 白痴 | `good` | `god` | No | Yes | First time exiled by `DAY_VOTE`/`DAY_PK_VOTE`, enters `IDIOT_REVEAL`: flips role publicly (`idiot_flipped=True`, `revealed_role="idiot"`), stays `alive=True` (still counts as an alive God for 屠边/屠城), permanently loses voting rights (`can_vote=False`, weight `0`) and loses Sheriff badge if held (`badge_swallowed=True`). Flipped Idiot cannot be targeted by subsequent exile votes, but dies normally to night kill / poison / shots / drag. |
| `villager` | 平民 | `good` | `villager` | No | No | No active skill; counts toward Villager side for `side` (屠边) win condition. |

---

## 3. Standard Presets & Custom Board Validator (`backend/presets.py`)

| `preset_id` | Name | Players | Role Composition | Default `sheriff_enabled` |
|---|---|---|---|---|
| `6p_starter` | 6人新手局 | 6 | 2 `werewolf`, 2 `villager`, 1 `seer`, 1 `hunter` | `false` |
| `9p_standard` | 9人标准预女猎 | 9 | 3 `werewolf`, 3 `villager`, 1 `seer`, 1 `witch`, 1 `hunter` | `true` |
| `10p_standard` | 10人标准预女猎 | 10 | 3 `werewolf`, 4 `villager`, 1 `seer`, 1 `witch`, 1 `hunter` | `true` |
| `12p_yu_nv_lie_bai` | 12人预女猎白 | 12 | 4 `werewolf`, 4 `villager`, 1 `seer`, 1 `witch`, 1 `hunter`, 1 `idiot` | `true` |
| `12p_wolf_king_guard` | 12人狼王守卫 | 12 | 3 `werewolf`, 1 `wolf_king`, 4 `villager`, 1 `seer`, 1 `witch`, 1 `hunter`, 1 `guard` | `true` |
| `12p_white_wolf_guard` | 12人白狼王守卫 | 12 | 3 `werewolf`, 1 `white_wolf_king`, 4 `villager`, 1 `seer`, 1 `witch`, 1 `hunter`, 1 `guard` | `true` |

**Custom Board (`preset_id = "custom"`) Validator (`validate_role_counts`)**:
- All role keys must be valid `Role` values; all counts must be non-negative `int`.
- Unique roles (`wolf_king`, `white_wolf_king`, `seer`, `witch`, `hunter`, `guard`, `idiot`) must have count `<= 1`.
- Total players: `6 <= total <= 16`.
- `wolf_count >= 1` and `good_count >= 1`.

---

## 4. Configurable House Rules (`RuleConfig`)

| Field | Type | Allowed Values | Default | Behavior |
|---|---|---|---|---|
| `win_mode` | `str` | `"side"` \| `"city"` | `"side"` | `"side"` (屠边): Wolves win when all initial Gods are dead OR all initial Villagers are dead. `"city"` (屠城): Wolves win when all Good players are dead. |
| `witch_self_save` | `str` | `"first_night"` \| `"never"` \| `"always"` | `"first_night"` | Whether Witch can use antidote on herself when attacked by wolves. |
| `witch_same_night_both` | `bool` | `true` \| `false` | `false` | Whether Witch can use both antidote and poison in the same night. |
| `witch_see_kill_without_antidote` | `bool` | `true` \| `false` | `false` | Whether Witch still sees `wolf_target` after antidote is spent. |
| `guard_witch_conflict_kills` | `bool` | `true` \| `false` | `true` | `true`: 同守同救 = 奶穿死亡 (`DeathCause.MILK_PIERCE`, suppresses Hunter shot). `false`: target survives. |
| `sheriff_enabled` | `bool` | `true` \| `false` | `true` (`false` on `6p_starter`) | Enables Day 1 Sheriff Election and `1.5x` Sheriff exile vote weight. |
| `wolf_bomb_badge_rule` | `str` | `"double_swallow"` \| `"single_swallow"` | `"double_swallow"` | See Section 5.4 for exact state transitions. |
| `first_night_last_words` | `bool` | `true` \| `false` | `true` | Whether Night 1 dawn victims receive `LAST_WORDS` (Day 2+ dawn victims never get last words). |
| `speech_seconds` | `int` | `0` or `5..600` | `120` | Per-speaker timer in seconds (`0` = unlimited until speaker clicks End Speech or Host advances). |
| `night_action_seconds` | `int` | `5..120` | `20` | Night role action timeout (clamped to `4s` when `fast_mode=true`). |
| `fast_mode` | `bool` | `true` \| `false` | `false` | Shrinks timers for rapid solo/bot testing & demos (night action `4s`, ghost wait `2-3s`, announcements `1.5-2s`, speeches `10s` if >10s). |
| `ghost_phase_mask` | `bool` | `true` \| `false` | `true` | When `true`, night roles configured in the board STILL run their phase + identical voice cues + randomized `8..14s` wait (`2..3s` in `fast_mode`) after the role holder dies, preventing timing tells. |
| `ambient_noise` | `str` | `"rain"` \| `"fireplace"` \| `"wind"` \| `"off"` | `"rain"` | Default tabletop masking audio mode during night phases. |

---

## 5. Deterministic 25-Phase State Machine

### 5.1 Complete Phase Enum (`Phase`)
1. `LOBBY`
2. `ROLE_REVEAL`
3. `NIGHT_START`
4. `NIGHT_GUARD`
5. `NIGHT_WOLF`
6. `NIGHT_WITCH`
7. `NIGHT_SEER`
8. `NIGHT_HUNTER_STATUS`
9. `SHERIFF_SIGNUP`
10. `SHERIFF_SPEECH`
11. `SHERIFF_VOTE`
12. `SHERIFF_PK_SPEECH`
13. `SHERIFF_PK_VOTE`
14. `DAWN_ANNOUNCE`
15. `BADGE_TRANSFER`
16. `HUNTER_SHOOT`
17. `WHITE_WOLF_DRAG`
18. `LAST_WORDS`
19. `DAY_ORDER_SELECT`
20. `DAY_SPEECH`
21. `DAY_VOTE`
22. `DAY_PK_SPEECH`
23. `DAY_PK_VOTE`
24. `IDIOT_REVEAL`
25. `GAME_OVER`

### 5.2 High-Level Phase Flow
```text
LOBBY ──(start_game)──> ROLE_REVEAL ──(all humans confirm)──> NIGHT_START (Night 1)

NIGHT CYCLE:
  NIGHT_START
    ──> [NIGHT_GUARD]          (if guard in board)
    ──>  NIGHT_WOLF            (always)
    ──> [NIGHT_WITCH]          (if witch in board)
    ──> [NIGHT_SEER]           (if seer in board)
    ──> [NIGHT_HUNTER_STATUS]  (if hunter in board)
    ──> resolve_night()
        ├─ Day 1 AND rules.sheriff_enabled AND not badge_swallowed:
        │     hold Night 1 deaths in pending_night_deaths (players still appear alive!)
        │     ──> SHERIFF_SIGNUP
        └─ Otherwise (Day 2+, or sheriff disabled):
              ──> DAWN_ANNOUNCE

DAY 1 SHERIFF ELECTION (runs BEFORE DAWN_ANNOUNCE):
  SHERIFF_SIGNUP ──> SHERIFF_SPEECH ──> SHERIFF_VOTE
                       ├─ 0 candidates / 0 voters -> badge_swallowed=True
                       ├─ 1 candidate -> auto-elected Sheriff
                       └─ tie -> SHERIFF_PK_SPEECH ──> SHERIFF_PK_VOTE (2nd tie -> badge_swallowed=True)
  After Sheriff Election completes normally:
    ├─ Day 1 (pre-dawn):  ──> DAWN_ANNOUNCE
    └─ Day 2 (resumed):   ──> DAY_ORDER_SELECT

DAWN_ANNOUNCE:
  Applies pending_night_deaths / deferred_dawn_deaths + tonight's resolved_deaths
  Announces dead seats in ascending order (or "平安夜") — NEVER reveals DeathCause!
  Enqueues triggers (see 5.5), sets after_triggers_phase:
    ├─ sheriff_resume_next_day and not badge_swallowed and sheriff_seat is None -> SHERIFF_SIGNUP
    └─ else -> DAY_ORDER_SELECT
  Drains triggers (with lethal win-check!) ──> after_triggers_phase (or GAME_OVER)

DAY DISCUSSION & EXILE:
  DAY_ORDER_SELECT ──> DAY_SPEECH ──> DAY_VOTE
                                        ├─ all abstain -> NIGHT_START
                                        ├─ tie -> DAY_PK_SPEECH ──> DAY_PK_VOTE
                                        │           ├─ tie/abstain -> NIGHT_START
                                        │           └─ single max -> Exile / IDIOT_REVEAL
                                        └─ single max:
                                             ├─ unflipped Idiot -> IDIOT_REVEAL ──> NIGHT_START
                                             └─ others -> kill (EXILE), after_triggers_phase=NIGHT_START,
                                                          drain triggers (with lethal win-check) ──> NIGHT_START / GAME_OVER
```

### 5.3 Night Resolution Truth Table (All Combinations)

Evaluated for every alive seat `X` after the final night sub-phase completes.
Let `W = (wolf_target == X)`, `G = (guard_target == X)`, `S = (witch_save and wolf_target == X)`, `P = (witch_poison_target == X)`.

| Case | `W` (Wolf hit) | `G` (Guarded) | `S` (Witch saved) | `P` (Witch poisoned) | Outcome | `DeathCause` | Hunter Eligible? |
|---:|:---:|:---:|:---:|:---:|---|---|---|
| 1 | No | No | No | No | Survives | — | — |
| 2 | No | Yes | No | No | Survives | — | — |
| 3 | No | No | No | Yes | **Dies** | `witch_poison` | **No** |
| 4 | No | Yes | No | Yes | **Dies** (Guard never blocks poison) | `witch_poison` | **No** |
| 5 | Yes | No | No | No | **Dies** | `wolf_kill` | **Yes** |
| 6 | Yes | Yes | No | No | Survives (Guarded) | — | — |
| 7 | Yes | No | Yes | No | Survives (Saved) | — | — |
| 8 | Yes | Yes | Yes | No | **Dies** if `guard_witch_conflict_kills=True`; Survives if `False` | `milk_pierce` | **No** |
| 9 | Yes | No | No | Yes | **Dies** (poison priority suppresses Hunter) | `witch_poison` | **No** |
| 10 | Yes | Yes | No | Yes | **Dies** (Guard blocks wolf, not poison) | `witch_poison` | **No** |
| 11 | Yes | No | Yes | Yes | **Dies** (`witch_same_night_both=True` only; poison kills) | `witch_poison` | **No** |
| 12 | Yes | Yes | Yes | Yes | **Dies** (poison kills & suppresses Hunter) | `witch_poison` | **No** |

**Exact Night Sub-phase Rules**:
- **Anti-Leak Night Timing**:
  - When a configured night role's holder is **dead**:
    - If `rules.ghost_phase_mask=True`: enter the phase with `room.is_ghost_phase = True` (internal ONLY), emit identical wake/sleep `voice_cue`s, wait `rng.uniform(8.0, 14.0)` seconds (`rng.uniform(2.0, 3.0)` in `fast_mode`), ignore all actions, then advance.
    - If `rules.ghost_phase_mask=False`: skip the phase.
  - When a configured night role's holder is **alive**:
    - Normal mode timeout: `rules.night_action_seconds` (default `20s`, `NIGHT_HUNTER_STATUS` uses `min(8, night_action_seconds)`). Minimum hold before closing on early submission when `ghost_phase_mask=True` and `fast_mode=False`: `6.0s` (so alive taps cannot be distinguished from ghost waits by sound/timing!).
    - `fast_mode=True`: timeout `4.0s`, minimum hold `0.5s` (advances quickly once submitted).
  - **Engine Determinism**: All engine methods MUST accept injectable `now: float` (default `time.time()`) and optional `rng: random.Random` so `engine-dev` and `verifier` can drive every phase transition synchronously in unit tests with zero `sleep()`.
- **Wolf Target Resolution (`NIGHT_WOLF`)**:
  - Alive wolves submit `wolf_kill` (`target_seat: int | null`, `lock: bool`).
  - Phase may close early (after `phase_min_until`) when ALL alive wolves have submitted with `lock=True` and agree on the same target.
  - On close: plurality vote among alive wolves who voted wins; ties break by choosing the target voted by the **lowest-seat** wolf among the tied votes; if no wolf voted, `wolf_target = None` (空刀).
- **Guard Rules (`NIGHT_GUARD`)**:
  - Cannot guard `target_seat == room.last_guard_target` when `last_guard_target is not None`.
  - Empty guard (`target_seat = None`) is valid and resets `room.last_guard_target = None`.
  - If Guard is alive, `room.last_guard_target` updates to tonight's `guard_target` on close.
- **Witch Rules (`NIGHT_WITCH`)**:
  - `can_see_wolf_target = witch_has_antidote or rules.witch_see_kill_without_antidote`.
  - `can_save = witch_has_antidote and wolf_target is not None and (wolf_target != witch.seat or witch_self_save == "always" or (witch_self_save == "first_night" and night_number == 1))`.
  - `can_poison = witch_has_poison`; poison target must be alive and `!= witch.seat`.
  - Using both `save=True` and `poison_target != None` is legal iff `rules.witch_same_night_both == True`.
- **Hunter Status (`NIGHT_HUNTER_STATUS`)**:
  - Computes tonight's `hunter_can_shoot` directly from tonight's `guard_target`, `wolf_target`, `witch_save`, `witch_poison_target`:
    - `False` if `witch_poison_target == hunter.seat` OR (`rules.guard_witch_conflict_kills` and `wolf_target == hunter.seat` and `guard_target == hunter.seat` and `witch_save`), else `True`.

### 5.4 Sheriff Election & Wolf Self-Destruct (`wolf_bomb`) Rules

**Sheriff Election Rules**:
1. **Signup (`SHERIFF_SIGNUP`)**:
   - Day 1 pre-dawn: all seated players are eligible. Day 2 resumed election: all `alive` players are eligible.
   - `sheriff_ever_ran = set(sheriff_candidates)` is frozen when `SHERIFF_SIGNUP` closes.
   - **退水 (Withdraw) Rule**: Any candidate in `SHERIFF_SPEECH` may `sheriff_withdraw`. Withdrawing removes them from `sheriff_candidates`, **NOT** from `sheriff_ever_ran`!
   - **Voting Rights Rule**: ONLY players in `eligible_voters = [s for s in visible_alive_seats if s not in sheriff_ever_ran]` may vote in `SHERIFF_VOTE` and `SHERIFF_PK_VOTE` (weight `1.0`).
   - **Auto-outcomes**:
     - `0` remaining candidates -> `badge_swallowed = True` (警徽流失).
     - `1` remaining candidate (at end of `SHERIFF_SIGNUP` or end of `SHERIFF_SPEECH`) -> auto-elected Sheriff (`sheriff_seat = candidate`, skips vote).
     - `>= 2` remaining candidates AND `0` eligible voters (全员上警) -> `badge_swallowed = True` (警徽流失).
   - **Speaking Order (`SHERIFF_SPEECH`)**: Random starting seat `1..N`, then ascending clockwise order wrapping around through `sheriff_candidates`.
   - **PK (`SHERIFF_PK_SPEECH` -> `SHERIFF_PK_VOTE`)**: Top-tied candidates speak in ascending seat order (no withdraw during PK); same `eligible_voters` vote among `sheriff_pk_candidates` or abstain. A 2nd tie or all-abstain sets `badge_swallowed = True`.

**Wolf Self-Destruct (`wolf_bomb`) Rules**:
- Legal phases (`BOMBABLE_DAY_PHASES`): `SHERIFF_SIGNUP`, `SHERIFF_SPEECH`, `SHERIFF_VOTE`, `SHERIFF_PK_SPEECH`, `SHERIFF_PK_VOTE`, `DAY_ORDER_SELECT`, `DAY_SPEECH`, `DAY_VOTE`, `DAY_PK_SPEECH`, `DAY_PK_VOTE`.
- Legal actor: any `alive` player with `role in (werewolf, wolf_king, white_wolf_king)`.
- Immediate effects:
  1. Bomber dies immediately (`alive = False`, `death_cause = DeathCause.WOLF_BOMB`, `revealed_role = bomber.role`, NO last words).
  2. If bomber was also in `pending_night_deaths` (Day 1 pre-dawn), remove bomber from `pending_night_deaths`.
  3. If bomber is `white_wolf_king`: enqueue `PendingTrigger(kind=WHITE_WOLF_DRAG)`.
  4. If bomber was `sheriff_seat` (during normal Day speech/vote): enqueue `PendingTrigger(kind=BADGE_TRANSFER)`.
  5. Set `after_triggers_phase = Phase.NIGHT_START` (bombing ALWAYS skips the remainder of the day!).
  6. **Special Handling if bombed during `SHERIFF_PHASES`**:
     - Increment `sheriff_bomb_count += 1`.
     - **Apply & Defer Day 1 Night Deaths**: If `pending_night_deaths` is non-empty (Day 1 pre-dawn): silently mark those victims `alive = False` (so they cannot act on Night 2!) and move their `DeathRecord`s into `deferred_dawn_deaths` (they will be publicly announced together with Night 2 deaths at Day 2 `DAWN_ANNOUNCE`, and any eligible N1 Hunter shoots at Day 2 `DAWN_ANNOUNCE`; no last words since Day 2).
     - Apply `rules.wolf_bomb_badge_rule`:
       - `"single_swallow"`: Set `badge_swallowed = True`, `sheriff_resume_next_day = False`, `sheriff_seat = None`.
       - `"double_swallow"`:
         - If `sheriff_bomb_count == 1`: Set `sheriff_resume_next_day = True` (Sheriff Election resumes on Day 2 right after Day 2's `DAWN_ANNOUNCE`!).
         - If `sheriff_bomb_count >= 2`: Set `badge_swallowed = True`, `sheriff_resume_next_day = False`, `sheriff_seat = None` (双爆吞警徽!).
  7. Drain `pending_triggers` (running `WHITE_WOLF_DRAG` + any triggered `HUNTER_SHOOT` + **win-check**!). If game is not over -> `NIGHT_START`.

### 5.5 Unified FIFO Death-Chain Trigger Queue & Win-Check Timing

Every death event enqueues triggers into `room.pending_triggers`, ordered strictly by `(priority, created_seq)` (FIFO within each priority tier):

| Priority | `TriggerKind` | Phase | Enqueued When |
|---:|---|---|---|
| `1` (lethal) | `white_wolf_drag` | `WHITE_WOLF_DRAG` | `white_wolf_king` dies by `WOLF_BOMB`. |
| `2` (lethal) | `hunter_shoot` | `HUNTER_SHOOT` | `hunter` dies by `WOLF_KILL` / `EXILE` / `WHITE_WOLF_DRAG` / `WOLF_KING_SHOT`; OR `wolf_king` dies by `EXILE` / `HUNTER_SHOT`. |
| `3` (non-lethal) | `badge_transfer` | `BADGE_TRANSFER` | Dying player is `room.sheriff_seat`. |
| `4` (non-lethal) | `last_words` | `LAST_WORDS` | Dying player is exiled (`EXILE`), OR died on Night 1 dawn (`day_number == 1 and rules.first_night_last_words` and not deferred to Day 2). |

**Exact Trigger Drain & Win-Check Algorithm (`advance_triggers()`)**:
1. Sort `pending_triggers` by `(trigger.priority, trigger.created_seq)`.
2. **If ANY lethal trigger (`priority in (1, 2)`) is in `pending_triggers`**:
   - Pop the first lethal trigger, set `active_trigger`, and enter its phase (`WHITE_WOLF_DRAG` or `HUNTER_SHOOT`).
   - Do **NOT** declare victory yet! Wait until all lethal chain reactions finish.
   - When the lethal trigger kills target `T`, immediately set `T.alive = False`, record `T.death_cause`, enqueue `T`'s cascading triggers (`hunter_shoot` if eligible, `badge_transfer` if `T == sheriff_seat`), then recurse to Step 1!
3. **When NO lethal triggers remain**:
   - Run `check_win(room)`:
     1. If `alive_wolves == 0`: **`Team.GOOD` WINS!** *(Ensures mutual annihilation — e.g., Hunter as last God shoots last Wolf — awards victory to Good!)*
     2. Else if `rules.win_mode == "city"` and `(alive_gods + alive_villagers) == 0`: **`Team.WOLF` WINS!**
     3. Else if `rules.win_mode == "side"` and ((`initial_gods > 0` and `alive_gods == 0`) or (`initial_villagers > 0` and `alive_villagers == 0`)): **`Team.WOLF` WINS!**
   - If a winner is found: clear remaining non-lethal triggers (`badge_transfer`, `last_words`), set `winner` & `win_reason`, enter `GAME_OVER`!
4. **If game continues and non-lethal triggers remain (`priority in (3, 4)`)**:
   - Pop the next trigger (`BADGE_TRANSFER` first, then `LAST_WORDS`), set `active_trigger`, and enter its phase.
5. **When `pending_triggers` is empty**:
   - Clear `active_trigger` and transition to `after_triggers_phase`!

### 5.6 Daytime Vote Weights & Idiot Rule
- **Vote Weights**:
  - `voter_seat == sheriff_seat` (alive): `1.5`
  - Alive player with `can_vote == True` (not Sheriff): `1.0`
  - Flipped `idiot` (`can_vote == False`, `idiot_flipped == True`): `0.0` (excluded from eligible voters).
- **Valid Exile Targets (`DAY_VOTE`)**: All `alive` seats with `not player.idiot_flipped`, plus `null` (abstain).
- **PK Exclusion (`DAY_PK_VOTE`)**: Tied candidates in `day_pk_candidates` cannot vote in `DAY_PK_VOTE`; if 0 eligible voters remain, resolve immediately as peaceful tie -> `NIGHT_START`.
- **Day Speech Order (`DAY_ORDER_SELECT`)**:
  - Anchor seat: `last_dawn_deaths[0]` if `len(last_dawn_deaths) == 1` else (`sheriff_seat` if Sheriff alive else `((day_number - 1) % total_players) + 1`).
  - If Sheriff is alive: Sheriff chooses `"clockwise"` or `"counterclockwise"` (`DAY_ORDER_SELECT`); alive seats wrap strictly after/before anchor, then `sheriff_seat` is moved to the **end** of `speech_queue` (警长归票位).
  - If no Sheriff: auto-builds `"clockwise"` order and transitions immediately to `DAY_SPEECH`.

---

## 6. REST & WebSocket API Contract

### 6.1 REST Endpoints

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/` | Serves `static/index.html` (Player / Host PWA shell; reads `?room=XXXX`). |
| `GET` | `/display` | Serves `static/index.html` (boots Tabletop Center Display mode; reads `?room=XXXX`). |
| `GET` | `/static/<path>` | Serves static CSS/JS assets (strictly confined to `static/`, blocks `..`). |
| `GET` | `/api/info` | Returns LAN URLs, port, TTS status/voices, presets, and `ROLE_METADATA`. |
| `POST` | `/api/rooms` | Creates a room (`{preset_id?, host_name?, rules?}`) -> `201` `{room_code, join_url, display_url, preset_id, player_count}`. |
| `GET` | `/api/rooms/{code}` | Public-only room summary (seat occupancy, phase, rules — ZERO secrets). `404` if missing. |
| `GET` | `/api/tts?text=...&voice=...&rate=...` | Synthesizes offline Chinese WAV via macOS `say` (`audio/wav`); `503` if unavailable, `400` if invalid. |

**`GET /api/info` Response Schema**:
```json
{
  "app": "werewolf-judge",
  "version": "1.0.0",
  "port": 8765,
  "lan_urls": ["http://192.168.1.10:8765"],
  "primary_url": "http://192.168.1.10:8765",
  "tts": {
    "available": true,
    "engine": "macos_say",
    "voice": "Tingting",
    "voices": ["Tingting"]
  },
  "presets": [],
  "roles": {}
}
```

### 6.2 WebSocket Endpoint (`/ws`)

RFC 6455 JSON text frames over `ws://<host>:<port>/ws`.

#### Client -> Server Actions (Exact 19 `type` values)

| `type` | Payload Fields | Allowed Context |
|---|---|---|
| `join` | `room_code: str`, `mode: "player"\|"display"`, `name?: str`, `seat?: int\|null`, `session_token?: str`, `reclaim?: bool` | Any phase (`mode="display"` anytime; new player in `LOBBY`, or mid-game with `reclaim=true` on a `reclaimable` seat or matching `session_token`). |
| `reconnect` | `room_code: str`, `session_token: str` | Any phase. Restores existing player identity & seat. |
| `select_seat` | `seat: int \| null` | `LOBBY` only. Claims free seat `1..N` or stands up (`null`). |
| `update_config` | `preset_id?: str`, `custom_roles?: Dict[str,int]`, `rules?: Partial<RuleConfig>` | Host only, `LOBBY` only. |
| `add_bots` | `count?: int` | Host only, `LOBBY` only. If omitted/<=0, fills all remaining empty seats. |
| `clear_bots` | *(none)* | Host only, `LOBBY` only. |
| `start_game` | *(none)* | Host only, `LOBBY` only. Requires all `1..N` seats occupied. |
| `confirm_role` | *(none)* | Seated human in `ROLE_REVEAL`. |
| `night_action` | `action: "guard"\|"wolf_kill"\|"witch"\|"seer_check"\|"seer_ack"\|"hunter_ack"`, plus: `target_seat?: int\|null`, `lock?: bool`, `save?: bool`, `poison_target?: int\|null` | Matching alive role in its active night phase ONLY (rejected silently/error on ghost phase or wrong role). |
| `sheriff_signup` | `run: bool` | Visible-alive player in `SHERIFF_SIGNUP`. |
| `sheriff_withdraw` | *(none)* | Active candidate in `SHERIFF_SPEECH`. |
| `sheriff_vote` | `target_seat: int \| null` | Eligible voter (`seat not in sheriff_ever_ran`) in `SHERIFF_VOTE` or `SHERIFF_PK_VOTE`. |
| `choose_order` | `direction: "clockwise" \| "counterclockwise"` | Alive `sheriff_seat` in `DAY_ORDER_SELECT`. |
| `end_speech` | *(none)* | `current_speaker` in speech phases OR `active_trigger.actor_seat` in `LAST_WORDS`. |
| `day_vote` | `target_seat: int \| null` | Eligible voter (`alive and can_vote`, and `not in day_pk_candidates` during PK) in `DAY_VOTE` or `DAY_PK_VOTE`. |
| `wolf_bomb` | *(none)* | Alive wolf (`werewolf`/`wolf_king`/`white_wolf_king`) in `BOMBABLE_DAY_PHASES`. |
| `trigger_action` | `action: "badge_transfer"\|"shoot"\|"white_wolf_drag"\|"end_last_words"\|"ack"`, `target_seat?: int\|null` | Active trigger actor in `BADGE_TRANSFER`, `HUNTER_SHOOT`, `WHITE_WOLF_DRAG`, `LAST_WORDS`, or Idiot/Host in `IDIOT_REVEAL`. |
| `host_control` | `command: "pause"\|"resume"\|"next_speaker"\|"next_phase"\|"replay_voice"\|"reclaim_seat"\|"kick_seat"\|"set_ambient"\|"restart_lobby"`, `seat?: int`, `ambient_noise?: str` | Host only (`self.is_host == true`). |
| `ping` | `ts?: int` | Any time. Server responds with `pong`. |

#### Server -> Client Envelopes (Exact 4 `type` values)

1. **`state`**:
   ```json
   {
     "type": "state",
     "view": "player",
     "data": { /* PlayerViewState or DisplayViewState */ }
   }
   ```
2. **`voice_cue`**:
   ```json
   {
     "type": "voice_cue",
     "cue_id": 7,
     "text": "天黑请闭眼。",
     "sfx": "nightfall",
     "phase": "NIGHT_START",
     "priority": "high",
     "replay": false
   }
   ```
   Valid `sfx` values (matching `static/js/audio.js`): `null`, `"nightfall"`, `"dawn"`, `"vote"`, `"bomb"`, `"victory"`, `"tick"`, `"confirm"`.
3. **`error`**:
   ```json
   {
     "type": "error",
     "code": "invalid_action",
     "message": "女巫首夜以外不能自救"
   }
   ```
4. **`pong`**:
   ```json
   {
     "type": "pong",
     "ts": 1700000000000,
     "server_ts": 1700000000005
   }
   ```

---

## 7. Zero-Leak Projection Schemas (`DisplayViewState` & `PlayerViewState`)

### 7.1 `DisplayViewState` (Public-Info-Only)
```json
{
  "room_code": "ABCD",
  "preset_id": "9p_standard",
  "role_counts": {"werewolf": 3, "villager": 3, "seer": 1, "witch": 1, "hunter": 1},
  "player_count": 9,
  "rules": { /* RuleConfig.to_dict() */ },
  "phase": "DAY_SPEECH",
  "day_number": 1,
  "night_number": 1,
  "paused": false,
  "server_ts": 1700000000.0,
  "phase_deadline": 1700000120.0,
  "remaining_seconds": 95.4,
  "sheriff_seat": 4,
  "badge_swallowed": false,
  "sheriff_candidates": [],
  "sheriff_pk_candidates": [],
  "day_pk_candidates": [],
  "speech_direction": "clockwise",
  "speech_queue": [5, 6, 7, 8, 9, 1, 2, 4],
  "current_speaker": 5,
  "vote_progress": {"voted_count": 0, "total_voters": 0, "voted_seats": []},
  "latest_vote": null,
  "vote_history": [],
  "active_prompt": {
    "kind": "day_speech",
    "actor_seat": 5,
    "title": "5 号玩家发言中",
    "subtitle": "警长 4 号将在末置位归票"
  },
  "last_dawn_deaths": [3],
  "last_voice_cue": {
    "cue_id": 14,
    "text": "请 5 号玩家开始发言。",
    "sfx": null,
    "phase": "DAY_SPEECH"
  },
  "players": [
    {
      "seat": 1,
      "name": "小明",
      "is_bot": false,
      "is_host": true,
      "connected": true,
      "reclaimable": false,
      "alive": true,
      "can_vote": true,
      "idiot_flipped": false,
      "is_sheriff": false,
      "role_confirmed": true,
      "revealed_role": null,
      "role": null,
      "team": null,
      "death_day": null,
      "death_cause": null
    }
  ],
  "public_log": [ /* PublicLogEntry.to_dict() */ ],
  "winner": null,
  "win_reason": null,
  "replay_log": []
}
```

**Public Field Visibility Rules**:
- **`role`, `team`, `death_cause`** on every item in `players[]`:
  - MUST be `null` whenever `phase != "GAME_OVER"`!
  - Populated with true `role`, `team`, and `death_cause` ONLY when `phase == "GAME_OVER"`.
- **`revealed_role`** on `players[]`:
  - `null` normally; populated ONLY when publicly revealed by game rules:
    1. Flipped `idiot` (`idiot_flipped == true`)
    2. Self-destructed wolf (`wolf_bomb`)
    3. Triggered `hunter` / `wolf_king` once `HUNTER_SHOOT` publicly activates for them.
- **`replay_log`**:
  - MUST be `[]` whenever `phase != "GAME_OVER"`!
  - Populated with full `ReplayEvent.to_dict()` list ONLY when `phase == "GAME_OVER"`.
- **`alive`** on `players[]` during Day 1 Pre-Dawn Sheriff Election (`day_number == 1` and `phase in SHERIFF_PHASES`):
  - Night 1 victims are STILL held in `pending_night_deaths` and have `alive == true` until `DAWN_ANNOUNCE` (or until silently applied when entering Night 2 after a sheriff bomb).
- **FORBIDDEN FIELDS** (MUST NEVER exist anywhere in `DisplayViewState` or `PlayerViewState`):
  - `is_ghost_phase`, `pending_night_deaths`, `deferred_dawn_deaths`, `current_night`, `session_token` of other players, `wolf_target` (outside authorized Witch/Wolf `self.private`).

### 7.2 `PlayerViewState` (Extends `DisplayViewState`)
Contains ALL fields of `DisplayViewState` PLUS a single `self` object scoped strictly to the receiving player:

```json
{
  "...": "all DisplayViewState fields",
  "self": {
    "player_id": "p_9f2a1b",
    "session_token": "tok_secret_for_this_client_only",
    "name": "小明",
    "seat": 1,
    "is_host": true,
    "role": "witch",
    "team": "good",
    "alive": true,
    "can_vote": true,
    "role_confirmed": true,
    "available_actions": ["night_witch"],
    "private": {
      "can_act": true,
      "role_panel": "witch",
      "has_antidote": true,
      "has_poison": true,
      "can_see_wolf_target": true,
      "wolf_target": 3,
      "can_save": true,
      "can_poison": true,
      "can_use_both": false,
      "poison_valid_targets": [2, 3, 4, 5, 6, 7, 8, 9],
      "submitted": false
    }
  }
}
```

**`self.private` Schema by Role**:
- **Before `ROLE_REVEAL` (`LOBBY`)**: `self.role = null`, `self.team = null`, `self.private = {"can_act": false}`.
- **Wolves (`werewolf`, `wolf_king`, `white_wolf_king`)**:
  - Always includes `wolf_teammates: [{"seat": int, "role": str, "alive": bool}]` (from `ROLE_REVEAL` onward).
  - During `NIGHT_WOLF` (ONLY if `self.alive == true`):
    `can_act: true`, `role_panel: "wolf"`, `wolf_votes: {"1": 5, "3": 5}`, `wolf_locks: [1]`, `valid_targets: [int]` (all alive seats), `my_target: int | null`, `my_locked: bool`.
- **Guard (`guard`)**:
  - Always includes `last_guard_target: int | null`.
  - During `NIGHT_GUARD` (ONLY if `self.alive == true`):
    `can_act: true`, `role_panel: "guard"`, `valid_targets: [int]` (alive seats != `last_guard_target`), `submitted: bool`, `selected_target: int | null`.
- **Witch (`witch`)**:
  - Always includes `has_antidote: bool`, `has_poison: bool`.
  - During `NIGHT_WITCH` (ONLY if `self.alive == true`):
    `can_act: true`, `role_panel: "witch"`, `can_see_wolf_target: bool`, `wolf_target: int | null` (`null` if `not can_see_wolf_target`!), `can_save: bool`, `can_poison: bool`, `can_use_both: bool`, `poison_valid_targets: [int]`, `submitted: bool`.
- **Seer (`seer`)**:
  - Always includes `seer_history: [{"night": int, "seat": int, "team": "wolf"|"good"}]`.
  - During `NIGHT_SEER` (ONLY if `self.alive == true`):
    `can_act: true`, `role_panel: "seer"`, `valid_targets: [int]` (alive seats != `self.seat`), `checked_this_night: {"night": int, "seat": int, "team": str} | null`, `acked: bool`.
- **Hunter (`hunter`)**:
  - During `NIGHT_HUNTER_STATUS` (ONLY if `self.alive == true`):
    `can_act: true`, `role_panel: "hunter"`, `hunter_can_shoot: bool`, `acked: bool`.
- **Trigger Phases (`BADGE_TRANSFER`, `HUNTER_SHOOT`, `WHITE_WOLF_DRAG`, `LAST_WORDS`)**:
  - When `active_trigger.actor_seat == self.seat`:
    `can_act: true`, `trigger_kind: str`, `valid_targets: [int]` (alive eligible seats; for `BADGE_TRANSFER`, alive seats with `can_vote == true`; for `HUNTER_SHOOT`/`WHITE_WOLF_DRAG`, all alive seats).
- **Any Non-Acting Player (including Host during night phases & Dead players during ghost-masked night phases)**:
  - `can_act: false`, NO night target or ghost-phase fields!

**Standard `self.available_actions` Tokens** (used by frontend to render exact controls):
- `LOBBY`: `"select_seat"`, `"host_config"`, `"start_game"`
- `ROLE_REVEAL`: `"confirm_role"`
- Night: `"night_guard"`, `"night_wolf"`, `"night_witch"`, `"night_seer"`, `"night_hunter_ack"`
- Sheriff: `"sheriff_signup"`, `"sheriff_withdraw"`, `"sheriff_vote"`, `"end_speech"`
- Day: `"choose_order"`, `"end_speech"`, `"day_vote"`, `"wolf_bomb"`
- Triggers: `"badge_transfer"`, `"shoot"`, `"white_wolf_drag"`, `"end_last_words"`, `"idiot_ack"`

---

## 8. File Ownership & Module Interfaces

| Module | Owner | Expected Public Interface |
|---|---|---|
| `docs/CONTRACT.md` | `architect` | Authoritative specification (this file). |
| `backend/__init__.py`, `backend/models.py`, `backend/presets.py` | `architect` | Domain enums, `RuleConfig`, `RoomState`, `PRESETS`, `validate_role_counts`. |
| `backend/engine.py` | `engine-dev` | `GameEngine` class implementing state machine, night resolution, sheriff & wolf-bomb rules, FIFO triggers, win check, bot AI helper, and zero-leak projections (`project_display(room, now)`, `project_player(room, player_id, now)`). |
| `backend/server.py`, `backend/ws.py`, `backend/tts.py`, `run.py` | `server-dev` | Zero-dep `asyncio` HTTP + RFC 6455 WebSocket server, room manager, periodic timer tick loop, macOS `say` TTS endpoint, LAN IP discovery, CLI launcher `python3 run.py`. |
| `static/css/*`, `static/js/icons.js`, `static/js/qr.js`, `static/js/audio.js` | `ui-assets` | Design tokens, OLED Night Shield, components, inline SVGs, offline QR SVG, Web Audio + TTS controller. |
| `static/index.html`, `static/js/net.js`, `static/js/views_*.js`, `static/js/app.js` | `frontend-dev` | Offline SPA implementing Player, Host, and Tabletop Center Display views bound strictly to Section 6 & 7 schemas. |
| `tests/*` | `verifier` | Unit, integration, E2E WebSocket, zero-leak security audit, and headless browser checks. |
