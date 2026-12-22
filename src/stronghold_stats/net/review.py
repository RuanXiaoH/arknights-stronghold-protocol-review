"""Convert recorded battle flows into local, player-only review data."""
from collections import defaultdict
from dataclasses import asdict
from datetime import datetime, timedelta
import json
from pathlib import Path

from ..models import MatchRecord
from .assembler import FrameAssembler
from .catalog import catalog_for
from .damage import damage_report, damage_stats
from .match import BOSS_ROUNDS, BOUNTY_MESSAGES, summarize_connections
from .messages import DECODERS, FULL_STATE, WireError, decode
from .ledger import SHOP_MESSAGES
from .replay import iter_capture, sidecar_path
from .pcapfile import read_capture


# Protocol-drift guard: a game update that changes the wire format shows up as
# decode errors, a battle without our own seat, or battle connections whose
# opening state no longer decodes. Such matches are not written to the db.
MIN_FRAMES_TO_JUDGE = 200
MAX_ERROR_RATE = 0.02
MIN_ERRORS = 5


def battle_problem(battle) -> str:
    """Why this battle's decode looks untrustworthy, or "" when it looks fine."""
    errors = sum(battle.decode_errors.values())
    total = errors + battle.frames_ok
    if total < MIN_FRAMES_TO_JUDGE:
        return ""
    if errors >= MIN_ERRORS and errors / total > MAX_ERROR_RATE:
        return f"解析出错 {errors}/{total} 条消息"
    if battle.self_uid is None:
        return "无法识别自己的座位"
    if not battle.rounds:
        return "没有解析出任何回合"
    return ""


def undecodable_battles(path: Path) -> int:
    """Connections that carry the battle opening message but fail to decode it."""
    assembler = FrameAssembler()
    seen, broken = set(), set()
    for segment, direction in iter_capture(path):
        for item in assembler.feed(segment, direction):
            f = item.frame
            if f.direction == "down" and f.message_id == FULL_STATE:
                client = segment.src if direction == "up" else segment.dst
                key = (client, item.server)
                try:
                    decode("down", FULL_STATE, f.body)
                    seen.add(key)
                except WireError:
                    broken.add(key)
    return len(broken - seen)


def battles(path: Path):
    assembler = FrameAssembler()
    flows = defaultdict(list)
    for segment, direction in iter_capture(path):
        for item in assembler.feed(segment, direction):
            f = item.frame
            key = (f.direction, f.message_id)
            if key in DECODERS or key in SHOP_MESSAGES or key in BOUNTY_MESSAGES:
                client = segment.src if direction == "up" else segment.dst
                flows[client, item.server].append(f)
    return summarize_connections(flows.values())


def recording_offset(path):
    # Older databases use the wall clock of the machine that made the recording.
    try:
        stamp = json.loads(sidecar_path(path).read_text(encoding="utf8"))["started_at"]
        first = datetime.fromtimestamp(next(read_capture(path))[1])
        delta = (datetime.fromisoformat(stamp) - first).total_seconds()
        hours = round(delta / 3600)
        if abs(hours) <= 26 and -120 <= delta - hours * 3600 <= 5:
            return timedelta(hours=hours)
    except (OSError, KeyError, TypeError, ValueError, StopIteration):
        pass
    return timedelta()


def import_capture(db, path: Path, problems: list[str] | None = None):
    """Save the recorded battles; untrustworthy ones go to `problems` instead."""
    ids = []
    offset = recording_offset(path)
    found = battles(path)
    if problems is not None and not found:
        broken = undecodable_battles(path)
        if broken:
            problems.append(f"{broken} 场对局的开局数据无法解析")
    for battle in found:
        problem = battle_problem(battle)
        if problem:
            if problems is not None:
                problems.append(problem)
            continue
        uid = battle.self_uid
        if uid is None or not battle.rounds:
            continue
        start = datetime.fromtimestamp(battle.started_at)
        end = datetime.fromtimestamp(battle.ended_at)
        mode = "solo" if battle.mode_id.startswith("mode_single_") else "coop"
        key = f"net_{round(battle.started_at * 1000000)}"
        candidates = []
        for item in db.list_matches(include_demo=False):
            if item["match_id"] == key:
                candidates = [key]
                break
            if item["match_id"].startswith("net_"):
                continue
            if item["mode"] != mode or not item["ended_at"]:
                continue
            if any(abs((datetime.fromisoformat(item["started_at"]) - start - shift).total_seconds()) <= 120
                   and abs((datetime.fromisoformat(item["ended_at"]) - end - shift).total_seconds()) <= 120
                   for shift in {timedelta(), offset}):
                candidates.append(item["match_id"])
        match_id = candidates[0] if len(candidates) == 1 else key
        rows = []
        for n, rnd in sorted(battle.rounds.items()):
            row = asdict(rnd.seat(uid))
            if n in BOSS_ROUNDS:
                for field in ("leaked", "assist_kills", "rescued", "remaining", "hp_cost"):
                    row[field] = None
            rows.append(dict(row, number=n, boss=n in BOSS_ROUNDS, shop=battle.economy.get(n)))
        report = dict(rows=rows, settled=battle.settled, errors=sum(battle.decode_errors.values()),
                      boss_wins=battle.defeated_boss_rounds, catalog=catalog_for(battle),
                      damage=damage_report(battle))
        match = MatchRecord(
            match_id=match_id, started_at=start.isoformat(" ", "seconds"),
            ended_at=end.isoformat(" ", "seconds"), mode=mode, difficulty="",
            duration_sec=int(battle.ended_at - battle.started_at),
            final_round=battle.last_round,
            result={"cleared": "win", "eliminated": "loss"}.get(battle.result, "unknown"),
            damage_stats=damage_stats(battle),
        )
        report["match"] = dict(
            mode=match.mode, started_at=match.started_at, ended_at=match.ended_at,
            duration_sec=match.duration_sec, final_round=match.final_round,
            result=match.result, player_ended_round=battle.eliminated_round.get(uid),
        )
        if battle.settlement is not None and uid not in battle.left_round:
            report["settlement"] = battle.settlement
        db.save_network_report(match, report)
        # Earlier versions saved each connection of a rejoined match as its own match.
        for started_at in battle.rejoined_at:
            stale = db.get_match(f"net_{round(started_at * 1000000)}")
            if stale and stale.match_id != match_id and not stale.skland_synced:
                db.delete_match(stale.match_id)
        ids.append(match_id)
    return ids
