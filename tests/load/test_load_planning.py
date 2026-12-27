import random
from datetime import date

import pytest

from packs.load_planning.demo.data import scenario as demo
from packs.load_planning.pallets import build_pallets
from packs.load_planning.patterns import layer
from packs.load_planning.schema import (
    CartonType,
    ContainerType,
    Order,
    PalletType,
    Rules,
    Scenario,
    Service,
)
from packs.load_planning.simulate import Settings, simulate
from packs.load_planning.solve import solve
from packs.load_planning.validate import validate
from packs.load_planning.verify import verify

BOX = CartonType(id="b", name="Box", length_mm=400, width_mm=400, height_mm=250, weight_g=10_000,
                 max_load_on_top_g=100_000)
TWENTY = ContainerType(id="20", name="20 ft", length_mm=5898, width_mm=2352, height_mm=2393,
                       max_payload_g=28_000_000)


def service(**kw):
    return Service(**{"id": "s", "name": "S", "mode": "truck", "destination_id": "d", "departs_minute": 2000,
                      "arrives_minute": 3000, "capacity_containers": 5, "cost_cents": {"20": 1000}, **kw})


def scenario(**kw) -> Scenario:
    base = {"start_date": date(2027, 1, 4), "cartons": [BOX], "containers": [TWENTY], "services": [service()],
            "orders": [Order(id="o", carton_id="b", quantity=24, destination_id="d", due_minute=4000)]}
    return Scenario(**{**base, **kw})


def order(quantity, **kw):
    return Order(**{"id": "o", "carton_id": "b", "quantity": quantity, "destination_id": "d",
                    "due_minute": 4000, **kw})


def checked(s):
    plan = solve(s, time_limit=4)
    assert verify(s, plan) == []
    return plan


@pytest.mark.parametrize("args,count", [
    ((1200, 800, 400, 400, True), 6), ((1200, 800, 600, 400, True), 4), ((1200, 800, 400, 300, True), 8),
    ((1200, 800, 700, 500, True), 2), ((1200, 800, 700, 500, False), 1), ((1200, 800, 1300, 100, False), 0),
])
def test_layer_patterns(args, count):
    rects = layer(*args)
    assert len(rects) == count
    assert all(0 <= r.x and r.x + r.length <= args[0] and 0 <= r.y and r.y + r.width <= args[1] for r in rects)


def test_exact_pallet_count():
    # 6 per layer, (1200 - 144) // 250 = 4 layers: 24 boxes per pallet.
    assert len(build_pallets(scenario())) == 1
    assert len(build_pallets(scenario(orders=[order(25)]))) == 2


def test_fragile_cartons_limit_the_stack():
    weak = BOX.model_copy(update={"max_load_on_top_g": 10_000})  # carries only one box above
    pallets = build_pallets(scenario(cartons=[weak]))
    assert len(pallets) == 2 and max(p.height_mm for p in pallets) == 144 + 2 * 250
    assert checked(scenario(cartons=[weak])).status == "complete"


def test_weight_limit():
    s = scenario(pallet=PalletType(max_load_g=120_000))
    assert len(build_pallets(s)) == 2


def test_heavy_carton_is_not_stacked_on_a_weak_one():
    weak = BOX.model_copy(update={"id": "w", "max_load_on_top_g": 1000, "weight_g": 500})
    s = scenario(cartons=[BOX, weak], orders=[order(6), order(6, id="p", carton_id="w")])
    plan = checked(s)
    assert len(plan.pallets) == 1
    assert [b.carton_id for b in plan.pallets[0].boxes if b.z == 0] == ["b"] * 6


def test_cheapest_container_mix_and_balance():
    big = ContainerType(id="40", name="40 ft", length_mm=12032, width_mm=2352, height_mm=2698,
                        max_payload_g=26_500_000)
    s = scenario(containers=[TWENTY, big], services=[service(cost_cents={"20": 1000, "40": 1500})],
                 orders=[order(24 * 15)], rules=Rules(stack_pallets=False))
    plan = checked(s)
    assert plan.freight_cost_cents == 1500 and [c.type_id for c in plan.containers] == ["40"]


def test_one_pallet_is_centred():
    plan = checked(scenario())
    (only,) = plan.containers[0].placements
    assert abs(only.x + only.length_mm / 2 - TWENTY.length_mm / 2) <= TWENTY.length_mm * 0.05


@pytest.mark.parametrize("changes,reason", [
    ({"orders": [order(24, due_minute=2500)]}, "No departure arrives"),
    ({"orders": [order(24, ready_minute=1990)]}, "not ready early enough"),
    ({"services": [service(capacity_containers=0)]}, "full"),
    ({"containers": [TWENTY.model_copy(update={"height_mm": 500})]}, "does not fit"),
])
def test_reasons_for_unshipped_pallets(changes, reason):
    plan = checked(scenario(**changes))
    assert plan.status == "partial" and reason in plan.unshipped[0].reason


def test_arrival_buffer_moves_to_the_earlier_departure():
    early = service(id="early", departs_minute=1500, arrives_minute=2000, cost_cents={"20": 5000})
    s = scenario(services=[service(), early])
    assert checked(s).containers[0].service_id == "s"
    s.rules.arrival_buffer_minutes = 1500
    assert checked(s).containers[0].service_id == "early"


def test_validation_messages():
    s = scenario(cartons=[BOX.model_copy(update={"length_mm": 2000})],
                 orders=[order(1, destination_id="nowhere"), order(1, id="x", carton_id="ghost")])
    text = " ".join(validate(s))
    for part in ("larger than the pallet", "no departure goes", "'ghost'"):
        assert part in text
    with pytest.raises(ValueError):
        solve(s)


def test_checker_catches_tampering():
    s = scenario(orders=[order(48)])
    good = checked(s)

    def broken(edit):
        plan = good.model_copy(deep=True)
        edit(plan)
        return " ".join(verify(s, plan))

    def set_box(**kw):
        def edit(plan):
            for k, v in kw.items():
                setattr(plan.pallets[0].boxes[-1], k, v)
        return edit

    assert "same space" in broken(set_box(x=plan_x(good), y=0, z=0))
    assert "overhangs" in broken(set_box(x=1100))
    assert "not supported" in broken(set_box(z=2000))
    assert "cartons palletised" in broken(lambda p: p.pallets[0].boxes.pop())
    assert "one container" in broken(lambda p: p.containers[0].placements.pop())
    assert "out of balance" in broken(lambda p: [setattr(q, "x", 0) for q in p.containers[0].placements])
    assert "sticks out" in broken(lambda p: setattr(p.containers[0].placements[0], "x", 9000))
    assert "freight cost" in broken(lambda p: setattr(p, "freight_cost_cents", 1))


def plan_x(plan):
    return plan.pallets[0].boxes[0].x


@pytest.mark.parametrize("seed", range(10))
def test_random_plans_obey_every_rule(seed):
    r = random.Random(seed)
    cartons = [CartonType(id=f"c{i}", name=f"C{i}", length_mm=r.choice([200, 300, 400, 600]),
                          width_mm=r.choice([200, 250, 400]), height_mm=r.choice([150, 220, 300, 410]),
                          weight_g=r.randint(1000, 25_000), max_load_on_top_g=r.choice([0, 20_000, 60_000, 200_000]),
                          can_rotate=r.random() < 0.8) for i in range(4)]
    big = ContainerType(id="40", name="40 ft", length_mm=12032, width_mm=2352, height_mm=2698,
                        max_payload_g=r.choice([8_000_000, 26_500_000]))
    orders = [Order(id=f"o{i}", carton_id=r.choice(cartons).id, quantity=r.randint(1, 250),
                    destination_id=r.choice(["d", "e"]), due_minute=r.choice([3500, 9000]),
                    ready_minute=r.choice([0, 600])) for i in range(6)]
    services = [service(id="s", cost_cents={"20": 900, "40": 1600}, capacity_containers=r.randint(1, 4)),
                service(id="t", destination_id="e", departs_minute=1800, arrives_minute=3400,
                        cost_cents={"20": 1200}, capacity_containers=r.randint(1, 5)),
                service(id="u", destination_id="e", departs_minute=4000, arrives_minute=8000,
                        cost_cents={"40": 700})]
    s = scenario(cartons=cartons, orders=orders, containers=[TWENTY, big], services=services,
                 pallet=PalletType(max_height_mm=r.choice([1200, 1600])),
                 rules=Rules(stack_pallets=r.random() < 0.7, min_support=r.choice([0.6, 0.85])))
    checked(s)


@pytest.fixture(scope="module")
def planned():
    s = demo()
    assert validate(s) == []
    return s, checked(s)


def test_demo_ships_everything_at_the_cheapest_price(planned):
    s, plan = planned
    assert plan.status == "complete"
    assert plan.freight_cost_cents == 445_000
    assert sum(len(p.boxes) for p in plan.pallets) == sum(o.quantity for o in s.orders)


def test_demo_reliability(planned):
    s, plan = planned
    calm = simulate(s, plan, Settings(runs=1, late_chance=0, variability=0, transport_delays=False))
    usual = simulate(s, plan, Settings(runs=100))
    assert calm.all_on_time == 1
    assert usual.all_on_time < 0.9
    assert usual == simulate(s, plan, Settings(runs=100))
    by_service = {}
    for c in plan.containers:
        by_service.setdefault(c.service_id, []).append(usual.container_on_time[c.id])
    assert all(max(v) - min(v) < 0.1 for v in by_service.values())  # one sailing, one delay


@pytest.mark.parametrize("kinds", [15, 40])
def test_many_carton_types(kinds):
    r = random.Random(kinds)
    cartons = [CartonType(id=f"c{i}", name=f"C{i}", length_mm=r.choice([200, 300, 400, 600]),
                          width_mm=r.choice([200, 250, 400]), height_mm=r.choice([150, 220, 300]),
                          weight_g=r.randint(1000, 15_000), max_load_on_top_g=r.choice([40_000, 200_000]))
               for i in range(kinds)]
    orders = [order(r.randint(10, 120), id=f"o{i}", carton_id=c.id) for i, c in enumerate(cartons)]
    s = scenario(cartons=cartons, orders=orders, services=[service(capacity_containers=60)])
    assert checked(s).status == "complete"
