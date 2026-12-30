"""Excel files of a plan."""
from __future__ import annotations

import io
from collections import Counter
from datetime import date, datetime, timedelta

from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

from packs.figures import Figure

RESULTS = {"best": "Proven best", "close": "Proven close to the best", "good": "Good, not proven to be the best", "none": "No solution found"}


def _sheet(book: Workbook, title: str, header: list[str], rows: list[list]) -> None:
    sheet = book.create_sheet(title)
    for r, row in enumerate([header, *rows], 1):
        for c, value in enumerate(row, 1):
            cell = sheet.cell(r, c, value)
            if isinstance(value, str):
                cell.data_type = "s"  # never a formula, even if a name starts with "="
            if r == 1:
                cell.font = Font(bold=True)
    sheet.freeze_panes = "A2"
    for c in range(1, len(header) + 1):
        longest = max(len(str(row[c - 1])) for row in [header, *rows])
        sheet.column_dimensions[get_column_letter(c)].width = min(60, longest + 3)


def _shift(book: Workbook, s: dict, plan: dict) -> None:
    first = date.fromisoformat(s["start_date"])
    people = {w["id"]: w["name"] for w in s["workers"]}
    stations = {x["id"]: x["name"] for x in s["stations"]}
    shifts = {x["id"]: x for x in s["shifts"]}
    kits = {k["id"]: k["name"] for k in s["kits"]}
    order = {x["id"]: i for i, x in enumerate(s["shifts"])}
    work = sorted(plan["assignments"], key=lambda a: (a["day"], order[a["shift_id"]], people[a["worker_id"]]))
    _sheet(book, "Roster", ["Date", "Shift", "Person", "Station", "Paid hours"], [
        [first + timedelta(a["day"]), shifts[a["shift_id"]]["name"], people[a["worker_id"]],
         stations[a["station_id"]],
         (shifts[a["shift_id"]]["duration_minutes"] - shifts[a["shift_id"]]["break_minutes"]) / 60] for a in work])
    _sheet(book, "Work", ["Date", "Shift", "Station", "Kit", "Units"], [
        [first + timedelta(p["day"]), shifts[p["shift_id"]]["name"], stations[p["station_id"]], kits[p["kit_id"]],
         p["units"]] for p in sorted(plan["production"], key=lambda p: (p["day"], order[p["shift_id"]]))])
    due = {o["id"]: o for o in s["orders"]}
    _sheet(book, "Orders", ["Order", "Kit", "Due", "Ordered", "Finished in time"], [
        [o["order_id"], kits[due[o["order_id"]]["kit_id"]], first + timedelta(due[o["order_id"]]["due_day"]),
         o["ordered"], o["completed"]] for o in plan["orders"]])


def _load(book: Workbook, s: dict, plan: dict) -> None:
    start = datetime.fromisoformat(s["start_date"])
    types = {t["id"]: t["name"] for t in s["containers"]}
    services = {x["id"]: x for x in s["services"]}
    cartons = {c["id"]: c["name"] for c in s["cartons"]}
    pallets = {p["id"]: p for p in plan["pallets"]}
    _sheet(book, "Departures", ["Container", "Type", "Departure", "Leaves", "Arrives", "Pallets", "Weight kg",
                                f"Price {s['currency']}"], [
        [c["id"], types[c["type_id"]], x["name"], start + timedelta(minutes=x["departs_minute"]),
         start + timedelta(minutes=x["arrives_minute"]), len(c["placements"]),
         sum(pallets[q["pallet_id"]]["weight_g"] for q in c["placements"]) / 1000,
         x["cost_cents"][c["type_id"]] / 100] for c in plan["containers"] for x in [services[c["service_id"]]]])
    _sheet(book, "Loading order", ["Container", "Step", "Pallet", "From the front cm", "From the left cm",
                                   "Stands on another", "Height cm", "Weight kg"], [
        [c["id"], i, q["pallet_id"], q["x"] / 10, q["y"] / 10, "yes" if q["z"] else "no",
         pallets[q["pallet_id"]]["height_mm"] / 10, pallets[q["pallet_id"]]["weight_g"] / 1000]
        for c in plan["containers"] for i, q in enumerate(c["placements"], 1)])
    _sheet(book, "Pallet contents", ["Pallet", "Order", "Carton", "Cartons"], [
        [p["id"], order, cartons[carton], n] for p in plan["pallets"]
        for (order, carton), n in Counter((b["order_id"], b["carton_id"]) for b in p["boxes"]).items()])
    if plan["unshipped"]:
        _sheet(book, "Not shipped", ["Pallet", "Reason"], [[u["pallet_id"], u["reason"]] for u in plan["unshipped"]])


def _process(book: Workbook, s: dict, plan: dict, reliability: dict | None) -> None:
    names = {st["id"]: st["name"] for st in s["stages"]}
    sim_by_id = {x["stage_id"]: x for x in (reliability or {}).get("stages", [])}
    _sheet(book, "Stages", [
        "Stage", "Base workstations", "Added workstations", "Total workstations",
        "Mean work min", "Simulated load %", "Mean queue", "Max queue", "Mean wait min",
    ], [
        [
            names.get(p["stage_id"], p["stage_id"]), p["base_workstations"], p["added_workstations"], p["total_workstations"],
            p["effective_minutes_per_unit"],
            round(sim_by_id[p["stage_id"]]["busy_share"] * 100, 1) if p["stage_id"] in sim_by_id else "",
            sim_by_id[p["stage_id"]]["mean_queue"] if p["stage_id"] in sim_by_id else "",
            sim_by_id[p["stage_id"]]["max_queue"] if p["stage_id"] in sim_by_id else "",
            sim_by_id[p["stage_id"]]["mean_wait_minutes"] if p["stage_id"] in sim_by_id else "",
        ]
        for p in plan["stages"]
    ])
    if reliability and reliability.get("timeline"):
        _sheet(book, "Timeline", ["Time", "Completed", "Reworked", "Total in queues"], [
            [t["label"], t["completed"], t["reworked"], t["in_queues"]] for t in reliability["timeline"]
        ])
    if reliability and reliability.get("frontier"):
        _sheet(book, "Capacity curve", ["Extra workstations", "Where added", "Throughput / day", "Mean wait min", "Peak load %"], [
            [
                f["extra_workstations"],
                ", ".join(f"+{n} {names.get(k, k)}" for k, n in f["allocation"].items()) or "Baseline",
                f["throughput_per_day"], f["mean_wait_minutes"], round(f["peak_utilization"] * 100, 1),
            ]
            for f in reliability["frontier"]
        ])
    _sheet(book, "Routes", ["Route", "Share %", "Stages"], [
        [r["name"], r["share_percent"], " -> ".join(names.get(sid, sid) for sid in r["stages"])] for r in s["routes"]
    ])


def workbook(pack: str, scenario: dict, result: dict) -> bytes:
    book = Workbook()
    book.remove(book.active)
    _sheet(book, "Summary", ["Figure", "Value"], [["Scenario", scenario["name"]], *(
        [f.label, f.text] for f in map(Figure.model_validate, result["figures"]))])
    if pack == "shift_planning":
        _shift(book, scenario, result["plan"])
    elif pack == "process_simulation":
        _process(book, scenario, result["plan"], result.get("reliability"))
    else:
        _load(book, scenario, result["plan"])
    if method := result.get("method"):  # plans made before this was recorded have none
        _sheet(book, "How it was made", ["Step", "Detail", "Outcome"], [
            *(["Tool", f"{t['name']} {t['version']} {t['role']}", f"{t['licence']} licence, {t['maker']}"] for t in method["tools"]),
            *(["Planned with OR-Tools", x["goal"], f"{RESULTS[x['result']]}; {x['choices']:,} choices, {x['limits']:,} limits"]
              for x in method["solves"]),
            *([["Chosen by simulation", f"Best of {c['tried']} plans, in {c['runs']:,} runs",
                f"Cheapest plan held in {c['first']:.0%}, this one in {c['chosen']:.0%}"]] if (c := method.get("choice")) else []),
            *(["Checked separately", r["rule"], f"No problem in {r['cases']:,} cases"] for r in method["rules"]),
            *(["Simulated with SimPy", v, f"{method['simulation']['runs']:,} runs"]
              for v in (method["simulation"] or {"varied": []})["varied"]),
            *(["Tested", t["name"], f"{t['result'].capitalize()}. {t['text']}"] for t in method.get("tests", []))])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()
