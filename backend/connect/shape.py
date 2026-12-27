"""Turns raw records into a business table through a fixed set of steps. The steps are data; the queries are ours."""
from __future__ import annotations

import json
import re
from typing import Literal

import duckdb
from pydantic import BaseModel, ConfigDict
from pydantic import Field as F


class ShapeProblem(ValueError):
    pass


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Source(Strict):
    alias: str = F(pattern=r"^[a-z][a-z0-9_]{0,30}$")
    connection: str
    collection: str


class Join(Source):
    left: str = F(description="Field already available, as alias.field")
    right: str = F(description="Field of the joined collection, without its alias")
    keep_unmatched: bool = F(default=False, description="Keep rows that find no partner")


class Where(Strict):
    field: str = F(description="alias.field")
    test: Literal["=", "!=", ">", ">=", "<", "<=", "in", "not in", "contains", "is empty", "is not empty"]
    value: str | float | bool | list[str | float] | None = None


class Column(Strict):
    to: str = F(description="Column of the business table")
    field: str | None = F(default=None, description="alias.field to take the value from")
    value: str | float | None = F(default=None, description="A fixed value instead of a field")
    multiply_by: float | None = F(default=None, description="To convert units, e.g. 60 for hours to minutes")
    translate: dict[str, str] | None = F(default=None, description="Replace codes; other values stay as they are")
    combine: Literal["sum", "min", "max", "count"] | None = F(
        default=None, description="Combine rows that agree in all other columns")


class Match(Strict):
    """How one business table is filled from records."""
    table: str
    source: Source
    joins: list[Join] = F(default_factory=list, max_length=6)
    unfold: str | None = F(default=None, description="alias.field holding a list: one row per entry, then available "
                                                     "as entry, or entry.field when the entries are records")
    split_by: str | None = F(default=None, max_length=3, description="If the list is written as text, such as A, B: its separator")
    where: list[Where] = F(default_factory=list, max_length=12)
    columns: list[Column] = F(min_length=1, max_length=20)

    def references(self) -> list[str]:
        out = [j.left for j in self.joins]
        out += [f"{j.alias}.{j.right}" for j in self.joins]
        out += [w.field for w in self.where] + [c.field for c in self.columns if c.field]
        return out + ([self.unfold] if self.unfold else [])

    def needed(self) -> dict[str, list[str]]:
        """Fields to read, by alias."""
        out: dict[str, list[str]] = {s.alias: [] for s in (self.source, *self.joins)}
        for ref in self.references():
            alias, _, name = ref.partition(".")
            if alias in out and name and name not in out[alias]:
                out[alias].append(name)
        return out


def _number(sql: str) -> str:
    return f"TRY_CAST({sql} AS DOUBLE)"


def shape(match: Match, data: dict[str, list[dict]]) -> list[dict]:
    """`data` holds the rows of every alias. All text is passed as parameters or replaced by names we made up."""
    needed = match.needed()
    if len(needed) != 1 + len(match.joins) or "entry" in needed:
        raise ShapeProblem("Every source needs its own alias, and none may be called entry.")
    place: dict[str, str] = {}
    db = duckdb.connect(":memory:", config={"enable_external_access": "false", "memory_limit": "512MB", "threads": "2"})
    try:
        db.execute("SET lock_configuration = true")
        for t, (alias, names) in enumerate(needed.items()):
            known = {k for r in data[alias] for k in r}
            for i, name in enumerate(names):
                if data[alias] and name not in known:
                    near = sorted(k for k in known if name.split(".")[0].lower() in k.lower())[:6]
                    raise ShapeProblem(f"{alias} has no field {name}." + (f" Similar: {', '.join(near)}." if near else ""))
                place[f"{alias}.{name}"] = f"t{t}.c{i}"
            rows = [[None if (v := r.get(n)) is None else v if isinstance(v, str) else json.dumps(v, default=str)
                     for n in names] for r in data[alias]]
            db.execute(f"CREATE TABLE t{t} (n INTEGER{''.join(f', c{i} VARCHAR' for i in range(len(names)))})")
            if rows:
                picked = "".join(f", x->>{i}" for i in range(len(names)))
                db.execute(f"INSERT INTO t{t} SELECT 1{picked} FROM (SELECT unnest(from_json(?, '[\"JSON\"]')) AS x)",
                           [json.dumps(rows)])
        params: list = []

        def ref(name: str) -> str:
            if name == "entry" and match.unfold:
                return "(u.x->>'$')"
            if name.startswith("entry.") and match.unfold:
                key = name[6:]
                if not re.fullmatch(r"[\w .-]{1,80}", key):
                    raise ShapeProblem(f"{name} cannot be used.")
                return f"(u.x->>'$.\"{key}\"')"
            if name not in place:
                raise ShapeProblem(f"{name} is not available. Write alias.field, with an alias from this match.")
            return place[name]

        sql, split = "FROM t0", []
        for t, join in enumerate(match.joins, 1):
            sql += f" {'LEFT ' if join.keep_unmatched else ''}JOIN t{t} ON {ref(join.left)} = t{t}." \
                   + place[f"{join.alias}.{join.right}"].split(".")[1]
        if match.unfold:
            if match.split_by:
                sql += f", (SELECT to_json(trim(unnest(string_split({ref(match.unfold)}, ?)))) AS x) u"
                split = [match.split_by]
            else:
                sql += f", (SELECT unnest(from_json({ref(match.unfold)}, '[\"JSON\"]')) AS x) u"

        columns, groups, column_params = [], [], []
        combining = any(c.combine for c in match.columns)
        for i, c in enumerate(match.columns):
            if (c.field is None) == (c.value is None) and c.combine != "count":
                raise ShapeProblem(f"Column {c.to} needs either a field or a fixed value.")
            if c.field is None:
                part, given = "?::VARCHAR", [None if c.value is None else str(c.value)]
            else:
                part, given = ref(c.field), []
            for old, new in (c.translate or {}).items():
                part, given = f"CASE WHEN {ref(c.field or '')} = ? THEN ? ELSE {part} END", [old, new, *given]
            if c.multiply_by is not None:
                part, given = f"({_number(part)} * ?)", [*given, c.multiply_by]
            if c.combine == "count":
                part, given = "count(*)", []
            elif c.combine:
                part = f"{c.combine}({_number(part) if c.combine == 'sum' else part})"
            elif combining:
                groups.append(str(i + 1))
            columns.append(f"{part} AS o{i}")
            column_params += given
        tests = []
        for w in match.where:
            field, many = ref(w.field), w.value if isinstance(w.value, list) else [w.value]
            if w.test in ("is empty", "is not empty"):
                tests.append(f"coalesce({field}, '') {'=' if w.test == 'is empty' else '!='} ''")
                continue
            if w.value is None:
                raise ShapeProblem(f"The condition on {w.field} needs a value.")
            many = [str(v).lower() if isinstance(v, bool) else v for v in many]
            numeric = all(isinstance(v, int | float) for v in many)
            left = _number(field) if numeric else field
            if w.test == "contains":
                tests.append(f"contains(lower({field}), lower(?))")
                params.append(str(many[0]))
            elif w.test in ("in", "not in", "=", "!="):
                inside = f"coalesce({left} IN ({', '.join('?' * len(many))}), false)"
                tests.append(inside if w.test in ("in", "=") else f"NOT {inside}")
                params += many
            else:
                tests.append(f"{left} {w.test} ?")
                params.append(many[0])
        sql = f"SELECT {', '.join(columns)} {sql}" + (f" WHERE {' AND '.join(tests)}" if tests else "")
        sql += f" GROUP BY {', '.join(groups)}" if combining and groups else ""
        try:
            found = db.execute(sql, [*column_params, *split, *params]).fetchmany(200_001)
        except duckdb.Error:
            raise ShapeProblem("These steps do not fit the data. Check that lists and joined fields are what you expect.") from None
    finally:
        db.close()
    if len(found) > 200_000:
        raise ShapeProblem("This gives far too many rows. A join probably matches on the wrong field.")
    return [dict(zip((c.to for c in match.columns), r, strict=True)) for r in found]
