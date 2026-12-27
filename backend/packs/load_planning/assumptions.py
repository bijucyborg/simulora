from __future__ import annotations

from ..fields import Entry, Row, Section
from .schema import Scenario


def assumptions(s: Scenario) -> list[Section]:
    cartons = {c.id: c for c in s.cartons}
    types = {t.id: t.name for t in s.containers}
    p, d, r = s.pallet, s.docks, s.rules
    return [
        Section(title="Orders", rows=[Row(label=f"{cartons[o.carton_id].name} to {o.destination_id.title()}", entries=[
            Entry(label="Cartons", path=f"orders[{o.id}].quantity", kind="count", value=o.quantity, min=1, max=20000),
            Entry(label="Arrives by", path=f"orders[{o.id}].due_minute", kind="moment", value=o.due_minute, min=1),
        ]) for o in s.orders]),
        Section(title="Departures", rows=[Row(label=x.name, entries=[
            Entry(label="Leaves", path=f"services[{x.id}].departs_minute", kind="moment", value=x.departs_minute, min=1),
            Entry(label="Arrives", path=f"services[{x.id}].arrives_minute", kind="moment", value=x.arrives_minute, min=1),
            Entry(label="Containers at most", path=f"services[{x.id}].capacity_containers", kind="count",
                  value=x.capacity_containers, min=0),
            *(Entry(label=f"Price, {types[t]}", path=f"services[{x.id}].cost_cents.{t}", kind="money", value=c, min=0)
              for t, c in x.cost_cents.items()),
        ]) for x in s.services]),
        Section(title="Pallets", rows=[
            Row(label="Height with the pallet", entries=[
                Entry(label="At most", path="pallet.max_height_mm", kind="length", value=p.max_height_mm, min=1)]),
            Row(label="Load on one pallet", entries=[
                Entry(label="At most", path="pallet.max_load_g", kind="weight", value=p.max_load_g, min=1)]),
            Row(label="Pallets may stand on each other", entries=[
                Entry(label="Allowed", path="rules.stack_pallets", kind="toggle", value=r.stack_pallets)]),
        ]),
        Section(title="Loading and delays", rows=[
            Row(label="Loading docks", entries=[
                Entry(label="In use at once", path="docks.count", kind="count", value=d.count, min=1)]),
            Row(label="Loading time per pallet", entries=[
                Entry(label="Minutes", path="docks.minutes_per_pallet", kind="count", value=d.minutes_per_pallet, min=1)]),
            Row(label="Arrive early, to absorb delays", entries=[
                Entry(label="At least", path="rules.arrival_buffer_minutes", kind="minutes",
                      value=r.arrival_buffer_minutes, min=0)]),
        ]),
        Section(title="Cartons", rows=[Row(label=c.name, entries=[
            Entry(label="", kind="text", value=f"{c.length_mm / 10:g} × {c.width_mm / 10:g} × {c.height_mm / 10:g} cm, "
                                               f"{c.weight_g / 1000:g} kg, carries {c.max_load_on_top_g / 1000:g} kg"),
        ]) for c in s.cartons]),
    ]
