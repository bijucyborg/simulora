"""What building blocks and the engine share. Blocks never import each other: they meet through named quantities.

A block *uses* or *offers* an amount under a key, such as ("minutes", step, day, shift). The engine makes sure that no
more is used than offered. `verify` does the same with a Ledger, from the finished plan and without any solver code.
Money is in cents, durations in minutes, days are numbers from 0.
"""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from fractions import Fraction

from ortools.sat.python import cp_model
from pydantic import BaseModel, ConfigDict, Field

from sim.process import Job, Outcome, Staff


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Shift(Model):
    id: str
    name: str
    start_minute: int = Field(ge=0, lt=1440, description="Start, in minutes after midnight")
    duration_minutes: int = Field(gt=0, le=1440, description="Length including breaks")
    break_minutes: int = Field(default=0, ge=0, description="Break time, neither paid nor productive")

    @property
    def work_minutes(self) -> int:
        return self.duration_minutes - self.break_minutes


Slot = tuple[int, str]  # day, shift id


class Frame(Model):
    """The period, and the working times that repeat every day."""
    start_date: date
    days: int = Field(gt=0, le=28)
    shifts: list[Shift] = Field(min_length=1)

    @property
    def shift(self) -> dict[str, Shift]:
        return {x.id: x for x in self.shifts}

    @property
    def slots(self) -> list[Slot]:
        """Every shift on every day, in order of start."""
        order = sorted(self.shifts, key=lambda x: (x.start_minute, x.duration_minutes, x.id))
        return [(d, x.id) for d in range(self.days) for x in order]

    def begin(self, slot: Slot) -> int:
        return slot[0] * 1440 + self.shift[slot[1]].start_minute

    def end(self, slot: Slot) -> int:
        return self.begin(slot) + self.shift[slot[1]].duration_minutes

    @property
    def day_end(self) -> int:
        return max(x.start_minute + x.duration_minutes for x in self.shifts)


def exact(number: float) -> Fraction:
    """A number of minutes in thousandths, rounded up, so that sums in the solver stay exact and small."""
    return Fraction(math.ceil(Fraction(str(number)) * 1000), 1000)


@dataclass
class Goal:
    """Something that makes a plan sturdier. `helps` names the outcomes in the simulation it is good for."""
    var: object
    weight: float
    helps: frozenset[str]
    at: tuple[str, int] | None = None  # place and day, if more people there would help


@dataclass
class Cushion:
    """Spare capacity: what is offered under `kind` up to and including `day`, beyond what is required."""
    kind: tuple
    day: int
    required: float
    unit: float
    helps: frozenset[str]


class Build:
    """The solver model while blocks add to it."""

    def __init__(self, frame: Frame, relax: str | None = None):
        self.frame, self.relax = frame, relax
        self.m = cp_model.CpModel()
        self.offers: dict[tuple, list] = defaultdict(list)
        self.uses: dict[tuple, list] = defaultdict(list)
        self.unlimited: set[str] = set()
        self.works: dict[tuple[str, int, str, str], object] = {}  # person, day, shift, place: is there
        self.missing: list = []   # units of what was asked for that the plan does not deliver
        self.cost60: list = []    # cents times 60, so that hourly rates stay whole numbers
        self.untidy: list = []    # unfair or late: decides between plans that are otherwise equal
        self.goals: list[Goal] = []
        self.cushions: list[Cushion] = []
        self.vars: list = []
        self.later: list[Callable[[], None]] = []  # adds goals and cushions; they would only slow down the first steps

    def var(self, low: int, high: int, name: str = ""):
        v = self.m.new_int_var(low, high, name)
        self.vars.append(v)
        return v

    def offer(self, key: tuple, amount, times: Fraction | int = 1) -> None:
        self.offers[key].append((Fraction(times), amount))

    def use(self, key: tuple, amount, times: Fraction | int = 1) -> None:
        self.uses[key].append((Fraction(times), amount))

    def settle(self) -> None:
        for key, uses in self.uses.items():
            if key[0] in self.unlimited:
                continue
            offers = self.offers.get(key, [])
            scale = math.lcm(*(c.denominator for c, _ in (*uses, *offers)))
            self.m.add(sum(int(c * scale) * x for c, x in uses) <= sum(int(c * scale) * x for c, x in offers))

    def add_goals(self) -> None:
        for add in self.later:
            add()
        for c in self.cushions:
            there = [(int(n), x) for key, offers in self.offers.items()
                     if key[:len(c.kind)] == c.kind and key[len(c.kind)] <= c.day for n, x in offers]
            spare = self.var(-100_000, 200)  # hundredths of a shift; two spare shifts are plenty
            self.m.add(math.ceil(c.unit) * spare <= 100 * (sum(n * x for n, x in there) - math.ceil(c.required)))
            self.goals.append(Goal(spare, 3, c.helps, (c.kind[1], c.day)))


class Ledger:
    """Used and offered amounts, added up from a finished plan."""

    def __init__(self) -> None:
        self.offered: Counter = Counter()
        self.used: Counter = Counter()
        self.unlimited: set[str] = set()
        self.words: dict[str, Callable[[tuple], str]] = {}  # kind of quantity: how to say that there is too little
        self.works: set[tuple[str, int, str, str]] = set()

    def settle(self) -> list[str]:
        return [self.words.get(k[0], lambda k: f"More is used than there is: {k}")(k) for k, n in self.used.items()
                if k[0] not in self.unlimited and n > self.offered[k]]


@dataclass
class Scene:
    """A plan turned into something that can be played through."""
    batch: int
    follow: bool = False  # work in the order of the plan
    staff: list[tuple[Staff, int, bool]] = field(default_factory=list)  # who, on which day, and can they be absent?
    jobs: list[Job] = field(default_factory=list)
    stock: Counter = field(default_factory=Counter)
    deliveries: list[tuple[float, str, int]] = field(default_factory=list)
    outcomes: dict[str, Callable[[Outcome, list[Staff]], bool]] = field(default_factory=dict)
    due: dict[str, int] = field(default_factory=dict)  # outcome: the day it is about


@dataclass(frozen=True)
class Block:
    """One building block. `me` is its part of the problem, `mine` its part of the plan."""
    title: str
    about: str
    view: str  # how the interface shows its part of a plan
    schema: type[Model]
    result: type[Model]
    validate: Callable     # (problem, me) -> problems in plain words
    contribute: Callable   # (build, me) -> function that reads its part of the plan from a solution
    verify: Callable       # (problem, me, mine, ledger) -> broken rules; shares no code with contribute
    checked: Callable      # (problem, me, mine) -> what verify looks at, with the number of cases
    simulate: Callable     # (problem, me, mine, scene) -> None
    figures: Callable      # (problem, me, mine) -> key figures
    assumptions: Callable  # (problem, me) -> what people can read and change
    relaxations: Callable = lambda me: {}  # rules that may stand in the way: name -> what dropping it means
    harder: Callable = lambda me: me       # the same with more to do, for the test that the model behaves sensibly
    easier: Callable = lambda me: me       # the same with more help
