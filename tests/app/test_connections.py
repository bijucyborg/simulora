"""Files, what may be read, and the way from records to a plan, with a scripted model."""
import io
import json
import os
import uuid
from datetime import date, timedelta

import pytest
from conftest import as_owner, new_workspace, person
from openpyxl import Workbook
from test_chat import Script, chat

from app import connections
from connect import Collection, ConnectProblem, seen_fields

pytestmark = [pytest.mark.usefixtures("worker"),
              pytest.mark.skipif(not os.environ.get("TEST_DB_PORT"), reason="no TEST_DB_PORT: needs PostgreSQL")]
MONDAY = date.today() + timedelta(7 - date.today().weekday())


def workbook(jobs=6):
    """An invented bicycle workshop."""
    book = Workbook()
    book.remove(book.active)
    for name, *rows in (
            ("Team", ["Nr", "Name", "Hours", "Rate", "Can"], [1, "Anke Moor", 38, 24, "CHECK, FIX"], [2, "Boris Tal", 38, 22, "FIX"]),
            ("Places", ["Code", "Title", "Number"], ["CHECK", "Reception", 1], ["FIX", "Repair stand", 2]),
            ("Tasks", ["Kind", "Place", "Order", "Hours"], ["INSP", "CHECK", 1, 0.25], ["INSP", "FIX", 2, 1.5]),
            ("Jobs", ["Job", "Kind", "Pieces", "Due", "State"], ["A-1", "INSP", jobs, MONDAY + timedelta(3), "open"],
             ["A-0", "INSP", 9, MONDAY + timedelta(1), "done"])):
        sheet = book.create_sheet(name)
        for row in rows:
            sheet.append(row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def upload(start, content, name="Shop.xlsx"):
    with start() as client:
        return client.post("~/files", params={"name": name}, content=content)


def fill(system, table, sheet, columns, **kw):
    return "fill_table", {"match": {"table": table, "source": {"alias": "a", "connection": system, "collection": sheet},
                                    "columns": [{"to": k, **({"field": f"a.{v}"} if isinstance(v, str) else v)} for k, v in columns.items()], **kw}}


def matching(system):
    return [
        ("search_data", {"system_id": system, "words": []}),
        ("look_at", {"system_id": system, "collections": ["Team", "Jobs"]}),
        fill(system, "people", "Team", {"id": "Nr", "name": "Name", "hours_per_week": "Hours", "cost_per_hour": "Rate"}),
        fill(system, "abilities", "Team", {"person": "Nr", "step": {"field": "entry"}}, unfold="a.Can", split_by=","),
        fill(system, "steps", "Places", {"id": "Code", "name": "Title", "places": "Number"}),
        fill(system, "products", "Tasks", {"id": "Kind", "name": "Kind"}, where=[{"field": "a.Order", "test": "=", "value": 1}]),
        fill(system, "work", "Tasks", {"product": "Kind", "step": "Place", "position": "Order",
                                       "minutes": {"field": "a.Hours", "multiply_by": 60}}),
        fill(system, "demand", "Jobs", {"id": "Job", "product": "Kind", "quantity": "Pieces", "due": "Due"},
             where=[{"field": "a.State", "test": "=", "value": "open"}]),
        ("set_rows", {"table": "shifts", "rows": [{"id": "day", "name": "Day", "start": "08:00", "end": "16:30", "break_minutes": 30}]})]


BUILD = ("build_from_data", {"name": "Workshop", "currency": "EUR", "days": 5})
ASK = ("ask_user", {"question": "Is that right?", "about": "data", "found": ["2 people", "1 open job"], "choices": ["Yes", "No"]})


def test_from_a_file_to_a_plan_and_again(signed_app):
    made = upload(signed_app, workbook())
    assert made.status_code == 201 and made.json()["sheets"] == ["Team", "Places", "Tasks", "Jobs"]
    system = made.json()["id"]
    script = Script(*matching(system), BUILD, ASK)
    conversation, events, _ = chat(signed_app, script, "We work 8:00 to 16:30 with a 30 minute break. Do we finish next week?")
    assert "ask_user" in script.retries[0]  # nothing is built before somebody has seen what was understood
    found, looked = script.results[:2]
    assert {"collection": "Jobs", "label": "", "rows": 2} in found
    assert "Anke" not in json.dumps(script.results) and "Person 1" in looked["Team"]["fields"]["Name"]
    assert script.results[6]["minutes"] == {"lowest": 15, "highest": 90, "sum": 105}
    question = events[-1][1]
    assert question["found"] == ["2 people", "1 open job"] and len(question["steps"]) == 7
    assert any("Only where “State” is open" in s and "Shop.xlsx" in s for s in question["steps"])

    hours = matching(system)[-1]  # said once more after the confirmation: no second question
    script = Script(hours, BUILD, lambda r: ("run_plan", {"scenario_id": r[2]["scenario_id"]}), "All done in time.")
    chat(signed_app, script, "Yes", conversation=conversation)
    _, _, built, planned = script.results
    assert (built["people"], built["orders"], built["units_ordered"]) == (2, 1, 6) and planned["figures"]
    assert not [x for x in built["filled_in_by_you"] if x.startswith(("People", "Orders", "Shifts", "Work per kit"))]
    with signed_app() as client:
        [s] = client.get(f"~/conversations/{conversation}/scenarios").json()
        assert s["origin"]["systems"] == ["Shop.xlsx"] and len(s["origin"]["steps"]) == 7
        assert {w["name"] for w in s["data"]["workers"]} == {"Anke Moor", "Boris Tal"}
        [saved] = [x for x in client.get("~/data-sets").json() if x["name"] == "Workshop"]
        assert saved["works"]
        # The same file with new content: read again, and use the match in another chat without searching or asking.
        again = client.post("~/files", params={"name": "Shop.xlsx"}, content=workbook(jobs=7)).json()
        assert again["id"] == system and again["replaced"]
        assert client.post(f"~/scenarios/{s['id']}/refresh").status_code == 201
        assert client.get(f"~/conversations/{conversation}/scenarios").json()[1]["data"]["orders"][0]["quantity"] == 7
    script = Script(("use_saved_data", {"data_id": saved["id"]}), "Ready.")
    chat(signed_app, script, "Plan the workshop")
    assert script.results[0]["units_ordered"] == 7
    with signed_app() as client:
        assert client.delete(f"~/files/{system}").status_code == 204
        assert not client.get("~/data-sets").json()[0]["works"]
        assert client.post(f"~/scenarios/{s['id']}/refresh").status_code == 422
        assert client.delete(f"~/data-sets/{saved['id']}").status_code == 204


def test_nobody_is_made_up_while_matching(signed_app):
    script = Script(("set_rows", {"table": "people", "rows": [{"id": "1", "name": "Lars Holm"}]}),
                    ("set_rows", {"table": "arrivals", "rows": []}), "Who works?")
    chat(signed_app, script, "Plan next week")
    assert "Never make up people" in script.retries[0] and "no table arrivals" in script.retries[1]


def test_files_that_are_refused(client, settings):
    post = lambda name, content: client.post("~/files", params={"name": name}, content=content)
    assert post("a.exe", b"x").status_code == 422
    assert post("a.xlsx", b"not a workbook").status_code == 422
    assert post("big.csv", b"a,b\n" + b"1,2\n" * 5_200_000).status_code == 413
    made = post("../../etc/b.csv", b"a,b\n1,2\n").json()
    assert made["name"] == "b.csv"
    client.workspace = new_workspace(settings)
    client.become(person(settings, "admin", client.workspace)[1])
    assert client.get("~/systems").json() == [] and client.delete(f"~/files/{made['id']}").status_code == 404
    assert client.get(f"~/systems/{made['id']}/collections").status_code == 404


class Erp:
    """Holds more than planning needs."""
    name, rows_ = "Erp", {"sale.order": [{"id": 1}], "hr.payslip": [{"id": 1, "wage": 5000}]}

    async def collections(self):
        return [Collection(id="sale.order", label="Sales order"), Collection(id="hr.payslip", label="Salary slip")]

    async def count(self, c):
        return 1

    async def fields(self, c):
        return seen_fields(self.rows_[c])

    async def rows(self, c, fields=None, limit=0):
        return self.rows_[c]


def test_the_assistant_reads_only_what_was_chosen(signed_app, monkeypatch):
    monkeypatch.setattr(connections, "connect", lambda *a: Erp())
    with signed_app() as client:
        system = client.post("~/systems", json={"name": "Erp", "kind": "postgres", "secret": "pw", "settings": {
            "host": "db.example", "database": "d", "username": "u"}}).json()
        id_ = system["id"]
        assert not system["explorable"]
        assert [c["chosen"] for c in client.get(f"~/systems/{id_}/collections").json()] == [True, False]  # a suggestion only
    look = [("search_data", {"system_id": id_, "words": []}), ("look_at", {"system_id": id_, "collections": ["hr.payslip", "sale.order"]}), "Hm."]
    script = Script(*look)
    chat(signed_app, script)
    assert "Nothing may be read here yet" in script.results[0][0]["note"] and "5000" not in json.dumps(script.results)
    with signed_app() as client:
        assert client.put(f"~/systems/{id_}/readable", json={"collections": ["nothing"]}).status_code == 422
        assert client.put(f"~/systems/{id_}/readable", json={"collections": ["sale.order"]}).json() == {"chosen": 1}
    script = Script(*look)
    chat(signed_app, script)
    assert [x["collection"] for x in script.results[0]] == ["sale.order"]
    assert "not_readable" in script.results[1]["hr.payslip"] and "fields" in script.results[1]["sale.order"]
    with signed_app() as client:  # another address: choose again
        moved = {"name": "Erp", "kind": "postgres", "secret": "pw", "settings": {"host": "other.example", "database": "d", "username": "u"}}
        assert client.put(f"~/systems/{id_}", json=moved).json()["readable"] is None


def test_a_password_goes_nowhere_new(client, monkeypatch):
    seen = []

    def connect(name, kind, x, secret):
        seen.append(secret.get_secret_value())
        return Erp()
    monkeypatch.setattr("app.systems.connect", connect)
    base = {"url": "https://api.example", "sign_in": {"how": "oauth", "username": "id", "token_url": "https://login.example/token"}}
    made = client.post("~/systems", json={"name": "Api", "kind": "rest", "secret": "s3cret", "settings": base})
    assert made.status_code == 201 and "s3cret" not in made.text
    again = {"id": made.json()["id"], "name": "Api", "kind": "rest", "settings": base}
    assert client.post("~/systems/test", json=again).json()["ok"] and seen == ["s3cret"]
    for change in ({"token_url": "https://evil.example"}, {"how": "header", "header": "X-Key"}):
        moved = again | {"settings": base | {"sign_in": base["sign_in"] | change}}
        assert client.post("~/systems/test", json=moved).status_code == 422
    assert client.post("~/systems", json={"name": "x", "kind": "file", "secret": "x", "settings": {}}).status_code == 422
    assert client.post("~/systems", json={"name": "x", "kind": "rest", "secret": "x", "settings": {}}).status_code == 422


def test_another_account_means_choosing_again(client, monkeypatch):
    monkeypatch.setattr(connections, "connect", lambda *a: Erp())
    body = {"name": "Api 2", "kind": "rest", "secret": "s", "settings": {"url": "https://api.example", "sign_in": {"how": "basic", "username": "a"}}}
    id_ = client.post("~/systems", json=body).json()["id"]
    client.put(f"~/systems/{id_}/readable", json={"collections": ["sale.order"]}).raise_for_status()
    assert client.put(f"~/systems/{id_}", json=body | {"name": "Renamed"}).json()["readable"] == 1
    body["settings"]["sign_in"]["username"] = "b"
    assert client.put(f"~/systems/{id_}", json=body).json()["readable"] is None


async def test_a_list_without_readable_records_is_not_a_working_connection():
    class Shut(Erp):
        async def rows(self, *a, **kw):
            raise ConnectProblem("Erp refused the sign-in for this data.")
    with pytest.raises(ConnectProblem, match="refused the sign-in"):
        await connections.try_out(Shut())


def test_uploads_are_walled(settings, client):
    client.post("~/files", params={"name": f"{uuid.uuid4().hex}.csv"}, content=b"a,b\n1,2\n").raise_for_status()
    assert as_owner(settings, ("SELECT count(*) FROM uploads",))[0][0] >= 1
