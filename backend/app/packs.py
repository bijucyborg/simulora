"""The solver packs the service can run."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from pydantic import BaseModel

from packs.load_planning import schema as load_schema
from packs.load_planning.demo import data as load_demo
from packs.load_planning.simulate import simulate as load_simulate
from packs.load_planning.solve import solve as load_solve
from packs.load_planning.validate import validate as load_validate
from packs.load_planning.verify import verify as load_verify
from packs.shift_planning import schema as shift_schema
from packs.shift_planning.demo import data as shift_demo
from packs.shift_planning.simulate import simulate as shift_simulate
from packs.shift_planning.solve import solve as shift_solve
from packs.shift_planning.validate import validate as shift_validate
from packs.shift_planning.verify import verify as shift_verify


@dataclass(frozen=True)
class Pack:
    title: str
    scenario: type[BaseModel]
    validate: Callable
    solve: Callable
    verify: Callable
    simulate: Callable
    has_plan: Callable  # is there anything to stress-test?
    demo: Callable
    questions: list[str]


PACKS: dict[str, Pack] = {
    "load_planning": Pack(
        "Load planning", load_schema.Scenario, load_validate, load_solve, load_verify, load_simulate,
        lambda plan: bool(plan.containers), load_demo.scenario, load_demo.QUESTIONS),
    "shift_planning": Pack(
        "Shift planning", shift_schema.Scenario, shift_validate, shift_solve, shift_verify, shift_simulate,
        lambda plan: plan.status != "no_solution", shift_demo.scenario, shift_demo.QUESTIONS),
}


def execute(pack_name: str, scenario: dict) -> dict:
    """Solve, check and stress-test. Blocking: call it from a thread."""
    pack = PACKS[pack_name]
    s = pack.scenario.model_validate(scenario)
    plan = pack.solve(s)
    if plan.status != "no_solution" and (errors := pack.verify(s, plan)):
        raise RuntimeError(f"The plan broke its own rules: {errors[:5]}")
    reliability = pack.simulate(s, plan).model_dump(mode="json") if pack.has_plan(plan) else None
    return {"plan": plan.model_dump(mode="json"), "reliability": reliability}
