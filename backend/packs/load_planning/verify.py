"""Independent geometric check of a plan. Shares no code with the solver modules."""
from __future__ import annotations

from collections import Counter, defaultdict
from itertools import combinations

from .schema import Plan, Scenario


def _area(a, b) -> int:
    dx = min(a.x + a.length_mm, b.x + b.length_mm) - max(a.x, b.x)
    dy = min(a.y + a.width_mm, b.y + b.width_mm) - max(a.y, b.y)
    return dx * dy if dx > 0 and dy > 0 else 0


def _check_pallet(s: Scenario, p, errors: list[str]) -> None:
    cartons = {c.id: c for c in s.cartons}
    orders = {o.id: o for o in s.orders}
    pt = s.pallet
    for b in p.boxes:
        c, o = cartons[b.carton_id], orders[b.order_id]
        shapes = {(c.length_mm, c.width_mm)} | ({(c.width_mm, c.length_mm)} if c.can_rotate else set())
        if (b.length_mm, b.width_mm) not in shapes or b.height_mm != c.height_mm:
            errors.append(f"{p.id}: a carton has the wrong size or was turned when it may not be")
        if b.x < 0 or b.y < 0 or b.x + b.length_mm > pt.length_mm or b.y + b.width_mm > pt.width_mm or b.z < 0:
            errors.append(f"{p.id}: a carton overhangs the pallet")
        if o.carton_id != b.carton_id or o.destination_id != p.destination_id:
            errors.append(f"{p.id}: a carton belongs to another order or destination")
        if p.due_minute > o.due_minute or p.ready_minute < o.ready_minute:
            errors.append(f"{p.id}: due or ready time does not respect order {o.id}")
    for a, b in combinations(p.boxes, 2):
        if _area(a, b) and a.z < b.z + b.height_mm and b.z < a.z + a.height_mm:
            errors.append(f"{p.id}: two cartons occupy the same space")
            break
    top = max((b.z + b.height_mm for b in p.boxes), default=0)
    if p.height_mm != top + pt.deck_height_mm or p.height_mm > pt.max_height_mm:
        errors.append(f"{p.id}: too tall, or height stated wrongly")
    load = sum(cartons[b.carton_id].weight_g for b in p.boxes)
    if load > pt.max_load_g or p.weight_g != load + pt.tare_g:
        errors.append(f"{p.id}: too heavy, or weight stated wrongly")

    # Pass weight down through the contact areas, from the highest carton to the deck.
    carried = [0.0] * len(p.boxes)
    for i in sorted(range(len(p.boxes)), key=lambda i: -p.boxes[i].z):
        b = p.boxes[i]
        c = cartons[b.carton_id]
        if carried[i] > c.max_load_on_top_g + 1:
            errors.append(f"{p.id}: {c.id} is crushed by the weight above")
        if b.z == 0:
            continue
        under = {k: _area(b, q) for k, q in enumerate(p.boxes) if q.z + q.height_mm == b.z}
        total = sum(under.values())
        if total < s.rules.min_support * b.length_mm * b.width_mm - 1:
            errors.append(f"{p.id}: a carton is not supported")
            continue
        for k, area in under.items():
            carried[k] += (carried[i] + c.weight_g) * area / total


def verify(s: Scenario, plan: Plan) -> list[str]:
    errors: list[str] = []
    pallets = {p.id: p for p in plan.pallets}
    if len(pallets) != len(plan.pallets):
        errors.append("pallet ids repeat")
    for p in plan.pallets:
        _check_pallet(s, p, errors)
    packed = Counter(b.order_id for p in plan.pallets for b in p.boxes)
    for o in s.orders:
        if packed[o.id] != o.quantity:
            errors.append(f"order {o.id}: {packed[o.id]} cartons palletised, {o.quantity} ordered")

    seen = Counter(q.pallet_id for c in plan.containers for q in c.placements)
    seen.update(u.pallet_id for u in plan.unshipped)
    if seen != Counter(pallets.keys()):
        errors.append("each pallet must be either in one container or listed as unshipped")
    if (plan.status == "complete") != (not plan.unshipped):
        errors.append("status does not match the unshipped list")

    types = {t.id: t for t in s.containers}
    services = {x.id: x for x in s.services}
    pt, d = s.pallet, s.docks
    footprint = {(pt.length_mm, pt.width_mm), (pt.width_mm, pt.length_mm)}
    used: Counter[str] = Counter()
    work: list[tuple[int, int, int]] = []
    cost = 0
    for c in plan.containers:
        t, x = types[c.type_id], services[c.service_id]
        used[x.id] += 1
        if c.type_id not in x.cost_cents:
            errors.append(f"{c.id}: the departure does not take this container type")
            continue
        cost += x.cost_cents[c.type_id]
        total = 0
        moment_x = moment_y = 0.0
        for q in c.placements:
            p = pallets[q.pallet_id]
            total += p.weight_g
            moment_x += p.weight_g * (q.x + q.length_mm / 2 - t.length_mm / 2)
            moment_y += p.weight_g * (q.y + q.width_mm / 2 - t.width_mm / 2)
            if (q.length_mm, q.width_mm) not in footprint:
                errors.append(f"{c.id}: pallet footprint is wrong")
            if (q.x < 0 or q.y < 0 or q.z < 0 or q.x + q.length_mm > t.length_mm
                    or q.y + q.width_mm > t.width_mm or q.z + p.height_mm > t.height_mm):
                errors.append(f"{c.id}: {p.id} sticks out of the container")
            if q.z:
                if not s.rules.stack_pallets:
                    errors.append(f"{c.id}: stacking is not allowed")
                below = [r for r in c.placements if (r.x, r.y, r.length_mm, r.width_mm)
                         == (q.x, q.y, q.length_mm, q.width_mm) and r.z + pallets[r.pallet_id].height_mm == q.z]
                if len(below) != 1 or below[0].z != 0:
                    errors.append(f"{c.id}: {p.id} is not standing on a floor pallet")
                if p.weight_g > pt.max_stack_load_g:
                    errors.append(f"{c.id}: {p.id} is too heavy to stand on another pallet")
            if x.destination_id != p.destination_id:
                errors.append(f"{c.id}: {p.id} is going to the wrong place")
            if x.arrives_minute > p.due_minute - s.rules.arrival_buffer_minutes:
                errors.append(f"{c.id}: {p.id} would arrive late")
            if p.ready_minute >= x.departs_minute - d.cutoff_minutes:
                errors.append(f"{c.id}: {p.id} is not ready before loading closes")
        for a, b in combinations(c.placements, 2):
            if (_area(a, b) and a.z < b.z + pallets[b.pallet_id].height_mm
                    and b.z < a.z + pallets[a.pallet_id].height_mm):
                errors.append(f"{c.id}: two pallets occupy the same space")
        if total > t.max_payload_g:
            errors.append(f"{c.id}: over the payload limit")
        if total and (abs(moment_x / total) > t.length_mm * s.rules.balance_length_percent / 100
                      or abs(moment_y / total) > t.width_mm * s.rules.balance_width_percent / 100):
            errors.append(f"{c.id}: the load is out of balance")
        if c.placements:
            work.append((min(pallets[q.pallet_id].ready_minute for q in c.placements),
                         x.departs_minute - d.cutoff_minutes,
                         d.minutes_per_container + d.minutes_per_pallet * len(c.placements)))

    for service_id, n in used.items():
        if n > services[service_id].capacity_containers:
            errors.append(f"{service_id}: more containers than it can carry")
    open_time = defaultdict(int)  # cut-off -> dock work that must be done by then
    for _, cutoff, _ in work:
        start = min(r for r, c, _ in work if c <= cutoff)
        open_time[cutoff] = sum(m for _, c, m in work if c <= cutoff)
        available = d.count * sum(
            max(0, min(cutoff, day * 1440 + d.close_minute) - max(start, day * 1440 + d.open_minute))
            for day in range(start // 1440, cutoff // 1440 + 1))
        if open_time[cutoff] > available:
            errors.append(f"not enough dock time before minute {cutoff}")
    if cost != plan.freight_cost_cents:
        errors.append(f"freight cost should be {cost}, not {plan.freight_cost_cents}")
    return errors


def checked(s: Scenario, plan: Plan) -> list[tuple[str, int]]:
    """What verify looks at, in plain words, with how many cases of each this plan has."""
    cartons, containers = sum(len(p.boxes) for p in plan.pallets), len(plan.containers)
    placed = sum(len(c.placements) for c in plan.containers)
    return [
        ("Every ordered carton is on exactly one pallet", cartons),
        ("No carton overlaps another, overhangs, floats or is crushed", cartons),
        ("No pallet is too tall or too heavy", len(plan.pallets)),
        ("Every pallet is in one container or listed as not shipped", len(plan.pallets)),
        ("Pallets fit inside the container and do not overlap", placed),
        ("Every pallet goes to the right place, is ready in time and arrives in time", placed),
        ("No container is too heavy or out of balance", containers),
        ("Departures have room, and the docks have enough time", containers),
        ("The freight cost adds up", containers),
    ]
