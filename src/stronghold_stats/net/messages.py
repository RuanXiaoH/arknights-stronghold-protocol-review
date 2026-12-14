"""Decode the Stronghold Protocol battle messages we currently understand.

Layouts were worked out from our own recordings (2026-12-08, two full
matches) with ArkLogsBeta's notes as a starting point; see
`docs/protocol_arklogs_notes.md`. Everything is big-endian: counts are u16,
strings are u16 length + UTF-8, `ints` is u16 count + n x i32.

Only the fields the match statistics need are kept; everything else is
skipped structurally so that `Reader.finish()` can confirm the body was
consumed exactly — a cheap check that the layout still matches the game
build.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field

# Message ids (direction, id).
FULL_STATE = 300  # down: roster + current scene (once per connection / rejoin)
SCENE = 302  # down: phase change
RUNTIME = 310  # down: every player's hp / connection
SELF_FINISH = 311  # up: own regular battle finished
HELP_FINISH = 313  # up: co-defense (协防) finished
UP_STEP = 341  # up: lockstep actions reported by this client (boss damage)
DOWN_STEPS = 344  # down: batch of lockstep steps
DOWN_STEP = 348  # down: one lockstep step (official damage board)
DAMAGE_OP = 3  # 341 action: (damage, attacker instance, source, player)
BOND_OP = 12  # 341 action: (seat, covenant id, 0, step, permanent layers after the step)
BOARD_OP = 20  # 344/348 action: n x (player, chess code, damage)

# Scene state byte -> phase name.
PHASES = {
    1: "loading",
    2: "special_prep",
    3: "prep",
    4: "self",
    5: "assist",
    6: "boss",
    7: "settle",
    8: "end",
    9: "pause",
    100: "battle_wait",
    101: "boss_wait",
    102: "prep",
    103: "special_prep",
    104: "boss",
}


class WireError(ValueError):
    """The body does not match the expected layout."""


class Reader:
    def __init__(self, data: bytes) -> None:
        self.data = data
        self.pos = 0

    def take(self, n: int) -> bytes:
        if n < 0 or self.pos + n > len(self.data):
            raise WireError(f"need {n} bytes at offset {self.pos}, body is {len(self.data)}")
        chunk = self.data[self.pos : self.pos + n]
        self.pos += n
        return chunk

    def read(self, fmt: str) -> tuple:
        s = struct.Struct("!" + fmt)
        return s.unpack(self.take(s.size))

    def u8(self) -> int:
        return self.take(1)[0]

    def i32(self) -> int:
        return self.read("i")[0]

    def boolean(self) -> bool:
        return self.u8() != 0

    def count(self) -> int:
        n = self.read("H")[0]
        if n > len(self.data) - self.pos:
            raise WireError(f"implausible count {n} at offset {self.pos - 2}")
        return n

    def string(self) -> str:
        return self.take(self.read("H")[0]).decode("utf-8", "replace")

    def ints(self) -> list[int]:
        return [self.i32() for _ in range(self.count())]

    def skip_list(self, item_size: int) -> None:
        self.take(item_size * self.count())

    def finish(self) -> None:
        if self.pos != len(self.data):
            raise WireError(f"{len(self.data) - self.pos} trailing bytes")


# --- shared sub-structures -------------------------------------------------


@dataclass(frozen=True)
class PlayerRuntime:
    uid: int
    hp: int
    finished: bool
    connection: int  # 1 = normal; 3 seen for players who left (待验证); 2 unknown
    state: int


@dataclass(frozen=True)
class EscapedEnemy:
    owner: int  # seat of the player the enemy leaked from
    enemy_id: str
    instance: int
    is_token: bool
    is_special: bool


def _runtime(r: Reader) -> dict[int, PlayerRuntime]:
    out: dict[int, PlayerRuntime] = {}
    n = r.count()
    if n > 4:
        raise WireError("runtime list exceeds four players")
    for _ in range(n):
        uid, finished, connection, _x, hp, state, _a, _b, _c, _boss = r.read("BBBBhBBBBi")
        out[uid] = PlayerRuntime(uid, hp, bool(finished), connection, state)
    return out


def _escaped_enemy(r: Reader) -> EscapedEnemy:
    owner = r.u8()
    enemy_id = r.string()
    instance = r.i32()
    return EscapedEnemy(owner, enemy_id, instance, r.boolean(), r.boolean())


def _spawn_group(r: Reader, targets=None) -> list[int]:
    r.string()  # enemy id
    index, effect = r.read("bi")
    ids = r.ints()
    if targets is not None and index == -1 and effect > 0:
        targets.extend((effect, inst) for inst in ids)
    return ids


def read_bonds(r: Reader) -> dict:
    bonds = {}
    for _ in range(r.count()):
        active, permanent, temporary, key, units = r.read("BhhBB")
        bonds[str(key)] = dict(active=bool(active), permanent=permanent, temporary=temporary, units=units)
    return bonds


def _deployed_state(r: Reader) -> dict:
    pieces = {}
    attachments = {}
    for _ in range(r.count()):  # pieces: instance, attachments, chess id + 3 bytes
        instance = r.i32()
        attached = r.ints()
        if attached:
            attachments[instance] = attached
        pieces[instance] = r.read("HBBB")[0]
    equipment = dict(r.read("iH") for _ in range(r.count()))
    r.skip_list(6)  # equipment or traps
    positions = read_positions(r)
    return dict(pieces=pieces, equipment=equipment, attachments=attachments,
                positions=positions, bonds=read_bonds(r))


def read_positions(r: Reader) -> dict:
    """instance -> position; negative positions are off the board (bench)."""
    out = {}
    for _ in range(r.count()):
        instance, position, _a, _b = r.read("iiBB")
        out[instance] = position
    return out


def read_preparation(r: Reader) -> dict:
    seat, _, number = r.read("BhB")
    tier, gold, _, _, goods_type, _, _ = r.read("7B")
    slots = {}
    for _ in range(r.count()):
        slot, price, code, locked = r.read("BBHB")
        slots[slot] = dict(slot=slot, price=price, code=code, locked=bool(locked))
    seq = r.u8()
    snapshot = dict(seat=seat, number=number, tier=tier, gold=gold, slots=slots,
                    seq=seq, goods_type=goods_type, **_deployed_state(r))
    for _ in range(r.count()):
        for _ in range(r.count()):
            r.string()
            r.take(2)
        r.string()
    r.take(1)
    for _ in range(r.count()):  # next round's enemies
        r.i32()
        r.string()
        r.read("BiB")
    r.skip_list(3)
    r.u8()  # coin_cost (meaning unknown)
    for _ in range(r.count()):
        r.take(5)
        r.string()
        r.skip_list(4)
    _special_effects(r)
    r.string()  # skill id
    r.take(13)
    return snapshot


def _special_effects(r: Reader) -> None:
    for _ in range(r.count()):
        r.string()
        r.i32()


def _boss_round(r: Reader) -> None:
    r.boolean()
    r.string()
    r.take(2)
    for _ in range(r.count()):
        r.u8()
        r.take(r.read("H")[0])


# --- messages ---------------------------------------------------------------


@dataclass(frozen=True)
class Scene:
    """302 (and the tail of 300): the match entered a new phase."""

    state: int
    round: int
    players: dict[int, PlayerRuntime]
    # seat -> spawned enemy instance ids (present in the regular battle scene)
    spawns: dict[int, list[int]]
    # Leaks of the regular battle, listed in the co-defense scene (None when absent).
    escaped: list[EscapedEnemy] | None
    # seat -> hp lost; in prep scenes this is the previous round's cost,
    # in the settle scene the current round's.
    last_hp_cost: dict[int, int]
    boss_record_rounds: list[int]
    defeated_boss_rounds: list[int]
    preparations: list[dict] = field(default_factory=list)
    options: dict[int, str] = field(default_factory=dict)
    extra_spawns: dict[int, list[tuple[int, int]]] = field(default_factory=dict)
    event: str = ""  # special-prep choice event id (e.g. enemy_initial_8_s)

    @property
    def phase(self) -> str:
        return PHASES.get(self.state, "other")


def _scene_header(r: Reader) -> tuple[int, int]:
    _x, state, round_number, _t = r.read("bBBq")
    if state not in PHASES and state not in (0,):
        raise WireError(f"unknown scene state {state}")
    return state, round_number


def _scene_body(r: Reader, state: int, round_number: int) -> Scene:
    players = _runtime(r)
    for _ in range(r.count()):  # spawn preview
        r.u8()
        r.string()
        r.read("bBB")
    options = {}
    event = ""
    option_count = r.count()
    for _ in range(option_count):  # special options
        for _ in range(r.count()):
            key = r.string()
            slot, _flag = r.read("BB")
            if option_count == 1:
                options[slot] = key
        r.skip_list(2)
        event = r.string()
        r.take(10)
    preparations = [read_preparation(r) for _ in range(r.count())]
    for _ in range(r.count()):
        _boss_round(r)

    spawns: dict[int, list[int]] = {}
    extras = {}
    for _ in range(r.count()):
        seat = r.u8()
        extras[seat] = []
        spawns[seat] = [inst for _ in range(r.count()) for inst in _spawn_group(r, extras[seat])]

    escaped: list[EscapedEnemy] | None = None
    for _ in range(r.count()):
        escaped = [_escaped_enemy(r) for _ in range(r.count())]
        for _ in range(r.count()):
            r.u8()
            _deployed_state(r)
            r.skip_list(7)

    for _ in range(r.count()):  # boss block
        r.read("Bih")
        for _ in range(r.count()):
            r.u8()
            _spawn_group(r)
        for _ in range(r.count()):
            r.u8()
            _deployed_state(r)

    last_hp_cost: dict[int, int] = {}
    for _ in range(r.count()):
        uid, cost = r.read("Bh")
        last_hp_cost[uid] = cost

    record: list[int] = []
    defeated: list[int] = []
    for _ in range(r.count()):
        r.take(1)
        for _ in range(r.count()):
            r.take(r.read("H")[0])
            beaten = r.boolean()
            boss_round = 15 if r.boolean() else 14
            record.append(boss_round)
            if beaten:
                defeated.append(boss_round)
    _special_effects(r)
    return Scene(state, round_number, players, spawns, escaped, last_hp_cost, record, defeated,
                 preparations, options, extras, event if option_count == 1 else "")


def decode_scene(body: bytes) -> Scene:
    r = Reader(body)
    scene = _scene_body(r, *_scene_header(r))
    r.finish()
    return scene


@dataclass(frozen=True)
class RosterPlayer:
    uid: int
    nickname: str
    account: bytes
    squad: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class FullState:
    """300: sent once when (re)joining a match."""

    mode_id: str
    stage_id: str
    boss_id: str
    hidden_boss_id: str
    stage_seed: int
    self_uid: int
    players: dict[int, RosterPlayer]
    scene: Scene


def decode_full_state(body: bytes) -> FullState:
    r = Reader(body)
    mode_id, stage_id, boss_id, hidden_boss_id = r.string(), r.string(), r.string(), r.string()
    stage_seed = r.i32()
    self_uid = r.u8()
    for _ in range(r.count()):  # banned bonds
        r.string()
    players: dict[int, RosterPlayer] = {}
    n = r.count()
    if n > 4:
        raise WireError("roster exceeds four players")
    for _ in range(n):
        account = r.take(r.count())
        uid = r.read("b")[0]
        if not 1 <= uid <= 4 or uid in players:
            raise WireError(f"invalid roster seat {uid}")
        squad = {}
        for _ in range(r.count()):
            chess_id, char_id = r.string(), r.string()
            squad[chess_id] = char_id
            for _ in range(4):
                r.string()
            r.take(3)
            for _ in range(r.count()):
                r.string()
            r.boolean()
        r.string()
        nickname = r.string()
        for _ in range(5):
            r.string()
        r.take(5)
        r.string()
        r.take(1)
        r.string()
        for _ in range(r.count()):  # banned units
            r.string()
            r.skip_list(2)
        players[uid] = RosterPlayer(uid, nickname, account, squad)
    scene = _scene_body(r, *_scene_header(r))
    for _ in range(r.count()):  # enemy types
        r.string()
    r.finish()
    return FullState(mode_id, stage_id, boss_id, hidden_boss_id, stage_seed, self_uid, players, scene)


def decode_runtime(body: bytes) -> dict[int, PlayerRuntime]:
    r = Reader(body)
    players = _runtime(r)
    r.finish()
    return players


@dataclass(frozen=True)
class SelfFinish:
    """311 (up): own regular battle ended; lists the enemies that got through."""

    round: int
    from_rejoin: bool
    escaped: list[int]
    tokens: list[int]

    @property
    def leaked(self) -> int:
        return len(self.escaped) + len(self.tokens)


def decode_self_finish(body: bytes) -> SelfFinish:
    r = Reader(body)
    round_number = r.u8()
    rejoin = r.boolean()
    escaped = r.ints()
    tokens = r.ints()
    # Remaining fields (per-unit status) are not needed yet.
    return SelfFinish(round_number, rejoin, escaped, tokens)


@dataclass(frozen=True)
class AssistKill:
    helper: int  # seat that killed the enemy
    enemy: EscapedEnemy  # enemy.owner = seat that leaked it


@dataclass(frozen=True)
class HelpFinish:
    """313 (up): co-defense ended. Every client reports the whole table's result."""

    round: int
    from_rejoin: bool
    remaining: list[EscapedEnemy]  # leaks nobody killed -> cost hp
    kills: list[AssistKill]


def decode_help_finish(body: bytes) -> HelpFinish:
    r = Reader(body)
    round_number = r.u8()
    rejoin = r.boolean()
    remaining = [_escaped_enemy(r) for _ in range(r.count())]
    kills: list[AssistKill] = []
    for _ in range(r.count()):
        helper = r.u8()
        enemy = _escaped_enemy(r)
        r.take(5)
        kills.append(AssistKill(helper, enemy))
    r.finish()
    return HelpFinish(round_number, rejoin, remaining, kills)


def _actions(r: Reader) -> list[tuple[int, list[int]]]:
    return [(r.u8(), r.ints()) for _ in range(r.count())]


@dataclass(frozen=True)
class Damage:
    amount: int
    attacker: int  # piece instance id; -1 = not an operator
    source: int  # 1 for operators, 0 seen with attacker -1
    player: int  # seat credited with the damage


@dataclass(frozen=True)
class UpStep:
    """341 (up): one lockstep step from this client. Only boss rounds carry damage."""

    seq: int
    uid: int
    damage: list[Damage]
    # Covenant layers gained in battle: (seat, covenant id, permanent layers after the gain).
    bonds: list[tuple[int, int, int]] = field(default_factory=list)


def decode_up_step(body: bytes) -> UpStep:
    r = Reader(body)
    seq = r.i32()
    uid = r.u8()
    actions = _actions(r)
    r.finish()
    damage = [Damage(*p) for op, p in actions if op == DAMAGE_OP and len(p) == 4]
    bonds = [(p[0], p[1], p[4]) for op, p in actions if op == BOND_OP and len(p) == 5]
    return UpStep(seq, uid, damage, bonds)


@dataclass(frozen=True)
class DownStep:
    seq: int
    board: list[tuple[int, int, int]] | None  # (player, chess code, cumulative damage)


@dataclass(frozen=True)
class DownSteps:
    """344/348 (down): lockstep steps. The board lists only the receiving player's top 3."""

    steps: list[DownStep]


def _down_step(r: Reader) -> DownStep:
    seq, _ = r.read("ii")
    board = None
    for op, p in _actions(r):
        if op == BOARD_OP and p and len(p) % 3 == 0:
            board = [tuple(p[i : i + 3]) for i in range(0, len(p), 3)]
    return DownStep(seq, board)


def decode_down_steps(body: bytes) -> DownSteps:
    r = Reader(body)
    steps = [_down_step(r) for _ in range(r.count())]
    r.finish()
    return DownSteps(steps)


def decode_down_step(body: bytes) -> DownSteps:
    r = Reader(body)
    step = _down_step(r)
    r.finish()
    return DownSteps([step])


DECODERS = {
    ("down", FULL_STATE): decode_full_state,
    ("down", SCENE): decode_scene,
    ("down", RUNTIME): decode_runtime,
    ("up", SELF_FINISH): decode_self_finish,
    ("up", HELP_FINISH): decode_help_finish,
    ("up", UP_STEP): decode_up_step,
    ("down", DOWN_STEPS): decode_down_steps,
    ("down", DOWN_STEP): decode_down_step,
}


@dataclass
class DecodeStats:
    decoded: int = 0
    failed: dict[int, int] = field(default_factory=dict)


def decode(direction: str, message_id: int, body: bytes):
    """Return the decoded message, or None for ids we do not decode. Raises WireError."""
    fn = DECODERS.get((direction, message_id))
    return fn(body) if fn else None
