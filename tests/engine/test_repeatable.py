"""The same input gives the same plan, whatever else the computer is doing."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from packs.method import fingerprint

BACKEND = Path(__file__).parents[2] / "backend"
RUN = """import json, sys
from app.packs import PACKS, execute
m = execute(sys.argv[1], PACKS[sys.argv[1]].demo().model_dump(mode="json"))["method"]
print(json.dumps([m["fingerprints"], m["repeatable"]]))"""


@pytest.mark.parametrize("pack", ["shift_planning", "load_planning"])
def test_two_processes_make_the_same_plan(pack):
    """At the same time, so that they slow each other down, and with a different order of sets in memory."""
    both = [subprocess.Popen([sys.executable, "-c", RUN, pack], cwd=BACKEND, stdout=subprocess.PIPE, text=True,
                             env=os.environ | {"PYTHONHASHSEED": seed, "PYTHONPATH": str(BACKEND)}) for seed in ("1", "2")]
    (one, sure), (two, _) = (json.loads(p.communicate(timeout=600)[0].splitlines()[-1]) for p in both)
    assert one == two and sure


def test_a_fingerprint_ignores_only_how_long_it_took():
    assert fingerprint({"a": [{"seconds": 1, "b": 2}], "seconds": 3}) == fingerprint({"seconds": 4, "a": [{"b": 2, "seconds": 9}]})
    assert fingerprint({"a": 1}) != fingerprint({"a": 2})
