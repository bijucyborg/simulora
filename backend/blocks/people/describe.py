"""People in plain words: problems, key figures and assumptions."""
from __future__ import annotations

from collections import Counter

from packs.fields import Entry, Row, Section
from packs.figures import Figure

from .schema import People, Roster

RELAXATIONS = {
    "people.rest": "Allowing a shorter rest between shifts",
    "people.weekly_hours": "Allowing overtime beyond the weekly hours limit",
    "people.days_per_week": "Allowing more working days per week",
    "people.seats": "Making room for more people",
    "people.skills": "Training everyone for every place",
}


def validate(problem, me: People) -> list[str]:
    out, days = [], problem.frame.days
    for label, items in (("person", me.people), ("place", me.places), ("need", me.needs)):
        out += [f"The {label} id '{i}' is used {n} times. Each needs its own id."
                for i, n in Counter(x.id for x in items).items() if n > 1]
    places = {x.id for x in me.places}
    for p in me.people:
        out += [f"{p.name} is trained for '{x}', which is not a place in this plan." for x in sorted(set(p.skills) - places)]
        out += [f"{p.name} is marked away on day {d + 1}, outside the {days}-day plan." for d in p.unavailable_days
                if not 0 <= d < days]
    for n in me.needs:
        if n.place_id not in places:
            out.append(f"{n.id} needs people at '{n.place_id}', which does not exist.")
        elif not any(n.place_id in p.skills for p in me.people):
            out.append(f"Nobody is trained for '{n.place_id}', where {n.id} needs people.")
        out += [f"{n.id} needs people in the shift '{x}', which does not exist." for x in n.shift_ids if x not in problem.frame.shift]
        out += [f"{n.id} needs people on day {d + 1}, outside the {days}-day plan." for d in n.days if not 0 <= d < days]
    return out


def figures(problem, me: People, mine: Roster) -> list[Figure]:
    minutes = {x.id: x.work_minutes for x in problem.frame.shifts}
    out = [Figure(label="Labour cost", value=mine.cost_cents, unit="money", currency=problem.currency),
           Figure(label="People working", value=len({a.person_id for a in mine.assignments})),
           Figure(label="Hours planned", value=sum(minutes[a.shift_id] for a in mine.assignments) / 60, unit="hours")]
    if me.needs:
        out.append(Figure(label="Shifts with too few people", value=len({(g.need_id, g.day, g.shift_id) for g in mine.gaps})))
    return out


def assumptions(problem, me: People) -> list[Section]:
    at, places = "blocks.people", {x.id: x.name for x in me.places}
    who = problem.word("person")
    out = [
        Section(title="Working rules", rows=[
            Row(label="Rest between two shifts", entries=[
                Entry(label="At least", path=f"{at}.min_rest_minutes", kind="minutes", value=me.min_rest_minutes, min=0)]),
            Row(label="Working days per week", entries=[
                Entry(label="At most", path=f"{at}.max_days_per_week", kind="count", value=me.max_days_per_week, min=0, max=7)])]),
        Section(title="Places", rows=[Row(label=x.name, entries=[
            Entry(label="Room for", path=f"{at}.places[{x.id}].seats", kind="count", value=x.seats, min=0)]) for x in me.places])]
    if me.needs:
        out.append(Section(title="People who must be there", rows=[Row(label=n.id, entries=[
            Entry(label=places.get(n.place_id, n.place_id), path=f"{at}.needs[{n.id}].people", kind="count", value=n.people, min=1)])
            for n in me.needs]))
    return [*out, Section(title=f"Every {who}", help="Mark the days someone cannot work.", rows=[Row(label=p.name, entries=[
        Entry(label="Away", path=f"{at}.people[{p.id}].unavailable_days", kind="days", value=p.unavailable_days),
        Entry(label="Hours per week", path=f"{at}.people[{p.id}].max_weekly_minutes", kind="minutes", value=p.max_weekly_minutes, min=0),
        Entry(label="Cost per hour", path=f"{at}.people[{p.id}].hourly_cost_cents", kind="money", value=p.hourly_cost_cents, min=0),
        Entry(label="Can work at", kind="text", value=", ".join(places.get(k, k) for k in p.skills))]) for p in me.people])]


def easier(me: People) -> People:
    return me.model_copy(update={
        "people": me.people + [p.model_copy(update={"id": p.id + "+"}) for p in me.people],
        "places": [x.model_copy(update={"seats": x.seats * 2}) for x in me.places]})
