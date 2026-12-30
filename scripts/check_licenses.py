"""Fail when a shipped dependency has a licence outside licenses/policy.toml.

npm:    reads package-lock.json, skipping dev-only packages.
Python: reads installed metadata of the interpreter's environment, so run it
        in an environment synced without dev dependencies.
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import re
import sys
import tomllib
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Free-text and classifier spellings seen in Python metadata, mapped to SPDX.
ALIASES = {
    "mit license": "MIT", "the mit license": "MIT", "mit": "MIT",
    "apache software license": "Apache-2.0", "apache license 2.0": "Apache-2.0",
    "apache license, version 2.0": "Apache-2.0", "apache 2.0": "Apache-2.0",
    "apache-2": "Apache-2.0", "apache license version 2.0": "Apache-2.0",
    "bsd license": "BSD-3-Clause", "bsd": "BSD-3-Clause", "3-clause bsd license": "BSD-3-Clause",
    "new bsd": "BSD-3-Clause", "bsd 3-clause": "BSD-3-Clause",
    "isc license (iscl)": "ISC", "isc license": "ISC",
    "python software foundation license": "PSF-2.0", "psf": "PSF-2.0",
    "mozilla public license 2.0 (mpl 2.0)": "MPL-2.0",
    "the unlicense (unlicense)": "Unlicense",
}


def satisfied(expression: str, allowed: set[str]) -> bool:
    """Evaluate an SPDX expression: any OR branch, and every AND part, must be allowed."""
    tokens = re.findall(r"\(|\)|[^\s()]+", expression)
    pos = 0

    def term() -> bool:
        nonlocal pos
        if pos >= len(tokens):
            return False
        token = tokens[pos]
        pos += 1
        if token == "(":
            value = either()
            if pos >= len(tokens) or tokens[pos] != ")":
                raise ValueError(expression)
            pos += 1
            return value
        value = token in allowed
        if pos < len(tokens) and tokens[pos].upper() == "WITH":
            pos += 2  # An exception only adds permissions.
        return value

    def both() -> bool:
        nonlocal pos
        value = term()
        while pos < len(tokens) and tokens[pos].upper() == "AND":
            pos += 1
            value = term() and value
        return value

    def either() -> bool:
        nonlocal pos
        value = both()
        while pos < len(tokens) and tokens[pos].upper() == "OR":
            pos += 1
            value = both() or value
        return value

    try:
        result = either()
    except ValueError:
        return False
    return result and pos == len(tokens)


def normalise(text: str | None) -> str | None:
    text = (text or "").strip()
    if not text or text.upper() == "UNKNOWN":
        return None
    return ALIASES.get(text.lower(), text)


def judge(name: str, licence: str | None, policy: dict) -> str | None:
    """Return a problem description, or None when the package is acceptable."""
    if any(fnmatch.fnmatch(name, p) for p in policy["connector_packages"]):
        want = policy["connector_license"]
        return None if licence == want else f"connector must be {want}, found {licence}"
    if licence is None:
        licence = policy.get("reviewed", {}).get(name, {}).get("license")
        if licence is None:
            return "no licence stated"
    allowed = set(policy["allowed"])
    exception = policy.get("exceptions", {}).get(name)
    if exception:
        allowed.add(exception["license"])
    return None if satisfied(licence, allowed) else f"licence not allowed: {licence[:80]}"


def npm_packages(lockfile: Path):
    for path, info in json.loads(lockfile.read_text())["packages"].items():
        if not path or info.get("dev") or info.get("link"):
            continue
        name = info.get("name") or path.split("node_modules/")[-1]
        yield name, info.get("version", "?"), normalise(info.get("license"))


def python_packages(skip: set[str]):
    for dist in metadata.distributions():
        meta = dist.metadata
        name = meta["Name"].lower().replace("_", "-")
        if name in skip:
            continue
        licence = normalise(meta.get("License-Expression"))
        if licence is None:
            found = [c.split("::")[-1].strip() for c in meta.get_all("Classifier") or []
                     if c.startswith("License ::") and not c.endswith("OSI Approved")]
            licence = " AND ".join(ALIASES.get(c.lower(), c) for c in found) or None
        if licence is None:
            raw = (meta.get("License") or "").strip()
            if len(raw) < 80:
                licence = normalise(raw)
            else:  # Full licence text: trust only a title line we recognise.
                licence = ALIASES.get(raw.splitlines()[0].strip().lower())
        yield name, dist.version, licence


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--npm", type=Path, action="append", default=[])
    parser.add_argument("--python", action="store_true")
    parser.add_argument("--policy", type=Path, default=ROOT / "licenses/policy.toml")
    args = parser.parse_args(argv)
    if not args.npm and not args.python:
        parser.error("nothing to check: pass --npm LOCKFILE and/or --python")
    policy = tomllib.loads(args.policy.read_text())

    failures = 0
    sources = [(str(p), npm_packages(p)) for p in args.npm]
    if args.python:
        sources.append(("python environment", python_packages({"simulora"})))
    for label, packages in sources:
        count = 0
        for name, version, licence in packages:
            count += 1
            if problem := judge(name, licence, policy):
                failures += 1
                print(f"FAIL {label}: {name} {version}: {problem}")
        if count == 0:
            failures += 1
            print(f"FAIL {label}: no packages found")
        print(f"{label}: {count} packages checked")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
