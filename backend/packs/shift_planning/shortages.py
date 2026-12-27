"""Which purchased parts are missing if every order is to be finished in time."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass

from .schema import Scenario


@dataclass(frozen=True)
class Shortage:
    name: str
    missing: int
    day: int  # when the most are missing


def shortages(s: Scenario) -> list[Shortage]:
    kits = {k.id: k for k in s.kits}
    stock = Counter({k.id: k.initial_stock for k in s.kits})
    wanted: dict[str, Counter[int]] = defaultdict(Counter)  # part: day it is needed: quantity

    def need(kit_id: str, quantity: int, day: int) -> None:
        ready = min(stock[kit_id], quantity)
        stock[kit_id] -= ready
        for n in kits[kit_id].materials:
            wanted[n.material_id][day] += n.quantity * (quantity - ready)
        for c in kits[kit_id].components:
            need(c.kit_id, c.quantity * (quantity - ready), day - 1)

    for o in sorted(s.orders, key=lambda o: o.due_day):
        need(o.kit_id, o.quantity, o.due_day)
    found = []
    for part in s.materials:
        gaps = [(sum(q for d, q in wanted[part.id].items() if d <= day) - part.on_hand
                 - sum(r.quantity for r in part.receipts if r.day <= day), -day) for day in range(s.days)]
        missing, day = max(gaps)
        if missing > 0:
            found.append(Shortage(part.name, missing, -day))
    return sorted(found, key=lambda x: -x.missing)
