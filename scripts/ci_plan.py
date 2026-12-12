"""Pure planning logic for the BoardGameRules smart local CI gate.

Determines which backend and cross-repo checks to run based on changed files,
mirroring D:/Boardgame/scripts/ci/plan.mjs.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable


@dataclass
class CiStep:
    id: str
    label: str
    command: list[str]
    cwd_kind: str  # "backend" | "frontend"
    reasons: list[str] = field(default_factory=list)


FRONTEND_API_PATTERNS = [
    re.compile(r"^app\.py$"),
    re.compile(r"^src/(api|editorial_api|editorial_flow|editorial_release|editorial_sessions|editorial_import|editorial_answer_contract|collection_session_api|game_catalog_api|community_api|storage|database|qa_service)\.py$"),
]

PDF_PATTERNS = [
    re.compile(r"^src/(editorial_source_pages|pdf_parser|pdf_layout_tables|gemini_pdf)\.py$"),
    re.compile(r"^src/pdf/"),
]


def normalize_path(path: str) -> str:
    return path.replace("\\", "/").lstrip("./").strip()


def is_docs_only(files: Iterable[str]) -> bool:
    items = [normalize_path(f) for f in files if normalize_path(f)]
    if not items:
        return False
    return all(
        f.endswith(".md")
        or f.startswith("docs/")
        or f.startswith(".agents/")
        or f.startswith(".codex/")
        for f in items
    )


def build_ci_plan(
    changed_files: Iterable[str],
    *,
    full: bool = False,
    backend_only: bool = False,
    has_frontend_sibling: bool = True,
    python_exe: str = "python",
) -> dict:
    normalized = sorted({normalize_path(f) for f in changed_files if normalize_path(f)})

    if not full and is_docs_only(normalized):
        return {
            "mode": "docs-only",
            "docsOnly": True,
            "changedFiles": normalized,
            "steps": [],
        }

    steps: dict[str, CiStep] = {}

    def add_step(step_id: str, label: str, command: list[str], cwd_kind: str, reason: str) -> None:
        if step_id in steps:
            if reason not in steps[step_id].reasons:
                steps[step_id].reasons.append(reason)
        else:
            steps[step_id] = CiStep(
                id=step_id,
                label=label,
                command=command,
                cwd_kind=cwd_kind,
                reasons=[reason],
            )

    core_reason = "full-mode" if full else "core"
    add_step(
        "syntax",
        "Python Syntax Check (compileall)",
        [python_exe, "-m", "compileall", "-q", "app.py", "src", "scripts"],
        "backend",
        core_reason,
    )
    add_step(
        "pytest",
        "Isolated Backend Pytest Suite",
        [python_exe, "-m", "pytest", "tests/rule_knowledge", "-q"],
        "backend",
        core_reason,
    )

    if not backend_only and has_frontend_sibling:
        touches_api = full or any(
            p.search(f) for f in normalized for p in FRONTEND_API_PATTERNS
        )
        touches_pdf = full or any(
            p.search(f) for f in normalized for p in PDF_PATTERNS
        )

        if touches_api:
            add_step(
                "frontend:verify:integration",
                "Cross-Repo Frontend/Backend Integration E2E",
                ["npm", "run", "verify:integration"],
                "frontend",
                "full-mode" if full else "frontend-api-contract",
            )
        if touches_pdf:
            add_step(
                "frontend:verify:pdf",
                "Cross-Repo Native PDF Viewer E2E",
                ["npm", "run", "verify:pdf"],
                "frontend",
                "full-mode" if full else "source-pdf",
            )

    return {
        "mode": "full" if full else "smart",
        "docsOnly": False,
        "changedFiles": normalized,
        "steps": [
            {
                "id": s.id,
                "label": s.label,
                "command": s.command,
                "cwdKind": s.cwd_kind,
                "reasons": s.reasons,
            }
            for s in steps.values()
        ],
    }


def render_markdown_report(summary: dict) -> str:
    lines = [
        "# BoardGameRules CI Gate Verification Report",
        "",
        f"- **Timestamp**: {summary['timestamp']}",
        f"- **Mode**: `{summary['mode']}`",
        f"- **Git HEAD**: `{summary['head']}` ({summary['branch']})",
        f"- **Overall Verdict**: **{summary['verdict']}**",
        f"- **Total Duration**: {summary['totalDurationMs'] / 1000:.1f}s",
        "",
    ]

    if summary.get("docsOnly"):
        lines.append("> Documentation/skill-only changes detected; runtime checks were skipped.")
        lines.append("")

    lines.extend(
        [
            "## Step Results",
            "",
            "| Step | Scope | Trigger | Status | Duration | Log |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
    )

    for r in summary["results"]:
        dur = f"{r['durationMs'] / 1000:.1f}s" if r.get("durationMs") is not None else "-"
        log_cell = f"`{r['logPath']}`" if r.get("logPath") else "-"
        lines.append(
            f"| {r['label']} | `{r['cwdKind']}` | {', '.join(r['reasons'])} | **{r['status']}** | {dur} | {log_cell} |"
        )
    lines.append("")

    if summary.get("changedFiles"):
        lines.append("## Changed Files Considered")
        lines.append("")
        for f in summary["changedFiles"]:
            lines.append(f"- `{f}`")
        lines.append("")

    return "\n".join(lines)
