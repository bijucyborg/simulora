from __future__ import annotations

from datetime import timedelta

from blocks.rules.verify import say

from ..fields import Entry, Row, Section
from .convert import to_problem
from .schema import Scenario


def clock(minute: int) -> str:
    return f"{minute // 60 % 24:02d}:{minute % 60:02d}"


def assumptions(s: Scenario) -> list[Section]:
    kits = {k.id: k.name for k in s.kits}
    stations = {x.id: x.name for x in s.stations}
    r, problem = s.rules, to_problem(s)
    return [
        Section(title="Orders", rows=[Row(label=f"{kits[o.kit_id]} ({o.id})", entries=[
            Entry(label="Kits", path=f"orders[{o.id}].quantity", kind="count", value=o.quantity, min=1),
            Entry(label="Finished by the end of", path=f"orders[{o.id}].due_day", kind="day", value=o.due_day),
        ]) for o in s.orders]),
        Section(title="Rules", help="The plan keeps to these rules. Nobody has checked them against the law of your country.", rows=[
            Row(label="Rest between two shifts", entries=[
                Entry(label="At least", path="rules.min_rest_minutes", kind="minutes", value=r.min_rest_minutes, min=0)]),
            Row(label="Working days per week", entries=[
                Entry(label="At most", path="rules.max_days_per_week", kind="count", value=r.max_days_per_week, min=0,
                      max=7)]),
            Row(label="Spare time for delays", entries=[
                Entry(label="On top of the expected work", path="rules.slack_percent", kind="percent",
                      value=r.slack_percent, min=0, max=100)]),
            Row(label="Everything on time", entries=[
                Entry(label="In at least this share of the simulated weeks", path="rules.on_time_percent", kind="percent",
                      value=r.on_time_percent, min=0, max=100),
                Entry(label="May raise the lowest cost by up to", path="rules.extra_cost_percent", kind="percent",
                      value=r.extra_cost_percent, min=0, max=100)]),
        ]),
        *([Section(title="Extra rules", rows=[Row(label=say(problem, x), entries=[
            Entry(label="Shifts", path=f"extra_rules[{x.id}].count", kind="count", value=x.count, min=0)]
            if x.kind in ("at_most", "at_least") else []) for x in s.extra_rules])] if s.extra_rules else []),
        *([Section(title="Parts in stock", rows=[Row(label=m.name, entries=[
            Entry(label="In stock", path=f"materials[{m.id}].on_hand", kind="count", value=m.on_hand, min=0),
            Entry(label="Deliveries expected", kind="text", value=", ".join(
                f"{r.quantity:,} on {s.start_date + timedelta(r.day):%A}" for r in m.receipts) or "None"),
        ]) for m in s.materials])] if s.materials else []),
        Section(title="Period", rows=[Row(label="First day", entries=[Entry(label="", kind="text", value=(
            f"{s.start_date:%A} {s.start_date.day} {s.start_date:%B %Y}, {s.days} days"))])]),
        Section(title="Work per kit", rows=[Row(label=f"{k.name}, {stations[x.station_id]}", entries=[
            Entry(label="", kind="text", value=f"{x.minutes_per_unit:g} minutes")]) for k in s.kits for x in k.steps]),
        Section(title="Stations", rows=[Row(label=x.name, entries=[
            Entry(label="Places", path=f"stations[{x.id}].seats", kind="count", value=x.seats, min=0)])
            for x in s.stations]),
        Section(title="Shifts", rows=[Row(label=x.name, entries=[
            Entry(label="", kind="text", value=f"{clock(x.start_minute)} to "
                                               f"{clock(x.start_minute + x.duration_minutes)}, "
                                               f"{x.break_minutes} minutes break")]) for x in s.shifts]),
        Section(title="People", help="Mark the days someone cannot work.", rows=[Row(label=w.name, entries=[
            Entry(label="Away", path=f"workers[{w.id}].unavailable_days", kind="days", value=w.unavailable_days),
            Entry(label="Hours per week", path=f"workers[{w.id}].max_weekly_minutes", kind="minutes",
                  value=w.max_weekly_minutes, min=0),
            Entry(label="Cost per hour", path=f"workers[{w.id}].hourly_cost_cents", kind="money",
                  value=w.hourly_cost_cents, min=0),
            Entry(label="Can work at", kind="text", value=", ".join(stations.get(k, k) for k in w.skills)),
        ]) for w in s.workers]),
    ]
