"""Turn one battle connection's decoded messages into per-round match statistics.

Game rules this relies on (confirmed against recordings, see
docs/protocol_arklogs_notes.md §7):

* Each round: prep (shop) -> own regular battle (leaks possible) -> co-defense
  when some players leaked and some did not. Helpers kill other players' leaks;
  only leaks nobody killed cost hp. No co-defense when nobody or everybody
  leaked.
* HP lost per round = min(remaining leaks, 10). The server reports it in the
  next prep scene's `last_hp_cost` (or the settle scene for the final round).
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field

from .framing import Frame
from .catalog_data import BOUNTIES
from .ledger import Ledger, SHOP_MESSAGES, lineup
from .messages import (
    FULL_STATE,
    HELP_FINISH,
    RUNTIME,
    SCENE,
    SELF_FINISH,
    FullState,
    HelpFinish,
    Scene,
    SelfFinish,
    DownSteps,
    UpStep,
    WireError,
    decode,
)

BOSS_ROUNDS = (14, 15)
CONNECTION_OUT = 3  # 310 connection byte for a player no longer playing (quit or eliminated)
MAX_HP_COST = 10
BOUNTY_MESSAGES = {("down", 332), ("up", 335)}


@dataclass
class SeatRound:
    """One player's numbers for one round. `None` = not observable."""

    leaked: int | None = None  # own regular battle leaks (before co-defense)
    rescued: int | None = None  # own leaks killed by helpers
    remaining: int | None = None  # leaks that got through co-defense
    assist_kills: int | None = None  # enemies this player killed for others (联防兜怪)
    hp_cost: int | None = None
    hp_after: int | None = None
    left: bool = False


@dataclass
class RoundStats:
    number: int
    phases: list[str] = field(default_factory=list)
    had_assist: bool = False
    seats: dict[int, SeatRound] = field(default_factory=dict)

    def seat(self, uid: int) -> SeatRound:
        return self.seats.setdefault(uid, SeatRound())


VISION = "16"  # 远见
VISION_BATTLE_ROUND = 14


@dataclass
class BossDamage:
    """Damage seen by this client in one boss round (341 up + 344/348 board).

    Only the local player's hits are complete. Teammates' damage shows up in
    our uploads in co-op but cannot be tied to their operators.
    """

    round: int
    first: float = 0.0  # time of the first damage event
    last: float = 0.0  # time of the last damage event
    units: dict[int, int] = field(default_factory=dict)  # own piece instance -> damage
    hits: dict[int, int] = field(default_factory=dict)  # own piece instance -> number of hits
    timeline: dict[int, list[int]] = field(default_factory=dict)  # instance -> damage per second
    other: int = 0  # own damage not tied to a piece (attacker -1 / unknown instance)
    teammates: dict[int, int] = field(default_factory=dict)  # seat -> damage credited to other seats
    pieces: dict[int, int] = field(default_factory=dict)  # instance -> chess code at fight time
    board: dict[int, int] = field(default_factory=dict)  # chess code -> latest official total (top 3)
    board_seq: int = -1

    @property
    def duration(self) -> float:
        return max(0.0, self.last - self.first)

    @property
    def total(self) -> int:
        return sum(self.units.values()) + self.other


@dataclass
class MatchSummary:
    mode_id: str = ""
    stage_id: str = ""
    boss_id: str = ""
    self_uid: int | None = None
    nicknames: dict[int, str] = field(default_factory=dict)
    rounds: dict[int, RoundStats] = field(default_factory=dict)
    final_hp: dict[int, int] = field(default_factory=dict)
    left_round: dict[int, int] = field(default_factory=dict)  # quit with hp left
    eliminated_round: dict[int, int] = field(default_factory=dict)
    defeated_boss_rounds: list[int] = field(default_factory=list)
    settled: bool = False
    settlement: dict | None = None
    decode_errors: Counter = field(default_factory=Counter)
    frames_ok: int = 0  # battle frames that decoded cleanly
    started_at: float = 0.0
    ended_at: float = 0.0
    rejoined_at: list[float] = field(default_factory=list)  # starts of later connections of this match
    economy: dict = field(default_factory=dict)
    squad: dict[str, str] = field(default_factory=dict)
    boss_damage: dict[int, BossDamage] = field(default_factory=dict)

    @property
    def last_round(self) -> int:
        return max(self.rounds, default=0)

    @property
    def result(self) -> str:
        """'cleared' / 'eliminated' / 'unfinished' from the recorder's point of view."""
        hp = self.final_hp.get(self.self_uid) if self.self_uid else None
        if hp is not None and hp <= 0:
            return "eliminated"
        if self.settled and (
            self.last_round >= BOSS_ROUNDS[-1]
            or (self.mode_id.startswith("mode_single_") and self.last_round == 14
                and 14 in self.defeated_boss_rounds)
        ):
            return "cleared"
        return "unfinished"

    def round(self, number: int) -> RoundStats:
        return self.rounds.setdefault(number, RoundStats(number))


class MatchBuilder:
    """Feed one battle connection's frames in order; read `summary`."""

    def __init__(self) -> None:
        self.summary = MatchSummary()
        self.ledger = Ledger()
        self.summary.economy = self.ledger.rounds
        self._round = 0
        self._phase = ""
        self._self_finish: dict[int, SelfFinish] = {}
        self._help_finish: dict[int, HelpFinish] = {}
        self._alive: dict[int, bool] = {}
        self._options = {}
        self._events = {}
        self._choices = {}
        self._extras = {}
        self._kills = set()
        self._pieces: dict[int, int] = {}
        self._boss_round = 0
        self._steps: set[tuple[int, int]] = set()

    def feed(self, frame: Frame) -> None:
        if frame.is_heartbeat:
            return
        if (frame.direction, frame.message_id) in BOUNTY_MESSAGES:
            if frame.message_id == 332 and len(frame.body) >= 2:
                seat, slot = frame.body[:2]
                self._choices[self._round, seat] = slot
            elif frame.message_id == 335 and self._phase == "self" and len(frame.body) == 9:
                self._kills.add((self._round, int.from_bytes(frame.body[:4], "big", signed=True)))
            return
        try:
            if (frame.direction, frame.message_id) in SHOP_MESSAGES:
                self.ledger.feed(frame, self.summary.self_uid)
                self._track_pieces()
                self.summary.frames_ok += 1
                return
            msg = decode(frame.direction, frame.message_id, frame.body)
        except WireError:
            self.summary.decode_errors[(frame.direction, frame.message_id)] += 1
            if (frame.direction, frame.message_id) in SHOP_MESSAGES and frame.message_id != 339:
                self.ledger.pending.clear()
                self.ledger.last = None
                row = self.ledger.rounds.get(self._round)
                if row and row["closing"] is None:
                    row["partial"] = True
            return
        self.summary.frames_ok += 1
        if msg is None:
            return
        s = self.summary
        if not s.started_at:
            s.started_at = frame.time
        s.ended_at = frame.time
        if isinstance(msg, FullState):
            self._full_state(msg)
        elif isinstance(msg, Scene):
            self._scene(msg)
        elif frame.message_id == RUNTIME:
            self._runtime(msg)
        elif isinstance(msg, SelfFinish):
            self._self_finish[msg.round] = msg  # resends replace earlier copies
        elif isinstance(msg, HelpFinish):
            self._help_finish[msg.round] = msg
        elif isinstance(msg, UpStep):
            self._up_step(msg, frame.time)
        elif isinstance(msg, DownSteps):
            self._down_steps(msg)

    def _battle_vision(self, msg: UpStep) -> None:
        """远见 layers at the end of the R14 battle. Layers gained in that battle pay
        nothing; layers gained after it, before R15, still pay (player-verified rule)."""
        if self._boss_round != VISION_BATTLE_ROUND:
            return
        row = self.ledger.rounds.get(self._boss_round)
        start = ((row or {}).get("battle_bonds") or {}).get(VISION)
        if not start:
            return
        me = self.summary.self_uid if self.summary.self_uid is not None else msg.uid
        end = row.get("battle_vision_end", start["permanent"])
        for seat, bond, layers in msg.bonds:
            if seat == me and str(bond) == VISION:
                end = max(end, layers)
        row["battle_vision_end"] = end

    def _track_pieces(self) -> None:
        snap = self.ledger.last
        if snap and snap.get("seat") == self.summary.self_uid and snap.get("pieces"):
            self._pieces = dict(snap["pieces"])

    def _boss(self) -> BossDamage | None:
        # Uploads can trail the next scene by a batch, so keep the last boss round open.
        if not self._boss_round:
            return None
        n = self._boss_round
        return self.summary.boss_damage.setdefault(n, BossDamage(n))

    def _up_step(self, msg: UpStep, time: float) -> None:
        self._battle_vision(msg)
        if not msg.damage:
            return
        boss = self._boss()
        if boss is None or (boss.round, msg.seq) in self._steps:
            return
        self._steps.add((boss.round, msg.seq))
        me = self.summary.self_uid if self.summary.self_uid is not None else msg.uid
        if not boss.first:
            boss.first = time
            boss.pieces = dict(self._pieces)
        boss.last = max(boss.last, time)
        second = int(time - boss.first)
        for hit in msg.damage:
            if hit.player != me:
                boss.teammates[hit.player] = boss.teammates.get(hit.player, 0) + hit.amount
                continue
            if hit.attacker not in boss.pieces and hit.attacker in self._pieces:
                boss.pieces[hit.attacker] = self._pieces[hit.attacker]
            if hit.attacker < 0 or hit.attacker not in boss.pieces:
                boss.other += hit.amount
                continue
            unit = hit.attacker
            boss.units[unit] = boss.units.get(unit, 0) + hit.amount
            boss.hits[unit] = boss.hits.get(unit, 0) + 1
            line = boss.timeline.setdefault(unit, [])
            line.extend([0] * (second + 1 - len(line)))
            line[second] += hit.amount

    def _down_steps(self, msg: DownSteps) -> None:
        boss = self._boss()
        if boss is None:
            return
        me = self.summary.self_uid
        for step in msg.steps:
            if step.board is None or step.seq < boss.board_seq:
                continue
            boss.board_seq = step.seq
            boss.board = {code: dmg for player, code, dmg in step.board if me is None or player == me}

    def finish(self) -> MatchSummary:
        s = self.summary
        for number, msg in self._self_finish.items():
            if s.self_uid is not None:
                seat = s.round(number).seat(s.self_uid)
                if seat.leaked is None:
                    seat.leaked = msg.leaked
        for number, msg in self._help_finish.items():
            rnd = s.round(number)
            rnd.had_assist = True
            remaining = Counter(e.owner for e in msg.remaining)
            assists = Counter(kill.helper for kill in msg.kills)
            rescued = Counter(kill.enemy.owner for kill in msg.kills)
            if s.self_uid is not None:
                rnd.seat(s.self_uid)
            for uid in rnd.seats.keys() | remaining.keys() | assists.keys() | rescued.keys():
                seat = rnd.seat(uid)
                if not seat.left:
                    seat.assist_kills = assists[uid]
                    seat.rescued = rescued[uid]
                    seat.remaining = remaining[uid]
        for rnd in s.rounds.values():
            if rnd.number in BOSS_ROUNDS:
                continue
            for seat in rnd.seats.values():
                if rnd.had_assist or seat.left or seat.hp_cost is None:
                    continue
                if "self" not in rnd.phases and rnd.number not in self._self_finish:
                    continue
                seat.assist_kills = seat.rescued = 0
                if seat.leaked is not None:
                    seat.remaining = seat.leaked
                # Without co-defense every leak costs 1 hp (capped at 10), so a
                # cost below the cap tells us the leak count.
                elif seat.hp_cost < MAX_HP_COST:
                    seat.leaked = seat.remaining = seat.hp_cost
        self._resolve_bounties()
        self._record_events()
        return s

    def _record_events(self):
        """Special-prep choices of the local player, attached to the round they were offered."""
        s = self.summary
        for n, options in self._options.items():
            if n not in s.economy:
                continue
            slot = self._choices.get((n, s.self_uid))
            s.economy[n]["event"] = dict(
                id=self._events.get(n, ""),
                options=[options[k] for k in sorted(options)],
                choice=options.get(slot) if slot is not None else None,
            )

    def _resolve_bounties(self):
        s = self.summary
        if s.self_uid is None or not s.stage_id.startswith("act3autochess_"):
            return
        rewards = Counter()
        for (start, seat), slot in self._choices.items():
            key = self._options.get(start, {}).get(slot)
            duration, price = BOUNTIES.get(key, (0, 0))
            for n in range(start, start + duration):
                targets = self._extras.get(n, {}).get(seat, [])
                if len(targets) != 1:
                    continue
                effect, instance = targets[0]
                if n != start:
                    first = self._extras.get(start, {}).get(seat, [])
                    if len(first) != 1 or first[0][0] != effect:
                        continue
                if seat == s.self_uid:
                    finish = self._self_finish.get(n)
                    if (finish and (n, instance) in self._kills and instance not in finish.escaped
                            and instance not in finish.tokens):
                        rewards[n] += price
                else:
                    assist = self._help_finish.get(n)
                    if assist and any(k.helper == s.self_uid and k.enemy.owner == seat
                                      and k.enemy.instance == instance for k in assist.kills):
                        rewards[n] += price
        for n, amount in rewards.items():
            # Already included in the next opening balance, never add a second transaction.
            if n + 1 in s.economy:
                s.economy[n + 1]["expected_bounty"] = amount

    # -- handlers ---------------------------------------------------------

    def _full_state(self, msg: FullState) -> None:
        s = self.summary
        s.mode_id, s.stage_id, s.boss_id = msg.mode_id, msg.stage_id, msg.boss_id
        s.self_uid = msg.self_uid
        s.nicknames = {uid: p.nickname for uid, p in msg.players.items()}
        if msg.self_uid in msg.players:
            s.squad.update(msg.players[msg.self_uid].squad)
        known = msg.scene.round in self.ledger.rounds
        self._scene(msg.scene)
        # Rejoined after this round's shop opened: its opening balance was never seen.
        row = self.ledger.rounds.get(msg.scene.round)
        if row and not known and msg.scene.round > 1:
            row["partial"] = True

    def _scene(self, scene: Scene) -> None:
        s = self.summary
        if scene.round <= 0:
            return
        self._round, self._phase = scene.round, scene.phase
        if scene.options:
            self._options[scene.round] = scene.options
            self._events[scene.round] = scene.event
        if scene.phase == "self" and scene.extra_spawns:
            self._extras[scene.round] = scene.extra_spawns
        self.ledger.scene(scene, s.self_uid)
        self._track_pieces()
        if scene.phase == "boss" and scene.round in BOSS_ROUNDS:
            self._boss_round = scene.round
        rnd = s.round(scene.round)
        if not rnd.phases or rnd.phases[-1] != scene.phase:
            rnd.phases.append(scene.phase)
        # last_hp_cost belongs to the previous round while preparing, else to this one.
        cost_round = scene.round - 1 if scene.phase in ("prep", "special_prep") else scene.round
        if scene.last_hp_cost and cost_round > 0:
            target = s.round(cost_round)
            for uid, cost in scene.last_hp_cost.items():
                target.seat(uid).hp_cost = cost
                if cost_round < scene.round and uid in scene.players:
                    target.seat(uid).hp_after = scene.players[uid].hp
        if scene.phase == "assist":
            rnd.had_assist = True
        if scene.escaped is not None:  # co-defense scene lists the regular-battle leaks
            rnd.had_assist = True
            leaked = Counter(e.owner for e in scene.escaped)
            for uid in scene.players:
                if uid not in s.left_round:
                    rnd.seat(uid).leaked = leaked.get(uid, 0)
        for uid in scene.spawns:
            rnd.seat(uid)
        if scene.phase == "settle":
            s.settled = True
            for snap in scene.preparations:
                if snap["seat"] == s.self_uid and snap["number"] == scene.round:
                    s.settlement = dict(lineup=lineup(snap), bonds=snap["bonds"])
                    break
        s.defeated_boss_rounds = sorted(set(s.defeated_boss_rounds) | set(scene.defeated_boss_rounds))
        self._runtime(scene.players)

    def _runtime(self, players) -> None:
        s = self.summary
        for uid, p in players.items():
            s.final_hp[uid] = p.hp
            if p.hp > 0:
                self._alive[uid] = True
            if self._round:
                seat = s.round(self._round).seat(uid)
                seat.hp_after = p.hp
                # hp is 0 before the match initialises; only a drop from >0 counts.
                if p.hp <= 0 and self._alive.get(uid):
                    s.eliminated_round.setdefault(uid, self._round)
                elif p.connection == CONNECTION_OUT:
                    seat.left = True
                    s.left_round.setdefault(uid, self._round)


def summarize(frames: Iterable[Frame]) -> MatchSummary:
    builder = MatchBuilder()
    for frame in frames:
        builder.feed(frame)
    return builder.finish()


def match_fingerprint(frames: Iterable[Frame]) -> tuple | None:
    """Identify the match a connection belongs to; a rejoin repeats it on a new connection."""
    for frame in frames:
        if frame.direction == "down" and frame.message_id == FULL_STATE:
            try:
                msg = decode("down", FULL_STATE, frame.body)
            except WireError:
                continue
            if not msg.stage_id or not msg.stage_seed or not msg.players:
                return None
            roster = tuple(sorted((uid, p.account, p.nickname) for uid, p in msg.players.items()))
            return msg.mode_id, msg.stage_id, msg.stage_seed, msg.self_uid, roster
    return None


def summarize_connections(flows: Iterable[list[Frame]]) -> list[MatchSummary]:
    """One summary per match: connections of a match that was rejoined are read as one."""
    matches: dict[object, list[list[Frame]]] = {}
    for flow in sorted((f for f in flows if is_battle_connection(f)), key=lambda f: f[0].time):
        matches.setdefault(match_fingerprint(flow) or object(), []).append(flow)
    result = []
    for parts in matches.values():
        summary = summarize(frame for part in parts for frame in part)
        summary.rejoined_at = [summarize(part).started_at for part in parts[1:]]
        result.append(summary)
    return sorted(result, key=lambda m: m.started_at)


def is_battle_connection(frames: Iterable[Frame]) -> bool:
    """A battle connection starts with (or contains) a decodable 300 full state."""
    for frame in frames:
        if frame.direction == "down" and frame.message_id == FULL_STATE:
            try:
                decode("down", FULL_STATE, frame.body)
                return True
            except WireError:
                continue
    return False


__all__ = [
    "BOSS_ROUNDS",
    "BossDamage",
    "HELP_FINISH",
    "SCENE",
    "SELF_FINISH",
    "MatchBuilder",
    "MatchSummary",
    "RoundStats",
    "SeatRound",
    "is_battle_connection",
    "match_fingerprint",
    "summarize",
    "summarize_connections",
]
