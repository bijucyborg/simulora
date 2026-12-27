import random
from datetime import date

import pytest

from packs.shift_planning.schema import (
    Assignment,
    Component,
    Kit,
    Order,
    Rules,
    Scenario,
    Shift,
    Station,
    Step,
    Worker,
)
from packs.shift_planning.solve import solve
from packs.shift_planning.validate import validate
from packs.shift_planning.verify import verify

DAY = Shift(id="day", name="Day", start_minute=480, duration_minutes=480)
LATE = Shift(id="late", name="Late", start_minute=960, duration_minutes=480)


def scenario(**changes) -> Scenario:
    base = dict(
        start_date=date(2027, 1, 4), days=1, shifts=[DAY], stations=[Station(id="pack", name="Pack", seats=9)],
        workers=[Worker(id="a", name="A", skills=["pack"], hourly_cost_cents=2000)],
        kits=[Kit(id="k", name="Kit", steps=[Step(station_id="pack", minutes_per_unit=10)])],
        orders=[Order(id="o", kit_id="k", quantity=48, due_day=0)],
        rules=Rules(fairness_cents_per_hour=0),
    )
    return Scenario(**{**base, **changes})


def people(n, **kw):
    return [Worker(**{**dict(id=f"w{i}", name=f"W{i}", skills=["pack"], hourly_cost_cents=2000), **kw})
            for i in range(n)]


def checked(s, **kw):
    plan = solve(s, time_limit=5, **kw)
    assert plan.status != "no_solution"
    assert verify(s, plan) == []
    return plan


def test_one_person_exactly_fills_the_day():
    plan = checked(scenario())
    assert (plan.status, plan.unmet_units, plan.labour_cost_cents) == ("optimal", 0, 16000)


def test_one_unit_more_than_capacity_is_unmet():
    assert checked(scenario(orders=[Order(id="o", kit_id="k", quantity=49, due_day=0)])).unmet_units == 1


def test_cheapest_people_are_chosen():
    s = scenario(workers=[Worker(id=i, name=i, skills=["pack"], hourly_cost_cents=c)
                          for i, c in (("dear", 3000), ("cheap", 1000), ("mid", 2000))],
                 orders=[Order(id="o", kit_id="k", quantity=96, due_day=0)])
    plan = checked(s)
    assert {a.worker_id for a in plan.assignments} == {"cheap", "mid"}
    assert plan.labour_cost_cents == 24000


def test_rest_rule_blocks_late_then_early():
    # Late ends at midnight and Day starts at 08:00: 8 hours of rest, below 11.
    late_then_day = dict(days=2, shifts=[DAY, LATE], orders=[Order(id="o", kit_id="k", quantity=96, due_day=1)])
    plan = checked(scenario(**late_then_day))
    assert plan.unmet_units == 0
    chosen = {a.day: a.shift_id for a in plan.assignments}
    assert (chosen[0], chosen[1]) != ("late", "day")


def test_seats_are_shared_by_overlapping_shifts():
    mid = Shift(id="mid", name="Mid", start_minute=720, duration_minutes=480)
    s = scenario(shifts=[DAY, mid], stations=[Station(id="pack", name="Pack", seats=1)], workers=people(2),
                 orders=[Order(id="o", kit_id="k", quantity=96, due_day=0)])
    plan = checked(s)
    assert plan.unmet_units == 48
    assert plan.advice[0].rule == "seats" and plan.advice[0].extra_units == 48


def test_weekly_hours_limit_and_its_advice():
    s = scenario(days=5, workers=people(1, max_weekly_minutes=960),
                 orders=[Order(id="o", kit_id="k", quantity=240, due_day=4)])
    plan = checked(s)
    assert len(plan.assignments) == 2 and plan.unmet_units == 144
    assert [a.rule for a in plan.advice] == ["weekly_hours"]


def test_components_are_finished_a_day_earlier():
    inner = Kit(id="inner", name="Inner", steps=[Step(station_id="pack", minutes_per_unit=10)])
    outer = Kit(id="outer", name="Outer", steps=[Step(station_id="pack", minutes_per_unit=10)],
                components=[Component(kit_id="inner", quantity=2)])
    base = dict(kits=[inner, outer], workers=people(3))
    one_day = checked(scenario(**base, orders=[Order(id="o", kit_id="outer", quantity=10, due_day=0)]))
    assert one_day.unmet_units == 10
    two_days = checked(scenario(**base, days=2, orders=[Order(id="o", kit_id="outer", quantity=10, due_day=1)]))
    assert two_days.unmet_units == 0
    stocked = inner.model_copy(update={"initial_stock": 20})
    assert checked(scenario(kits=[stocked, outer], workers=people(3),
                            orders=[Order(id="o", kit_id="outer", quantity=10, due_day=0)])).unmet_units == 0


def test_later_station_is_not_staffed_before_the_work_reaches_it():
    """Regression: per-day planning let sealing be staffed before anything was packed."""
    s = scenario(shifts=[DAY, LATE], stations=[Station(id="pack", name="P", seats=1), Station(id="seal", name="S", seats=1)],
                 workers=[Worker(id="p", name="P", skills=["pack"], hourly_cost_cents=2000),
                          Worker(id="q", name="Q", skills=["seal"], hourly_cost_cents=2000)],
                 kits=[Kit(id="k", name="Kit", steps=[Step(station_id="pack", minutes_per_unit=10),
                                                      Step(station_id="seal", minutes_per_unit=10)])])
    plan = checked(s)
    order = {"day": 0, "late": 1}
    at = {a.station_id: order[a.shift_id] for a in plan.assignments}
    assert plan.unmet_units == 0 and at["seal"] >= at["pack"]
    swap = {"pack": "late", "seal": "day"}
    wrong = plan.model_copy(update={
        "assignments": [a.model_copy(update={"shift_id": swap[a.station_id]}) for a in plan.assignments],
        "production": [x.model_copy(update={"shift_id": swap[x.station_id]}) for x in plan.production]})
    assert any("reaches seal before pack" in e for e in verify(s, wrong))


def test_verifier_catches_tampering():
    s = scenario(days=2, shifts=[DAY, LATE], stations=[Station(id="pack", name="Pack", seats=1)],
                 workers=[*people(2), Worker(id="new", name="New", skills=[], hourly_cost_cents=2000)],
                 orders=[Order(id="o", kit_id="k", quantity=96, due_day=1)])
    good = checked(s)

    def broken(**kw):
        return " ".join(verify(s, good.model_copy(update=kw)))

    def at(worker, day, shift="day"):
        return Assignment(worker_id=worker, day=day, shift_id=shift, station_id="pack")

    assert "more work" in broken(assignments=[])
    assert "not trained" in broken(assignments=[at("new", 0)])
    assert "overcrowded" in broken(assignments=[at("w0", 0), at("w1", 0)])
    assert "two shifts" in broken(assignments=[at("w0", 0), at("w0", 0, "late")])
    assert "rests too little" in broken(assignments=[at("w0", 0, "late"), at("w0", 1)])
    assert "short" in broken(production=[])
    assert "labour cost" in broken(labour_cost_cents=1)
    assert "unmet total" in broken(unmet_units=5)


def test_validation_messages():
    s = scenario(orders=[Order(id="o", kit_id="ghost", quantity=1, due_day=5)],
                 kits=[Kit(id="k", name="Kit", steps=[Step(station_id="seal", minutes_per_unit=1)],
                           components=[Component(kit_id="k", quantity=1)])])
    text = " ".join(validate(s))
    for part in ("'seal', which does not exist", "'ghost'", "after the 1-day plan", "loop"):
        assert part in text
    with pytest.raises(ValueError):
        solve(s)


@pytest.mark.parametrize("seed", range(12))
def test_random_plans_obey_every_rule(seed):
    r = random.Random(seed)
    stations = [Station(id=f"s{i}", name=f"S{i}", seats=r.randint(1, 4)) for i in range(3)]
    kits = [Kit(id=f"k{i}", name=f"K{i}", initial_stock=r.choice([0, 0, 15]),
                steps=[Step(station_id=st.id, minutes_per_unit=r.choice([0.7, 2.5, 6, 11.35]))
                       for st in r.sample(stations, r.randint(1, 3))]) for i in range(3)]
    kits[2].components = [Component(kit_id="k0", quantity=r.randint(1, 3))]
    days = r.randint(3, 9)
    s = Scenario(
        start_date=date(2027, 1, 4), days=days, stations=stations, kits=kits,
        shifts=[DAY, Shift(id="mid", name="Mid", start_minute=780, duration_minutes=480, break_minutes=30),
                Shift(id="night", name="Night", start_minute=1320, duration_minutes=480, break_minutes=45)],
        workers=[Worker(id=f"w{i}", name=f"W{i}", hourly_cost_cents=r.randint(1500, 3500),
                        skills=[st.id for st in r.sample(stations, r.randint(1, 3))],
                        max_weekly_minutes=r.choice([1200, 2400]),
                        unavailable_days=r.sample(range(days), r.randint(0, 2))) for i in range(6)]
        + [Worker(id="all", name="All", hourly_cost_cents=4000, skills=[st.id for st in stations])],
        orders=[Order(id=f"o{i}", kit_id=r.choice(kits).id, quantity=r.randint(20, 300), due_day=r.randrange(days))
                for i in range(5)],
        rules=Rules(min_rest_minutes=660, max_days_per_week=r.randint(3, 5)),
    )
    plan = solve(s, time_limit=3, workers=1, advise=False)
    assert plan.status != "no_solution"
    assert verify(s, plan) == []
