"""The building blocks a problem can be put together from, in the order in which they add to a model.

Blocks that use something come before blocks that offer it. To add a block, add it here: the engine needs no change.
"""
from .flow import FLOW
from .people import PEOPLE
from .rules import RULES
from .stock import STOCK

BLOCKS = {"flow": FLOW, "stock": STOCK, "people": PEOPLE, "rules": RULES}
