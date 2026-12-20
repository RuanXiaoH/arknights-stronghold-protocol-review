"""Use complete capture measurements when reading a merged match."""

from stronghold_stats.models import MatchRecord, NON_STACKING_COVENANTS


def _total_spent(rows: list[dict], final_round: int) -> int | None:
    shops = {r["number"]: r.get("shop") for r in rows if r["number"] <= final_round}
    if not final_round or shops.keys() != set(range(1, final_round + 1)):
        return None
    total = 0
    for shop in shops.values():
        if (not shop or shop.get("partial") or shop.get("difference") != 0
                or not isinstance(shop.get("actions"), list)):
            return None
        for action in shop["actions"]:
            kind = action.get("kind")
            if kind == "buy":
                amount = action.get("cost")
            elif kind in ("upgrade", "refresh"):
                delta = action.get("delta")
                amount = -delta if isinstance(delta, int) else None
            elif kind == "unknown":
                return None
            else:
                continue
            if not isinstance(amount, int) or amount < 0:
                return None
            total += amount
    return total


def _settlement_squad(settlement: dict, catalog: dict, fallback: list[dict]) -> list[dict] | None:
    units = catalog.get("units") or {}
    products = catalog.get("products") or {}
    squad = []
    for unit in settlement["lineup"]["board"]:
        info = units.get(str(unit["code"]))
        if not info or any(str(code) not in products for code in unit["equipment"]):
            return None
        elite = bool(info.get("elite"))
        candidates = [
            u for u in fallback
            if u.get("char_id") == info["char_id"] and bool(u.get("is_upgraded")) == elite
        ]
        extra = candidates[0] if len(candidates) == 1 else {}
        equips = []
        for code in unit["equipment"]:
            name = products[str(code)]
            detail = next((e for e in extra.get("equips", []) if e.get("name") == name), {})
            equips.append({**detail, "name": name})
        squad.append({**extra, "char_id": info["char_id"], "name": info["name"],
                      "is_upgraded": elite, "equips": equips})
    return squad


def apply_capture_fields(match: MatchRecord, report: dict) -> None:
    rows = sorted(report.get("rows") or [], key=lambda row: row["number"])
    if not rows:
        return
    captured = report.get("match") or {}
    match.mode = captured.get("mode") or match.mode
    end = rows[-1]
    result = captured.get("result")
    eliminated = captured.get("player_ended_round")
    settled = bool(report.get("settled")) and not any(r.get("left") for r in rows)
    # Legacy reports still carry the last round, HP and boss outcome.
    if not captured and report.get("settled"):
        hp = end.get("hp_after")
        if hp is not None and hp <= 0:
            result = "loss"
        elif end["number"] >= 15 or (match.mode == "solo" and 14 in (report.get("boss_wins") or [])):
            result = "win"
    if result in ("win", "loss"):
        match.result = result
    if settled or eliminated:
        match.final_round = eliminated or captured.get("final_round") or end["number"]
        match.capture_gold_spent = _total_spent(rows, match.final_round)
    if settled and not eliminated:
        match.ended_at = captured.get("ended_at") or match.ended_at
        if rows[0]["number"] == 1 and captured.get("duration_sec", 0) > 0:
            match.started_at = captured.get("started_at") or match.started_at
            match.duration_sec = captured["duration_sec"]

    settlement = report.get("settlement")
    if not settlement or not settled or (eliminated and eliminated != end["number"]):
        return
    catalog = report.get("catalog") or {}
    squad = _settlement_squad(settlement, catalog, match.final_squad)
    if squad is not None:
        match.final_squad = squad
        match.capture_final_squad = True

    names = catalog.get("bonds") or {}
    active = {key: bond for key, bond in settlement["bonds"].items() if bond["active"]}
    if all(key in names for key in active):
        match.final_covenants = {
            names[key]: bond["permanent"] for key, bond in active.items()
            if names[key] not in NON_STACKING_COVENANTS and bond["permanent"] > 0
        }
        match.primary_covenant = max(match.final_covenants, key=match.final_covenants.get, default="")
        match.active_non_stack_covenants = [
            names[key] for key in active if names[key] in NON_STACKING_COVENANTS
        ]
        match.capture_final_covenants = True
