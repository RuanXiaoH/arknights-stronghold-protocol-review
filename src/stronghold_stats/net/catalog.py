"""Translate wire identifiers using only the local player's match-specific roster."""
from .catalog_data import BONDS, EQUIPMENT, OPERATORS, SLOTS


def catalog_for(battle):
    if not battle.stage_id.startswith("act3autochess_"):
        return {}
    products = {}
    codes = {g["code"] for r in battle.economy.values() for s in r["shelves"] for g in s["goods"]}
    codes.update(a["code"] for r in battle.economy.values() for a in r["actions"] if a.get("code") is not None)
    for code in sorted(codes):
        if code in EQUIPMENT:
            products[code] = EQUIPMENT[code]
        elif code in SLOTS:
            key, elite = SLOTS[code]
            name = OPERATORS.get(battle.squad.get(key))
            if name:
                products[code] = ("精锐" if elite else "") + name
    return dict(version="V3_1_1", products=products, bonds=BONDS)
