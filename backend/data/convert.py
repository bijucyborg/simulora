"""Turns records from an ERP and a second system into a scenario. No network, no database.

Every record that is left out or changed is mentioned in the notes: nothing disappears silently.
"""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from datetime import UTC, date, datetime, time
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from . import DataProblem

SLACK_PERCENT = 25
BEARS = 5  # A carton is assumed to carry this many times its own weight: the ERP does not say.
MODES = {"road": "truck", "truck": "truck", "rail": "rail", "train": "rail", "sea": "vessel", "vessel": "vessel",
         "ocean": "vessel"}


def slug(text: object) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", str(text)).strip("-") or "x"


def number(value: object, what: str) -> Decimal:
    try:
        found = Decimal(str(value))
    except InvalidOperation:
        found = None
    if found is None or not found.is_finite() or found < 0:
        raise DataProblem(f"{what} is missing or is not a number. Check the field mapping or the record.")
    return found


def listing(names, limit: int = 4) -> str:
    names = list(dict.fromkeys(re.sub(r"^\[[^\]]*\] ", "", str(n)) for n in names))  # without Odoo's “[CODE] ”
    rest = len(names) - limit
    return ", ".join(names[:limit]) + (f" and {rest} more" if rest > 0 else "")


class Clock:
    """Moments as minutes from midnight of the first day, in the local time of the site."""

    def __init__(self, start: date, zone: ZoneInfo):
        self.start, self.zone = start, zone
        self.zero = datetime.combine(start, time())

    def minute(self, value: object, what: str) -> int:
        try:
            moment = datetime.fromisoformat(str(value))
        except ValueError:
            raise DataProblem(f"{what} is missing or is not a date.") from None
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=UTC)  # Odoo stores UTC without saying so
        return int((moment.astimezone(self.zone).replace(tzinfo=None) - self.zero).total_seconds() // 60)

    def day(self, value: object, what: str) -> int:
        try:
            return (date.fromisoformat(str(value)[:10]) - self.start).days
        except ValueError:
            raise DataProblem(f"{what} is missing or is not a date.") from None


def _minutes(clock: object, what: str) -> int:
    match = re.fullmatch(r"(\d{1,2}):(\d{2})(:\d{2})?", str(clock))
    if not match:
        raise DataProblem(f"{what} is missing or is not a time such as 06:00.")
    return int(match[1]) * 60 + int(match[2])


def _products(erp: dict) -> dict[int, dict]:
    out, taken = {}, Counter()
    for p in erp["products"]:
        code = slug(p["default_code"] or f"P{p['id']}")
        taken[code] += 1
        out[p["id"]] = p | {"code": code if taken[code] == 1 else f"{code}-{p['id']}"}
    return out


def _currency(erp: dict, others, name: str) -> str:
    currency = erp["company"][0]["currency_id"][1]
    if wrong := {c for c in others if c and c != currency}:
        raise DataProblem(f"The ERP uses {currency}, but {name} has prices in {', '.join(sorted(wrong))}.")
    return currency


def staff_people(staff: dict, clock: Clock, days: int, place) -> tuple[list[dict], list[str], int]:
    """People for a shift plan, those with no matching skill, and how many absences count. `place` turns a skill into a station id."""
    away, absent = defaultdict(set), 0
    for a in staff["absences"]:
        first, last = (clock.day(a[k], f"An absence of {a['person']}") for k in ("first_day", "last_day"))
        hit = set(range(max(first, 0), min(last, days - 1) + 1))
        away[str(a["person"])] |= hit
        absent += bool(hit)
    workers, untrained = [], []
    for x in staff["people"]:
        skills = [found for k in x["skills"] or [] if (found := place(str(k)))]
        if not skills:
            untrained.append(str(x["name"]))
            continue
        workers.append({
            "id": slug(x["id"]), "name": str(x["name"]), "skills": list(dict.fromkeys(skills)),
            "hourly_cost_cents": round(number(x["cost_per_hour"], f"The cost of {x['name']}") * 100),
            "max_weekly_minutes": round(number(x["hours_per_week"], f"The weekly hours of {x['name']}") * 60),
            "unavailable_days": sorted(away[str(x["id"])])})
    return workers, untrained, absent


def shift_plan(erp: dict, staff: dict, start: date, days: int, zone: ZoneInfo) -> tuple[dict, list[str]]:
    clock, notes = Clock(start, zone), []
    products = _products(erp)
    by_template = defaultdict(list)
    for pid, p in products.items():
        by_template[p["product_tmpl_id"][0]].append(pid)
    boms: dict[int, dict] = {}
    for b in sorted(erp["boms"], key=lambda b: (not b["product_id"], b["sequence"], b["id"])):
        if b["type"] == "normal":
            for pid in [b["product_id"][0]] if b["product_id"] else by_template[b["product_tmpl_id"][0]]:
                boms.setdefault(pid, b)
    lines, steps = defaultdict(list), defaultdict(list)
    for x in erp["bom_lines"]:
        lines[x["bom_id"][0]].append(x)
    for x in sorted(erp["operations"], key=lambda x: (x["sequence"], x["id"])):
        steps[x["bom_id"][0]].append(x)

    # What has to be packed, and by when.
    wanted: Counter = Counter()
    other, later, overdue = [], [], []
    for m in erp["outgoing"]:
        pid = m["product_id"][0]
        name = m["origin"] or f"Delivery {m['id']}"
        if pid not in products or pid not in boms:
            other.append(m["product_id"][1])
            continue
        day = clock.minute(m["date"], f"The shipping date of {name}") // 1440
        if day >= days:
            later.append(name)
            continue
        if day < 0:
            overdue.append(name)
        wanted[slug(name), pid, max(day, 0)] += math.ceil(number(m["product_uom_qty"], f"The quantity of {name}"))
    if not wanted:
        raise DataProblem("The ERP has no open deliveries of packed kits in this period.")
    if other:
        notes.append(f"Left out because they are not packed here: {listing(other)}.")
    if later:
        notes.append(f"Left out because they ship after this period: {listing(later)}.")
    if overdue:
        notes.append(f"Already late, so planned for the first day: {listing(overdue)}.")
    repeated = Counter((o, p) for o, p, _ in wanted)
    orders = [{"id": f"{o}-{products[p]['code']}" + (f"-{d + 1}" if repeated[o, p] > 1 else ""),
               "kit_id": products[p]["code"], "quantity": q, "due_day": d}
              for (o, p, d), q in sorted(wanted.items(), key=lambda x: (x[0][2], x[0][0], x[0][1])) if q]

    # The kits in those orders, and the kits inside them.
    needed, queue = {}, [p for _, p, _ in wanted]
    centres = {c["id"]: c["code"] or c["name"] for c in erp["workcenters"]}
    rounded = []
    while queue:
        pid = queue.pop()
        if pid in needed:
            continue
        p, bom = products[pid], boms[pid]
        batch = number(bom["product_qty"], f"The batch size of {p['name']}") or Decimal(1)
        if not steps[bom["id"]]:
            raise DataProblem(f"{p['name']} has no packing steps in the ERP. Add operations to its bill of materials.")
        kits, parts = Counter(), Counter()
        for x in lines[bom["id"]]:
            each = number(x["product_qty"], f"A quantity in {p['name']}") / batch
            if each != math.ceil(each):
                rounded.append(p["name"])
            part = x["product_id"][0]
            (kits if part in boms else parts)[part] += math.ceil(each)
            if part in boms:
                queue.append(part)
        needed[pid] = {
            "id": p["code"], "name": p["name"], "initial_stock": max(0, math.floor(p["qty_available"])),
            "steps": [{"station_id": slug(centres[x["workcenter_id"][0]]), "minutes_per_unit": x["time_cycle_manual"]}
                      for x in steps[bom["id"]]],
            "components": [{"kit_id": products[k]["code"], "quantity": q} for k, q in kits.items() if q],
            "materials": [{"material_id": products[k]["code"], "quantity": q} for k, q in parts.items() if q]}
    if rounded:
        notes.append(f"Part quantities were rounded up to whole pieces in {listing(rounded)}.")

    # Shifts, stations and people.
    shifts = []
    for x in staff["shifts"]:
        begin, end = (_minutes(x[k], f"The {k} of shift {x['name']}") for k in ("start", "end"))
        shifts.append({"id": slug(x["id"]), "name": str(x["name"]), "start_minute": begin,
                       "duration_minutes": (end - begin) % 1440 or 1440,
                       "break_minutes": int(number(x["break_minutes"] or 0, f"The break of shift {x['name']}"))})
    if not shifts:
        raise DataProblem("The workforce planner has no shifts.")
    used = {s["station_id"] for k in needed.values() for s in k["steps"]}
    stations = [{"id": slug(x["id"]), "name": str(x["name"]), "seats": int(number(x["places"], f"The places at {x['name']}"))}
                for x in staff["stations"] if slug(x["id"]) in used]
    if missing := used - {x["id"] for x in stations}:
        raise DataProblem(f"The ERP packs at {', '.join(sorted(missing))}, which the workforce planner does not know. "
                          "The codes must be the same in both systems.")
    workers, untrained, absent = staff_people(staff, clock, days, lambda code: slug(code) if slug(code) in used else None)
    if not workers:
        raise DataProblem("Nobody in the workforce planner is trained for these stations.")
    if untrained:
        notes.append(f"Left out because they are not trained for these stations: {listing(untrained)}.")
    if absent:
        notes.append(f"Absences taken into account: {absent}.")

    # Purchased parts. A delivery counts from the first shift that starts after it.
    opens = min(x["start_minute"] for x in shifts)
    receipts, late_supply = defaultdict(Counter), []
    for m in erp["incoming"]:
        minute = clock.minute(m["date"], f"The delivery date of {m['product_id'][1]}")
        day = max(0, math.ceil((minute - opens) / 1440))
        if minute < 0:
            late_supply.append(m["product_id"][1])
        elif day < days:
            receipts[m["product_id"][0]][day] += math.floor(number(m["product_uom_qty"], "An expected delivery"))
    codes = {n["material_id"] for k in needed.values() for n in k["materials"]}
    if overdue_parts := [n for n in late_supply]:
        notes.append(f"Deliveries that are overdue are not counted on: {listing(overdue_parts)}.")
    materials = [{"id": p["code"], "name": p["name"], "on_hand": max(0, math.floor(p["qty_available"])),
                  "receipts": [{"day": d, "quantity": q} for d, q in sorted(receipts[pid].items()) if q]}
                 for pid, p in products.items() if p["code"] in codes]
    notes.append(f"Assumed, because no system says so: {SLACK_PERCENT}% spare time for delays.")
    return {
        "name": f"Packing, week of {start.day} {start:%B}", "start_date": str(start), "days": days,
        "currency": _currency(erp, (x["currency"] for x in staff["people"]), "the workforce planner"),
        "shifts": shifts, "stations": stations, "workers": workers, "kits": list(needed.values()),
        "materials": materials, "orders": orders, "rules": {"slack_percent": SLACK_PERCENT}}, notes


def load_plan(erp: dict, tms: dict, start: date, days: int, zone: ZoneInfo) -> tuple[dict, list[str]]:
    clock, notes = Clock(start, zone), []
    products = _products(erp)
    kinds = {x["id"]: x for x in erp["package_types"]}
    cartons: dict[int, tuple[int, dict]] = {}
    for x in sorted(erp["packagings"], key=lambda x: -x["qty"]):
        size = kinds.get(x["package_type_id"][0]) if x["package_type_id"] else None
        pid = x["product_id"][0] if x["product_id"] else None
        if size and pid in products and pid not in cartons and x["qty"] >= 1 and all(
                size[k] >= 1 for k in ("packaging_length", "width", "height")):
            p, each = products[pid], int(x["qty"])
            grams = max(1, round((p["weight"] * each + size["base_weight"]) * 1000))
            cartons[pid] = each, {
                "id": p["code"], "name": f"{p['name']}, carton of {each}" if each > 1 else p["name"],
                "length_mm": round(size["packaging_length"]), "width_mm": round(size["width"]),
                "height_mm": round(size["height"]), "weight_g": grams, "max_load_on_top_g": BEARS * grams}

    containers = [{"id": slug(x["id"]), "name": str(x["name"]),
                   **{k: int(number(x[k], f"The size of {x['name']}")) for k in ("length_mm", "width_mm", "height_mm")},
                   "max_payload_g": int(number(x["payload_kg"], f"The payload of {x['name']}") * 1000)}
                  for x in tms["equipment"]]
    known = {c["id"] for c in containers}
    services, gone, odd = [], [], []
    for x in tms["departures"]:
        name = str(x["name"])
        leaves, arrives = (clock.minute(x[k], f"A time of departure {name}") for k in ("leaves", "arrives"))
        mode = MODES.get(str(x["mode"]).lower())
        if leaves <= 0:
            gone.append(name)
        elif mode is None:
            odd.append(name)
        else:
            services.append({
                "id": slug(x["id"]), "name": name, "mode": mode, "destination_id": slug(x["destination"]),
                "departs_minute": leaves, "arrives_minute": arrives,
                "capacity_containers": int(number(x["capacity"], f"The free space on {name}")),
                "cost_cents": {slug(p["price_type"]): round(number(p["price"], f"A price of {name}") * 100)
                               for p in x["prices"] if slug(p["price_type"]) in known},
                "mean_delay_minutes": int(number(x["delay_minutes"] or 0, f"The delay of {name}"))})
    if gone:
        notes.append(f"Departures before this period were left out: {listing(gone)}.")
    if odd:
        notes.append(f"Departures with an unknown means of transport were left out: {listing(odd)}.")

    hubs = {p["id"]: p for p in erp["partners"]}
    goes_to = {x["destination_id"] for x in services}
    receiver = {d["id"]: d["partner_id"] for d in erp["deliveries"]}
    orders, no_carton, nowhere, later, partly = Counter(), [], [], [], []
    for m in erp["outgoing"]:
        pid, name = m["product_id"][0], m["origin"] or f"Delivery {m['id']}"
        partner = receiver.get(m["picking_id"][0]) if m["picking_id"] else None
        hub = hubs.get(partner[0]) if partner else None
        due = clock.minute(m["date_deadline"] or m["date"], f"The delivery date of {name}")
        if due >= days * 1440:
            later.append(name)
        elif pid not in cartons:
            no_carton.append(m["product_id"][1])
        elif hub is None or slug(hub["ref"]) not in goes_to:
            nowhere.append(f"{name} to {partner[1] if partner else 'an unknown address'}")
        else:
            each, carton = cartons[pid]
            quantity = number(m["product_uom_qty"], f"The quantity of {name}")
            if quantity % each:
                partly.append(name)
            ready = max(0, clock.minute(m["date"], f"The shipping date of {name}"))
            orders[slug(name), carton["id"], slug(hub["ref"]), ready, max(due, 1)] += math.ceil(quantity / each)
    for label, names in (("Left out because the ERP has no carton size for them", no_carton),
                         ("Left out because the TMS has no departure to the place", nowhere),
                         ("Left out because they are due after this period", later),
                         ("The last carton is not full, but counted as full", partly)):
        if names:
            notes.append(f"{label}: {listing(names)}.")
    if not orders:
        raise DataProblem("The ERP has no open deliveries that the TMS can transport in this period.")
    repeated = Counter((o, c) for o, c, *_ in orders)
    seen: Counter = Counter()
    lines = []
    for (o, c, hub, ready, due), q in orders.items():
        seen[o, c] += 1
        lines.append({"id": f"{o}-{c}" + (f"-{seen[o, c]}" if repeated[o, c] > 1 else ""), "carton_id": c, "quantity": q,
                      "destination_id": hub, "ready_minute": ready, "due_minute": due})
    ordered = {x["carton_id"] for x in lines}
    served = {x["destination_id"] for x in lines}
    notes.append(f"Assumed, because no system says so: a carton carries up to {BEARS} times its own weight.")
    return {
        "name": f"Shipments, week of {start.day} {start:%B}", "start_date": str(start),
        "currency": _currency(erp, (p["currency"] for x in tms["departures"] for p in x["prices"]), "the TMS"),
        "cartons": [c for _, c in cartons.values() if c["id"] in ordered], "orders": lines, "containers": containers,
        "services": [x for x in services if x["destination_id"] in served]}, notes
