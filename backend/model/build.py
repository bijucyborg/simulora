"""From business tables to building blocks or a stand-alone simulation. Knows no particular system or industry."""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field

from engine.problem import Problem, validate
from engine.standalone import Process

Tables = dict[str, list[dict]]


class Unclear(ValueError):
    """The tables do not make a model yet. Each entry says what is missing."""

    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


class PlanSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    first_day: date
    days: int = Field(ge=1, le=28)
    currency: str = Field(default="EUR", pattern="^[A-Z]{3}$")
    spare_percent: int = Field(default=25, ge=0, le=100, description="Spare time planned for delays")
    on_time_percent: int = Field(default=80, ge=0, le=100, description="Aim: everything on time in this share of simulated weeks")
    rest_hours: float = Field(default=11, ge=0, le=24)
    days_per_week: int = Field(default=5, ge=1, le=7)


class QueueSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    opens: str = Field(pattern=r"^\d{2}:\d{2}$")
    closes: str = Field(pattern=r"^\d{2}:\d{2}$")
    target_wait_minutes: float = Field(default=10, ge=0, description="A wait people still find acceptable")


def _some(names) -> str:
    names = list(dict.fromkeys(map(str, names)))
    return ", ".join(names[:4]) + (f" and {len(names) - 4} more" if len(names) > 4 else "")


def _clock(text: str) -> int:
    return int(text[:2]) * 60 + int(text[3:5])


def _need(tables: Tables, names: list[str]) -> None:
    if gone := [n for n in names if not tables.get(n)]:
        raise Unclear([f"The table {n} is still empty." for n in gone])


def _minute(value: str, first: date, zone: ZoneInfo) -> int:
    moment = datetime.fromisoformat(value)
    if moment.tzinfo:
        moment = moment.astimezone(zone).replace(tzinfo=None)
    return int((moment - datetime.combine(first, time())).total_seconds() // 60)


def _day_only(value: str) -> bool:
    return len(value) == 10


def work_plan(t: Tables, x: PlanSettings, zone: ZoneInfo) -> tuple[Problem, list[str]]:
    _need(t, ["people", "abilities", "shifts", "steps", "products", "work", "demand"])
    notes: list[str] = []
    products = {p["id"]: p for p in t["products"]}
    parts = {p["id"]: p for p in t.get("parts", [])}
    steps_of = defaultdict(list)
    for w in t["work"]:
        steps_of[w["product"]].append(w)
    contents = defaultdict(list)
    for c in t.get("contents", []):
        contents[c["product"]].append(c)

    wanted, no_work, later, overdue = Counter(), [], [], []
    for d in t["demand"]:
        if d["product"] not in steps_of:
            no_work.append(products.get(d["product"], {}).get("name") or d["product"])
            continue
        day = _minute(d["due"], x.first_day, zone) // 1440
        if day >= x.days:
            later.append(d["id"])
            continue
        if day < 0:
            overdue.append(d["id"])
        wanted[d["id"], d["product"], max(0, day)] += math.ceil(d["quantity"])
    if no_work:
        notes.append(f"Left out, because no work steps are known for them: {_some(no_work)}.")
    if later:
        notes.append(f"Left out, because they are due after this period: {_some(later)}.")
    if overdue:
        notes.append(f"Already overdue, so planned for the first day: {_some(overdue)}.")
    if not (wanted := {k: q for k, q in wanted.items() if q}):
        raise Unclear(["Nothing in demand falls in this period and has work steps. " + " ".join(notes)])

    kits, queue, unknown, rounded, free = {}, [p for _, p, _ in wanted], [], [], []
    while queue:
        pid = queue.pop()
        if pid in kits:
            continue
        inside, used = Counter(), Counter()
        for c in contents[pid]:
            n = math.ceil(c["quantity"])
            if n != c["quantity"]:
                rounded.append(pid)
            if c["item"] in steps_of:
                inside[c["item"]] += n
                queue.append(c["item"])
            elif c["item"] in parts:
                used[c["item"]] += n
            else:
                free.append(c["item"])
        kits[pid] = {
            "id": pid, "name": products.get(pid, {}).get("name") or pid,
            "in_stock": math.floor(products.get(pid, {}).get("in_stock") or 0),
            "route": [{"step_id": w["step"], "minutes_per_unit": w["minutes"]}
                      for w in sorted(steps_of[pid], key=lambda w: w["position"] or 0)],
            "contains": [{"product_id": k, "quantity": q} for k, q in inside.items() if q],
            "uses": [{"part_id": k, "quantity": q} for k, q in used.items() if q]}
        if not products.get(pid):
            unknown.append(pid)
    if unknown:
        notes.append(f"Not in the product list, so assumed to have no stock: {_some(unknown)}.")
    if rounded:
        notes.append(f"Part quantities were rounded up to whole pieces in {_some(rounded)}.")
    if free:
        notes.append(f"Stock unknown, so assumed to be always available: {_some(free)}.")

    needed = {s["step_id"] for k in kits.values() for s in k["route"]}
    known = {s["id"]: s for s in t["steps"]}
    if gone := needed - set(known):
        raise Unclear([(f"The work uses steps that are not in the table steps: {_some(sorted(gone))}. Known are: "
                       f"{_some(known)}. The same step must have the same id everywhere.")])
    everyone = {p["id"] for p in t["people"]}
    skills = defaultdict(set)
    strangers = []
    for a in t["abilities"]:
        if a["person"] != "*" and a["person"] not in everyone:
            strangers.append(a["person"])
            continue
        for person in everyone if a["person"] == "*" else [a["person"]]:
            skills[person] |= needed if a["step"] == "*" else {a["step"]} & needed
    if strangers:
        notes.append(f"Abilities of people who are not in the list were ignored: {_some(strangers)}.")
    away, known_absent = defaultdict(set), 0
    for a in t.get("absences", []):
        first, last = ((date.fromisoformat(a[k]) - x.first_day).days for k in ("first_day", "last_day"))
        hit = set(range(max(0, first), min(last, x.days - 1) + 1))
        away[a["person"]] |= hit
        known_absent += bool(hit) and a["person"] in everyone
    if known_absent:
        notes.append(f"Absences taken into account: {known_absent}.")
    workers, idle, unpaid, no_hours = [], [], 0, 0
    for p in t["people"]:
        if not skills[p["id"]]:
            idle.append(p["name"] or p["id"])
            continue
        unpaid += p["cost_per_hour"] is None
        no_hours += p["hours_per_week"] is None
        workers.append({"id": p["id"], "name": p["name"] or p["id"], "skills": sorted(skills[p["id"]]),
                        "hourly_cost_cents": round((p["cost_per_hour"] or 0) * 100),
                        "max_weekly_minutes": round((40 if p["hours_per_week"] is None else p["hours_per_week"]) * 60),
                        "unavailable_days": sorted(away[p["id"]])})
    if idle:
        notes.append(f"People left out, because they can do none of these steps: {len(idle)}.")
    if unpaid:
        notes.append(f"Cost per hour unknown for {unpaid} people, so costs are too low.")
    if no_hours:
        notes.append(f"Weekly hours unknown for {no_hours} people, so 40 assumed.")
    if not workers:
        raise Unclear(["Nobody can do any of the steps this work needs. Steps in abilities must have the same ids as in steps."])

    shifts = []
    for s in t["shifts"]:
        begin, end = _clock(s["start"]), _clock(s["end"])
        shifts.append({"id": s["id"], "name": s["name"] or s["id"], "start_minute": begin,
                       "duration_minutes": (end - begin) % 1440 or 1440, "break_minutes": round(s["break_minutes"] or 0)})
    opens = min(s["start_minute"] for s in shifts)
    used_parts = {m["part_id"] for k in kits.values() for m in k["uses"]}
    receipts, late = defaultdict(Counter), []
    for d in t.get("deliveries", []):
        minute = _minute(d["arrives"], x.first_day, zone)
        # A delivery known only by its day may come in the evening, so it counts from the next day.
        day = max(0, minute // 1440 + 1 if _day_only(d["arrives"]) else math.ceil((minute - opens) / 1440))
        if minute < 0:
            late.append(parts.get(d["item"], {}).get("name") or d["item"])
        elif day < x.days and d["item"] in used_parts:
            receipts[d["item"]][day] += math.floor(d["quantity"])
    if late:
        notes.append(f"Deliveries that are already overdue are not counted on: {_some(late)}.")
    repeated = Counter((i, p) for i, p, _ in wanted)
    lines = Counter(i for i, _, _ in wanted)
    orders = [{"id": i + (f" / {p}" if lines[i] > 1 else "") + (f" / day {d + 1}" if repeated[i, p] > 1 else ""),
               "product_id": p, "quantity": q, "due_day": d}
              for (i, p, d), q in sorted(wanted.items(), key=lambda e: (e[0][2], e[0][0], e[0][1]))]
    notes.append(f"Spare time planned for delays: {x.spare_percent}%.")
    try:
        s = Problem.model_validate({
            "currency": x.currency, "frame": {"start_date": x.first_day, "days": x.days, "shifts": shifts},
            "aims": {"on_time_percent": x.on_time_percent},
            "blocks": {
                "flow": {"steps": [{"id": k, "name": known[k]["name"] or k} for k in known if k in needed],
                         "products": list(kits.values()), "demand": orders, "spare_percent": x.spare_percent},
                "stock": {"parts": [{"id": k, "name": parts[k]["name"] or k, "on_hand": math.floor(parts[k]["in_stock"]),
                                     "deliveries": [{"day": d, "quantity": q} for d, q in sorted(receipts[k].items()) if q]}
                                    for k in sorted(used_parts)]},
                "people": {"people": workers, "min_rest_minutes": round(x.rest_hours * 60), "max_days_per_week": x.days_per_week,
                           "places": [{"id": k, "name": known[k]["name"] or k, "seats": known[k]["places"]}
                                      for k in known if k in needed]}}})
    except ValueError as error:
        details = error.errors() if hasattr(error, "errors") else []
        raise Unclear([f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in details[:6]] or ["The numbers do not fit."]) from None
    if problems := validate(s):
        raise Unclear(problems[:8])
    return s, notes


def queue_model(t: Tables, x: QueueSettings) -> tuple[Process, list[str]]:
    _need(t, ["steps", "products", "work", "arrivals"])
    opens, closes = _clock(x.opens), _clock(x.closes)
    if closes <= opens:
        raise Unclear(["It must close later than it opens."])
    routes = defaultdict(list)
    for w in sorted(t["work"], key=lambda w: w["position"] or 0):
        routes[w["product"]].append((w["step"], w["minutes"]))
    places = {s["id"]: s["places"] for s in t["steps"]}
    problems = [f"No work steps are known for {a['product']}." for a in t["arrivals"] if a["product"] not in routes]
    problems += [f"The step {s} is not in the table steps." for r in routes.values() for s, _ in r if s not in places]
    notes, arrivals = [], []
    for a in t["arrivals"]:
        start, end = max(opens, _clock(a["start"])), min(closes, _clock(a["end"]))
        if end <= start:
            notes.append(f"Arrivals from {a['start']} to {a['end']} fall outside the opening hours and were left out.")
        else:
            arrivals.append({"kind_id": a["product"], "start_minute": start, "end_minute": end, "per_hour": a["per_hour"]})
    if problems or not arrivals:
        raise Unclear(list(dict.fromkeys(problems)) or ["No arrivals fall inside the opening hours."])
    notes.append("Arrivals are spread at random around their average. Staff stay until everybody has been served.")
    return Process.model_validate({
        "opens": opens, "closes": closes, "target": x.target_wait_minutes, "arrivals": arrivals,
        "points": [{"id": s["id"], "name": s["name"] or s["id"], "places": s["places"]} for s in t["steps"]],
        "kinds": [{"id": k, "route": [{"point_id": s, "minutes": m} for s, m in r]} for k, r in routes.items()]}), notes
