"""Stand-ins for a workforce planner and a transport management system (TMS). Not real products; all data is invented.

They answer like typical business systems: own field names, pages, an API key. Dates are always next week.
"""
from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta

from fastapi import Depends, FastAPI, Header, HTTPException, Request

app = FastAPI(title="Example systems")
KEYS = {"workforce": "demo-workforce-key", "tms": "demo-tms-key"}  # public on purpose: there is nothing to protect
PAGE = 10


def monday() -> date:
    today = datetime.now(UTC).date()
    return today + timedelta(days=7 - today.weekday())


def signed_in(system: str):
    def check(authorization: str = Header("")) -> None:
        if authorization != f"Bearer {KEYS[system]}":
            raise HTTPException(401, "Unknown key")
    return Depends(check)


def pages(request: Request, rows: list, page: int) -> dict:
    more = page * PAGE < len(rows)
    return {"data": rows[(page - 1) * PAGE:page * PAGE], "total": len(rows),
            "next": str(request.url.include_query_params(page=page + 1)) if more else None}


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


NAMES = ["Amara", "Bram", "Chloe", "Dario", "Elif", "Farid", "Greta", "Hugo", "Ines", "Jonas", "Kavya", "Leo", "Mina",
         "Noor", "Oskar", "Priya", "Quinn", "Rosa", "Samir", "Tove", "Umar", "Vera", "Wen", "Yusuf"]
SKILLS = [["PICK", "ASSY"], ["ASSY", "SEAL"], ["ASSY", "QC"], ["PICK", "PAL"], ["ASSY", "SEAL", "PAL"],
          ["PICK", "ASSY", "QC"]]


@app.get("/workforce/api/employees", dependencies=[signed_in("workforce")])
def employees(request: Request, page: int = 1) -> dict:
    return pages(request, [
        {"employeeNumber": f"E{100 + i}", "displayName": n, "qualifications": SKILLS[i % 6],
         "contract": {"hoursPerWeek": 22.5 if i % 8 == 7 else 37.5},
         "cost": {"perHour": ("21.00", "23.00", "26.50")[i % 3], "currency": "EUR"}} for i, n in enumerate(NAMES)], page)


@app.get("/workforce/api/absences", dependencies=[signed_in("workforce")])
def absences(request: Request, page: int = 1) -> dict:
    away = [(5, 0, 0, "Leave"), (11, 1, 2, "Sick"), (17, 2, 2, "Training"), (23, 3, 4, "Leave")]
    return pages(request, [
        {"employeeNumber": f"E{100 + i}", "firstDay": str(monday() + timedelta(a)),
         "lastDay": str(monday() + timedelta(b)), "reason": why} for i, a, b, why in away], page)


@app.get("/workforce/api/shift-patterns", dependencies=[signed_in("workforce")])
def shift_patterns(request: Request) -> dict:
    return pages(request, [{"code": "EARLY", "label": "Early", "startsAt": "06:00", "endsAt": "14:00", "breakMinutes": 30},
                           {"code": "LATE", "label": "Late", "startsAt": "14:00", "endsAt": "22:00", "breakMinutes": 30}], 1)


@app.get("/workforce/api/work-areas", dependencies=[signed_in("workforce")])
def work_areas(request: Request) -> dict:
    return pages(request, [{"code": c, "label": n, "places": p} for c, n, p in (
        ("PICK", "Picking", 5), ("ASSY", "Assembly", 8), ("QC", "Quality check", 2), ("SEAL", "Sealing", 3),
        ("PAL", "Palletising", 2))], 1)


@app.get("/tms/v2/departures", dependencies=[signed_in("tms")])
def departures(request: Request, page: int = 1) -> dict:
    def leg(number, title, mode, hub, leaves, arrives, free, small, large, late):
        def moment(t):
            return datetime.combine(monday() + timedelta(t[0]), time(t[1]), UTC).isoformat()
        return {"departureNo": number, "title": title, "transportMode": mode, "destination": {"code": hub},
                "etd": moment(leaves), "eta": moment(arrives), "freeUnits": free, "averageDelayMinutes": late,
                "rates": [{"equipment": "20GP", "amount": small, "currency": "EUR"},
                          {"equipment": "40HC", "amount": large, "currency": "EUR"}]}
    return pages(request, [
        leg("D-201", "North road, Wednesday", "ROAD", "NORTH", (2, 17), (4, 9), 4, "900.00", "1500.00", 150),
        leg("D-202", "Coast road, Friday", "ROAD", "COAST", (4, 17), (6, 9), 3, "1600.00", "2600.00", 240),
        leg("D-203", "Coast sailing, Friday", "SEA", "COAST", (4, 17), (9, 6), 6, "650.00", "1100.00", 360),
        leg("D-204", "Highland rail, Saturday", "RAIL", "HIGH", (5, 12), (7, 6), 3, "700.00", "1200.00", 300),
        leg("D-205", "Highland road, Saturday", "ROAD", "HIGH", (5, 14), (6, 18), 3, "1300.00", "2200.00", 180)], page)


@app.get("/tms/v2/equipment", dependencies=[signed_in("tms")])
def equipment(request: Request) -> dict:
    return pages(request, [
        {"code": "20GP", "label": "20 ft container", "inside": {"length": 5898, "width": 2352, "height": 2393}, "payloadKg": 28000},
        {"code": "40HC", "label": "40 ft high cube", "inside": {"length": 12032, "width": 2352, "height": 2698}, "payloadKg": 26500}], 1)
