from agent.paths import Change
from agent.provenance import after_change, assumed, summary, unknown_people
from app.packs import PACKS

PACK = PACKS["shift_planning"]
TEXT = "Ana and Ben cost 20 euros an hour and work at Packing. 100 boxes by Friday, 10 minutes each, 8 to 16."


def scenario(**kw):
    return PACK.scenario.model_validate({
        "start_date": "2027-01-04", "days": 5, "shifts": [{"id": "d", "name": "Day", "start_minute": 480, "duration_minutes": 480}],
        "stations": [{"id": "p", "name": "Packing", "seats": 3}],
        "workers": [{"id": n, "name": n, "skills": ["p"], "hourly_cost_cents": 2000} for n in ("Ana", "Ben")],
        "kits": [{"id": "k", "name": "Box", "steps": [{"station_id": "p", "minutes_per_unit": 10}]}],
        "orders": [{"id": "o", "kit_id": "k", "quantity": 100, "due_day": 4}]} | kw)


def test_only_what_nobody_said_is_marked():
    s = scenario()
    keys = assumed(PACK.assumptions, s, [TEXT])
    assert summary(PACK.assumptions, s, keys) == ["Period", "Stations: Places", "People: Hours per week"]
    assert "People: Cost per hour" in summary(PACK.assumptions, s, assumed(PACK.assumptions, s, ["Plan 100 boxes"]))


def test_changes_by_people_and_by_the_assistant():
    s = scenario()
    path = "stations[p].seats"
    changed = scenario(stations=[{"id": "p", "name": "Packing", "seats": 7}])
    change = [Change(op="set", path=path, value="7")]
    assert after_change(PACK.assumptions, s, changed, [path], change, None) == []  # a person typed it
    assert after_change(PACK.assumptions, s, changed, [], change, [TEXT]) == [path]
    assert after_change(PACK.assumptions, s, changed, [], change, ["make it 7 places"]) == []
    more = scenario(orders=[{"id": "o", "kit_id": "k", "quantity": 120, "due_day": 4}])
    up = [Change(op="multiply", path="orders[o].quantity", value="1.2")]
    assert after_change(PACK.assumptions, s, more, [], up, ["20% more"]) == []


def test_people():
    assert unknown_people(["Ana", "Lars Hansen"], ["ana is here"], set()) == (["Lars Hansen"], 0)
    assert unknown_people(["Person 1", "Person 2"], [""], set()) == ([], 2)
    assert unknown_people(["Lars 1", "Mette 2"], [""], set())[0] == ["Lars 1", "Mette 2"]
    assert unknown_people(["Lars Hansen"], [""], {"Lars Hansen"}) == ([], 0)
    assert unknown_people(["Ana"], ["Anabel"], set())[0] == ["Ana"]
