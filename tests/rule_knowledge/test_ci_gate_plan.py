from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from ci_plan import build_ci_plan, is_docs_only, render_markdown_report


def test_smart_plan_core_backend_only_change():
    plan = build_ci_plan(["src/rule_taxonomy.py"])
    assert plan["mode"] == "smart"
    assert [s["id"] for s in plan["steps"]] == ["syntax", "pytest"]


def test_smart_plan_triggers_frontend_integration_for_api_change():
    plan = build_ci_plan(["src/editorial_api.py"], has_frontend_sibling=True)
    ids = [s["id"] for s in plan["steps"]]
    assert "syntax" in ids
    assert "pytest" in ids
    assert "frontend:verify:integration" in ids
    assert "frontend:verify:pdf" not in ids


def test_smart_plan_triggers_pdf_e2e_for_source_page_change():
    plan = build_ci_plan(["src/editorial_source_pages.py"], has_frontend_sibling=True)
    ids = [s["id"] for s in plan["steps"]]
    assert "frontend:verify:pdf" in ids


def test_smart_plan_respects_backend_only_flag():
    plan = build_ci_plan(["app.py", "src/pdf_parser.py"], backend_only=True, has_frontend_sibling=True)
    assert [s["id"] for s in plan["steps"]] == ["syntax", "pytest"]


def test_docs_only_skips_runtime_steps():
    assert is_docs_only(["AGENTS.md", ".agents/skills/autonomous-delivery/SKILL.md"])
    plan = build_ci_plan(["README.md", "AGENTS.md"])
    assert plan["mode"] == "docs-only"
    assert plan["docsOnly"] is True
    assert plan["steps"] == []


def test_full_mode_includes_all_steps_even_for_docs():
    plan = build_ci_plan(["README.md"], full=True, has_frontend_sibling=True)
    assert plan["mode"] == "full"
    assert [s["id"] for s in plan["steps"]] == [
        "syntax",
        "pytest",
        "frontend:verify:integration",
        "frontend:verify:pdf",
    ]


def test_render_markdown_report_contains_verdict_and_logs():
    md = render_markdown_report(
        {
            "timestamp": "2026-12-10T12:00:00Z",
            "head": "deadbee",
            "branch": "main",
            "mode": "smart",
            "docsOnly": False,
            "changedFiles": ["app.py"],
            "verdict": "PASS",
            "totalDurationMs": 4200,
            "results": [
                {
                    "id": "pytest",
                    "label": "Isolated Backend Pytest Suite",
                    "cwdKind": "backend",
                    "reasons": ["core"],
                    "status": "PASS",
                    "durationMs": 3900,
                    "logPath": "tmp/ci-gate/logs/pytest.log",
                }
            ],
        }
    )
    assert "**PASS**" in md
    assert "Isolated Backend Pytest Suite" in md
    assert "`tmp/ci-gate/logs/pytest.log`" in md
