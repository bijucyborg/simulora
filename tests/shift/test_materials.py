"""Purchased parts limit what can be packed."""
import random

import pytest

from packs.shift_planning.report import figures
from packs.shift_planning.schema import Scenario
from packs.shift_planning.shortages import shortages
from packs.shift_planning.simulate import Settings, simulate
from packs.shift_planning.solve import solve
from packs.shift_planning.validate import validate
from packs.shift_planning.verify import verify


def scenario(on_hand=30, receipts=(), quantity=60, due=2, **kit):
    return Scenario.model_validate({
        "start_date": "2027-01-04", "days": 3,
        "shifts": [{"id": "day", "name": "Day", "start_minute": 480, "duration_minutes": 480}],
        "stations": [{"id": "pack", "name": "Pack", "seats": 3}],
        "workers": [{"id": f"w{i}", "name": f"W{i}", "skills": ["pack"], "hourly_cost_cents": 2000} for i in range(3)],
        "materials": [{"id": "soap", "name": "bars of soap", "on_hand": on_hand,
                       "receipts": [{"day": d, "quantity": q} for d, q in receipts]}],
        "kits": [{"id": "k", "name": "Kit", "steps": [{"station_id": "pack", "minutes_per_unit": 5}],
                  "materials": [{"material_id": "soap", "quantity": 2}], **kit}],
        "orders": [{"id": "o", "kit_id": "k", "quantity": quantity, "due_day": due}]})


@pytest.mark.parametrize(("on_hand", "receipts", "due", "made"), [
    (30, [], 2, 15), (31, [], 2, 15), (120, [], 2, 60), (0, [(2, 200)], 2, 60), (0, [(2, 200)], 1, 0),
    (20, [(1, 40), (2, 400)], 1, 30)])
def test_known_answers(on_hand, receipts, due, made):
    s = scenario(on_hand, receipts, due=due)
    plan = solve(s, time_limit=3)
    assert verify(s, plan) == [] and plan.orders[0].completed == made
    if made < 60:
        assert "materials" in {a.rule for a in plan.advice}
        assert any(f.label == "Missing parts" for f in figures(s, plan, None))


def test_finished_stock_needs_no_parts():
    s = scenario(on_hand=0, initial_stock=10)
    assert solve(s, time_limit=2).orders[0].completed == 10
    assert [(x.missing, x.day) for x in shortages(s)] == [(100, 2)]


def test_checker_catches_parts_used_before_they_arrive():
    s = scenario(on_hand=0, receipts=[(2, 120)])
    plan = solve(scenario(on_hand=120), time_limit=2)
    for p in plan.production:
        p.day = 0
    assert any("before enough has arrived" in e for e in verify(s, plan))


def test_simulation_waits_for_the_delivery():
    s = scenario(on_hand=0, receipts=[(2, 120)])
    plan = solve(s, time_limit=2)
    calm = Settings(runs=5, absence_rate=0, variability=0)
    assert simulate(s, plan, calm).all_on_time == 1
    late = s.model_copy(deep=True)
    late.materials[0].receipts = []
    assert simulate(late, plan, calm).all_on_time == 0


def test_mistakes_are_named():
    s = scenario(receipts=[(3, 5)])
    s.kits[0].materials[0].material_id = "foam"
    assert len([p for p in validate(s) if "foam" in p or "after the 3-day plan" in p]) == 2


def test_random_cases():
    rng = random.Random(4)
    for _ in range(12):
        s = scenario(rng.randrange(0, 150), [(rng.randrange(3), rng.randrange(1, 80)) for _ in range(2)],
                     quantity=rng.randrange(10, 90), due=rng.randrange(3), initial_stock=rng.randrange(0, 20))
        plan = solve(s, time_limit=1, advise=False)
        assert verify(s, plan) == []
        supply = s.kits[0].initial_stock + (s.materials[0].on_hand + sum(
            r.quantity for r in s.materials[0].receipts if r.day <= s.orders[0].due_day)) // 2
        assert plan.orders[0].completed <= min(s.orders[0].quantity, supply)
