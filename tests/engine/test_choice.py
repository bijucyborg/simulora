"""The simulation chooses between plans, and every plan is tested."""
import pytest

from engine import check, simulate
from engine import solve as solving
from engine.problem import Problem
from engine.simulate import Settings
from engine.solve import solve
from engine.verify import verify
from packs.shift_planning import simulate as old
from packs.shift_planning.convert import to_plan, to_problem
from packs.shift_planning.demo.data import scenario as demo
from packs.shift_planning.solve import solve as plan_shifts


def desk(aim, extra, people=6) -> Problem:
    """Three jobs a day keep one person busy. One more person is a safeguard against absences."""
    return Problem.model_validate({
        "frame": {"start_date": "2027-01-04", "days": 5, "shifts": [{"id": "d", "name": "Day", "start_minute": 480, "duration_minutes": 480}]},
        "aims": {"on_time_percent": aim, "extra_cost_percent": extra},
        "blocks": {"people": {"people": [{"id": f"p{i}", "name": f"P{i}", "skills": ["desk"], "hourly_cost_cents": 2000} for i in range(people)],
                              "places": [{"id": "desk", "name": "Desk", "seats": 3}]},
                   "flow": {"steps": [{"id": "desk", "name": "Desk"}],
                            "products": [{"id": "j", "name": "Job", "route": [{"step_id": "desk", "minutes_per_unit": 100}]}],
                            "demand": [{"id": f"o{d}", "product_id": "j", "quantity": 3, "due_day": d} for d in range(5)]}}})


ROUGH = Settings(absence_rate=0.2, batch_size=1)


def test_more_is_only_spent_when_it_helps():
    plans = {k: solve(desk(*k), time_limit=6, workers=2, settings=ROUGH) for k in ((0, 100), (90, 0), (90, 100))}
    assert all(verify(desk(*k), x) == [] for k, x in plans.items())
    cheap, tied, sturdy = plans.values()
    assert cheap.cost_cents == tied.cost_cents == cheap.least_cost_cents and cheap.choice.tried == 1
    assert cheap.cost_cents < sturdy.cost_cents <= 2 * cheap.cost_cents
    held = [simulate.simulate(desk(90, 100), x, ROUGH).all_well for x in (cheap, sturdy)]
    assert held[0] < 0.6 and held[1] > 0.85  # these runs had no part in the choice


def hurried(monkeypatch, hurry):
    """Searches number `hurry` stop at the first plan they find, as on a busy computer."""
    make, calls = solving._solver, []

    def solver(*args):
        calls.append(0)
        out = make(*args)
        out.parameters.stop_after_first_solution = len(calls) in hurry
        out.parameters.num_workers = 1
        if len(calls) in hurry:
            out.parameters.cp_model_presolve = False
        return out
    monkeypatch.setattr(solving, "_solver", solver)


def test_a_search_cut_short_does_not_claim_that_work_is_impossible(monkeypatch):
    s = demo()
    hurried(monkeypatch, {1})
    plan = plan_shifts(s, time_limit=10, workers=1, advise=False)
    assert plan.unmet_units == 0 and verify(to_problem(s), to_plan(s, plan)) == []
    hurried(monkeypatch, {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20})
    plan = plan_shifts(s, time_limit=2, workers=1)
    assert plan.unmet_units > 0 and [a.rule for a in plan.advice] == ["time"]  # no rule is blamed without proof


@pytest.fixture(scope="module")
def shifts():
    s = demo()
    return s, plan_shifts(s, time_limit=12, workers=2)


def test_old_and_new_simulation_agree(shifts):
    s, plan = shifts
    a = old.simulate(s, plan, old.Settings(runs=20))
    b = simulate.simulate(to_problem(s), to_plan(s, plan), Settings(runs=20))
    assert (a.all_on_time, a.order_on_time, a.bottleneck) == (b.all_well, b.each, b.bottleneck)


def results(p, plan, all_well=0.9):
    return {c.name: c.result for c in check.test(p, plan, all_well, Settings())}


def test_a_good_plan_passes(shifts):
    s, plan = shifts
    found = results(to_problem(s), to_plan(s, plan))
    assert found.pop("Matches the past") == "unsure" and set(found.values()) == {"passed"}


def test_wrong_models_and_plans_are_caught(shifts, monkeypatch):
    s, plan = shifts
    p, whole = to_problem(s), to_plan(s, plan)
    lazy = whole.model_copy(deep=True)
    lazy.parts["people"].assignments = lazy.parts["people"].assignments[::2]
    found = results(p, lazy, 0.3)
    assert found["Keeps every rule"] == found["Works when nothing goes wrong"] == "failed" and found["Holds up in real life"] == "unsure"
    # A model in which more work leaves less undone.
    answers = iter([(5, 5), (2, 2), (0, 0)])
    monkeypatch.setattr(check, "least_missing", lambda p: next(answers))
    assert check.behaves(p).result == "failed"
