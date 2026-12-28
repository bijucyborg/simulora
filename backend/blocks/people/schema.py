from __future__ import annotations

from pydantic import Field

from engine.base import Model


class Person(Model):
    id: str
    name: str
    skills: list[str] = Field(description="Ids of the places this person can work at")
    hourly_cost_cents: int = Field(ge=0)
    max_weekly_minutes: int = Field(default=2400, ge=0)
    unavailable_days: list[int] = Field(default_factory=list, description="Day numbers, 0 is the first day")


class Place(Model):
    """Where people work: a station, a ward, a desk. Work steps use the place with the same id."""
    id: str
    name: str
    seats: int = Field(ge=0, description="Most people who can work here at the same time")


class Need(Model):
    """People who have to be there, whatever the amount of work."""
    id: str
    place_id: str
    people: int = Field(gt=0)
    shift_ids: list[str] = Field(default_factory=list, description="Empty: every shift")
    days: list[int] = Field(default_factory=list, description="Empty: every day")


class People(Model):
    people: list[Person] = Field(min_length=1)
    places: list[Place] = Field(min_length=1)
    needs: list[Need] = Field(default_factory=list)
    min_rest_minutes: int = Field(default=660, ge=0)
    max_days_per_week: int = Field(default=5, ge=0, le=7)
    fairness_cents_per_hour: int = Field(
        default=10, ge=0, description="Weight on the gap between the most and least worked person")


class Assignment(Model):
    person_id: str
    day: int
    shift_id: str
    place_id: str


class Gap(Model):
    need_id: str
    day: int
    shift_id: str
    missing: int


class Roster(Model):
    assignments: list[Assignment] = Field(default_factory=list)
    gaps: list[Gap] = Field(default_factory=list, description="Needs that could not be met")
    cost_cents: int = 0

    @property
    def missing(self) -> int:
        return sum(g.missing for g in self.gaps)
