"""Plain-language problems in a scenario, found before any solving."""
from __future__ import annotations

from collections import Counter

from .schema import Scenario


def validate(s: Scenario) -> list[str]:
    problems: list[str] = []
    for label, items in (("carton", s.cartons), ("order", s.orders), ("container type", s.containers),
                         ("departure", s.services)):
        for item_id, n in Counter(i.id for i in items).items():
            if n > 1:
                problems.append(f"The {label} id '{item_id}' is used {n} times. Each needs its own id.")
    p = s.pallet
    usable = p.max_height_mm - p.deck_height_mm
    if usable <= 0:
        problems.append("The pallet height limit is no taller than the pallet deck.")
    for c in s.cartons:
        flat = c.length_mm <= p.length_mm and c.width_mm <= p.width_mm
        turned = c.can_rotate and c.width_mm <= p.length_mm and c.length_mm <= p.width_mm
        if not (flat or turned):
            problems.append(f"{c.name} is larger than the pallet.")
        if c.height_mm > usable:
            problems.append(f"{c.name} is taller than a pallet may be loaded.")
        if c.weight_g > p.max_load_g:
            problems.append(f"{c.name} is heavier than a pallet may carry.")
    cartons = {c.id for c in s.cartons}
    destinations = {x.destination_id for x in s.services}
    for o in s.orders:
        if o.carton_id not in cartons:
            problems.append(f"Order {o.id} asks for '{o.carton_id}', which is not a known carton.")
        if o.destination_id not in destinations:
            problems.append(f"Order {o.id} goes to '{o.destination_id}', where no departure goes.")
    types = {c.id for c in s.containers}
    for x in s.services:
        for t in set(x.cost_cents) - types:
            problems.append(f"{x.name} prices '{t}', which is not a known container type.")
        if x.arrives_minute < x.departs_minute:
            problems.append(f"{x.name} arrives before it departs.")
    if s.docks.close_minute <= s.docks.open_minute:
        problems.append("The loading docks close before they open.")
    return problems
