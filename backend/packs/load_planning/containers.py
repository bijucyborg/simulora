"""Stages 2 and 3: pallets into containers, and containers onto departures.

For each destination CP-SAT chooses containers, departures and which pallet stands on the
floor or on another (two high at most). A second CP-SAT model then places the stacks on the
floor so that the weight is balanced.
"""
from __future__ import annotations

import math
from collections import defaultdict

from ortools.sat.python import cp_model

from ..method import run_solver
from .patterns import Rect, layer
from .schema import Container, ContainerType, Pallet, Placement, Scenario, Service, Unshipped

UNSHIPPED_COST = 10**9


def dock_minutes(s: Scenario, start: int, end: int) -> int:
    """Total dock time available between two moments."""
    d = s.docks
    days = range(start // 1440, end // 1440 + 1)
    return d.count * sum(max(0, min(end, day * 1440 + d.close_minute) - max(start, day * 1440 + d.open_minute))
                         for day in days)


def _floor(s: Scenario, t: ContainerType) -> list[Rect]:
    return layer(t.length_mm, t.width_mm, s.pallet.length_mm, s.pallet.width_mm, True)


def _slots(s: Scenario, t: ContainerType) -> list[Rect]:
    """Floor positions: the dense layout, plus centred ones for part-filled containers."""
    slots = _floor(s, t)
    for length, width in ((s.pallet.length_mm, s.pallet.width_mm), (s.pallet.width_mm, s.pallet.length_mm)):
        if length <= t.length_mm and width <= t.width_mm:
            spare = t.length_mm - (t.length_mm // length) * length
            slots += [Rect(spare // 2 + i * length, (t.width_mm - width) // 2, length, width)
                      for i in range(t.length_mm // length)]
    return list(dict.fromkeys(slots))


def _clash(a: Rect, b: Rect) -> bool:
    return (a.x < b.x + b.length and b.x < a.x + a.length
            and a.y < b.y + b.width and b.y < a.y + a.width)


def _solver(seconds: float) -> cp_model.CpSolver:
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = seconds
    solver.parameters.num_workers = 4
    solver.parameters.random_seed = 1
    return solver


def _place(s: Scenario, t: ContainerType, stacks: list[list[Pallet]], seconds: float) -> list[Placement] | None:
    slots = _slots(s, t)
    m = cp_model.CpModel()
    alike: dict[int, list[list[Pallet]]] = defaultdict(list)  # weight in units of 100 g -> stacks
    for stack in stacks:
        alike[sum(p.weight_g for p in stack) // 100].append(stack)
    x = {(w, k): m.new_bool_var(f"x{w}_{k}") for w in alike for k in range(len(slots))}
    for w, group in alike.items():
        m.add(sum(x[w, k] for k in range(len(slots))) == len(group))
    used = [sum(x[w, k] for w in alike) for k in range(len(slots))]
    for k in range(len(slots)):
        m.add(used[k] <= 1)
        for j in range(k + 1, len(slots)):
            if _clash(slots[k], slots[j]):
                m.add(used[k] + used[j] <= 1)
    total = sum(w * len(group) for w, group in alike.items())
    off = []
    for axis, size, percent in (("length", t.length_mm, s.rules.balance_length_percent),
                                ("width", t.width_mm, s.rules.balance_width_percent)):
        # Twice the moment about the centre line, so that everything stays whole.
        arm = [2 * r.x + r.length - size if axis == "length" else 2 * r.y + r.width - size for r in slots]
        moment = sum(w * arm[k] * v for (w, k), v in x.items())
        limit = int(2 * size * total * percent / 100 * 0.99)  # margin for the rounded weights
        bound = total * size
        dev = m.new_int_var(0, bound, f"dev_{axis}")
        m.add(dev >= moment)
        m.add(dev >= -moment)
        m.add(dev <= limit)
        off.append(dev)
    m.minimize(sum(off))
    solver = _solver(seconds)
    solver.parameters.relative_gap_limit = 0.5  # any well-balanced layout will do
    if run_solver(solver, m, "Pallets evenly balanced on the floor of each container") not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return None
    queue = {w: list(group) for w, group in alike.items()}
    chosen = sorted(((slots[k], queue[w].pop()) for (w, k), v in x.items() if solver.value(v)),
                    key=lambda c: (c[0].x, c[0].y))  # load from the far end towards the doors
    placements = []
    for r, stack in chosen:
        z = 0
        for p in stack:
            placements.append(Placement(pallet_id=p.id, x=r.x, y=r.y, z=z, length_mm=r.length, width_mm=r.width))
            z += p.height_mm
    return placements


def _why(s: Scenario, p: Pallet, services: list[Service]) -> str:
    in_time = [x for x in services if x.arrives_minute <= p.due_minute - s.rules.arrival_buffer_minutes]
    if not in_time:
        return "No departure arrives by the due time."
    loadable = [x for x in in_time if dock_minutes(s, p.ready_minute, x.departs_minute - s.docks.cutoff_minutes)
                >= s.docks.minutes_per_pallet + s.docks.minutes_per_container]
    if not loadable:
        return "The cartons are not ready early enough to be loaded before any suitable departure."
    accepted = {t for x in loadable for t in x.cost_cents}
    fits = [t for t in s.containers if t.id in accepted and _floor(s, t)
            and p.height_mm <= t.height_mm and p.weight_g <= t.max_payload_g]
    if not fits:
        return "The pallet does not fit any container these departures accept."
    return "The suitable departures or loading docks are full."


def build_containers(s: Scenario, pallets: list[Pallet], seconds: float = 10
                     ) -> tuple[list[Container], list[Unshipped], int]:
    types = {t.id: t for t in s.containers}
    by_destination: dict[str, list[Pallet]] = defaultdict(list)
    for p in pallets:
        by_destination[p.destination_id].append(p)
    docks = s.docks
    taken: list[tuple[int, int, int]] = []  # (ready, dock cut-off, minutes) of containers already planned
    load: dict[str, int] = defaultdict(int)  # containers per departure
    containers: list[Container] = []
    unshipped: list[Unshipped] = []
    cost = 0

    for destination, items in sorted(by_destination.items(), key=lambda kv: min(p.due_minute for p in kv[1])):
        services = [x for x in s.services if x.destination_id == destination]
        m = cp_model.CpModel()
        boxes: list[tuple[ContainerType, cp_model.IntVar]] = []
        for t in s.containers:
            floor = len(_floor(s, t))
            if floor and any(t.id in x.cost_cents for x in services):
                per = min(floor, max(1, t.max_payload_g // max(p.weight_g for p in items)))
                for n in range(min(len(items), math.ceil(len(items) / per) + 1)):
                    boxes.append((t, m.new_bool_var(f"used_{t.id}_{n}")))
                    if n:
                        m.add(boxes[-1][1] <= boxes[-2][1])
        serve = {(c, x.id): m.new_bool_var(f"serve_{c}_{x.id}")
                 for c, (t, _) in enumerate(boxes) for x in services if t.id in x.cost_cents}
        for c, (_, used) in enumerate(boxes):
            m.add(sum(v for (cc, _), v in serve.items() if cc == c) == used)

        kinds: dict[tuple[int, int, int, int], list[Pallet]] = defaultdict(list)
        for p in items:
            kinds[p.height_mm, p.weight_g, p.ready_minute, p.due_minute].append(p)
        groups = list(kinds.values())
        first, count = [g[0] for g in groups], [len(g) for g in groups]

        inside, top = {}, {}  # pallets of kind i in container c, and how many of those stand on another
        for c, (t, used) in enumerate(boxes):
            fit = [i for i, p in enumerate(first) if p.height_mm <= t.height_mm and p.weight_g <= t.max_payload_g]
            for i in fit:
                inside[i, c] = m.new_int_var(0, count[i], f"in{i}_{c}")
                stackable = s.rules.stack_pallets and first[i].weight_g <= s.pallet.max_stack_load_g
                top[i, c] = m.new_int_var(0, count[i] if stackable else 0, f"top{i}_{c}")
                m.add(top[i, c] <= inside[i, c])
                m.add(inside[i, c] == 0).only_enforce_if(used.negated())
                for x in services:
                    if (c, x.id) in serve:
                        deadline = x.departs_minute - docks.cutoff_minutes
                        if (x.arrives_minute > first[i].due_minute - s.rules.arrival_buffer_minutes
                                or first[i].ready_minute >= deadline):
                            m.add(inside[i, c] == 0).only_enforce_if(serve[c, x.id])
            # Two pallets fit one above the other if their heights add up. Every upper pallet can be
            # given its own lower one exactly when, for each height h, there are no more upper
            # pallets of at least h than lower pallets short enough to carry one of height h.
            for h in sorted({first[i].height_mm for i in fit}):
                m.add(sum(top[i, c] for i in fit if first[i].height_mm >= h)
                      <= sum(inside[i, c] - top[i, c] for i in fit if first[i].height_mm <= t.height_mm - h))
            m.add(sum(inside[i, c] - top[i, c] for i in fit) <= len(_floor(s, t)))
            m.add(sum(first[i].weight_g * inside[i, c] for i in fit) <= t.max_payload_g)

        shipped = []
        for i in range(len(groups)):
            here = sum(v for (a, _), v in inside.items() if a == i)
            m.add(here <= count[i])
            shipped.append(here)
        for x in services:
            m.add(sum(v for (_, xid), v in serve.items() if xid == x.id) <= x.capacity_containers - load[x.id])

        # Dock time: whatever must leave by a cut-off has to be loadable before it.
        ready = min(p.ready_minute for p in items)
        minutes = {}
        for (c, x_id), serves in serve.items():
            minutes[c, x_id] = m.new_int_var(0, 100_000, f"min{c}_{x_id}")
            here = sum(v for (i, cc), v in inside.items() if cc == c)
            m.add(minutes[c, x_id] == docks.minutes_per_container + docks.minutes_per_pallet * here
                  ).only_enforce_if(serves)
            m.add(minutes[c, x_id] == 0).only_enforce_if(serves.negated())
        for cutoff in sorted({x.departs_minute - docks.cutoff_minutes for x in s.services}):
            early = [x.id for x in services if x.departs_minute - docks.cutoff_minutes <= cutoff]
            new = [v for (_, x_id), v in minutes.items() if x_id in early]
            if not new:
                continue
            earlier = [(r, mins) for r, d, mins in taken if d <= cutoff]
            start = min([ready, *(r for r, _ in earlier)])
            m.add(sum(new) <= max(0, dock_minutes(s, start, cutoff) - sum(mins for _, mins in earlier)))

        price = {x.id: x.cost_cents for x in services}
        m.minimize(sum(UNSHIPPED_COST * (count[i] - v) for i, v in enumerate(shipped))
                   + sum(price[x_id][boxes[c][0].id] * v for (c, x_id), v in serve.items())
                   + sum(used for _, used in boxes))
        solver = _solver(seconds)
        status = run_solver(solver, m, "Pallets into containers and onto departures, at the lowest price")
        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            unshipped += [Unshipped(pallet_id=p.id, reason="No plan found within the time limit.") for p in items]
            continue

        queue = [list(g) for g in groups]
        unbalanced: set[str] = set()
        packed: set[str] = set()
        for c, (t, used) in enumerate(boxes):
            if not solver.value(used):
                continue
            x_id = next(xid for (cc, xid), v in serve.items() if cc == c and solver.value(v))
            stacks: list[list[Pallet]] = []
            uppers: list[Pallet] = []
            for (i, cc), v in inside.items():
                if cc == c:
                    above = solver.value(top[i, c])
                    stacks += [[queue[i].pop()] for _ in range(solver.value(v) - above)]
                    uppers += [queue[i].pop() for _ in range(above)]
            for p in sorted(uppers, key=lambda p: -p.height_mm):  # tallest first: they fit fewest places
                next(st for st in stacks
                     if len(st) == 1 and st[0].height_mm + p.height_mm <= t.height_mm).append(p)
            if not stacks:
                continue
            loaded = [p for st in stacks for p in st]
            placements = _place(s, types[t.id], stacks, seconds=seconds / 2)
            if placements is None:
                unbalanced |= {p.id for p in loaded}
                continue
            containers.append(Container(id=f"C{len(containers) + 1:02d}", type_id=t.id, service_id=x_id,
                                        placements=placements))
            packed |= {p.id for p in loaded}
            load[x_id] += 1
            x = next(x for x in services if x.id == x_id)
            taken.append((min(p.ready_minute for p in loaded), x.departs_minute - docks.cutoff_minutes,
                          docks.minutes_per_container + docks.minutes_per_pallet * len(loaded)))
            cost += x.cost_cents[t.id]
        unshipped += [Unshipped(pallet_id=p.id, reason="The load could not be balanced in the container."
                                if p.id in unbalanced else _why(s, p, services))
                      for p in items if p.id not in packed]
    return containers, unshipped, cost
