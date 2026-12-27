"""Records as read from the example Odoo 18 and the stand-in systems, turned into scenarios."""
import copy
import json
from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from app.packs import PACKS
from data import DataProblem
from data.convert import load_plan, shift_plan

START, UTC, VIENNA = date(2026, 12, 28), ZoneInfo("UTC"), ZoneInfo("Europe/Vienna")


@pytest.fixture
def shift():
    return json.loads((Path(__file__).parent / "shift.json").read_text())


@pytest.fixture
def load():
    return json.loads((Path(__file__).parent / "load.json").read_text())


def packed(records, days=5, zone=UTC):
    data, notes = shift_plan(records["erp"], records["other"], START, days, zone)
    scenario = PACKS["shift_planning"].scenario.model_validate(data)
    assert PACKS["shift_planning"].validate(scenario) == []
    return scenario, " ".join(notes)


def shipped(records, days=14):
    data, notes = load_plan(records["erp"], records["other"], START, days, UTC)
    scenario = PACKS["load_planning"].scenario.model_validate(data)
    assert PACKS["load_planning"].validate(scenario) == []
    return scenario, " ".join(notes)


def test_shift_plan_from_both_systems(shift):
    s, notes = packed(shift)
    assert [(o.kit_id, o.quantity, o.due_day) for o in s.orders] == [
        ("HYG", 400, 1), ("SCH", 350, 2), ("PLAY", 220, 3), ("FAM", 150, 4), ("SCH", 250, 4)]
    family = next(k for k in s.kits if k.id == "FAM")
    assert {c.kit_id: c.quantity for c in family.components} == {"HYG": 2, "SCH": 1}
    assert [m.material_id for m in family.materials] == ["BOX"]
    assert [x.station_id for x in family.steps] == ["ASSY", "QC", "SEAL", "PAL"]
    blocks = next(m for m in s.materials if m.id == "BLOCKS")
    assert (blocks.on_hand, [(r.day, r.quantity) for r in blocks.receipts]) == (150, [(2, 40)])
    assert next(k for k in s.kits if k.id == "HYG").initial_stock == 80
    hugo = next(w for w in s.workers if w.name == "Hugo")
    assert (len(s.workers), hugo.max_weekly_minutes, hugo.hourly_cost_cents) == (24, 1350, 2300)
    assert next(w for w in s.workers if w.name == "Leo").unavailable_days == [1, 2]
    assert "Water container pack" in notes and "Absences taken into account: 4" in notes


def test_reasons_for_absence_are_never_read(shift):
    assert set(shift["other"]["absences"][0]) == {"person", "first_day", "last_day"}


def test_nothing_disappears_silently(shift):
    shift["erp"]["outgoing"][0]["date"] = "2026-12-20 10:00:00"
    shift["erp"]["outgoing"][-2]["date"] = "2027-02-01 10:00:00"
    late = shift["erp"]["outgoing"][-2]["origin"]
    shift["erp"]["incoming"][0]["date"] = "2026-12-20 10:00:00"
    shift["erp"]["bom_lines"][0]["product_qty"] = 1.5
    s, notes = packed(shift)
    assert s.orders[0].due_day == 0 and "Already late" in notes
    assert f"ship after this period: {late}" in notes
    assert "overdue are not counted on" in notes and "rounded up" in notes


def test_a_delivery_after_the_first_shift_counts_from_the_next_day(shift):
    shift["erp"]["incoming"] = [m | {"date": "2026-12-29 09:00:00"} for m in shift["erp"]["incoming"]]
    s, _ = packed(shift)
    assert {r.day for m in s.materials for r in m.receipts} == {2}


def test_local_time_decides_the_day(shift):
    shift["erp"]["outgoing"][0]["date"] = "2026-12-29 23:30:00"
    assert packed(shift)[0].orders[0].due_day == 1
    assert next(o for o in packed(shift, zone=VIENNA)[0].orders if o.kit_id == "HYG").due_day == 2


@pytest.mark.parametrize(("spoil", "says"), [
    (lambda r: r["other"]["stations"].pop(0), "PICK, which the workforce planner does not know"),
    (lambda r: r["erp"].update(operations=[]), "no packing steps"),
    (lambda r: r["erp"].update(outgoing=[]), "no open deliveries"),
    (lambda r: r["other"]["people"][0].update(currency="USD"), "prices in USD"),
    (lambda r: r["other"]["people"][0].update(cost_per_hour=None), "The cost of Amara is missing"),
    (lambda r: r["other"]["shifts"][0].update(start="early"), "not a time such as 06:00"),
    (lambda r: r["other"].update(people=[]), "Nobody in the workforce planner"),
])
def test_problems_are_explained(shift, spoil, says):
    spoil(shift)
    with pytest.raises(DataProblem, match=says):
        shift_plan(shift["erp"], shift["other"], START, 5, UTC)


def test_load_plan_from_both_systems(load):
    s, notes = shipped(load)
    assert {(o.carton_id, o.destination_id): o.quantity for o in s.orders}["HYG", "NORTH"] == 40  # 400 kits, 10 each
    hygiene = next(c for c in s.cartons if c.id == "HYG")
    assert (hygiene.length_mm, hygiene.weight_g) == (400, 8900)
    rail = next(x for x in s.services if x.id == "D-204")
    assert (rail.mode, rail.departs_minute, rail.cost_cents) == ("rail", 5 * 1440 + 720, {"20GP": 70000, "40HC": 120000})
    assert "times its own weight" in notes and "last carton is not full" in notes


def test_load_plan_names_what_it_leaves_out(load):
    load["other"]["departures"] = [x for x in load["other"]["departures"] if x["destination"] != "NORTH"]
    load["erp"]["packagings"] = [x for x in load["erp"]["packagings"] if "WATER" not in x["product_id"][1]]
    before = copy.deepcopy(load)
    s, notes = shipped(load)
    assert "to North hub" in notes and "Water container pack" in notes and load == before
    assert {o.destination_id for o in s.orders} == {"COAST", "HIGH"}
