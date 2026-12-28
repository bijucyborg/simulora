"""Plain-language problems in a scenario, found before any solving."""
from __future__ import annotations

from collections import Counter

from blocks.rules.schema import Rules
from blocks.rules.verify import validate as rule_problems

from .convert import to_problem
from .schema import Scenario


def validate(s: Scenario) -> list[str]:
    problems: list[str] = []
    for label, items in (("shift", s.shifts), ("station", s.stations), ("worker", s.workers),
                         ("kit", s.kits), ("part", s.materials), ("order", s.orders)):
        for item_id, n in Counter(i.id for i in items).items():
            if n > 1:
                problems.append(f"The {label} id '{item_id}' is used {n} times. Each needs its own id.")

    stations = {x.id for x in s.stations}
    kits = {k.id: k for k in s.kits}
    for shift in s.shifts:
        if shift.work_minutes <= 0:
            problems.append(f"Shift '{shift.name}' is all break and leaves no working time.")
    for w in s.workers:
        for skill in set(w.skills) - stations:
            problems.append(f"{w.name} is trained for '{skill}', which is not a station in this plan.")
        for day in w.unavailable_days:
            if not 0 <= day < s.days:
                problems.append(f"{w.name} is marked away on day {day + 1}, outside the {s.days}-day plan.")
    for k in s.kits:
        visited = [x.station_id for x in k.steps]
        for station in dict.fromkeys(visited):
            if station not in stations:
                problems.append(f"{k.name} needs station '{station}', which does not exist.")
            elif not any(station in w.skills for w in s.workers):
                problems.append(f"Nobody is trained for '{station}', which {k.name} needs.")
            if visited.count(station) > 1:
                problems.append(f"{k.name} visits station '{station}' more than once, which is not supported.")
        listed = [c.kit_id for c in k.components]
        for part in dict.fromkeys(listed):
            if part not in kits:
                problems.append(f"{k.name} contains '{part}', which is not a known kit.")
            if listed.count(part) > 1:
                problems.append(f"{k.name} lists '{part}' more than once. Use one line with the total quantity.")
    parts = {m.id for m in s.materials}
    for k in s.kits:
        needed = [n.material_id for n in k.materials]
        for part in dict.fromkeys(needed):
            if part not in parts:
                problems.append(f"{k.name} needs the part '{part}', which is not in the stock list.")
            if needed.count(part) > 1:
                problems.append(f"{k.name} lists the part '{part}' more than once. Use one line with the total.")
    for part in s.materials:
        for r in part.receipts:
            if r.day >= s.days:
                problems.append(f"A delivery of {part.name} is on day {r.day + 1}, after the {s.days}-day plan ends.")
    for o in s.orders:
        if o.kit_id not in kits:
            problems.append(f"Order {o.id} asks for '{o.kit_id}', which is not a known kit.")
        if o.due_day >= s.days:
            problems.append(f"Order {o.id} is due on day {o.due_day + 1}, after the {s.days}-day plan ends.")

    if s.extra_rules and not problems:
        problems += rule_problems(to_problem(s), Rules(rules=s.extra_rules))

    # Kits must not contain themselves, directly or through other kits.
    done: set[str] = set()

    def visit(kit_id: str, path: tuple[str, ...]) -> None:
        if kit_id in path:
            names = " contains ".join(kits[i].name for i in (*path[path.index(kit_id):], kit_id))
            problems.append(f"Kits contain each other in a loop: {names}.")
            return
        if kit_id in done or kit_id not in kits:
            return
        for c in kits[kit_id].components:
            visit(c.kit_id, (*path, kit_id))
        done.add(kit_id)

    for kit_id in kits:
        visit(kit_id, ())
    return problems
