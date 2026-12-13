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
from .match import BOSS_ROUNDS, BOUNTY_MESSAGES, is_battle_connection, summarize
from .messages import DECODERS
from .ledger import SHOP_MESSAGES
from .replay import iter_capture, sidecar_path
from .pcapfile import read_capture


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
    return sorted((summarize(flow) for flow in flows.values() if is_battle_connection(flow)),
                  key=lambda m: m.started_at)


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


def import_capture(db, path: Path):
    ids = []
    offset = recording_offset(path)
    for battle in battles(path):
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
        db.save_network_report(match, report)
        ids.append(match_id)
    return ids
