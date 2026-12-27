import json

import pytest

from agent.grounding import unfounded
from agent.paths import Change, PathError, apply, places, shorten

DATA = {"workers": [{"id": "ana", "pay": 2000, "off": []}, {"id": "ben", "pay": 2100, "off": [1]}],
        "rules": {"slack": 0.5}, "plain": [5, 6, 7]}


def change(op, path, value=None):
    return Change(op=op, path=path, value="" if value is None else json.dumps(value))


def test_changes_do_not_touch_the_original():
    new, done = apply(DATA, [
        change("set", "workers[ana].off", [0, 1]), change("add_item", "workers[ben].off", 4),
        change("multiply", "workers[*].pay", 1.1), change("increase", "rules.slack", -0.5),
        change("remove", "plain[1]")])
    assert new == {"workers": [{"id": "ana", "pay": 2200, "off": [0, 1]}, {"id": "ben", "pay": 2310, "off": [1, 4]}],
                   "rules": {"slack": 0.0}, "plain": [5, 7]}
    assert DATA["workers"][0] == {"id": "ana", "pay": 2000, "off": []} and DATA["plain"] == [5, 6, 7]
    assert "workers[ana].off: [] -> [0, 1]" in done and "plain[1]: removed" in done


def test_remove_all():
    assert apply(DATA, [change("remove", "plain[*]")])[0]["plain"] == []


@pytest.mark.parametrize("bad", [
    change("set", "workers[zoe].pay", 1), change("set", "nope", 1), change("set", "workers..pay", 1),
    change("increase", "workers[ana].id", 1), change("multiply", "rules.slack", "x"), change("remove", "rules"),
    change("add_item", "rules", 1), Change(op="set", path="rules.slack", value="{oops"), change("set", "", {}),
])
def test_bad_changes(bad):
    with pytest.raises(PathError):
        apply(DATA, [bad])


def test_error_lists_what_exists():
    with pytest.raises(PathError, match="ana, ben"):
        places(DATA, "workers[zoe]")


def test_long_lists_are_cut():
    assert shorten(list(range(100)), items=2) == [0, 1, "... 98 more, 100 in total"]


SOURCE = ['{"cost": "4,450.00 EUR", "chance": "62%", "day": "2027-01-04", "cartons": 2610, "id": "ORD-101"}']


@pytest.mark.parametrize("reply,missing", [
    ("It costs 4,450.00 EUR, or 4,450 EUR.", []), ("Kosten: 4.450,00 €, Chance 62 %, 2.610 Kartons.", []),
    ("On 4 January 2027, order ORD-101 leaves.", []), ("1. First\n2. Second\n3. Third", []),
    ("There are two options and 1 risk.", []), ("It costs 4,451 EUR.", ["4,451"]), ("You save 12.5%.", ["12.5"]),
    ("About 26 cartons.", ["26"]), ("It costs **5,000 EUR**.", ["5,000"]),
])
def test_unfounded_numbers(reply, missing):
    assert unfounded(reply, SOURCE) == missing
