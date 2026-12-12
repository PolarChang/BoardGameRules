"""Unified smart CI gate runner for BoardGameRules.

Usage:
  .venv/Scripts/python.exe scripts/ci_gate.py [--dry-run] [--full] [--backend-only] [--fail-fast] [--files a,b] [--base ref] [--json]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FRONTEND_ROOT = Path(os.environ.get("BOARDGAME_FRONTEND_DIR", str(ROOT.parent / "Boardgame")))
OUT_DIR = ROOT / "tmp" / "ci-gate"
LOGS_DIR = OUT_DIR / "logs"

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ci_plan import build_ci_plan, render_markdown_report  # noqa: E402


def run_git(args: list[str]) -> str:
    try:
        res = subprocess.run(
            ["git", *args],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        return res.stdout.strip() if res.returncode == 0 else ""
    except OSError:
        return ""


def get_changed_files(base_ref: str | None) -> list[str]:
    files: set[str] = set()
    if base_ref:
        for line in run_git(["diff", "--name-only", f"{base_ref}...HEAD"]).splitlines():
            if line.strip():
                files.add(line.strip())
    for git_args in (
        ["diff", "--name-only", "HEAD"],
        ["diff", "--cached", "--name-only"],
        ["ls-files", "--others", "--exclude-standard"],
    ):
        for line in run_git(git_args).splitlines():
            if line.strip():
                files.add(line.strip())
    return sorted(files)


def resolve_python() -> str:
    venv_py = ROOT / ".venv" / "Scripts" / "python.exe"
    if venv_py.exists():
        return str(venv_py)
    return sys.executable


def run_step(command: list[str], cwd: Path, log_path: Path) -> tuple[str, int, int]:
    start = time.monotonic()
    actual_cmd = command
    if os.name == "nt" and command and command[0] == "npm":
        actual_cmd = ["cmd.exe", "/d", "/s", "/c", " ".join(command)]

    env = os.environ.copy()
    env.setdefault("KNOWLEDGE_BACKEND_DIR", str(ROOT))
    env.setdefault("KNOWLEDGE_PYTHON", resolve_python())

    output_chunks: list[str] = []
    try:
        proc = subprocess.Popen(
            actual_cmd,
            cwd=cwd,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        assert proc.stdout is not None
        for line in proc.stdout:
            sys.stdout.write(line)
            output_chunks.append(line)
        code = proc.wait()
    except OSError as exc:
        output_chunks.append(f"Failed to execute {actual_cmd}: {exc}\n")
        code = 1

    duration_ms = int((time.monotonic() - start) * 1000)
    log_path.write_text("".join(output_chunks), encoding="utf-8")
    return ("PASS" if code == 0 else "FAIL"), code, duration_ms


def main() -> int:
    parser = argparse.ArgumentParser(description="BoardGameRules Smart CI Gate")
    parser.add_argument("--dry-run", action="store_true", help="Print planned checks without executing")
    parser.add_argument("--full", action="store_true", help="Run full backend + cross-repo verification suite")
    parser.add_argument("--backend-only", action="store_true", help="Skip cross-repo frontend E2E checks")
    parser.add_argument("--fail-fast", action="store_true", help="Stop on first failing step")
    parser.add_argument("--base", type=str, default=None, help="Git ref to diff against")
    parser.add_argument("--files", type=str, default=None, help="Comma-separated file paths to scope smart detection")
    parser.add_argument("--json", action="store_true", help="Print JSON summary to stdout")
    args = parser.parse_args()

    head = run_git(["rev-parse", "--short", "HEAD"]) or "unknown"
    branch = run_git(["rev-parse", "--abbrev-ref", "HEAD"]) or "unknown"
    changed_files = (
        [f.strip() for f in args.files.split(",") if f.strip()]
        if args.files
        else get_changed_files(args.base)
    )

    plan = build_ci_plan(
        changed_files,
        full=args.full,
        backend_only=args.backend_only,
        has_frontend_sibling=(FRONTEND_ROOT / "package.json").exists(),
        python_exe=resolve_python(),
    )

    print(f"\n=== BoardGameRules CI Gate ({plan['mode']}) | HEAD {head} ({branch}) ===")
    print(f"Changed files detected: {len(plan['changedFiles'])}")
    if not plan["steps"]:
        print("Planned steps: (none - docs/skills-only changes)")
    else:
        print("Planned steps:")
        for s in plan["steps"]:
            print(f"  - [{s['cwdKind']}] {s['label']} (trigger: {', '.join(s['reasons'])})")

    if args.dry_run:
        if args.json:
            print(json.dumps({"head": head, "branch": branch, **plan}, indent=2, ensure_ascii=False))
        return 0

    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    total_start = time.monotonic()
    results: list[dict] = []
    aborted = False

    for step in plan["steps"]:
        if aborted:
            results.append({**step, "status": "NOT_RUN", "exitCode": None, "durationMs": None, "logPath": None})
            continue

        cwd = FRONTEND_ROOT if step["cwdKind"] == "frontend" else ROOT
        safe_name = re.sub(r"[^a-zA-Z0-9_-]", "_", step["id"])
        log_abs = LOGS_DIR / f"{safe_name}.log"
        log_rel = log_abs.relative_to(ROOT).as_posix()

        print(f"\n--- Running: {step['label']} ---")
        status, code, duration_ms = run_step(step["command"], cwd, log_abs)
        results.append(
            {
                **step,
                "status": status,
                "exitCode": code,
                "durationMs": duration_ms,
                "logPath": log_rel,
            }
        )
        print(f"--- Finished: {step['label']} => {status} ({duration_ms / 1000:.1f}s) ---")

        if status == "FAIL" and args.fail_fast:
            aborted = True

    total_duration_ms = int((time.monotonic() - total_start) * 1000)
    any_fail = any(r["status"] == "FAIL" for r in results)
    verdict = "FAIL" if any_fail else "PASS"

    summary = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "head": head,
        "branch": branch,
        "mode": plan["mode"],
        "docsOnly": plan["docsOnly"],
        "changedFiles": plan["changedFiles"],
        "verdict": verdict,
        "totalDurationMs": total_duration_ms,
        "results": results,
    }

    (OUT_DIR / "latest.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (OUT_DIR / "latest.md").write_text(render_markdown_report(summary), encoding="utf-8")

    print(f"\n=== BoardGameRules CI Gate Verdict: {verdict} ({total_duration_ms / 1000:.1f}s) ===")
    print("Summary report: tmp/ci-gate/latest.md")

    if args.json:
        print(json.dumps(summary, indent=2, ensure_ascii=False))

    return 1 if any_fail else 0


if __name__ == "__main__":
    raise SystemExit(main())
