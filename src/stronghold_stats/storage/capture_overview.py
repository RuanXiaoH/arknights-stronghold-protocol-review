"""Cross-match averages from captured (network) reports, for the Overview KPI row."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any


REFRESH_KINDS = ("refresh", "free")
MIN_SEEN = 3
# Shop shelves that are a fresh offer; "other" restores a shelf after a choice and "pick" is a 3-choose-1.
OFFER_SOURCES = ("opening", "refresh", "free")


def _avg(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 2) if values else None


def _regular_total(rows: list[dict], key: str) -> int | None:
    """Sum of a defense field over non-boss rounds; None when any round is missing it."""
    regular = [r for r in rows if not r.get("boss")]
    if not regular or any(r.get(key) is None for r in regular):
        return None
    return sum(int(r[key]) for r in regular)


def capture_overview(items: Iterable[tuple[str, dict]]) -> dict[str, Any]:
    """Average leaks, covers, paid refreshes and boss damage per captured match.

    `items` are (mode, network_report) pairs. Each figure is averaged only over the
    matches that recorded it, and the sample size is returned next to it.
    Refreshes count both paid and free ones.
    """
    leaked: list[float] = []
    covered: list[float] = []
    refresh: list[float] = []
    boss: dict[str, list[float]] = {}
    matches = 0
    for mode, report in items:
        rows = (report or {}).get("rows") or []
        if not rows:
            continue
        matches += 1
        total = _regular_total(rows, "leaked")
        if total is not None:
            leaked.append(total)
        if mode == "coop":
            total = _regular_total(rows, "assist_kills")
            if total is not None:
                covered.append(total)
        shops = [r.get("shop") for r in rows if isinstance(r.get("shop"), dict)]
        if shops:
            refresh.append(sum(
                1 for shop in shops for a in shop.get("actions") or [] if a.get("kind") in REFRESH_KINDS
            ))
        for number, fight in ((report or {}).get("damage") or {}).items():
            if fight and fight.get("total"):
                boss.setdefault(str(number), []).append(fight["total"])
    return {
        "matches": matches,
        "avg_leaked": _avg(leaked),
        "leaked_samples": len(leaked),
        "avg_covered": _avg(covered),
        "covered_samples": len(covered),
        "avg_refresh": _avg(refresh),
        "refresh_samples": len(refresh),
        "avg_boss_damage": {k: _avg(v) for k, v in sorted(boss.items(), key=lambda kv: int(kv[0]))},
        "boss_samples": {k: len(v) for k, v in boss.items()},
    }


def operator_grab_rates(reports: Iterable[dict]) -> list[dict[str, Any]]:
    """Per operator: how often it was bought when the shop offered it (buys / shop appearances)."""
    stats: dict[str, dict[str, Any]] = {}
    for report in reports:
        units = ((report or {}).get("catalog") or {}).get("units") or {}

        def entry(code):
            info = units.get(str(code))
            if not info or not info.get("char_id"):
                return None
            name = str(info.get("name") or "").removeprefix("精锐")
            return stats.setdefault(info["char_id"], dict(char_id=info["char_id"], name=name, seen=0, grabbed=0))

        for row in (report or {}).get("rows") or []:
            shop = row.get("shop") or {}
            for shelf in shop.get("shelves") or []:
                if shelf.get("source") not in OFFER_SOURCES:
                    continue
                for good in shelf.get("goods") or []:
                    e = entry(good.get("code"))
                    if e:
                        e["seen"] += 1
            for action in shop.get("actions") or []:
                if action.get("kind") == "buy":
                    e = entry(action.get("code"))
                    if e:
                        e["grabbed"] += 1
    out = [dict(e, grab_rate=round(min(e["grabbed"], e["seen"]) / e["seen"], 4)) for e in stats.values() if e["seen"]]
    # Operators seen fewer than MIN_SEEN times go last so one-off offers do not top the list.
    return sorted(out, key=lambda e: (e["seen"] < MIN_SEEN, -e["grab_rate"], -e["seen"], e["name"]))
