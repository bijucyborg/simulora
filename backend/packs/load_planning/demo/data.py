"""Synthetic demo: relief supplies from one warehouse to three fictional hubs.

Every name, size, price and timetable here is invented.
"""
from __future__ import annotations

from datetime import date

from ..schema import CartonType, ContainerType, Docks, Order, Scenario, Service

DAY = 1440

QUESTIONS = [
    "How many pallets and containers do we need this week, and on which departures?",
    "What if the North hub needs everything a day earlier?",
    "What happens if the rail service is cancelled?",
    "How likely is it that every container arrives on time?",
]


def _carton(cid, name, l, w, h, kg, bears_kg, rotate=True):
    return CartonType(id=cid, name=name, length_mm=l, width_mm=w, height_mm=h, weight_g=int(kg * 1000),
                      max_load_on_top_g=int(bears_kg * 1000), can_rotate=rotate)


def _service(sid, name, mode, hub, departs_day, arrives_day, capacity, price20, price40, delay):
    return Service(id=sid, name=name, mode=mode, destination_id=hub, departs_minute=departs_day * DAY + 17 * 60,
                   arrives_minute=arrives_day * DAY + 9 * 60, capacity_containers=capacity,
                   cost_cents={"20ft": price20 * 100, "40hc": price40 * 100}, mean_delay_minutes=delay)


def scenario() -> Scenario:
    cartons = [
        _carton("water", "Water container pack", 400, 400, 320, 14, 90),
        _carton("blanket", "Blanket bale", 600, 400, 350, 11, 60),
        _carton("hygiene", "Hygiene kit carton", 400, 300, 250, 9, 45),
        _carton("school", "School kit carton", 400, 300, 220, 8, 40),
        _carton("play", "Play kit carton", 600, 400, 300, 7, 18),
    ]
    lines = [("north", 4, {"water": 180, "blanket": 120, "hygiene": 300}),
             ("coast", 9, {"school": 700, "play": 200, "hygiene": 400, "water": 240}),
             ("highland", 6, {"blanket": 200, "hygiene": 150, "school": 120})]
    orders = [Order(id=f"{hub}-{cid}", carton_id=cid, quantity=q, destination_id=hub, ready_minute=6 * 60,
                    due_minute=due * DAY + 18 * 60)
              for hub, due, wanted in lines for cid, q in wanted.items()]
    return Scenario(
        name="Relief supplies to three hubs", start_date=date(2027, 1, 4), cartons=cartons, orders=orders,
        containers=[ContainerType(id="20ft", name="20 ft container", length_mm=5898, width_mm=2352,
                                  height_mm=2393, max_payload_g=28_000_000),
                    ContainerType(id="40hc", name="40 ft high cube", length_mm=12032, width_mm=2352,
                                  height_mm=2698, max_payload_g=26_500_000)],
        services=[
            _service("n-truck1", "North road, Tuesday", "truck", "north", 1, 3, 4, 900, 1500, 180),
            _service("n-truck2", "North road, Wednesday", "truck", "north", 2, 4, 4, 900, 1500, 180),
            _service("c-truck", "Coast road, Wednesday", "truck", "coast", 2, 4, 3, 1600, 2600, 240),
            _service("c-vessel", "Coast sailing, Thursday", "vessel", "coast", 3, 9, 6, 650, 1100, 600),
            _service("h-rail", "Highland rail, Wednesday", "rail", "highland", 2, 5, 3, 700, 1200, 360),
            _service("h-truck", "Highland road, Friday", "truck", "highland", 4, 6, 3, 1300, 2200, 240),
        ],
        docks=Docks(count=2),
    )
