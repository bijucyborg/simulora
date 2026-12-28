"""Purchased parts: small enough for one file, except for the check, which must not share code with the solver part."""
from __future__ import annotations

from collections import Counter
from datetime import timedelta

from engine.base import Block, Build, Scene
from packs.fields import Entry, Row, Section

from .schema import Nothing, Stock
from .verify import checked, verify


def contribute(b: Build, me: Stock):
    if b.relax == "stock.parts":
        b.unlimited.add("part")
    for part in me.parts:
        for d in range(b.frame.days):  # all that has arrived up to and including this day
            b.offer(("part", part.id, d), 1, part.on_hand + sum(x.quantity for x in part.deliveries if x.day <= d))
    return lambda value: Nothing()


def simulate(problem, me: Stock, mine: Nothing, scene: Scene) -> None:
    for part in me.parts:
        scene.stock["part:" + part.id] = part.on_hand
        scene.deliveries += [(x.day * 1440, "part:" + part.id, x.quantity) for x in part.deliveries]


def validate(problem, me: Stock) -> list[str]:
    out = [f"The part id '{i}' is used {n} times. Each needs its own id."
           for i, n in Counter(x.id for x in me.parts).items() if n > 1]
    known = {x.id for x in me.parts}
    out += [f"A delivery of {x.name} is on day {d.day + 1}, after the {problem.frame.days}-day plan ends."
            for x in me.parts for d in x.deliveries if d.day >= problem.frame.days]
    if flow := problem.blocks.get("flow"):
        out += [f"{p.name} needs the part '{u.part_id}', which is not in the stock list."
                for p in flow.products for u in p.uses if u.part_id not in known]
    return out


def assumptions(problem, me: Stock) -> list[Section]:
    first = problem.frame.start_date
    return [Section(title="Parts in stock", rows=[Row(label=x.name, entries=[
        Entry(label="In stock", path=f"blocks.stock.parts[{x.id}].on_hand", kind="count", value=x.on_hand, min=0),
        Entry(label="Deliveries expected", kind="text", value=", ".join(
            f"{d.quantity:,} on {first + timedelta(d.day):%A}" for d in x.deliveries) or "None")]) for x in me.parts])] if me.parts else []


STOCK = Block("Stock", "Are the purchased parts there in time?", "stock", Stock, Nothing, validate, contribute, verify, checked,
              simulate, lambda problem, me, mine: [], assumptions,
              relaxations=lambda me: {"stock.parts": "Having all parts in stock from the start"} if me.parts else {})
