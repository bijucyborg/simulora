"""Connects the three example systems, unless they already are."""
import json
import urllib.error
import urllib.request

API = "http://api:8000/api/systems"
SYSTEMS = [
    ("Example ERP (Odoo)", "odoo", {"url": "http://erp:8069", "database": "erp", "username": "admin"}, "admin"),
    ("Example workforce planner", "rest_workforce", {"url": "http://example-systems:8200/workforce"}, "demo-workforce-key"),
    ("Example TMS", "rest_tms", {"url": "http://example-systems:8200/tms"}, "demo-tms-key"),
]


def call(url, body=None):
    request = urllib.request.Request(url, json.dumps(body).encode() if body else None, {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        raise SystemExit(f"Could not connect the example systems: {error.read().decode()[:300]}") from None


have = {s["name"] for s in call(API)}
for name, kind, settings, secret in SYSTEMS:
    system = {"name": name, "kind": kind, "settings": settings, "secret": secret}
    print(name, "-", call(f"{API}/test", system)["message"])
    if name not in have:
        call(API, system)
