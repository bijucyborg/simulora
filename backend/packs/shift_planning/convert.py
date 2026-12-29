"""Shift planning as a template: the same scenario and plan, put together from building blocks and back."""
from __future__ import annotations

from engine.check import Check, behaves, test
from engine.problem import Plan as BlockPlan
from engine.problem import Problem
from engine.simulate import Settings

from .schema import Plan, Scenario

WORDS = {"person": "person", "unit": "kit"}


def to_problem(s: Scenario) -> Problem:
    r = s.rules
    return Problem.model_validate({
        "name": s.name, "currency": s.currency, "words": WORDS,
        "frame": {"start_date": s.start_date, "days": s.days, "shifts": [x.model_dump() for x in s.shifts]},
        "aims": {"on_time_percent": r.on_time_percent, "extra_cost_percent": r.extra_cost_percent},
        "blocks": {
            "flow": {
                "spare_percent": r.slack_percent, "steps": [{"id": x.id, "name": x.name} for x in s.stations],
                "products": [{
                    "id": k.id, "name": k.name, "in_stock": k.initial_stock,
                    "route": [{"step_id": x.station_id, "minutes_per_unit": x.minutes_per_unit} for x in k.steps],
                    "contains": [{"product_id": c.kit_id, "quantity": c.quantity} for c in k.components],
                    "uses": [{"part_id": n.material_id, "quantity": n.quantity} for n in k.materials]} for k in s.kits],
                "demand": [{"id": o.id, "product_id": o.kit_id, "quantity": o.quantity, "due_day": o.due_day} for o in s.orders]},
            "stock": {"parts": [{"id": m.id, "name": m.name, "on_hand": m.on_hand,
                                 "deliveries": [x.model_dump() for x in m.receipts]} for m in s.materials]},
            "people": {
                "people": [w.model_dump() for w in s.workers], "places": [x.model_dump() for x in s.stations],
                "min_rest_minutes": r.min_rest_minutes, "max_days_per_week": r.max_days_per_week,
                "fairness_cents_per_hour": r.fairness_cents_per_hour},
            "rules": {"rules": [x.model_dump() for x in s.extra_rules]}}})


# Which part of the assumptions each business table ends up in.
SHOWN_IN = {"demand": "Orders", "parts": "Parts in stock", "deliveries": "Parts in stock", "work": "Work per kit", "steps": "Stations",
            "shifts": "Shifts", "people": "People", "abilities": "People", "absences": "People"}


def from_problem(p: Problem, name: str) -> dict:
    """A problem made of people, steps, stock and demand as the data of a scenario."""
    b, frame = p.blocks, p.frame
    flow, people = b["flow"], b["people"]
    return {
        "name": name, "start_date": str(frame.start_date), "currency": p.currency, "days": frame.days,
        "shifts": [x.model_dump() for x in frame.shifts], "stations": [x.model_dump() for x in people.places],
        "workers": [w.model_dump() for w in people.people],
        "kits": [{"id": k.id, "name": k.name, "initial_stock": k.in_stock,
                  "steps": [{"station_id": x.step_id, "minutes_per_unit": x.minutes_per_unit} for x in k.route],
                  "components": [{"kit_id": c.product_id, "quantity": c.quantity} for c in k.contains],
                  "materials": [{"material_id": u.part_id, "quantity": u.quantity} for u in k.uses]} for k in flow.products],
        "materials": [{"id": m.id, "name": m.name, "on_hand": m.on_hand, "receipts": [d.model_dump() for d in m.deliveries]}
                      for m in b["stock"].parts],
        "orders": [{"id": d.id, "kit_id": d.product_id, "quantity": d.quantity, "due_day": d.due_day} for d in flow.demand],
        "rules": {"min_rest_minutes": people.min_rest_minutes, "max_days_per_week": people.max_days_per_week,
                  "slack_percent": flow.spare_percent, "on_time_percent": p.aims.on_time_percent}}


def from_plan(plan: BlockPlan) -> Plan:
    advice = [{**a.model_dump(), "rule": a.rule.split(".", 1)[1].replace("parts", "materials")} for a in plan.advice]
    if plan.status == "no_solution":
        return Plan(status="no_solution", advice=advice, solve_seconds=plan.seconds)
    work, roster = plan.parts["flow"], plan.parts["people"]
    return Plan.model_validate({
        "status": plan.status, "labour_cost_cents": plan.cost_cents, "least_cost_cents": plan.least_cost_cents,
        "unmet_units": plan.missing, "advice": advice, "solve_seconds": plan.seconds,
        "choice": plan.choice.model_dump() if plan.choice else None,
        "assignments": [{"worker_id": a.person_id, "day": a.day, "shift_id": a.shift_id, "station_id": a.place_id}
                        for a in roster.assignments],
        "production": [{"kit_id": x.product_id, "station_id": x.step_id, "day": x.day, "shift_id": x.shift_id, "units": x.units}
                       for x in work.made],
        "orders": [{"order_id": x.demand_id, "ordered": x.asked, "completed": x.done} for x in work.demand]})


def to_plan(s: Scenario, plan: Plan) -> BlockPlan:
    """For checking a stored plan with the engine as well."""
    return BlockPlan.model_validate({
        "status": plan.status, "missing": plan.unmet_units, "cost_cents": plan.labour_cost_cents,
        "least_cost_cents": plan.least_cost_cents,
        "parts": {
            "flow": {"made": [{"product_id": x.kit_id, "step_id": x.station_id, "day": x.day, "shift_id": x.shift_id,
                               "units": x.units} for x in plan.production],
                     "demand": [{"demand_id": x.order_id, "asked": x.ordered, "done": x.completed} for x in plan.orders]},
            "stock": {}, "rules": {},
            "people": {"cost_cents": plan.labour_cost_cents, "assignments": [
                {"person_id": a.worker_id, "day": a.day, "shift_id": a.shift_id, "place_id": a.station_id}
                for a in plan.assignments]}}})


def sane(s: Scenario) -> Check:
    return behaves(to_problem(s))


def tests(s: Scenario, plan: Plan, reliability, settings, sane: Check | None = None) -> list[Check]:
    return test(to_problem(s), to_plan(s, plan) if plan.status != "no_solution" else BlockPlan(status="no_solution"),
                reliability.all_on_time if reliability else None, Settings.model_validate(settings.model_dump()), sane)
