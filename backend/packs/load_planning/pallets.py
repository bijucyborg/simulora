"""Stage 1: cartons onto pallets.

A pallet is a stack of single-carton-type layers, strongest at the bottom, with at most one
part-filled layer on top. Every feasible stack is listed, then CP-SAT picks the fewest
that carry exactly what was ordered. With many carton types there are too many stacks to
list, so layers are then placed one at a time on the first pallet that can take them.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from itertools import pairwise

from ortools.sat.python import cp_model

from ..method import run_solver
from .patterns import Rect, layer
from .schema import Box, CartonType, Order, Pallet, Scenario

MAX_STACKS = 4_000


@dataclass(frozen=True)
class Layer:
    carton: CartonType
    rects: tuple[Rect, ...]
    partial: bool = False


def _overlap(a: Rect, b: Rect) -> int:
    return (max(0, min(a.x + a.length, b.x + b.length) - max(a.x, b.x))
            * max(0, min(a.y + a.width, b.y + b.width) - max(a.y, b.y)))


def _holds(stack: list[Layer], s: Scenario) -> bool:
    """Height, weight, support and crush checks for layers listed bottom first."""
    p = s.pallet
    if sum(x.carton.height_mm for x in stack) > p.max_height_mm - p.deck_height_mm:
        return False
    if sum(x.carton.weight_g * len(x.rects) for x in stack) > p.max_load_g:
        return False
    for below, above in pairwise(stack):
        for r in above.rects:
            if sum(_overlap(r, b) for b in below.rects) < s.rules.min_support * r.length * r.width:
                return False
    load = [0.0] * len(stack[-1].rects)  # resting on each carton of the current layer
    for i in range(len(stack) - 1, -1, -1):
        here = stack[i]
        if any(x > here.carton.max_load_on_top_g + 1e-6 for x in load):
            return False
        if i == 0:
            break
        under = stack[i - 1].rects
        next_load = [0.0] * len(under)
        for r, carried in zip(here.rects, load, strict=True):
            shares = [_overlap(r, b) for b in under]
            total = sum(shares)
            for k, share in enumerate(shares):
                next_load[k] += (carried + here.carton.weight_g) * share / total
        load = next_load
    return True


def _stacks(full: list[tuple[Layer, int]], partial: list[Layer], s: Scenario) -> list[list[Layer]] | None:
    """Every stack that holds, or None when there are too many to list."""
    found: list[list[Layer]] = []

    def grow(stack: list[Layer], start: int, used: dict[int, int]) -> None:
        if len(found) > MAX_STACKS:
            return
        if stack:
            found.append(list(stack))
        for top in partial:
            if _holds([*stack, top], s):
                found.append([*stack, top])
        for i in range(start, len(full)):
            kind, available = full[i]
            if used.get(i, 0) < available and _holds([*stack, kind], s):
                stack.append(kind)
                used[i] = used.get(i, 0) + 1
                grow(stack, i, used)
                used[i] -= 1
                stack.pop()

    grow([], 0, {})
    return found if len(found) <= MAX_STACKS else None


def _first_fit(full: list[tuple[Layer, int]], partial: list[Layer], s: Scenario) -> list[list[Layer]]:
    """Strongest layers first, part-filled layers last so that nothing goes on top of them."""
    stacks: list[list[Layer]] = []
    for kind in [kind for kind, count in full for _ in range(count)] + partial:
        for stack in stacks:
            if not stack[-1].partial and _holds([*stack, kind], s):
                stack.append(kind)
                break
        else:
            stacks.append([kind])
    return stacks


def _fewest(full: list[tuple[Layer, int]], partial: list[Layer], stacks: list[list[Layer]],
            seconds: float) -> list[list[Layer]]:
    m = cp_model.CpModel()
    n = [m.new_int_var(0, sum(q for _, q in full) + len(partial), f"n{i}") for i in range(len(stacks))]
    for kind, count in full:
        m.add(sum(n[i] * sum(x == kind for x in stack) for i, stack in enumerate(stacks)) == count)
    for top in partial:
        m.add(sum(n[i] for i, stack in enumerate(stacks) if top in stack) == 1)
    mixed = [len({x.carton.id for x in stack}) - 1 for stack in stacks]
    m.minimize(sum(n[i] * (100 + mixed[i]) for i in range(len(stacks))))
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = seconds
    solver.parameters.num_workers = 4
    solver.parameters.random_seed = 1
    if run_solver(solver, m, "Cartons onto as few pallets as possible") not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return []
    return [stack for i, stack in enumerate(stacks) for _ in range(solver.value(n[i]))]


def _group(orders: list[Order], s: Scenario, seconds: float) -> list[list[tuple[Layer, str]]]:
    """Pallets for orders that share a destination, ready time and due time."""
    cartons = {c.id: c for c in s.cartons}
    wanted: dict[str, list[list]] = defaultdict(list)  # carton -> [[order id, quantity left]]
    for o in orders:
        wanted[o.carton_id].append([o.id, o.quantity])

    full: list[tuple[Layer, int]] = []
    partial: list[Layer] = []
    for carton_id, lines in wanted.items():
        c = cartons[carton_id]
        rects = tuple(layer(s.pallet.length_mm, s.pallet.width_mm, c.length_mm, c.width_mm, c.can_rotate))
        count, rest = divmod(sum(q for _, q in lines), len(rects))
        if count:
            full.append((Layer(c, rects), count))
        if rest:
            partial.append(Layer(c, rects[:rest], partial=True))
    full.sort(key=lambda x: (-x[0].carton.max_load_on_top_g, -x[0].carton.weight_g, x[0].carton.id))

    stacks = _stacks(full, partial, s)
    chosen = _fewest(full, partial, stacks, seconds) if stacks is not None else []
    result = []
    for stack in chosen or _first_fit(full, partial, s):
        tagged = []
        for kind in stack:  # Give each carton to the order it belongs to.
            owners = []
            for line in wanted[kind.carton.id]:
                take = min(line[1], len(kind.rects) - len(owners))
                owners += [line[0]] * take
                line[1] -= take
            tagged.append((kind, owners))
        result.append(tagged)
    return result


def build_pallets(s: Scenario, seconds: float = 5) -> list[Pallet]:
    groups: dict[tuple[str, int, int], list[Order]] = defaultdict(list)
    for o in s.orders:
        groups[o.destination_id, o.due_minute, o.ready_minute].append(o)
    pallets: list[Pallet] = []
    for (destination, due, ready), orders in sorted(groups.items()):
        for stack in _group(orders, s, seconds):
            z, boxes, weight = 0, [], s.pallet.tare_g
            for kind, owners in stack:
                c = kind.carton
                boxes += [Box(order_id=owner, carton_id=c.id, x=r.x, y=r.y, z=z, length_mm=r.length,
                              width_mm=r.width, height_mm=c.height_mm)
                          for r, owner in zip(kind.rects, owners, strict=True)]
                z += c.height_mm
                weight += c.weight_g * len(kind.rects)
            pallets.append(Pallet(id=f"P{len(pallets) + 1:03d}", destination_id=destination, boxes=boxes,
                                  height_mm=z + s.pallet.deck_height_mm, weight_g=weight,
                                  ready_minute=ready, due_minute=due))
    return pallets
