"""A load that is planned in a moment."""
from packs.load_planning import schema

SMALL = schema.Scenario.model_validate({
    "name": "Small", "start_date": "2027-01-04",
    "cartons": [{"id": "b", "name": "Box", "length_mm": 400, "width_mm": 400, "height_mm": 250, "weight_g": 10000,
                 "max_load_on_top_g": 100000}],
    "orders": [{"id": "o", "carton_id": "b", "quantity": 24, "destination_id": "d", "due_minute": 4000}],
    "containers": [{"id": "20", "name": "20 ft", "length_mm": 5898, "width_mm": 2352, "height_mm": 2393,
                    "max_payload_g": 28000000}],
    "services": [{"id": "s", "name": "Tuesday truck", "mode": "truck", "destination_id": "d", "departs_minute": 2000,
                  "arrives_minute": 3000, "capacity_containers": 5, "cost_cents": {"20": 123400}}],
}).model_dump(mode="json")
