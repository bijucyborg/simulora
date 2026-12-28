import io
import re
from pathlib import Path

import httpx
import pytest
from openpyxl import Workbook
from pydantic import SecretStr, ValidationError

from connect import ConnectProblem
from connect.files import FileConnection
from connect.rest import RestConnection
from connect.shape import Match, ShapeProblem, shape

BACKEND = Path(__file__).resolve().parents[2] / "backend"


def match(**kw):
    return Match.model_validate({"table": "t", "source": {"alias": "a", "connection": "c", "collection": "x"}, **kw})


def col(to, field=None, **kw):
    return {"to": to, "field": field, **kw}


def test_join_unfold_convert_and_combine():
    m = match(joins=[{"alias": "b", "connection": "c", "collection": "y", "left": "a.kind.id", "right": "id"}],
              unfold="a.tags", where=[{"field": "a.q", "test": ">", "value": 1}],
              columns=[col("name", "b.name"), col("tag", "entry"), col("minutes", "a.q", multiply_by=60, combine="sum")])
    data = {"a": [{"kind.id": 1, "q": 2, "tags": ["P", "Q"]}, {"kind.id": 1, "q": 3, "tags": ["P"]}, {"kind.id": 2, "q": 1, "tags": ["P"]}],
            "b": [{"id": 1, "name": "O'Neil \"x\""}, {"id": 2, "name": "z"}]}
    assert sorted(shape(m, data), key=lambda r: r["tag"]) == [
        {"name": "O'Neil \"x\"", "tag": "P", "minutes": 300}, {"name": "O'Neil \"x\"", "tag": "Q", "minutes": 120}]


def test_text_lists_codes_and_empty_values():
    m = match(unfold="a.can", split_by=",", where=[{"field": "a.state", "test": "not in", "value": ["done"]}],
              columns=[col("can", "entry"), col("state", "a.state", translate={"o": "open"})])
    rows = shape(m, {"a": [{"can": "BR, EL", "state": "o"}, {"can": "X", "state": "done"}, {"can": "Y", "state": None}]})
    assert sorted((r["can"], r["state"]) for r in rows if r["state"]) == [("BR", "open"), ("EL", "open")]
    assert ("Y", None) in [(r["can"], r["state"]) for r in rows]  # an empty value is not "done"


@pytest.mark.parametrize("bad", ["a.q); DROP TABLE t0; --", "a.nothing", "entry.x' OR 1=1", "q"])
def test_fields_cannot_smuggle_in_queries(bad):
    with pytest.raises(ShapeProblem):
        shape(match(columns=[col("v", bad)], unfold="a.l"), {"a": [{"q": 1, "l": [{"x": 1}]}]})


def test_steps_are_a_closed_list():
    with pytest.raises(ValidationError):
        match(columns=[col("v", "a.q", sql="1")])


async def test_excel_with_odd_sheets():
    book = Workbook()
    s = book.active
    s.title = "Team"
    for row in ([], ["Nr", "Name", "Name"], [1, " Anke ", None], [None, None, None], [2.5, "Bo", "x"]):
        s.append(row)
    book.create_sheet("Empty")
    out = io.BytesIO()
    book.save(out)
    c = FileConnection("a.xlsx", out.getvalue())
    assert [x.id for x in await c.collections()] == ["Team"]
    assert await c.rows("Team") == [{"Nr": 1, "Name": "Anke", "Name'": None}, {"Nr": 2.5, "Name": "Bo", "Name'": "x"}]
    with pytest.raises(ConnectProblem, match="could not be read"):
        FileConnection("a.xlsx", b"not a workbook")
    csv = FileConnection("b.csv", "id;größe\n1;2\n".encode())
    assert await csv.rows("b.csv") == [{"id": "1", "größe": "2"}]


class Api(RestConnection):
    def _client(self):
        def answer(request):
            assert request.method == "GET"
            if request.url.path == "/openapi.json":
                return httpx.Response(200, json={"paths": {
                    "/v1/things": {"get": {"summary": "Things"}, "delete": {}}, "/v1/things/{id}": {"get": {}}, "/other": {"get": {}}, "/v10/x": {"get": {}},
                    "/v1/away": {"get": {}}, "/v1/bad": {"get": {}}}})
            if request.url.path == "/v1/away":
                return httpx.Response(200, json={"data": [], "next": "https://evil.example/x"})
            if request.url.path == "/v1/bad":
                return httpx.Response(500, text="password=secret-key")
            second = "page" in request.url.params
            return httpx.Response(200, json={"data": [{"a": {"b": 2 if second else 1}}], "next": None if second else "/v1/things?page=2"})
        return httpx.AsyncClient(transport=httpx.MockTransport(answer))


async def test_web_api():
    c = Api("Api", "https://api.example/v1", SecretStr("secret-key"), description="/openapi.json")
    assert [x.id for x in await c.collections()] == ["/v1/things", "/v1/away", "/v1/bad"]
    assert await c.rows("/v1/things") == [{"a.b": 1}, {"a.b": 2}]
    for path, text in (("/v1/away", "another address"), ("/other", "nothing called"), ("/v1/bad", "answer 500")):
        with pytest.raises(ConnectProblem, match=text) as e:
            await c.rows(path)
        assert "secret" not in str(e.value)


def test_no_system_is_known_by_name():
    """The engines must work for systems nobody thought of."""
    known = re.compile(r"odoo|netsuite|workday|stock\.move|mrp\.|sale\.order|employeeNumber|kit", re.IGNORECASE)
    for path in [*(BACKEND / "connect").glob("*.py"), BACKEND / "model" / "tables.py", BACKEND / "agent" / "guide.py"]:
        assert not known.search(path.read_text()), path.name
