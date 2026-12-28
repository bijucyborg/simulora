import random

import pytest

from engine.standalone import Process, test_process, waits
from sim.process import Breakdowns, Job, Staff, run


def desk(places=1, per_hour=8.0, **kw) -> Process:
    return Process.model_validate({
        "opens": 0, "closes": 1440 * 3, "points": [{"id": "d", "name": "Desk", "places": places, **kw}],
        "kinds": [{"id": "c", "route": [{"point_id": "d", "minutes": 5}]}],
        "arrivals": [{"kind_id": "c", "start_minute": 0, "end_minute": 1440 * 3, "per_hour": per_hour}]})


def test_queue_agrees_with_theory():
    busy = 8 / 60 * 5
    expected = 8 / 60 * 25 * (1 + 0.5**2) / (2 * (1 - busy))  # Pollaczek-Khinchine
    found = waits(desk(), days=40)
    assert abs(found["mean"] - expected) < 2 * found["error"]


def test_breakdowns_cost_the_expected_share_of_time():
    jobs = [Job(id=str(i), route=(("a", 10),)) for i in range(20_000)]
    out = run(jobs, [Staff("a", 0, 100_000)], rng=random.Random(3), breakdowns=[Breakdowns("a", 90, 10)])
    assert len(out.finished) * 10 / 100_000 == pytest.approx(0.9, abs=0.01)
    assert out.busy["a"] == pytest.approx(90_000, rel=0.01)
    assert waits(desk(stops_every_minutes=200, stops_for_minutes=30), days=20)["mean"] > waits(desk(), days=20)["mean"]


def test_shared_equipment_is_used_by_one_at_a_time():
    jobs = [Job(id="x", route=(("a", 30),)), Job(id="y", route=(("b", 30),))]
    staff = [Staff("a", 0, 100), Staff("b", 0, 100)]
    assert sorted(run(jobs, staff, rng=random.Random(1)).finished.values()) == [30, 30]
    one = run(jobs, staff, rng=random.Random(1), shared=[(("a", "b"), 1)])
    assert sorted(one.finished.values()) == [30, 60] and sorted(one.waited.values()) == [0, 30]
    late = run(jobs, [Staff("a", 0, 100), Staff("b", 0, 20), Staff("b", 40, 90)], rng=random.Random(1), shared=[(("a", "b"), 1)])
    assert sorted(late.finished.values()) == [30, 70]  # went home before the equipment was free


def test_a_process_is_tested_as_well():
    assert test_process(desk(places=2)).ok and not test_process(desk(places=0)).ok
    with pytest.raises(ValueError, match="no point till"):
        Process.model_validate(desk().model_dump() | {"shared": [{"name": "terminal", "quantity": 1, "point_ids": ["till"]}]})
