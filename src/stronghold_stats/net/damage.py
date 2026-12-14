"""Boss-round damage of the local player's operators, for the match page and the review report.

DPS uses the team's boss-fight time (first to last damage event of the round),
not each operator's own time on the field.
"""
from __future__ import annotations

from .catalog_data import OPERATORS, SLOTS

OTHER = "其他"  # damage not tied to an operator (attacker -1 or an unknown instance)


def unit_info(battle, code: int) -> dict:
    """Chess code -> char_id / name / elite, using this match's roster."""
    if battle.stage_id.startswith("act3autochess_") and code in SLOTS:
        key, elite = SLOTS[code]
        char = battle.squad.get(key)
        name = OPERATORS.get(char)
        if name:
            return dict(char_id=char, name=("精锐" if elite else "") + name, elite=elite)
    return dict(char_id="", name=f"棋子 #{code}", elite=False)


def _per_unit(battle, boss) -> dict[int, dict]:
    """One row per piece on the board: two copies of an operator stay apart, as on
    the in-game damage board (the piece instance id is what tells them apart)."""
    rows: dict[int, dict] = {}
    for instance, damage in boss.units.items():
        code = boss.pieces[instance]
        rows[instance] = dict(code=code, **unit_info(battle, code), damage=damage,
                              hits=boss.hits.get(instance, 0), instances=[instance])
    return rows


def _dps(damage: int, seconds: float) -> float | None:
    return round(damage / seconds, 1) if seconds > 0 else None


def damage_stats(battle) -> list[dict]:
    """`MatchRecord.damage_stats` rows: own operators over all boss rounds, plus an「其他」row."""
    totals: dict[int, dict] = {}
    other = 0
    seconds = 0.0
    for boss in battle.boss_damage.values():
        if not boss.total:
            continue
        seconds += boss.duration
        other += boss.other
        for instance, row in _per_unit(battle, boss).items():
            acc = totals.setdefault(instance, dict(char_id=row["char_id"], name=row["name"], damage=0, hits=0))
            acc["damage"] += row["damage"]
            acc["hits"] += row["hits"]
    rows = [dict(r, dps=_dps(r["damage"], seconds)) for r in totals.values()]
    if other:
        rows.append(dict(char_id="", name=OTHER, damage=other, hits=None, dps=_dps(other, seconds)))
    rows.sort(key=lambda r: -r["damage"])
    return rows


def damage_report(battle) -> dict:
    """Per boss round detail kept in the network report (teammates are stored, not shown)."""
    out = {}
    for n, boss in sorted(battle.boss_damage.items()):
        if not (boss.total or boss.teammates or boss.board):
            continue
        units = sorted(_per_unit(battle, boss).values(), key=lambda r: -r["damage"])
        for row in units:
            row["dps"] = _dps(row["damage"], boss.duration)
            row["timeline"] = _sum_lines([boss.timeline.get(i, []) for i in row["instances"]])
        out[str(n)] = dict(
            seconds=round(boss.duration, 1),
            total=boss.total,
            units=units,
            other=boss.other,
            teammates={str(k): v for k, v in sorted(boss.teammates.items())},
            board=[dict(code=c, name=unit_info(battle, c)["name"], damage=d)
                   for c, d in sorted(boss.board.items(), key=lambda x: -x[1])],
        )
    return out


def _sum_lines(lines: list[list[int]]) -> list[int]:
    out = [0] * max((len(x) for x in lines), default=0)
    for line in lines:
        for i, v in enumerate(line):
            out[i] += v
    return out
