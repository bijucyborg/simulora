"""Independent check of a whole plan. Shares no code with solve.py."""
from __future__ import annotations

from .base import Ledger
from .problem import Plan, Problem


def verify(p: Problem, plan: Plan) -> list[str]:
    ledger, errors = Ledger(), []
    for name, block, me in p.each():
        errors += block.verify(p, me, plan.parts[name], ledger)
    errors += ledger.settle()
    if plan.cost_cents != sum(getattr(x, "cost_cents", 0) for x in plan.parts.values()):
        errors.append("the total cost does not match its parts")
    if plan.missing != sum(getattr(x, "missing", 0) for x in plan.parts.values()):
        errors.append("the total of what is missing does not match its parts")
    return errors


def checked(p: Problem, plan: Plan) -> list[tuple[str, int]]:
    return [line for name, block, me in p.each() for line in block.checked(p, me, plan.parts[name])]
