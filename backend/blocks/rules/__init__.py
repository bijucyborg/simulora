from engine.base import Block
from packs.fields import Entry, Row, Section

from .contribute import contribute
from .schema import Nothing, Rules
from .verify import checked, say, validate, verify


def assumptions(problem, me: Rules) -> list[Section]:
    return [Section(title="Extra rules", rows=[Row(label=say(problem, r), entries=[
        Entry(label="Shifts", path=f"blocks.rules.rules[{r.id}].count", kind="count", value=r.count, min=0)]
        if r.kind in ("at_most", "at_least") else []) for r in me.rules])] if me.rules else []


RULES = Block(
    "Rules", "Extra limits on who works when and where: at most, at least, together, apart, never.", "none", Rules, Nothing, validate,
    contribute, verify, checked, lambda problem, me, mine, scene: None, lambda problem, me, mine: [], assumptions,
    relaxations=lambda me: {f"rules.{r.id}": f"Dropping the rule '{r.id}'" for r in me.rules})
