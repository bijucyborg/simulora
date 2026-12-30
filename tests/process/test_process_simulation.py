"""Tests for process_simulation (OR-Tools capacity advisor, SimPy replay, independent verifier, Excel, PDF/DOCX extraction)."""
from __future__ import annotations

import ast
import io
import zipfile
from pathlib import Path

import pytest
from openpyxl import load_workbook
from pypdf import PdfWriter

from app import export
from app.packs import check_again, execute
from connect import ConnectProblem
from connect.documents import extract_document
from packs.process_simulation.demo.data import scenario as demo_scenario
from packs.process_simulation.schema import Route, Scenario, Stage
from packs.process_simulation.simulate import Settings
from packs.process_simulation.validate import validate
from packs.process_simulation.verify import verify


def test_verify_never_imports_solve_or_simulate():
    path = Path(__file__).resolve().parents[2] / "backend/packs/process_simulation/verify.py"
    tree = ast.parse(path.read_text())
    imported = {
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import | ast.ImportFrom)
        for alias in node.names
    } | {
        node.module or ""
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom)
    }
    assert not any("solve" in name or "simulate" in name for name in imported)


def test_demo_is_valid_deterministic_and_verifiable():
    s = demo_scenario()
    assert validate(s) == []
    first = execute("process_simulation", s.model_dump(mode="json"), {"runs": 20, "seed": 7})
    second = execute("process_simulation", s.model_dump(mode="json"), {"runs": 20, "seed": 7})
    assert first["plan"] == second["plan"]
    assert first["reliability"] == second["reliability"]
    assert first["method"]["fingerprints"]["result"] == second["method"]["fingerprints"]["result"]
    assert first["reliability"]["timeline"] and len(first["reliability"]["frontier"]) == 5
    recheck = check_again("process_simulation", s.model_dump(mode="json"), {"runs": 20, "seed": 7}, first)
    assert recheck["broken"] == 0 and recheck["same"] is True


def test_branching_rework_and_four_workstation_investment_proposals():
    """Models a realistic 6-stage e-vehicle plant with parallel power branches, 3% rework, and 3 proposals."""
    base = Scenario(
        name="Baseline plant",
        operating_hours_per_day=8.0,
        arrivals_per_day=4.4,
        target_wait_minutes=60.0,
        target_utilization_min=80,
        target_utilization_max=90,
        stages=[
            Stage(id="frame", name="Build frame", workstations=5, mean_minutes=474, variability=0.30),
            Stage(id="p1", name="Power system 1", workstations=5, mean_minutes=750, variability=0.35),
            Stage(id="p2", name="Power system 2", workstations=3, mean_minutes=600, variability=0.30),
            Stage(id="steer", name="Steering & suspension", workstations=3, mean_minutes=300, variability=0.25),
            Stage(id="fit", name="Fittings", workstations=2, mean_minutes=180, variability=0.25),
            Stage(id="qc", name="Quality check & fix", workstations=1, mean_minutes=96, variability=0.30,
                  rework_percent=3.0, rework_to_stage_id="frame"),
        ],
        routes=[
            Route(id="r1", name="Power 1 models", share_percent=65, stages=["frame", "p1", "steer", "fit", "qc"]),
            Route(id="r2", name="Power 2 models", share_percent=35, stages=["frame", "p2", "steer", "fit", "qc"]),
        ],
    )
    assert validate(base) == []

    # Proposal 1: Invest 4 new workstations -> OR-Tools allocates them to relieve the bottleneck
    invest = base.model_copy(update={"name": "Add 4 workstations", "extra_workstations_budget": 4})
    res_base = execute("process_simulation", base.model_dump(mode="json"), Settings(runs=15, seed=11).model_dump())
    res_invest = execute("process_simulation", invest.model_dump(mode="json"), Settings(runs=15, seed=11).model_dump())
    assert sum(res_invest["plan"]["added_workstations"].values()) <= 4
    assert res_invest["plan"]["added_workstations"].get("p1", 0) >= 1
    assert res_invest["reliability"]["peak_utilization"] < res_base["reliability"]["peak_utilization"]

    # Proposal 2: 15% speed-up via PMS
    pms = base.model_copy(update={"name": "PMS 15% faster", "time_reduction_percent": 15})
    res_pms = execute("process_simulation", pms.model_dump(mode="json"), Settings(runs=15, seed=11).model_dump())
    assert res_pms["reliability"]["mean_cycle_minutes"] < res_base["reliability"]["mean_cycle_minutes"]

    # Proposal 3: Embedding quality (+30 min/stage, rework reduced 3% -> 1%)
    stages_eq = [st.model_copy(update={"rework_percent": 1.0}) if st.id == "qc" else st for st in base.stages]
    eq = base.model_copy(update={"name": "Embedding quality", "extra_minutes_per_stage": 30.0, "stages": stages_eq})
    res_eq = execute("process_simulation", eq.model_dump(mode="json"), Settings(runs=15, seed=11).model_dump())
    assert res_eq["reliability"]["rework_rate"] <= res_base["reliability"]["rework_rate"] + 0.05

    # Excel export produces all sheets cleanly without formulas
    book = load_workbook(io.BytesIO(export.workbook("process_simulation", invest.model_dump(mode="json"), res_invest)))
    assert book.sheetnames == ["Summary", "Stages", "Timeline", "Capacity curve", "Routes", "How it was made"]
    assert all(cell.data_type != "f" for sheet in book for row in sheet.iter_rows() for cell in row)


def test_verify_catches_budget_violation():
    s = demo_scenario()
    res = execute("process_simulation", s.model_dump(mode="json"), {"runs": 10})
    from packs.process_simulation.schema import Plan
    bad = Plan.model_validate(res["plan"])
    bad.stages[0].added_workstations = 2
    bad.stages[0].total_workstations += 2
    assert verify(s, bad)


def test_extract_docx_markdown_and_pdf():
    # DOCX with paragraph + table
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(
            "word/document.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            "<w:body>"
            "<w:p><w:r><w:t>Workshop Case Study</w:t></w:r></w:p>"
            "<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Stage</w:t></w:r></w:p></w:tc>"
            "<w:tc><w:p><w:r><w:t>Workstations</w:t></w:r></w:p></w:tc></w:tr></w:tbl>"
            "</w:body></w:document>",
        )
    doc = extract_document("brief.docx", buf.getvalue())
    assert "Workshop Case Study" in doc.pages[0] and "Stage | Workstations" in doc.pages[0]

    # Markdown
    md = extract_document("notes.md", b"# Assembly\n5 workstations, 3% rework.")
    assert "3% rework" in md.pages[0]

    # Empty PDF raises clean ConnectProblem
    pdf_buf = io.BytesIO()
    w = PdfWriter()
    w.add_blank_page(width=200, height=200)
    w.write(pdf_buf)
    with pytest.raises(ConnectProblem, match="no readable text"):
        extract_document("blank.pdf", pdf_buf.getvalue())
