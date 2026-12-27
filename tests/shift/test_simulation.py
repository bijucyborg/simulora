import random

import pytest

from packs.shift_planning.demo.data import scenario as demo
from packs.shift_planning.simulate import Settings, simulate
from packs.shift_planning.solve import solve
from packs.shift_planning.validate import validate
from packs.shift_planning.verify import verify
from sim.process import Job, Staff, run


def test_queue_matches_pollaczek_khinchine():
    """One server, random arrivals: the average queue has a known formula."""
    rng, t, jobs = random.Random(5), 0.0, []
    load, cv = 0.6, 0.5
    for i in range(40_000):
        t += rng.expovariate(load / 10)
        jobs.append(Job(id=str(i), route=(("s", 10),), release=t))
    result = run(jobs, [Staff("s", 0, t)], rng=rng, variability=cv)
    expected = load**2 * (1 + cv**2) / (2 * (1 - load))
    assert result.mean_queue["s"] == pytest.approx(expected, rel=0.06)
    assert result.busy["s"] / result.staffed["s"] == pytest.approx(load, rel=0.02)


def test_unfinished_work_passes_to_the_next_shift():
    job = [Job(id="j", route=(("a", 90),))]
    result = run(job, [Staff("a", 0, 60), Staff("a", 100, 200)], rng=random.Random(1))
    assert result.finished["j"] == pytest.approx(130)


def test_breaks_slow_work_down():
    result = run([Job(id="j", route=(("a", 60),))], [Staff("a", 0, 480, 0.5)], rng=random.Random(1))
    assert result.finished["j"] == pytest.approx(120)


def test_job_waits_for_its_parts():
    jobs = [Job(id="box", route=(("a", 10),), needs=(("part", 2),), priority=0),
            Job(id="part", route=(("a", 30),), yields=(("part", 2),), priority=1)]
    result = run(jobs, [Staff("a", 0, 100)], rng=random.Random(1))
    assert (result.finished["part"], result.finished["box"]) == (30, 40)


@pytest.fixture(scope="module")
def planned():
    s = demo()
    assert validate(s) == []
    plan = solve(s, time_limit=12, workers=2)
    assert verify(s, plan) == []
    return s, plan


def test_demo_completes_every_order(planned):
    assert planned[1].unmet_units == 0


def test_demo_reliability(planned):
    s, plan = planned
    calm = simulate(s, plan, Settings(runs=1, absence_rate=0, variability=0))
    usual = simulate(s, plan, Settings(runs=60))
    rough = simulate(s, plan, Settings(runs=60, absence_rate=0.3))
    assert calm.all_on_time == 1
    assert rough.all_on_time <= usual.all_on_time <= 1
    assert rough.all_on_time < 0.5
    assert usual == simulate(s, plan, Settings(runs=60))
    assert all(0 < x.busy_share <= 1.0001 for x in usual.stations)
    print(usual)
