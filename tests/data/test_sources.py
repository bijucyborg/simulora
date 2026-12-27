"""Reading REST systems: pages, mapping and errors. The systems are played by a fake transport."""
from datetime import date

import httpx
import pytest
from pydantic import SecretStr, ValidationError

from data import DataProblem, sources
from data.sources import Settings, System, read

DAY = date(2027, 1, 4)


@pytest.fixture
def web(monkeypatch):
    """Answers requests with `web.answer` and remembers them."""
    class Web:
        answer = None

    web = Web()
    web.seen = []

    def handle(request):
        web.seen.append(request)
        return web.answer(request)
    real = httpx.AsyncClient
    monkeypatch.setattr(sources.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handle), **kw))
    return web


def system(kind="rest_workforce", **settings):
    return System(name="Planner", kind=kind, settings=Settings(url="https://hr.example/base", **settings),
                  secret=SecretStr("sk-secret"))


async def test_pages_mapping_and_dates(web):
    def answer(request):
        if "page=2" in str(request.url):
            return httpx.Response(200, json={"data": [{"employeeNumber": 2, "firstDay": "x", "lastDay": "y"}]})
        return httpx.Response(200, json={"next": "/base/api/absences?page=2", "data": [
            {"employeeNumber": 1, "firstDay": "a", "lastDay": "b", "reason": "private"}]})
    web.answer = answer
    got = await read(system(), ["absences"], DAY, DAY)
    assert got == {"absences": [{"person": 1, "first_day": "a", "last_day": "b"},
                                {"person": 2, "first_day": "x", "last_day": "y"}]}
    assert str(web.seen[0].url) == "https://hr.example/base/api/absences?from=2027-01-04&to=2027-01-04"
    assert web.seen[0].headers["authorization"] == "Bearer sk-secret"


async def test_own_mapping(web):
    web.answer = lambda _: httpx.Response(200, json=[{"nr": 7, "x": {"n": "Pack"}, "p": 3}])
    mapping = {"stations": {"path": "areas", "fields": {"id": "nr", "name": "x.n", "places": "p"}}}
    assert await read(system(mapping=mapping), ["stations"], DAY, DAY) == {
        "stations": [{"id": 7, "name": "Pack", "places": 3}]}


@pytest.mark.parametrize(("response", "says"), [
    (httpx.Response(401), "refused the sign-in"), (httpx.Response(404), "has nothing at"),
    (httpx.Response(302, headers={"location": "https://evil.example"}), "answer 302"),
    (httpx.Response(200, text="<html>"), "did not answer with data"), (httpx.Response(200, json={"a": 1}), "a list"),
    (httpx.Response(200, json={"data": [], "next": "https://evil.example/"}), "another address")])
async def test_errors_are_clean_and_the_key_stays_home(web, response, says):
    web.answer = lambda _: response
    with pytest.raises(DataProblem, match=says) as error:
        await read(system(), ["shifts"], DAY, DAY)
    assert "sk-secret" not in str(error.value) and {r.url.host for r in web.seen} == {"hr.example"}


async def test_odoo_goes_through_the_connector_service(web):
    web.answer = lambda _: httpx.Response(502, json={"problem": "sign_in"})
    with pytest.raises(DataProblem, match="Planner refused the sign-in"):
        await read(system("odoo", database="d", username="u"), ["company"], DAY, DAY)
    assert str(web.seen[0].url) == f"{sources.CONNECTOR_URL}/read"


@pytest.mark.parametrize("url", ["ftp://x", "https://user:pw@x.example", "http://169.254.169.254/latest", "nonsense",
                                 "http://metadata.google.internal"])
def test_addresses_that_are_refused(url):
    with pytest.raises(ValidationError):
        Settings(url=url)
