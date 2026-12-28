from engine.base import Block

from .contribute import contribute
from .describe import assumptions, figures, harder, validate
from .schema import Flow, Work
from .simulate import simulate
from .verify import checked, verify

FLOW = Block(
    "Flow", "How much passes through each step in every shift, so that what is asked for is finished in time.", "flow",
    Flow, Work, validate, contribute, verify, checked, simulate, figures, assumptions, harder=harder)
