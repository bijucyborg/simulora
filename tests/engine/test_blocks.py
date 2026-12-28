"""Building blocks on their own and together. Every plan goes through the separate check."""
import random
import re
from pathlib import Path

import pytest

from blocks import BLOCKS
from engine.problem import Plan, Problem, validate
from engine.solve import solve
from engine.verify import checked, verify

DAY = {"id": "day", "name": "Day", "start_minute": 480, "duration_minutes": 480}
NIGHT = {"id": "night", "name": "Night", "start_minute": 1320, "duration_minutes": 480}


def person(i, **kw):
    return {"id": f"p{i}", "name": f"P{i}", "skills": ["ward"], "hourly_cost_cents": 2000, **kw}


def problem(days=1, shifts=(DAY,), aim=0, extra=0, **blocks) -> Problem:
    return Problem.model_validate({"frame": {"start_date": "2027-01-04", "days": days, "shifts": list(shifts)},
                                   "aims": {"on_time_percent": aim, "extra_cost_percent": extra}, "blocks": blocks})


def rota(people=4, needs=None, days=2, rules=(), **kw):
    ward = {"people": [person(i) for i in range(people)], "places": [{"id": "ward", "name": "Ward", "seats": 9}],
            "needs": needs or [{"id": "cover", "place_id": "ward", "people": 2}]}
    return problem(days=days, people=ward, rules={"rules": list(rules)}, **kw)


def planned(p, **kw) -> Plan:
    plan = solve(p, **{"time_limit": 4, "workers": 2, **kw})
    assert plan.status != "no_solution" and verify(p, plan) == []
    assert Plan.model_validate_json(plan.model_dump_json()) == plan and Problem.model_validate_json(p.model_dump_json()) == p
    return plan


def works(plan):
    return {(a.person_id, a.day, a.shift_id) for a in plan.parts["people"].assignments}


def test_rota_without_any_flow_of_work():
    plan = planned(rota())
    assert (plan.missing, plan.cost_cents, len(works(plan))) == (0, 4 * 16000, 4)
    short = planned(rota(people=1))
    assert short.missing == 2 and {g.missing for g in short.parts["people"].gaps} == {1}


def test_machines_need_no_people():
    flow = {"steps": [{"id": "saw", "name": "Saw", "minutes_per_shift": 100}], "demand": [
        {"id": "o", "product_id": "p", "quantity": 25, "due_day": 1}],
        "products": [{"id": "p", "name": "P", "route": [{"step_id": "saw", "minutes_per_unit": 10}]}]}
    plan = planned(problem(days=2, flow=flow))
    assert plan.missing == 5 and plan.cost_cents == 0


@pytest.mark.parametrize("rule, holds", [
    ({"kind": "never", "people": ["p0"], "days": [0]}, lambda w: not any(p == "p0" and d == 0 for p, d, _ in w)),
    ({"kind": "at_most", "people": ["p0", "p1"], "count": 0}, lambda w: {p for p, _, _ in w} == {"p2", "p3"}),
    ({"kind": "at_least", "people": ["p3"], "count": 2}, lambda w: sum(p == "p3" for p, _, _ in w) == 2),
    ({"kind": "together", "people": ["p0", "p1"]}, lambda w: {(d, s) for p, d, s in w if p == "p0"} == {(d, s) for p, d, s in w if p == "p1"}),
    ({"kind": "apart", "people": ["p0", "p1", "p2"]}, lambda w: all(sum(p != "p3" for p, d, _ in w if d == day) <= 1 for day in (0, 1)))])
def test_extra_rules(rule, holds):
    p = rota(rules=[{"id": "r", **rule}])
    assert holds(works(planned(p)))
    # The same plan is refused as soon as it breaks the rule.
    free = planned(rota())
    for seed in range(40):
        everyone = random.Random(seed).sample([(i, d) for i in range(4) for d in (0, 1)], 4)
        plan = free.model_copy(deep=True)
        for a, (i, d) in zip(plan.parts["people"].assignments, everyone, strict=True):
            a.person_id, a.day = f"p{i}", d
        assert ("the rule 'r' is broken" in verify(p, plan)) == (not holds(works(plan)))


def test_impossible_rules_get_a_reason():
    p = rota(people=2, rules=[{"id": "Ana works", "kind": "at_least", "people": ["p0"], "count": 1},
                              {"id": "Ana is away", "kind": "never", "people": ["p0"]}])
    plan = solve(p, time_limit=2, workers=2)
    assert plan.status == "no_solution"
    assert {a.rule for a in plan.advice} == {"rules.Ana works", "rules.Ana is away"}


def test_mistakes_are_named():
    p = rota(rules=[{"id": "r", "kind": "apart", "people": ["p0"]}, {"id": "s", "kind": "never", "people": ["ghost"], "shift_ids": ["x"]}],
             needs=[{"id": "cover", "place_id": "moon", "people": 1, "days": [7]}])
    text = " ".join(validate(p))
    for part in ("at least two people", "'ghost'", "'x'", "'moon'", "day 8"):
        assert part in text
    with pytest.raises(ValueError, match="Unknown building blocks: magic"):
        problem(magic={})
    assert "Extra rules need people" in " ".join(validate(problem(rules={"rules": [{"id": "r", "kind": "never", "days": [0]}]})))


def _random(seed) -> Problem:
    r = random.Random(seed)
    steps, days = ["s0", "s1", "s2"], r.randint(2, 6)
    blocks = {
        "people": {"places": [{"id": s, "name": s, "seats": r.randint(1, 3)} for s in steps], "min_rest_minutes": 660,
                   "people": [person(i, skills=r.sample(steps, r.randint(1, 3)), hourly_cost_cents=r.randint(1500, 3500),
                                     unavailable_days=r.sample(range(days), r.randint(0, 1))) for i in range(6)],
                   "needs": [{"id": "n", "place_id": r.choice(steps), "people": 1, "shift_ids": ["day"]}] if r.random() < 0.5 else []},
        "rules": {"rules": [{"id": f"r{i}", "kind": kind, "people": r.sample([f"p{j}" for j in range(6)], 2), "count": r.randint(1, 4),
                             "shift_ids": r.choice([[], ["night"]])}
                            for i, kind in enumerate(r.sample(["at_most", "together", "apart", "never"], 2))]}}
    if r.random() < 0.8:
        blocks["flow"] = {
            "spare_percent": r.choice([0, 20]), "steps": [{"id": s, "name": s, "minutes_per_shift": r.choice([0, 0, 200])} for s in steps],
            "products": [{"id": f"k{i}", "name": f"K{i}", "in_stock": r.choice([0, 10]), "uses": [{"part_id": "x", "quantity": 1}],
                          "contains": [{"product_id": "k0", "quantity": 2}] if i == 2 else [],
                          "route": [{"step_id": s, "minutes_per_unit": r.choice([0.7, 6, 10 / 3])} for s in r.sample(steps, 2)]}
                         for i in range(3)],
            "demand": [{"id": f"o{i}", "product_id": f"k{r.randrange(3)}", "quantity": r.randint(5, 80), "due_day": r.randrange(days)}
                       for i in range(4)]}
        blocks["stock"] = {"parts": [{"id": "x", "name": "X", "on_hand": r.randint(0, 200),
                                      "deliveries": [{"day": r.randrange(days), "quantity": 50}]}]}
    return problem(days=days, shifts=(DAY, NIGHT), aim=r.choice([0, 80]), extra=10, **blocks)


@pytest.mark.parametrize("seed", range(10))
def test_random_combinations_keep_every_rule(seed):
    p = _random(seed)
    if missing := [x for x in validate(p) if "Nobody is trained" not in x]:
        raise AssertionError(missing)
    if not validate(p):
        plan = planned(p, time_limit=2, workers=1, advise=False)
        assert all(n >= 0 for _, n in checked(p, plan))


def test_the_checker_catches_tampering():
    p = next(q for q in map(_random, range(20)) if "flow" in q.blocks and not validate(q))
    good = planned(p, time_limit=2, advise=False)

    def broken(change) -> str:
        plan = good.model_copy(deep=True)
        change(plan.parts)
        return " ".join(verify(p, plan))

    assert "more work than it has people" in broken(lambda x: x["people"].assignments.clear())
    assert "short" in broken(lambda x: x["flow"].made.clear())
    assert "total cost" in broken(lambda x: setattr(x["people"], "cost_cents", 1))


def test_a_wrong_total_is_caught():
    p = rota(people=1)
    assert "total of what is missing" in " ".join(verify(p, planned(p).model_copy(update={"missing": 1})))


def test_the_engine_names_no_block():
    """Adding a block must need no change to the engine, and blocks must not import each other."""
    root = Path(__file__).parents[2] / "backend"
    for path in (root / "engine").glob("*.py"):
        assert not re.search(rf"[\"'.]({'|'.join(BLOCKS)})[\"' ]", path.read_text()), path
    for name in BLOCKS:
        for path in (root / "blocks" / name).glob("*.py"):
            text = path.read_text()
            assert not re.search(r"^from blocks", text, re.MULTILINE), path
            assert path.name != "verify.py" or "contribute" not in text.split('"""', 2)[2 if text.startswith('"""') else 0], path
