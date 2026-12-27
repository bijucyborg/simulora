"""Synthetic demo: a fictional relief warehouse packing children's aid kits.

Every name, rate and quantity here is invented.
"""
from __future__ import annotations

from datetime import date

from ..schema import Component, Kit, Order, Rules, Scenario, Shift, Station, Step, Worker

NAMES = ["Amara", "Bram", "Chloe", "Dario", "Elif", "Farid", "Greta", "Hugo", "Ines", "Jonas", "Kavya", "Leo", "Mina", "Noor", "Oskar", "Priya", "Quinn", "Rosa", "Samir", "Tove", "Umar", "Vera", "Wen", "Yusuf"]
SKILLS = [("picking", "assembly"), ("assembly", "sealing"), ("assembly", "checking"),
          ("picking", "palletising"), ("assembly", "sealing", "palletising"), ("picking", "assembly", "checking")]

QUESTIONS = [
    "Who should work where this week to finish every order at the lowest cost?",
    "What happens if two people are off sick on Wednesday?",
    "Could we take 200 more hygiene kits by Friday?",
    "Which station is holding us up?",
]


def _steps(**minutes: float) -> list[Step]:
    return [Step(station_id=k, minutes_per_unit=v) for k, v in minutes.items()]


def scenario() -> Scenario:
    return Scenario(
        name="Children's aid kits: one week", start_date=date(2027, 1, 4), days=5,
        shifts=[Shift(id="early", name="Early", start_minute=360, duration_minutes=480, break_minutes=30),
                Shift(id="late", name="Late", start_minute=840, duration_minutes=480, break_minutes=30)],
        stations=[Station(id="picking", name="Picking", seats=5), Station(id="assembly", name="Assembly", seats=8),
                  Station(id="checking", name="Quality check", seats=2),
                  Station(id="sealing", name="Sealing", seats=3),
                  Station(id="palletising", name="Palletising", seats=2)],
        workers=[Worker(id=n.lower(), name=n, skills=list(SKILLS[i % len(SKILLS)]),
                        hourly_cost_cents=(2100, 2300, 2650)[i % 3],
                        max_weekly_minutes=1350 if i % 8 == 7 else 2250,
                        unavailable_days=[i % 5] if i % 6 == 5 else []) for i, n in enumerate(NAMES)],
        kits=[
            Kit(id="hygiene", name="Child hygiene kit", initial_stock=80,
                steps=_steps(picking=3, assembly=6, checking=1, sealing=1.5, palletising=0.8)),
            Kit(id="school", name="School kit", steps=_steps(picking=4, assembly=7.5, checking=1.2, sealing=1.5,
                                                             palletising=0.8)),
            Kit(id="play", name="Early childhood play kit",
                steps=_steps(picking=6, assembly=12, checking=2.5, sealing=2, palletising=1.5)),
            Kit(id="family", name="Family box (2 hygiene + 1 school)",
                components=[Component(kit_id="hygiene", quantity=2), Component(kit_id="school", quantity=1)],
                steps=_steps(assembly=5, checking=1.5, sealing=2.5, palletising=2)),
        ],
        orders=[Order(id="ORD-101", kit_id="hygiene", quantity=400, due_day=1),
                Order(id="ORD-102", kit_id="school", quantity=350, due_day=2),
                Order(id="ORD-103", kit_id="play", quantity=220, due_day=3),
                Order(id="ORD-104", kit_id="family", quantity=150, due_day=4),
                Order(id="ORD-105", kit_id="school", quantity=250, due_day=4)],
        rules=Rules(slack_percent=10),
    )
