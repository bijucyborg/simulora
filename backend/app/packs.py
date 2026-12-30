"""The solver packs the service can run."""
from __future__ import annotations

import os
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime

from pydantic import BaseModel

from packs.load_planning import schema as load_schema
from packs.load_planning.assumptions import assumptions as load_assumptions
from packs.load_planning.demo import data as load_demo
from packs.load_planning.report import CAUTION as LOAD_CAUTION
from packs.load_planning.report import COMPARISON_NOTE as LOAD_NOTE
from packs.load_planning.report import figures as load_figures
from packs.load_planning.simulate import Settings as LoadSettings
from packs.load_planning.simulate import simulate as load_simulate
from packs.load_planning.simulate import varied as load_varied
from packs.load_planning.solve import solve as load_solve
from packs.load_planning.validate import validate as load_validate
from packs.load_planning.verify import checked as load_checked
from packs.load_planning.verify import verify as load_verify
from packs.method import TOOLS, code_fingerprint, fingerprint, recording
from packs.process_simulation import schema as process_schema
from packs.process_simulation.assumptions import assumptions as process_assumptions
from packs.process_simulation.demo import data as process_demo
from packs.process_simulation.report import CAUTION as PROCESS_CAUTION
from packs.process_simulation.report import COMPARISON_NOTE as PROCESS_NOTE
from packs.process_simulation.report import figures as process_figures
from packs.process_simulation.simulate import Settings as ProcessSettings
from packs.process_simulation.simulate import simulate as process_simulate
from packs.process_simulation.simulate import varied as process_varied
from packs.process_simulation.solve import solve as process_solve
from packs.process_simulation.validate import validate as process_validate
from packs.process_simulation.verify import checked as process_checked
from packs.process_simulation.verify import verify as process_verify
from packs.shift_planning import schema as shift_schema
from packs.shift_planning.assumptions import assumptions as shift_assumptions
from packs.shift_planning.convert import sane as shift_sane
from packs.shift_planning.convert import tests as shift_tests
from packs.shift_planning.demo import data as shift_demo
from packs.shift_planning.report import CAUTION as SHIFT_CAUTION
from packs.shift_planning.report import COMPARISON_NOTE as SHIFT_NOTE
from packs.shift_planning.report import figures as shift_figures
from packs.shift_planning.simulate import Settings as ShiftSettings
from packs.shift_planning.simulate import simulate as shift_simulate
from packs.shift_planning.simulate import varied as shift_varied
from packs.shift_planning.solve import solve as shift_solve
from packs.shift_planning.validate import validate as shift_validate
from packs.shift_planning.verify import checked as shift_checked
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
    checked: Callable  # what verify looks at, for people
    simulate: Callable
    varied: Callable  # what the simulation changes at random, for people
    simulation: type[BaseModel]
    figures: Callable
    comparison_note: str  # for the assistant: how much two plans differ by chance
    caution: str  # the same for people
    assumptions: Callable
    has_plan: Callable  # is there anything to stress-test?
    demo: Callable
    questions: list[str]
    tests: Callable = lambda s, plan, reliability, settings, sane: []  # what else is tested before anybody sees a plan
    sane: Callable = lambda s: None  # the part of the tests that needs no plan, so it runs while the plan is made
    people: Callable = lambda s: []  # names of real people in a scenario, which the assistant must never make up


PACKS: dict[str, Pack] = {
    "load_planning": Pack(
        "Load planning",
        "Cartons onto pallets, pallets into containers, containers onto truck, rail or vessel departures.",
        load_schema.Scenario, load_schema.Plan, load_validate, load_solve, load_verify, load_checked, load_simulate, load_varied,
        LoadSettings, load_figures, LOAD_NOTE, LOAD_CAUTION, load_assumptions,
        lambda plan: bool(plan.containers), load_demo.scenario, load_demo.QUESTIONS),
    "process_simulation": Pack(
        "Process & queue simulation",
        "Multi-stage workflows, queues, bottlenecks, rework loops, and where to invest in new workstations.",
        process_schema.Scenario, process_schema.Plan, process_validate, process_solve, process_verify, process_checked,
        process_simulate, process_varied, ProcessSettings, process_figures, PROCESS_NOTE, PROCESS_CAUTION, process_assumptions,
        lambda plan: plan.status != "no_solution", process_demo.scenario, process_demo.QUESTIONS),
    "shift_planning": Pack(
        "Shift planning",
        "Who works which shift at which station so that kits are packed on time.",
        shift_schema.Scenario, shift_schema.Plan, shift_validate, shift_solve, shift_verify, shift_checked, shift_simulate, shift_varied,
        ShiftSettings, shift_figures, SHIFT_NOTE, SHIFT_CAUTION, shift_assumptions,
        lambda plan: plan.status != "no_solution", shift_demo.scenario, shift_demo.QUESTIONS, shift_tests, shift_sane,
        lambda s: [w.name for w in s.workers]),
}


AI_KEYS = ("GEMINI_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY")


def _rules(pack: Pack, s, plan) -> list[dict]:
    return [{"rule": rule, "cases": cases} for rule, cases in pack.checked(s, plan)]


def execute(pack_name: str, scenario: dict, simulation: dict | None = None, plan: dict | None = None) -> dict:
    """Solve, check and stress-test; with `plan`, only stress-test it. Blocking: call it from a thread."""
    pack = PACKS[pack_name]
    s = pack.scenario.model_validate(scenario)
    with recording() as solves, ThreadPoolExecutor(1) as beside:
        sane = beside.submit(pack.sane, s) if plan is None else None
        result = pack.solve(s) if plan is None else pack.plan.model_validate(plan)
    solved = result.status != "no_solution"
    if solved and (errors := pack.verify(s, result)):
        raise RuntimeError(f"The plan broke its own rules: {errors[:5]}")
    settings = pack.simulation.model_validate(simulation or {})
    began = time.monotonic()
    reliability = pack.simulate(s, result, settings) if pack.has_plan(result) else None
    took = time.monotonic() - began
    tests = pack.tests(s, result, reliability, settings, sane.result()) if plan is None else []
    choice = getattr(result, "choice", None)
    out = {"plan": result.model_dump(mode="json"), "reliability": reliability.model_dump(mode="json") if reliability else None}
    return {
        **out,
        "record": {"solves": [x.model_dump(mode="json", include={"goal", "calls", "raw"}) for x in solves],
                   "simulation": settings.model_dump(mode="json")},
        "figures": [f.model_dump(mode="json") for f in pack.figures(s, result, reliability)],
        "method": {
            "tools": TOOLS, "made_at": datetime.now(UTC).isoformat(),
            "ai_key_here": any(os.environ.get(k) for k in AI_KEYS),  # false in the worker: it cannot reach an AI model
            "solves": [x.model_dump(mode="json", exclude={"raw"}) for x in solves],
            "fingerprints": {"input": fingerprint([s.model_dump(mode="json"), settings.model_dump(mode="json")]),
                             "result": fingerprint(out), "code": code_fingerprint()},
            "repeatable": all(x.repeatable for x in solves),
            "rules": _rules(pack, s, result) if solved else [],
            "simulation": {"runs": settings.runs, "varied": pack.varied(settings),
                           "seconds": took} if reliability else None,
            "choice": choice.model_dump(mode="json") if choice and plan is None else None,
            "tests": [t.model_dump(mode="json") for t in tests],
        },
    }


def check_again(pack_name: str, scenario: dict, simulation: dict | None, result: dict) -> dict:
    """Look for broken rules in a stored plan and play the simulation again. The random numbers are the same as the first
    time, so the outcome must be too. Blocking: call it from a thread."""
    pack = PACKS[pack_name]
    s, plan = pack.scenario.model_validate(scenario), pack.plan.model_validate(result["plan"])
    solved = plan.status != "no_solution"
    broken = pack.verify(s, plan) if solved else []
    settings = pack.simulation.model_validate(simulation or {})
    reliability = pack.simulate(s, plan, settings).model_dump(mode="json") if pack.has_plan(plan) else None
    return {"rules": _rules(pack, s, plan) if solved else [], "broken": len(broken),
            "runs": settings.runs if reliability else 0, "same": reliability == result["reliability"]}
