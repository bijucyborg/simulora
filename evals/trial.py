"""Trial of the guided conversation: a second AI plays a user who is not technical and knows only everyday facts.

    backend/.venv/bin/python evals/trial.py [case ...]        (from the repository; costs a few cents)

Needs GEMINI_API_KEY in .env, the example systems, and a connector service at CONNECTOR_URL for the ERP case.
"""
from __future__ import annotations

import asyncio
import io
import json
import os
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from openpyxl import Workbook
from pydantic import SecretStr
from pydantic_ai import Agent
from pydantic_ai.usage import UsageLimits

from agent.guide import Ask, State, guide, heard
from connect.files import FileConnection
from connect.package import PackageConnection
from connect.rest import RestConnection

TODAY = datetime.now().date()
MONDAY = TODAY + timedelta(days=7 - TODAY.weekday())


@dataclass
class Case:
    first: str
    facts: str
    connect: dict = field(default_factory=dict)  # what the user can connect, by a word that describes it
    judge: object = None


def workshop() -> bytes:
    """An invented bicycle workshop, kept the way small firms keep things."""
    book = Workbook()
    def sheet(name, *rows):
        s = book.create_sheet(name)
        for r in rows:
            s.append(r)
    book.remove(book.active)
    sheet("Team", ["Nr", "Name", "Std/Woche", "Satz", "Kann"], [1, "Anke", 38, 24, "ANN, MECH"], [2, "Boris", 38, 22, "MECH, RAD"],
          [3, "Cem", 20, 22, "RAD"], [4, "Dörte", 38, 27, "ELEK, MECH"], [5, "Emil", 38, 19, "ANN"])
    sheet("Urlaub", ["Nr", "von", "bis"], [4, MONDAY + timedelta(3), MONDAY + timedelta(8)])
    sheet("Plätze", ["Kürzel", "Bezeichnung", "Anzahl"], ["ANN", "Annahme und Prüfung", 1], ["MECH", "Montageständer", 2],
          ["RAD", "Zentrierständer", 1], ["ELEK", "Elektrikplatz", 1])
    sheet("Arbeiten", ["Art", "Platz", "Folge", "Dauer (h)"], ["INSP", "ANN", 1, 0.25], ["INSP", "MECH", 2, 1.5],
          ["RADB", "ANN", 1, 0.25], ["RADB", "RAD", 2, 2], ["EUMB", "ANN", 1, 0.5], ["EUMB", "MECH", 2, 2], ["EUMB", "ELEK", 3, 3])
    d = lambda n: MONDAY + timedelta(n)
    sheet("Aufträge", ["Auftrag", "Art", "Stück", "Angenommen", "Termin", "Stand"],
          ["A-201", "INSP", 12, d(-9), d(1), "offen"], ["A-202", "RADB", 6, d(-8), d(2), "offen"],
          ["A-203", "EUMB", 9, d(-6), d(4), "offen"], ["A-204", "INSP", 14, d(-5), d(4), "offen"],
          ["A-198", "EUMB", 5, d(-20), d(1), "erledigt"], ["A-205", "RADB", 4, d(-4), d(4), "offen"])
    sheet("Lager", ["Teil", "Bestand"], ["Motorsatz", 7], ["Speichensatz", 40])
    sheet("Teile je Arbeit", ["Art", "Teil", "Menge"], ["EUMB", "Motorsatz", 1], ["RADB", "Speichensatz", 1])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def erp():
    return PackageConnection("ERP", "odoo", {"url": "http://127.0.0.1:8069", "database": "erp", "username": "admin"}, SecretStr("admin"))


def staff():
    return RestConnection("Staff planner", "http://127.0.0.1:8200/workforce", SecretStr("demo-workforce-key"), "/openapi.json")


def judge_kits(s, text):
    m = s.versions[0].model
    r = s.versions[0].tested.raw["plan"]
    return {"5 days from Monday": m.frame.days >= 5 and m.frame.start_date == MONDAY, "people 24 or fewer untrained": len(m.blocks["people"].people) == 24,
            "absences found": sum(map(bool, (w.unavailable_days for w in m.blocks["people"].people))) == 4,
            "1370 kits ordered": sum(o.quantity for o in m.blocks["flow"].demand) == 1370, "30 kits short": r["missing"] == 30,
            "names the missing part": "block" in text.lower()}


def judge_workshop(s, text):
    m = s.versions[0].model
    r = s.versions[0].tested.raw["plan"]
    work = sum(o.quantity * sum(x.minutes_per_unit for k in m.blocks["flow"].products if k.id == o.product_id for x in k.route) for o in m.blocks["flow"].demand)
    return {"45 open jobs": sum(o.quantity for o in m.blocks["flow"].demand) == 45, "hours turned into minutes": round(work) == 26 * 105 + 10 * 135 + 9 * 330,
            "holiday found": sum(map(bool, (w.unavailable_days for w in m.blocks["people"].people))) == 1,
            "motor kits limit it": r["missing"] >= 2, "says so": "motor" in text.lower()}


def judge_desk(s, text):
    waits = {}
    for v in s.versions:  # the first of each: later ones may vary other things
        waits.setdefault(tuple(p.places for p in v.model.points), v.tested.raw["mean"])
    return {"two people: 3 to 4.5 min": 3 <= waits.get((2,), 0) <= 4.5, "three people tried": (3,) in waits,
            "both busy times": all(len(v.model.arrivals) >= 2 for v in s.versions)}


def judge_vans(s, text):
    return {"built nothing": not s.versions}


CASES = {
    "vans": Case(
        "In which order should our 4 vans visit the 60 customers tomorrow so that they drive as little as possible?",
        "You plan deliveries for a furniture shop. The addresses are in a list you could send. You only want the driving routes.",
        {}, judge_vans),
    "kits": Case(
        "Can we pack everything that has to go out next week, with the people and parts we have?",
        "You run a small relief warehouse that packs kits. The orders, kit contents and stock are in the ERP. Staff, shifts, work areas and "
        "leave are in the staff planner. Kits must be packed by the day their delivery is scheduled to leave the warehouse. You work Monday "
        "to Friday. You do not know how long packing takes; the ERP does.",
        {"erp": erp, "staff": staff}, judge_kits),
    "workshop": Case(
        "Wir haben nächste Woche ziemlich viele Aufträge in der Werkstatt. Schaffen wir das alles rechtzeitig?",
        "You run a bicycle workshop and speak German only. You keep one Excel file with everything (team, holidays, jobs, stock). It does not "
        "contain the opening hours: you work Monday to Friday from 8:00 to 16:30 with a 30 minute break. The deadline of a job is 'Termin'.",
        {"excel": lambda: FileConnection("Werkstatt.xlsx", workshop())}, judge_workshop),
    "desk": Case(
        "People complain about the queue at our repair desk. Would a third person help?",
        "You run a walk-in repair desk. No files or systems. Two people serve today. Open 9:00 to 17:00. About 20 customers an hour until "
        "noon, about 10 an hour afterwards. One customer takes about 5 minutes. Waiting more than 10 minutes is too long for you.",
        {}, judge_desk),
}


async def play(name: str, case: Case, model) -> dict:
    began = time.monotonic()
    user = Agent(model, instructions=(
        "You play a user of a planning assistant. You are busy, friendly and NOT technical: you know nothing about data, fields, tables or "
        f"models, and you say so if asked. Your situation: {case.facts} Answer only what is asked, in one or two short sentences, in "
        "the language of your first message. Pick one of the offered answers if one fits. If you do not know, say you are not sure. "
        "If asked to confirm something that fits your situation, confirm it. Never invent facts."))
    s = State(today=TODAY, zone=ZoneInfo("Europe/Berlin"))
    text, history, last, lines, usage = case.first, None, None, [], 0
    for turn in range(10):
        lines.append(f"\nUSER: {text}")
        heard(s, last, text)
        mark = len(s.log)
        r = await asyncio.wait_for(guide.run(text, deps=s, model=model, message_history=history, usage_limits=UsageLimits(request_limit=60)), 420)
        history = r.all_messages()
        lines += [f"   · {x}" for x in s.log[mark:]]
        if s.unverified:
            lines.append(f"   ! unverified numbers: {s.unverified}")
        if not isinstance(r.output, Ask):
            lines.append(f"\nASSISTANT ({r.output.kind}): {r.output.text}")
            break
        last = r.output
        shown = "\n".join([last.intro, *(f"  - {f}" for f in last.found),
                           *(f"  ? {q.text}  [{' / '.join([*q.options, 'Not sure'])}]" for q in last.questions),
                           *(f"  > connect: {c}" for c in last.connect)])
        lines.append(f"\nASSISTANT: {shown}")
        added = ""
        if last.connect and len(s.connections) < len(case.connect):
            for make in case.connect.values():
                c = make()
                s.connections[c.name] = c
            added = f"(You have just connected: {', '.join(s.connections)}. Say so.) "
        elif last.connect:
            added = "(You have nothing else to connect.) "
        history_text = "\n".join(x for x in lines[-6:] if x.startswith("\n"))
        text = (await user.run(f"{added}The assistant says:\n{shown}\n\nEarlier:\n{history_text}\n\nYour reply:")).output
    usage = sum((m.usage.total_tokens or 0) for m in history if hasattr(m, "usage"))
    final = r.output.text if not isinstance(r.output, Ask) else ""
    try:
        marks = case.judge(s, final) if final and (s.versions or name == "vans") else {"reached an answer": False}
        if name == "vans":
            marks["says that it cannot"] = not isinstance(r.output, Ask) and r.output.kind == "cannot"
    except Exception as e:  # noqa: BLE001 - a wrong kind of model is a result, too
        marks = {f"judged ({type(e).__name__})": False}
    lines.append(f"\nFIGURES: {json.dumps([v.tested.figures for v in s.versions], ensure_ascii=False)[:3000]}")
    lines.append(f"CHECKS: {[(c.name, c.result) for v in s.versions for c in v.tested.checks]}")
    return {"case": name, "marks": marks, "turns": turn + 1, "seconds": round(time.monotonic() - began), "tokens": usage, "text": "\n".join(lines)}


def _gemini(name: str, key: SecretStr):
    """The trial still uses Pydantic AI; it moves to Genkit when it becomes part of the app."""
    from pydantic_ai.models.google import GoogleModel
    from pydantic_ai.providers.google import GoogleProvider

    return GoogleModel(name, provider=GoogleProvider(api_key=key.get_secret_value()))


async def main() -> None:
    env = dict(x.split("=", 1) for x in (ROOT / ".env").read_text().splitlines() if "=" in x and not x.startswith("#"))
    model = _gemini(os.environ.get("TRIAL_MODEL", "gemini-3.8-flash"),
                       SecretStr(env["GEMINI_API_KEY"].strip().strip("'\"")))
    chosen = sys.argv[1:] or list(CASES)
    results = await asyncio.gather(*(play(n, CASES[n], model) for n in chosen), return_exceptions=True)
    for n, r in zip(chosen, results, strict=True):
        if isinstance(r, BaseException):
            print(f"===== {n}: stopped, {type(r).__name__}: {str(r)[:300] if 'key' not in str(r).lower() else ''}")
            continue
        print(f"===== {n}: {sum(map(bool, r['marks'].values()))}/{len(r['marks'])} in {r['turns']} turns, {r['seconds']} s, {r['tokens']} tokens")
        print(r["text"], "\n", json.dumps(r["marks"]))


if __name__ == "__main__":
    asyncio.run(main())
