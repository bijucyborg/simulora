from engine.base import Block

from .contribute import contribute
from .describe import RELAXATIONS, assumptions, easier, figures, validate
from .schema import People, Roster
from .simulate import simulate
from .verify import checked, verify

PEOPLE = Block(
    "People", "Who works when and where, within rest, hours and fairness rules.", "roster", People, Roster, validate, contribute,
    verify, checked, simulate, figures, assumptions, relaxations=lambda me: RELAXATIONS, easier=easier)
