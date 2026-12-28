"""The steps of a match in words, written from the match itself and not by the AI model."""
from __future__ import annotations

from model.tables import TABLES

from .shape import Match

TESTS = {"=": "is", "!=": "is not", "in": "is one of", "not in": "is none of"}


def title(table: str) -> str:
    return TABLES[table][0].split(". ")[0].split(":")[0]


def _field(m: Match, name: str) -> str:
    """alias.field as people know it: with the collection only when there are several."""
    alias, _, rest = name.partition(".")
    if alias == "entry":
        return f"each entry{f' ({rest})' if rest else ''}"
    where = next((s.collection for s in (m.source, *m.joins) if s.alias == alias), "")
    return f"“{rest}”" + (f" of {where}" if m.joins else "")


def explain(m: Match, names: dict[str, str]) -> str:
    """`names`: what people call each connection."""
    out = [f"{title(m.table)}: from {m.source.collection} in {names.get(m.source.connection, 'a removed system')}."]
    for j in m.joins:
        out.append(f"Combined with {j.collection} in {names.get(j.connection, 'a removed system')} where {_field(m, j.left)} "
                   f"equals its “{j.right}”.")
    if m.unfold:
        out.append(f"One row for each entry of {_field(m, m.unfold)}.")
    if m.where:
        out.append("Only where " + " and ".join(
            f"{_field(m, w.field)} {TESTS.get(w.test, w.test)}" + (
                "" if w.value is None else f" {', '.join(map(str, w.value)) if isinstance(w.value, list) else w.value}")
            for w in m.where) + ".")
    parts = []
    for c in m.columns:
        text = f"{c.to.replace('_', ' ')} is " + (_field(m, c.field) if c.field else "counted" if c.combine == "count" else f"always {c.value}")
        text += f", multiplied by {c.multiply_by:g}" if c.multiply_by is not None else ""
        text += f", with {'; '.join(f'{a} read as {b}' for a, b in c.translate.items())}" if c.translate else ""
        text += f" ({c.combine} of all matching rows)" if c.combine and c.combine != "count" else ""
        parts.append(text)
    return " ".join(out) + " " + "; ".join(parts) + "."
