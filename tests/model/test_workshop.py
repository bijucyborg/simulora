"""An invented bicycle workshop. The electrician is away from Thursday, so jobs due on Friday must come first."""
from datetime import date, timedelta
from zoneinfo import ZoneInfo

from model.build import PlanSettings, work_plan
from model.check import test_plan as plan_and_test
from model.tables import clean

MONDAY = date(2027, 1, 4)
STAFF = {"1": (38, "ANN MECH"), "2": (38, "MECH RAD"), "3": (20, "RAD"), "4": (38, "ELEK MECH"), "5": (38, "ANN")}
WORK = {"INSP": {"ANN": 15, "MECH": 90}, "RADB": {"ANN": 15, "RAD": 120}, "EUMB": {"ANN": 30, "MECH": 120, "ELEK": 180}}
JOBS = [("A-201", "INSP", 12, 1), ("A-202", "RADB", 6, 2), ("A-203", "EUMB", 9, 4), ("A-204", "INSP", 14, 4), ("A-205", "RADB", 4, 4)]


def day(n):
    return (MONDAY + timedelta(n)).isoformat()


def test_the_simulation_follows_the_order_of_the_plan():
    tables = {
        "people": [{"id": i, "hours_per_week": h, "cost_per_hour": 22} for i, (h, _) in STAFF.items()],
        "abilities": [{"person": i, "step": s} for i, (_, steps) in STAFF.items() for s in steps.split()],
        "absences": [{"person": "4", "first_day": day(3), "last_day": day(8)}],
        "shifts": [{"id": "d", "start": "08:00", "end": "17:00", "break_minutes": 60}],
        "steps": [{"id": s, "places": n} for s, n in (("ANN", 1), ("MECH", 2), ("RAD", 1), ("ELEK", 1))],
        "products": [{"id": p} for p in WORK],
        "work": [{"product": p, "step": s, "position": i, "minutes": m} for p, x in WORK.items() for i, (s, m) in enumerate(x.items())],
        "contents": [{"product": "EUMB", "item": "motor", "quantity": 1}],
        "parts": [{"id": "motor", "in_stock": 7}],
        "demand": [{"id": i, "product": p, "quantity": q, "due": day(d)} for i, p, q, d in JOBS]}
    problem, _ = work_plan({k: clean(k, v).rows for k, v in tables.items()}, PlanSettings(first_day=MONDAY, days=5), ZoneInfo("Europe/Berlin"))
    tested = plan_and_test(problem, 12)
    found = {c.name: c.result for c in tested.checks}
    assert found["Keeps every rule"] == found["Behaves sensibly"] == found["Works when nothing goes wrong"] == "passed"
    assert 2 <= tested.raw["plan"]["missing"] <= 8  # two motor kits are missing, and the electrician is short of time
