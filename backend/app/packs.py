"""The solver packs the service can run."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from pydantic import BaseModel

from packs.load_planning import schema as load_schema
from packs.load_planning.assumptions import assumptions as load_assumptions
from packs.load_planning.demo import data as load_demo
from packs.load_planning.report import CAUTION as LOAD_CAUTION
from packs.load_planning.report import COMPARISON_NOTE as LOAD_NOTE
from packs.load_planning.report import figures as load_figures
from packs.load_planning.simulate import Settings as LoadSettings
from packs.load_planning.simulate import simulate as load_simulate
from packs.load_planning.solve import solve as load_solve
from packs.load_planning.validate import validate as load_validate
from packs.load_planning.verify import verify as load_verify
from packs.shift_planning import schema as shift_schema
from packs.shift_planning.assumptions import assumptions as shift_assumptions
from packs.shift_planning.demo import data as shift_demo
from packs.shift_planning.report import CAUTION as SHIFT_CAUTION
from packs.shift_planning.report import COMPARISON_NOTE as SHIFT_NOTE
from packs.shift_planning.report import figures as shift_figures
from packs.shift_planning.simulate import Settings as ShiftSettings
from packs.shift_planning.simulate import simulate as shift_simulate
from packs.shift_planning.solve import solve as shift_solve
from packs.shift_planning.validate import validate as shift_validate
from packs.shift_planning.verify import verify as shift_verify


@dataclass(frozen=True)
class Pack:
    title: str
    about: str
    scenario: type[BaseModel]
    plan: type[BaseModel]
    validate: Callable
    solve: Callable
    verify: Callable
    simulate: Callable
    simulation: type[BaseModel]
    figures: Callable
    comparison_note: str  # for the assistant: how much two plans differ by chance
    caution: str  # the same for people
    assumptions: Callable
    has_plan: Callable  # is there anything to stress-test?
    demo: Callable
    questions: list[str]


PACKS: dict[str, Pack] = {
    "load_planning": Pack(
        "Load planning",
        "Cartons onto pallets, pallets into containers, containers onto truck, rail or vessel departures.",
        load_schema.Scenario, load_schema.Plan, load_validate, load_solve, load_verify, load_simulate,
        LoadSettings, load_figures, LOAD_NOTE, LOAD_CAUTION, load_assumptions,
        lambda plan: bool(plan.containers), load_demo.scenario, load_demo.QUESTIONS),
    "shift_planning": Pack(
        "Shift planning",
        "Who works which shift at which station so that kits are packed on time.",
        shift_schema.Scenario, shift_schema.Plan, shift_validate, shift_solve, shift_verify, shift_simulate,
        ShiftSettings, shift_figures, SHIFT_NOTE, SHIFT_CAUTION, shift_assumptions,
        lambda plan: plan.status != "no_solution", shift_demo.scenario, shift_demo.QUESTIONS),
}


def execute(pack_name: str, scenario: dict, simulation: dict | None = None, plan: dict | None = None) -> dict:
    """Solve, check and stress-test; with `plan`, only stress-test it. Blocking: call it from a thread."""
    pack = PACKS[pack_name]
    s = pack.scenario.model_validate(scenario)
    result = pack.solve(s) if plan is None else pack.plan.model_validate(plan)
    if result.status != "no_solution" and (errors := pack.verify(s, result)):
        raise RuntimeError(f"The plan broke its own rules: {errors[:5]}")
    settings = pack.simulation.model_validate(simulation or {})
    reliability = pack.simulate(s, result, settings) if pack.has_plan(result) else None
    return {
        "plan": result.model_dump(mode="json"),
        "reliability": reliability.model_dump(mode="json") if reliability else None,
        "figures": [f.model_dump(mode="json") for f in pack.figures(s, result, reliability)],
    }
