"""Player-scoped shop ledger and covenant snapshots. Only confirmed operations get a cost."""
from .messages import Reader, read_bonds, read_preparation

SHOP_MESSAGES = {("up", n) for n in (315, 317, 321, 323, 325, 339)} | {
    ("down", n) for n in (306, 328, 354)
}


def lineup(snap):
    """Battle-start formation: board pieces with grid cells, bench, and loose equipment."""
    equipment = snap.get("equipment", {})
    attachments = snap.get("attachments", {})
    positions = snap.get("positions", {})
    attached = {e for items in attachments.values() for e in items}
    board, bench = [], []
    for instance, code in snap.get("pieces", {}).items():
        unit = dict(code=code, equipment=[equipment[e] for e in attachments.get(instance, ())
                                          if e in equipment])
        position = positions.get(instance)
        if position is not None and position > 0:
            board.append(dict(unit, row=position >> 16, col=position & 0xFFFF))
        else:
            bench.append(dict(unit, slot=-position if position is not None else None))
    spare = [dict(code=code, slot=-positions[e] if positions.get(e) is not None else None)
             for e, code in equipment.items() if e not in attached]
    board.sort(key=lambda u: (u["row"], u["col"]))
    bench.sort(key=lambda u: (u["slot"] is None, u["slot"] or 0))
    spare.sort(key=lambda u: (u["slot"] is None, u["slot"] or 0))
    return dict(board=board, bench=bench, spare=spare)


class Ledger:
    def __init__(self):
        self.rounds = {}
        self.pending = []
        self.seen = set()
        self.last = None
        self.current = None

    def scene(self, scene, uid):
        n = scene.round
        if scene.phase == "loading":
            return
        if self.current != n:
            previous = self.rounds.get(n - 1)
            if previous and previous.get("battle_bonds"):
                for s in scene.preparations:
                    if s["seat"] == uid and s["number"] == n and scene.phase in ("prep", "special_prep"):
                        before = previous["battle_bonds"].get("16")
                        after = s["bonds"].get("16")
                        if before and after and before["active"]:
                            start = before["permanent"]
                            end = previous.get("battle_vision_end")
                            if end is not None:
                                # Battle layers pay nothing; only the crossings after the battle count.
                                previous["vision_split"] = dict(battle=end - start,
                                                                rest=after["permanent"] - end)
                                start = max(start, end)
                            gain = after["permanent"] // 10 - start // 10
                            if gain > 0:
                                previous["expected_vision"] = 2 * gain
            self.last = None
            self.pending.clear()
            self.current = n
        for snap in scene.preparations:
            if snap["seat"] == uid and snap["number"] == n:
                self.snapshot(snap, opening=scene.phase in ("prep", "special_prep"))
        row = self.rounds.get(n)
        if row and scene.phase in ("self", "boss") and "lineup" not in row:
            for snap in scene.preparations:
                if snap["seat"] == uid and snap["number"] == n and "positions" in snap:
                    row["lineup"] = lineup(snap)
                    break
        if row and scene.phase in ("self", "boss") and row["closing"] is None:
            if self.last and not self.pending:
                row["closing"] = self.last["gold"]
                row["tier"] = self.last["tier"]
                row["battle_bonds"] = row.pop("latest")
                if row["opening"] is not None and not row["partial"]:
                    row["difference"] = row["opening"] + sum(a["delta"] for a in row["actions"]) - row["closing"]
            else:
                row["partial"] = True

    def feed(self, frame, uid):
        k = frame.message_id
        r = Reader(frame.body)
        row = self.rounds.get(self.current)
        if k == 339:
            source, seq = r.read("iH")
            changes = [r.read("BBhh") for _ in range(r.count())]
            r.finish()
            if row:
                for index, (temp, bond, delta, after) in enumerate(changes):
                    key = (self.current, source, seq, index)
                    if key not in self.seen:
                        self.seen.add(key)
                        row["changes"].append(dict(id=str(bond), temporary=bool(temp), delta=delta, after=after))
            return
        if row and row["closing"] is not None:
            return
        if k == 328:
            if r.u8() == uid and row:
                r.skip_list(10)
                bonds = read_bonds(r)
                r.finish()
                row["latest"] = bonds
            return
        if k in (315, 321, 325, 317, 323):
            fmt = {317: "IBB", 325: "iB", 323: "iiBi"}.get(k)
            args = r.read(fmt) if fmt else ()
            r.finish()
            self.pending.append((k, args))
            return
        request = None
        if k == 354:
            request = r.read("I")[0]
            if r.take(3) != bytes([0, 0, 1]):
                self.pending = [(op, a) for op, a in self.pending if op != 317 or a[0] != request]
                return
            if ("buy", request) in self.seen:
                return
        snap = read_preparation(r)
        r.finish()
        if snap["seat"] == uid and snap["number"] == self.current:
            if request is not None:
                self.seen.add(("buy", request))
            self.snapshot(snap, request=request)

    def snapshot(self, snap, opening=False, request=None):
        n = snap["number"]
        row = self.rounds.setdefault(n, dict(
            opening=snap["gold"] if opening else None, closing=None, tier=None,
            opening_tier=snap["tier"] if opening else None, actions=[], changes=[],
            shelves=[], battle_bonds=None,
            partial=not opening))
        if row["closing"] is not None:
            return
        row["latest"] = snap["bonds"]
        old, self.last = self.last, snap
        pending, self.pending = self.pending, []
        slots = snap.get("slots", {})
        if slots and not row["shelves"] and opening:
            self.shelf(row, snap, "opening")
        if not old:
            return
        delta = snap["gold"] - old["gold"]
        op, args = pending[0] if len(pending) == 1 else (None, ())
        kind = None
        slot = None
        item = None
        cost = 0
        income = 0
        a = old["bonds"].get("16")
        b = snap["bonds"].get("16")
        reward = 0
        if a and b and b["active"]:
            reward = 2 * max(0, b["permanent"] // 10 - a["permanent"] // 10)
        if request is not None:
            if op == 317 and args[0] == request:
                slot = args[1]
                item = old["slots"].get(slot)
                if item and args[2] == old["goods_type"] == 0:
                    kind = "buy"
                    cost = item["price"]
                    income = delta + cost
                elif item and args[2] == 1 and old["goods_type"] in (1, 2):
                    kind = "pick"
                    income = delta
                if kind:
                    self.mark_selected(row, item, kind)
        elif not opening:
            if op == 315 and (snap["seq"] - old["seq"]) % 256 == 1 and delta <= 0:
                kind = "refresh" if delta else "free"
                if slots:
                    self.shelf(row, snap, kind)
            elif op == 321 and snap["tier"] == old["tier"] + 1 and delta <= 0:
                kind = "upgrade"
            elif op == 325 and args[0] in old["pieces"] and args[0] not in snap["pieces"] and delta >= 0:
                kind = "sell"
                item = dict(code=old["pieces"][args[0]])
            elif delta > 0 and (not pending or op == 323):
                if reward == delta:
                    kind = "vision"
                    income = delta
                elif op == 323 and args[1] in old["equipment"] and args[1] not in snap["equipment"]:
                    kind = "consume"
                    item = dict(code=old["equipment"][args[1]])
                    income = delta
        if opening and not pending and delta > 0 and delta == reward:
            kind, income = "vision", delta
        if snap.get("goods_type") in (1, 2) and slots and (
                old["seq"] != snap["seq"] or old["goods_type"] != snap["goods_type"]):
            self.shelf(row, snap, "pick")
        elif slots and not snap["goods_type"] and kind not in ("refresh", "free"):
            # Returning from a choice usually restores the unsold part of the same shelf.
            prior = next((s for s in reversed(row["shelves"]) if s["source"] != "pick"), None)
            if prior and not prior["goods"]:
                prior = None
            if prior and any(not any(g["slot"] == k and g["code"] == v["code"] and not g["selected"]
                                     for g in prior["goods"]) for k,v in slots.items()):
                self.shelf(row, snap, "other")
        if kind in ("buy", "pick") and (income < 0 or income > 0 and income != reward):
            row["partial"] = True
        if not kind:
            if not (any(k != 323 for k, _ in pending) or delta or request is not None or old["tier"] != snap["tier"]):
                return
            row["partial"] = True
        row["actions"].append(dict(kind=kind or "unknown", before=old["gold"], after=snap["gold"],
                                   delta=delta if kind else None, tier=snap["tier"], slot=slot,
                                   code=item["code"] if item else None, cost=cost, income=income,
                                   vision=reward if reward == income else 0))

    @staticmethod
    def shelf(row, snap, source):
        goods = [dict(g, selected=False) for _, g in sorted(snap["slots"].items(), reverse=True)]
        row["shelves"].append(dict(source=source, goods=goods, goods_type=snap["goods_type"]))

    @staticmethod
    def mark_selected(row, item, kind):
        for shelf in reversed(row["shelves"]):
            if (kind == "pick") != (shelf["source"] == "pick"):
                continue
            for g in shelf["goods"]:
                if g["slot"] == item["slot"] and g["code"] == item["code"]:
                    g["selected"] = True
                    return
            break
        row["partial"] = True
