"""Translate wire identifiers using only the local player's match-specific roster."""
from .catalog_data import BONDS, EQUIPMENT, EVENTS, OPERATORS, OPTIONS, SLOTS


def catalog_for(battle):
    if not battle.stage_id.startswith("act3autochess_"):
        return {}
    products = {}
    codes = {g["code"] for r in battle.economy.values() for s in r["shelves"] for g in s["goods"]}
    codes.update(a["code"] for r in battle.economy.values() for a in r["actions"] if a.get("code") is not None)
    formations = [r.get("lineup") or {} for r in battle.economy.values()]
    if battle.settlement is not None:
        formations.append(battle.settlement["lineup"])
    for formation in formations:
        for unit in formation.get("board", []) + formation.get("bench", []):
            codes.add(unit["code"])
            codes.update(unit["equipment"])
        codes.update(u["code"] for u in formation.get("spare", []))
    events = {}
    for r in battle.economy.values():
        event = r.get("event")
        if event:
            name = EVENTS.get(event["id"]) or EVENTS.get(event["id"] + "_s")
            if name:
                events[event["id"]] = name
            for key in event["options"]:
                if key in OPTIONS:
                    events[key] = OPTIONS[key]
    units = {}
    for code in sorted(codes):
        if code in EQUIPMENT:
            products[code] = EQUIPMENT[code]
        elif code in SLOTS:
            key, elite = SLOTS[code]
            char = battle.squad.get(key)
            name = OPERATORS.get(char)
            if name:
                products[code] = ("精锐" if elite else "") + name
                units[code] = dict(char_id=char, name=name, elite=elite)
    return dict(version="V3_1_1", products=products, bonds=BONDS, events=events, units=units)
