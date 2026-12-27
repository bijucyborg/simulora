"""Fills the example Odoo with an invented relief warehouse. Safe to repeat: it then only moves the dates to next week.

Standard library only. Everything here is made up.
"""
from __future__ import annotations

import os
import xmlrpc.client
from datetime import datetime, time, timedelta
from time import sleep

URL, DB = os.environ.get("ERP_URL", "http://erp:8069"), "erp"
USER = PASSWORD = "admin"

today = datetime.now()
MONDAY = datetime.combine(today.date() + timedelta(days=7 - today.weekday()), time())


def at(day: int, hour: int) -> str:
    return f"{MONDAY + timedelta(days=day, hours=hour):%Y-%m-%d %H:%M:%S}"


for _ in range(60):  # on its very first start Odoo restarts once, just after it reports to be ready
    try:
        uid = xmlrpc.client.ServerProxy(f"{URL}/xmlrpc/2/common").authenticate(DB, USER, PASSWORD, {})
        break
    except (OSError, xmlrpc.client.Error):
        sleep(2)
else:
    raise SystemExit("The example ERP does not answer.")
models = xmlrpc.client.ServerProxy(f"{URL}/xmlrpc/2/object", allow_none=True)


def call(model, method, *args, **kw):
    return models.execute_kw(DB, uid, PASSWORD, model, method, list(args), kw)


def find(model, *domain):
    return call(model, "search", list(domain), limit=1)


def make(model, **values):
    return call(model, "create", values)


# part: name, in stock, (day of delivery, quantity) or None
PARTS = {
    "SOAP": ("Soap bars", 1500, (1, 600)), "TOWEL": ("Hand towels", 900, None),
    "BRUSH": ("Toothbrushes", 1700, None), "BOOK": ("Exercise books", 2600, (2, 1200)),
    "PENCIL": ("Pencil sets", 850, None), "BAG": ("School bags", 800, None),
    "BLOCKS": ("Building block sets", 150, (2, 40)), "PUZZLE": ("Wooden puzzles", 260, None),
    "PICTURE": ("Picture books", 480, None), "BOX": ("Family boxes, empty", 200, None),
}
STATIONS = {"PICK": "Picking", "ASSY": "Assembly", "QC": "Quality check", "SEAL": "Sealing", "PAL": "Palletising"}
# kit: name, kg, finished stock, parts, minutes per station, (kits per carton, length, width, height in mm, empty kg)
KITS = {
    "HYG": ("Child hygiene kit", 0.85, 80, {"SOAP": 2, "TOWEL": 1, "BRUSH": 2},
            {"PICK": 3, "ASSY": 6, "QC": 1, "SEAL": 1.5, "PAL": 0.8}, (10, 400, 300, 250, 0.4)),
    "SCH": ("School kit", 1.9, 0, {"BOOK": 4, "PENCIL": 1, "BAG": 1},
            {"PICK": 4, "ASSY": 7.5, "QC": 1.2, "SEAL": 1.5, "PAL": 0.8}, (4, 400, 300, 220, 0.4)),
    "PLAY": ("Early childhood play kit", 3.2, 0, {"BLOCKS": 1, "PUZZLE": 1, "PICTURE": 2},
             {"PICK": 6, "ASSY": 12, "QC": 2.5, "SEAL": 2, "PAL": 1.5}, (2, 600, 400, 300, 0.6)),
    "FAM": ("Family box", 4.2, 0, {"BOX": 1, "HYG": 2, "SCH": 1},
            {"ASSY": 5, "QC": 1.5, "SEAL": 2.5, "PAL": 2}, (1, 600, 400, 250, 0.2)),
}
BULK = {"WATER": ("Water container pack", 13.5, 400, (1, 400, 400, 320, 0.5)),
        "BLANKET": ("Blanket bale", 10.8, 300, (1, 600, 400, 350, 0.2))}
HUBS = {"NORTH": "North hub", "COAST": "Coast hub", "HIGH": "Highland hub"}
# customer order: hub, packed by (day), delivered by (day), lines
ORDERS = {
    "PO-7101": ("NORTH", 1, 4, {"HYG": 400, "WATER": 180}),
    "PO-7102": ("COAST", 2, 9, {"SCH": 350}),
    "PO-7103": ("COAST", 3, 9, {"PLAY": 220, "BLANKET": 120}),
    "PO-7104": ("HIGH", 4, 7, {"FAM": 150}),
    "PO-7105": ("HIGH", 4, 7, {"SCH": 250, "WATER": 90}),
}


def product(code, name, kg=0.0, in_stock=0, **values):
    new = make("product.product", name=name, default_code=code, type="consu", is_storable=True, weight=kg, **values)
    if in_stock:
        make("stock.quant", product_id=new, location_id=location, quantity=in_stock)
    return new


def carton(product_id, name, spec):
    each, length, width, height, empty = spec
    kind = make("stock.package.type", name=f"Carton for {name}", packaging_length=length, width=width, height=height,
                base_weight=empty)
    make("product.packaging", name=f"Carton of {each}", product_id=product_id, qty=each, package_type_id=kind)


if not find("sale.order", ("client_order_ref", "=", "PO-7101")):
    euro = call("res.currency", "search", [("name", "=", "EUR")], context={"active_test": False})
    call("res.currency", "write", euro, {"active": True})
    call("res.company", "write", [1], {"name": "Example relief warehouse", "currency_id": euro[0]})
    [location] = find("stock.location", ("usage", "=", "internal"))
    ids = {code: product(code, name, 0.1, stock) for code, (name, stock, _) in PARTS.items()}
    centres = {code: make("mrp.workcenter", name=name, code=code) for code, name in STATIONS.items()}
    for code, (name, kg, stock, parts, steps, spec) in KITS.items():
        ids[code] = product(code, name, kg, stock)
        [row] = call("product.product", "read", [ids[code]], fields=["product_tmpl_id"])
        make("mrp.bom", product_tmpl_id=row["product_tmpl_id"][0], product_qty=1,
             bom_line_ids=[(0, 0, {"product_id": ids[p], "product_qty": q}) for p, q in parts.items()],
             operation_ids=[(0, 0, {"name": STATIONS[c], "workcenter_id": centres[c], "time_mode": "manual",
                                    "time_cycle_manual": minutes, "sequence": i})
                            for i, (c, minutes) in enumerate(steps.items(), 1)])
        carton(ids[code], name, spec)
    for code, (name, kg, stock, spec) in BULK.items():
        ids[code] = product(code, name, kg, stock)
        carton(ids[code], name, spec)
    supplier = make("res.partner", name="Example supplier", is_company=True)
    for code, (name, _, delivery) in PARTS.items():
        if delivery:
            order = make("purchase.order", partner_id=supplier, partner_ref=code, order_line=[(0, 0, {
                "product_id": ids[code], "name": name, "product_qty": delivery[1], "price_unit": 1})])
            call("purchase.order", "button_confirm", [order])
    for ref, (hub, _, deliver, lines) in ORDERS.items():
        partner = (find("res.partner", ("ref", "=", hub)) or [make("res.partner", name=HUBS[hub], ref=hub, is_company=True)])[0]
        order = make("sale.order", partner_id=partner, client_order_ref=ref, commitment_date=at(deliver, 16),
                     order_line=[(0, 0, {"product_id": ids[c], "product_uom_qty": q}) for c, q in lines.items()])
        call("sale.order", "action_confirm", [order])
    print("Example data created")

for ref, (_, packed, deliver, _) in ORDERS.items():
    [order] = call("sale.order", "search_read", [("client_order_ref", "=", ref)], fields=["picking_ids"])
    call("sale.order", "write", [order["id"]], {"commitment_date": at(deliver, 16)})
    open_ = call("stock.picking", "search", [("id", "in", order["picking_ids"]), ("state", "not in", ["done", "cancel"])])
    call("stock.picking", "write", open_, {"scheduled_date": at(packed, 20)})
    moves = call("stock.move", "search", [("picking_id", "in", open_)])
    call("stock.move", "write", moves, {"date_deadline": at(deliver, 16)})
for code, (_, _, delivery) in PARTS.items():
    if delivery:
        for order in call("purchase.order", "search_read", [("partner_ref", "=", code)], fields=["picking_ids"]):
            open_ = call("stock.picking", "search", [("id", "in", order["picking_ids"]), ("state", "not in", ["done", "cancel"])])
            call("stock.picking", "write", open_, {"scheduled_date": at(delivery[0], 3)})
print(f"Dates set to the week of {MONDAY:%d %B %Y}")
