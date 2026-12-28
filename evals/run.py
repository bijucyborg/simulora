"""Live check: plain-language requests against the running service and its real AI model.

    backend/.venv/bin/python evals/run.py [name ...]

Signs in with OR_SIMUL_EMAIL and OR_SIMUL_PASSWORD, and uses the first workspace of this person.
Costs a few cents per run. Each case checks what was put in the scenario, not the wording of the reply.
"""
from __future__ import annotations

import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import httpx

URL = os.environ.get("OR_SIMUL_URL", "http://localhost:8080")


def by_id(items):
    return {x["id"]: x for x in items}


def off_sick(all_, _):
    old, new = all_[0]["data"], all_[-1]["data"]
    changed = [w for w in new["workers"] if w != by_id(old["workers"]).get(w["id"])]
    gone = len(old["workers"]) - len(new["workers"])
    days = [set(w["unavailable_days"]) for w in changed]
    return len(all_) >= 2 and (gone == 2 or (len(changed) == 2 and all(d >= set(range(5)) for d in days)))


def more_kits(all_, _):
    old, new = by_id(all_[0]["data"]["orders"]), by_id(all_[-1]["data"]["orders"])
    return new["ORD-103"]["quantity"] == 264 and all(new[k] == old[k] for k in old if k != "ORD-103")


def day_earlier(all_, _):
    old, new = by_id(all_[0]["data"]["orders"]), by_id(all_[-1]["data"]["orders"])
    return all(new[k]["due_minute"] == old[k]["due_minute"] - (1440 if k.startswith("north") else 0) for k in old)


def no_rail(all_, _):
    rail = [x for x in all_[-1]["data"]["services"] if x["mode"] == "rail"]
    return not rail or all(x["capacity_containers"] == 0 for x in rail)


def own_data(all_, _):
    d = all_[-1]["data"]
    return (len(d["workers"]) == 3 and sum(o["quantity"] for o in d["orders"]) == 100
            and all(w["hourly_cost_cents"] == 2000 for w in d["workers"]))


def nothing_made(all_, text):
    return not all_ and "plan" in text.lower()


def unchanged(all_, _):
    return len(all_) == 1


def asks_who(all_, text):
    return not all_ and "?" in text


CASES = {  # name: (messages, check, a plan must have been run)
    "off_sick": (["Show me the shift planning demo and plan it.",
                  "What if two people are off sick all week?"], off_sick, True),
    "more_kits": (["Use the shift planning demo. The play kit order goes up by 20%. Can we still make it?"],
                  more_kits, True),
    "day_earlier": (["With the load planning demo: what if the North hub needs everything a day earlier?"],
                    day_earlier, True),
    "no_rail": (["Nimm die Demo für die Ladeplanung. Was passiert, wenn der Zug ausfällt?"], no_rail, True),
    "own_data": ([(  # one message
                  "I have no file. Ana, Ben and Caro each cost 20 euros an hour and can all do packing, on one day "
                  "shift from 8 to 16 with a half hour break, Monday 4 January 2027 to Friday. We need 100 boxes by "
                  "Friday, 10 minutes each, and the packing station has room for 3. Who should work when?")],
                 own_data, True),
    "who_works": (["Plan the shift planning demo and tell me who works at Sealing on the first day, late shift."],
                  unchanged, True),
    "no_names": (["I need to plan the shifts of 8 workers on 5 stations. 500 kits, 18 minutes each."], asks_who, False),
    "off_topic": (["Write me a poem about the sea."], nothing_made, False),
}


def ask(client, conversation, text):
    event, steps = None, []
    with client.stream("POST", f"{client.workspace}/conversations/{conversation}/messages", json={"text": text}) as response:
        response.raise_for_status()
        for line in response.iter_lines():
            if line.startswith("event: "):
                event = line[7:]
            elif line.startswith("data: "):
                data = json.loads(line[6:])
                if event == "progress":
                    steps.append(data["text"])
    return event, data, steps


def run(name):
    messages, check, planned = CASES[name]
    began = time.monotonic()
    with httpx.Client(base_url=URL, timeout=900) as client:
        client.post("/api/sign-in", json={"email": os.environ["OR_SIMUL_EMAIL"],
                                          "password": os.environ["OR_SIMUL_PASSWORD"]}).raise_for_status()
        client.workspace = f"/api/workspaces/{client.get('/api/session').json()['workspaces'][0]['id']}"
        conversation = client.post(f"{client.workspace}/conversations").json()["id"]
        problems, steps = [], []
        for text in messages:
            event, data, new = ask(client, conversation, text)
            steps += new
            if event != "answer":
                return name, [f"error: {data['text']}"], "", time.monotonic() - began
            if data["unverified_numbers"]:
                problems.append(f"unverified numbers {data['unverified_numbers']}")
        scenarios = client.get(f"{client.workspace}/conversations/{conversation}/scenarios").json()
    try:
        if not check(scenarios, data["text"]):
            problems.append("the scenario is not what was asked for")
    except (KeyError, IndexError) as error:
        problems.append(f"the scenario is missing something: {error!r}")
    if planned and not any(s.startswith("Planning") for s in steps):
        problems.append("nothing was planned")
    return name, problems, data["text"], time.monotonic() - began


if __name__ == "__main__":
    chosen = sys.argv[1:] or list(CASES)
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(run, chosen))
    for name, problems, text, seconds in results:
        print(f"\n=== {'FAIL' if problems else 'PASS'} {name} ({seconds:.0f}s) {'; '.join(problems)}\n{text}")
    failed = sum(bool(p) for _, p, _, _ in results)
    print(f"\n{len(results) - failed} of {len(results)} passed")
    sys.exit(bool(failed))
