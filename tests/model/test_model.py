from datetime import date
from zoneinfo import ZoneInfo

import pytest

from agent.guide import State, _agreement, _masked
from model.build import PlanSettings, Queue, QueueSettings, Unclear, queue_model, work_plan
from model.check import _wait
from model.check import test_plan as run_plan
from model.check import test_queue as run_queue
from model.tables import clean
from packs.shift_planning.schema import Plan
from packs.shift_planning.verify import verify

BERLIN = ZoneInfo("Europe/Berlin")
MONDAY = PlanSettings(first_day=date(2026, 6, 1), days=5)


def tables(**changes):
    raw = {
        "people": [{"id": 1, "cost_per_hour": 20, "hours_per_week": 40}, {"id": 2.0}, {"id": 3}],
        "abilities": [{"person": "1", "step": "*"}, {"person": "2", "step": "CUT"}],
        "absences": [{"person": "1", "first_day": "2026-05-30", "last_day": "2026-06-01"}],
        "shifts": [{"id": "D", "start": "8.5", "end": "16:30", "break_minutes": 30}],
        "steps": [{"id": "CUT", "places": 2}, {"id": "SEW", "places": 1}],
        "products": [{"id": "coat"}, {"id": "gift"}], "parts": [{"id": "zip", "in_stock": 3}],
        "work": [{"product": "coat", "step": "SEW", "position": 2, "minutes": 60},
                 {"product": "coat", "step": "CUT", "position": 1, "minutes": 30}],
        "contents": [{"product": "coat", "item": "zip", "quantity": 1}],
        "deliveries": [{"item": "zip", "arrives": "2026-06-04", "quantity": 1}, {"item": "zip", "arrives": "2026-05-01", "quantity": 99}],
        "demand": [{"id": "J1", "product": "coat", "quantity": 6, "due": "2026-06-05"},
                   {"id": "J2", "product": "gift", "quantity": 1, "due": "2026-06-05"},
                   {"id": "J3", "product": "coat", "quantity": 1, "due": "2026-07-05"}]}
    return {k: clean(k, v).rows for k, v in (raw | changes).items()}


def test_work_plan_and_its_notes():
    s, notes = work_plan(tables(), MONDAY, BERLIN)
    assert [x.station_id for x in s.kits[0].steps] == ["CUT", "SEW"] and s.shifts[0].start_minute == 510
    assert {w.id: w.unavailable_days for w in s.workers} == {"1": [0], "2": []}
    assert [(r.day, r.quantity) for r in s.materials[0].receipts] == [(4, 1)]  # known by its day only: counts from the next
    text = " ".join(notes)
    for part in ("gift", "J3", "People left out, because they can do none of these steps: 1", "overdue are not counted on"):
        assert part in text
    tested = run_plan(s, seconds=4)
    assert tested.raw["plan"]["unmet_units"] == 2 and tested.ok
    assert verify(s, Plan.model_validate(tested.raw["plan"])) == []


def test_moments_are_read_in_local_time():
    due = [{"id": "J", "product": "coat", "quantity": 1, "due": "2026-06-02T23:00:00Z"}]  # 01:00 on the 3rd in Berlin
    assert work_plan(tables(demand=due), MONDAY, BERLIN)[0].orders[0].due_day == 2


@pytest.mark.parametrize("change, text", [
    ({"steps": [{"id": "cutting", "places": 1}]}, "not in the table steps"), ({"people": []}, "people is still empty"),
    ({"abilities": [{"person": "1", "step": "x"}]}, "Nobody can do any")])
def test_what_is_missing_is_said(change, text):
    with pytest.raises(Unclear, match=text):
        work_plan(tables(**change), MONDAY, BERLIN)


def test_cleaning_reports_what_it_drops():
    c = clean("parts", [{"id": "a", "in_stock": 1}, {"id": "a", "in_stock": 2}, {"id": None, "in_stock": 1}, {"id": "b", "in_stock": "many"}])
    assert [r["id"] for r in c.rows] == ["a"] and len(c.left_out) == 3 and "'many'" in " ".join(c.left_out)
    assert "also needs: in_stock" in clean("parts", [{"id": "a"}]).problems[0]


def test_queue_agrees_with_theory():
    days = 1440 * 3
    q = Queue(opens=0, closes=days, target=10, places={"d": 1}, names={"d": "Desk"}, routes={"c": [("d", 5.0)]}, arrivals=[("c", 0, days, 8.0)])
    rate, busy = 8 / 60, 8 / 60 * 5
    expected = rate * 25 * (1 + 0.5**2) / (2 * (1 - busy))  # Pollaczek-Khinchine
    found = _wait(q, days=40)
    assert abs(found["mean"] - expected) < 2 * found["error"]


def test_queue_model():
    t = {"steps": [{"id": "d", "places": 2}], "products": [{"id": "c"}], "work": [{"product": "c", "step": "d", "minutes": 5}],
         "arrivals": [{"product": "c", "start": "09:00", "end": "12:00", "per_hour": 20}, {"product": "c", "start": "18:00", "end": "19:00", "per_hour": 9}]}
    q, notes = queue_model({k: clean(k, v).rows for k, v in t.items()}, QueueSettings(opens="09:00", closes="17:00"))
    assert len(q.arrivals) == 1 and "outside the opening hours" in notes[0]
    assert run_queue(q).ok
    q.places["d"] = 0
    assert not run_queue(q).ok


def test_ids_that_do_not_agree_are_reported():
    t = {"steps": [{"id": "PICK"}], "work": [{"product": "p", "step": "7"}], "products": [{"id": "p"}]}
    assert len(_agreement(t, "work")) == 1 and "PICK" in _agreement(t, "work")[0]


def test_names_and_private_details_are_hidden():
    s = State(today=date.today(), zone=BERLIN)
    assert _masked(s, "/api/employees", "displayName", "Amara Example") == "Person 1" == _masked(s, "x", "employee_name", "Amara Example")
    assert _masked(s, "x", "private_email", "a@b.example") == "(hidden)" and _masked(s, "products", "name", "Soap") == "Soap"
    assert len(s.people) == 1
