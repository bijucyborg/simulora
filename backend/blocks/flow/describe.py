"""Work in plain words: problems, key figures and assumptions."""
from __future__ import annotations

import math
from collections import Counter

from packs.fields import Entry, Row, Section
from packs.figures import Figure

from .schema import Flow, Work


def validate(problem, me: Flow) -> list[str]:
    out, days = [], problem.frame.days
    for label, items in (("step", me.steps), ("product", me.products), ("demand", me.demand)):
        out += [f"The {label} id '{i}' is used {n} times. Each needs its own id."
                for i, n in Counter(x.id for x in items).items() if n > 1]
    steps, products = {s.id: s for s in me.steps}, {p.id: p for p in me.products}
    people = problem.blocks.get("people")
    for p in me.products:
        for step, n in Counter(x.step_id for x in p.route).items():
            if step not in steps:
                out.append(f"{p.name} needs step '{step}', which does not exist.")
            elif not steps[step].minutes_per_shift and not (people and any(step in x.skills for x in people.people)):
                out.append(f"Nobody is trained for '{step}', which {p.name} needs.")
            if n > 1:
                out.append(f"{p.name} visits step '{step}' more than once, which is not supported.")
        for item, n in Counter(c.product_id for c in p.contains).items():
            if item not in products:
                out.append(f"{p.name} contains '{item}', which is not a known product.")
            if n > 1:
                out.append(f"{p.name} lists '{item}' more than once. Use one line with the total quantity.")
        out += [f"{p.name} lists the part '{i}' more than once. Use one line with the total."
                for i, n in Counter(u.part_id for u in p.uses).items() if n > 1]
        if p.uses and "stock" not in problem.blocks:
            out.append(f"{p.name} uses parts, but nothing says how many there are.")
    for o in me.demand:
        if o.product_id not in products:
            out.append(f"{o.id} asks for '{o.product_id}', which is not a known product.")
        if o.due_day >= days:
            out.append(f"{o.id} is due on day {o.due_day + 1}, after the {days}-day plan ends.")

    done: set[str] = set()  # products must not contain themselves, directly or through others

    def visit(product: str, path: tuple[str, ...]) -> None:
        if product in path:
            names = " contains ".join(products[i].name for i in (*path[path.index(product):], product))
            out.append(f"Products contain each other in a loop: {names}.")
        elif product not in done and product in products:
            for c in products[product].contains:
                visit(c.product_id, (*path, product))
            done.add(product)

    for product in products:
        visit(product, ())
    return out


def figures(problem, me: Flow, mine: Work) -> list[Figure]:
    unit = problem.word("unit").capitalize()
    out = [Figure(label=f"{unit}s asked for", value=sum(o.quantity for o in me.demand)),
           Figure(label=f"{unit}s not finished in time", value=sum(x.asked - x.done for x in mine.demand))]
    return out + [Figure(label=f"{x.demand_id} not finished in time", value=x.asked - x.done) for x in mine.demand if x.done < x.asked]


def assumptions(problem, me: Flow) -> list[Section]:
    names, at = {p.id: p.name for p in me.products}, "blocks.flow"
    return [Section(title="What is asked for", rows=[Row(label=f"{names[o.product_id]} ({o.id})", entries=[
                Entry(label="Quantity", path=f"{at}.demand[{o.id}].quantity", kind="count", value=o.quantity, min=1),
                Entry(label="Finished by the end of", path=f"{at}.demand[{o.id}].due_day", kind="day", value=o.due_day)])
                for o in me.demand]),
            Section(title="Spare time", rows=[Row(label="Spare time for delays", entries=[
                Entry(label="On top of the expected work", path=f"{at}.spare_percent", kind="percent", value=me.spare_percent,
                      min=0, max=100)])])]


def harder(me: Flow) -> Flow:
    return me.model_copy(update={"demand": [o.model_copy(update={"quantity": math.ceil(o.quantity * 1.3)}) for o in me.demand]})
