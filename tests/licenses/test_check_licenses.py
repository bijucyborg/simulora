import importlib.util
import json
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("check_licenses", ROOT / "scripts/check_licenses.py")
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)
POLICY = tomllib.loads((ROOT / "licenses/policy.toml").read_text())


@pytest.mark.parametrize("name,licence,ok", [
    ("left-pad", "MIT", True),
    ("x", "(MIT OR GPL-3.0-only)", True),
    ("x", "MIT AND GPL-3.0-only", False),
    ("x", "Apache-2.0 WITH LLVM-exception", True),
    ("x", "(MIT", False),
    ("x", "AGPL-3.0", False),
    ("x", "LGPL-3.0-only", False),
    ("x", "Elastic-2.0", False),
    ("x", "MPL-2.0", False),
    ("x", None, False),
    ("certifi", "MPL-2.0", True),
    ("certifi", "AGPL-3.0", False),
    ("meteorjson", "MPL-2.0 AND (Apache-2.0 OR MIT)", True),
    ("@prismatic-io/components-odoo", "Apache-2.0", True),
    ("@prismatic-io/components-odoo", "MIT", False),
    ("@prismatic-io/components-odoo", None, False),
])
def test_judge(name, licence, ok):
    assert (gate.judge(name, licence, POLICY) is None) is ok


def lock(tmp_path, **packages):
    path = tmp_path / "package-lock.json"
    path.write_text(json.dumps({"packages": {"": {}, **packages}}))
    return ["--npm", str(path)]


def test_bad_package_fails(tmp_path, capsys):
    args = lock(tmp_path, **{"node_modules/evil": {"version": "1.0.0", "license": "AGPL-3.0"}})
    assert gate.main(args) == 1
    assert "evil" in capsys.readouterr().out


def test_dev_only_package_is_ignored(tmp_path):
    args = lock(tmp_path, **{
        "node_modules/ok": {"license": "MIT"},
        "node_modules/devtool": {"license": "AGPL-3.0", "dev": True},
    })
    assert gate.main(args) == 0


def test_empty_lockfile_fails(tmp_path):
    assert gate.main(lock(tmp_path)) == 1


@pytest.mark.parametrize("title,expected", [("MIT License", "MIT"), ("Custom Terms", None)])
def test_full_text_licence_uses_only_known_titles(monkeypatch, title, expected):
    from email.message import Message
    from types import SimpleNamespace

    meta = Message()
    meta["Name"] = "pkg"
    meta["License"] = title + "\n\n" + "text " * 40
    dist = SimpleNamespace(metadata=meta, version="1")
    monkeypatch.setattr(gate.metadata, "distributions", lambda: [dist])
    assert list(gate.python_packages(set())) == [("pkg", "1", expected)]
