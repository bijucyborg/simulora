"""Tests a model and its plan before anybody relies on it.

Each test has a result in plain words. "unsure" is an honest outcome: it is reported, never hidden.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

from .problem import Plan, Problem
from .simulate import Settings, play, scene_of
from .solve import least_missing
from .verify import verify


class Check(BaseModel):
    name: str
    result: Literal["passed", "failed", "unsure"]
    text: str


def _with(p: Problem, how: str) -> Problem | None:
    parts = {name: getattr(block, how)(me) for name, block, me in p.each()}
    return p.model_copy(update={"blocks": parts}) if any(parts[k] is not p.blocks[k] for k in parts) else None


def behaves(p: Problem) -> Check:
    """More work must never leave less undone, and more help never more. Compares proven limits, not single plans."""
    name = "Behaves sensibly"
    base = least_missing(p)
    if base is None:
        return Check(name=name, result="unsure", text="This test did not finish in time.")
    said = [f"As it is, {base[1]:,} stay unfinished"]
    for how, words in (("harder", "with 30% more work"), ("easier", "with twice the people and room")):
        if (other := _with(p, how)) is None:
            continue
        if (found := least_missing(other)) is None:
            return Check(name=name, result="unsure", text="This test did not finish in time.")
        if (found[1] < base[0]) if how == "harder" else (found[0] > base[1]):
            return Check(name=name, result="failed", text="More work or more people changed the result the wrong way.")
        said.append(f"{words}, {found[1]:,}")
    return Check(name=name, result="passed", text="; ".join(said) + ".")


def test(p: Problem, plan: Plan, all_well: float | None, settings: Settings, sane: Check | None = None) -> list[Check]:
    """`all_well`: the chance from the reported simulation, which must not be the one that chose the plan. `sane`: what `behaves`
    said, if it has run already."""
    if plan.status == "no_solution":
        return [Check(name="A plan exists", result="failed", text="The rules leave no possible plan.")]
    broken = verify(p, plan)
    checks = [Check(name="Keeps every rule", result="failed" if broken else "passed",
                    text=f"A separate check found {len(broken)} broken rules." if broken
                    else "A separate check of every rule found nothing wrong."), sane or behaves(p)]
    if all_well is not None:
        still = settings.model_copy(update={"absence_rate": 0, "variability": 0})
        calm = play(scene_of(p, plan, settings), still, 0, 1).share == 1
        checks.append(Check(name="Works when nothing goes wrong", result="passed" if calm else "failed",
                            text="Played through without any disturbance, everything in the plan works out." if calm
                            else "Even without any disturbance, some planned work comes late: the plan is too tight."))
        aim = p.aims.on_time_percent / 100
        checks.append(Check(
            name="Holds up in real life", result="passed" if all_well >= aim - 0.05 else "unsure",
            text=f"Everything worked out in {all_well:.0%} of {settings.runs:,} simulated runs. The aim was {aim:.0%}."
                 + ("" if all_well >= aim - 0.05 else " The allowed extra cost or time was not enough to reach it.")))
    return [*checks, Check(name="Matches the past", result="unsure", text="Not compared with the past, because no past data was given.")]


test.__test__ = False  # not a test for pytest
