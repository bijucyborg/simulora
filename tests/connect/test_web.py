"""Web services: signing in, pages, OData, and where connections may go."""
import httpx
import pytest
from pydantic import SecretStr

from connect import ConnectProblem, net
from connect.odata import ODataConnection
from connect.rest import RestConnection
from connect.web import SignIn


def served(kind, answer, **kw):
    seen = []

    class Played(kind):
        def _client(self):
            def handle(request):
                seen.append(request)
                return answer(request)
            return httpx.AsyncClient(transport=httpx.MockTransport(handle))
    c = Played("Api", "https://api.example/v1", SecretStr("s3cret"), **kw)
    return c, seen


@pytest.mark.parametrize("sign_in,name,value", [
    (SignIn(), "authorization", "Bearer s3cret"), (SignIn(how="header", header="X-Key"), "x-key", "s3cret"),
    (SignIn(how="basic", username="u"), "authorization", "Basic dTpzM2NyZXQ=")])
async def test_sign_in(sign_in, name, value):
    c, seen = served(RestConnection, lambda r: httpx.Response(200, json=[{"a": 1}]), sign_in=sign_in, paths={"/jobs": ""})
    assert await c.rows("/jobs") == [{"a": 1}]
    assert seen[0].headers[name] == value and str(seen[0].url) == "https://api.example/v1/jobs" and seen[0].method == "GET"


async def test_oauth_token_is_fetched_once():
    def answer(r):
        if r.url.host == "login.example":
            assert b"client_secret=s3cret" in r.content
            return httpx.Response(200, json={"access_token": "t1"})
        assert r.headers["authorization"] == "Bearer t1"
        return httpx.Response(200, json=[{"a": 1}])
    c, seen = served(RestConnection, answer, sign_in=SignIn(how="oauth", username="id", token_url="https://login.example/t"), paths={"/jobs": ""})
    await c.rows("/jobs")
    await c.rows("/jobs")
    assert [r.url.host for r in seen].count("login.example") == 1


@pytest.mark.parametrize("first", [
    {"json": {"items": [{"a": 1}], "next": "/v1/jobs?p=2"}}, {"json": {"items": [{"a": 1}], "links": {"next": "?p=2"}}},
    {"json": {"items": [{"a": 1}], "_links": {"next": {"href": "https://api.example/v1/jobs?p=2"}}}},
    {"json": [{"a": 1}], "headers": {"link": '<https://api.example/v1/jobs?p=2>; rel="next"'}}])
async def test_ways_to_turn_pages(first):
    c, _ = served(RestConnection, lambda r: httpx.Response(200, json=[{"a": 2}]) if r.url.query else httpx.Response(200, **first), paths={"/jobs": ""})
    assert await c.rows("/jobs") == [{"a": 1}, {"a": 2}]


async def test_an_incomplete_list_is_never_passed_off_as_complete():
    c, _ = served(RestConnection, lambda r: httpx.Response(200, json={"data": [{"a": 1}], "total": 90}), paths={"/jobs": ""})
    with pytest.raises(ConnectProblem, match="only 1 of 90"):
        await c.rows("/jobs")
    assert await c.rows("/jobs", limit=1) == [{"a": 1}]


@pytest.mark.parametrize("answer,says", [
    (httpx.Response(302, headers={"location": "https://evil.example"}), "answer 302"), (httpx.Response(401, text="s3cret"), "refused"),
    (httpx.Response(200, json={"data": [], "next": "https://evil.example/x"}), "another address"),
    (httpx.Response(200, json={"data": [], "next": "http://api.example/v1/x"}), "another address")])
async def test_the_key_stays_home(answer, says):
    c, seen = served(RestConnection, lambda r: answer, paths={"/jobs": ""})
    with pytest.raises(ConnectProblem, match=says) as e:
        await c.rows("/jobs")
    assert "s3cret" not in str(e.value) and {str(r.url)[:19] for r in seen} == {"https://api.example"}


META = """<edmx:Edmx Version="4.0" xmlns:edmx="e"><edmx:DataServices><Schema Namespace="M" xmlns="s">
<EntityType Name="Base"><Property Name="Id" Type="Edm.Int32"/></EntityType>
<EntityType Name="Job" BaseType="M.Base"><Property Name="Kind" Type="Edm.String"/><Property Name="Photo" Type="Edm.Binary"/>
<NavigationProperty Name="K" Type="M.Kind"><ReferentialConstraint Property="Kind" ReferencedProperty="Id"/></NavigationProperty></EntityType>
<EntityContainer Name="C"><EntitySet Name="Jobs" EntityType="M.Job"/></EntityContainer></Schema></edmx:DataServices></edmx:Edmx>"""


async def test_odata_describes_itself():
    def answer(r):
        if r.url.path.endswith("$metadata"):
            return httpx.Response(200, text=META)
        if "skip" in str(r.url):
            return httpx.Response(200, json={"value": [{"Id": 2, "Kind": "b"}]})
        assert r.url.params["$select"] == "Id,Kind"
        return httpx.Response(200, json={"value": [{"@odata.etag": "x", "Id": 1, "Kind": "a"}], "@odata.nextLink": "Jobs?$skip=1"})
    c, _ = served(ODataConnection, answer)
    assert [x.id for x in await c.collections()] == ["Jobs"]
    assert [(f.name, f.links_to) for f in await c.fields("Jobs")] == [("Id", ""), ("Kind", "Kind")]
    assert await c.rows("Jobs") == [{"Id": 1, "Kind": "a"}, {"Id": 2, "Kind": "b"}]
    with pytest.raises(ConnectProblem, match="nothing called"):
        await c.rows("Jobs/../Users")


async def test_xml_tricks_are_refused():
    c, _ = served(ODataConnection, lambda r: httpx.Response(200, text='<!DOCTYPE a [<!ENTITY b "c">]><a>&b;</a>'))
    with pytest.raises(ConnectProblem, match="does not describe"):
        await c.collections()


@pytest.mark.parametrize("address", ["169.254.169.254", "::ffff:169.254.169.254", "0.0.0.0", "fd00:ec2::254"])
async def test_addresses_nobody_may_reach(address):
    with pytest.raises(ConnectProblem, match="cannot be used"):
        await net.look_up(address, 80)


async def test_private_networks_can_be_blocked(monkeypatch):
    assert await net.look_up("127.0.0.1", 80) == "127.0.0.1"  # a company's own network is normal
    monkeypatch.setenv("BLOCK_PRIVATE_NETWORKS", "true")
    for address in ("127.0.0.1", "10.0.0.5", "::1", "192.168.1.1"):
        with pytest.raises(ConnectProblem):
            await net.look_up(address, 80)


async def test_a_name_that_leads_inside_is_refused(monkeypatch):
    class Loop:
        async def getaddrinfo(self, *a, **kw):
            return [(0, 0, 0, "", ("93.184.216.34", 443)), (0, 0, 0, "", ("169.254.169.254", 443))]
    monkeypatch.setattr(net.asyncio, "get_running_loop", Loop)
    with pytest.raises(ConnectProblem, match="cannot be used"):
        await net.look_up("innocent.example", 443)
