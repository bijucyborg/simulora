"""Hiding names and private details before records are shown to an AI model. By field name, so it can miss some."""
from __future__ import annotations

import re

PERSONAL = re.compile(r"e-?mail|phone|mobil|street|birth|geburt|address|adresse|\bssn\b|iban|passport|private", re.IGNORECASE)
NAMES = re.compile(r"name|vorname|nachname|display|label", re.IGNORECASE)
PEOPLE = re.compile(r"employ|worker|person|staff|people|team|mitarbeit|personal|user|\bhr\b|hr\.|colleague|crew|nurse|driver", re.IGNORECASE)


def masked(people: dict[str, str], collection: str, field: str, value: object) -> object:
    """`people` remembers who became Person 1."""
    if value in (None, "") or not isinstance(value, str):
        return value
    if PERSONAL.search(field):
        return "(hidden)"
    if NAMES.search(field) and (PEOPLE.search(field) or PEOPLE.search(collection)):
        return people.setdefault(value, f"Person {len(people) + 1}")
    return value
