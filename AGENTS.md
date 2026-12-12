# Repository Guidelines (`D:/BoardGameRules`)

## Cost & Billing Guardrails

Before recommending, configuring, enabling, or deploying any feature, cloud service, database, storage tier, or third-party LLM API that could incur ongoing or usage-based monetary charges (including GCP Cloud Run, Cloud SQL, Artifact Registry, GCS, Gemini API, OpenAI API, or Anthropic API), explicitly inform the user of the expected cost model and wait for explicit user approval before proceeding. Automated tests must use isolated temporary SQLite databases with paid model calls disabled by default.

## Production and Git Synchronization

When the user requests a production release, verify the target branch (`main`), preserve unrelated uncommitted work, commit cleanly, and push to `origin main`. Report both the pushed commit SHA and branch. Do not run Cloud Run deployment (`gcloud run deploy`) unless explicitly requested and approved.

## Testing & Verification Commands

Use the project's virtual environment (`.venv\Scripts\python.exe`):

- **Unified Smart CI Gate**: `.venv\Scripts\python.exe scripts/ci_gate.py`
  - Always runs Python syntax verification (`compileall`) and isolated backend tests (`pytest tests/rule_knowledge -q`).
  - Automatically triggers cross-repo frontend E2E in sibling `D:/Boardgame` (`npm run verify:integration` for API/auth/editorial changes; `npm run verify:pdf` for PDF/source-page changes).
  - Useful flags: `--dry-run`, `--full`, `--backend-only`, `--fail-fast`, `--files <a,b>`.
  - Outputs structured reports to `tmp/ci-gate/latest.md` and `tmp/ci-gate/latest.json`.
- **Direct isolated pytest**: `.venv\Scripts\python.exe -m pytest tests/rule_knowledge -q`

## Autonomous Delivery Flow (Discuss → Autonomous Build & Verify → Release Review)

For standard feature development, API changes, and bug fixes (including cross-repo work with `D:/Boardgame`), follow `.agents/skills/autonomous-delivery/SKILL.md`:

- **Stage 1 (Single Upfront Gate)**: Align requirements, observable Acceptance Criteria (AC), cost impact (`$0` or explicit approval), and verification scope once upfront. Wait for one user confirmation (`確認` / `開始`) before executing.
- **Stage 2 (Autonomous Execution)**: Implement code + isolated `pytest` tests, run `.venv\Scripts\python.exe scripts/ci_gate.py` (plus `D:/Boardgame`'s `npm run ci:gate` when frontend also changes), then run an **independent Black-Box QA** pass (isolated API contract verification and, for UI-facing changes, independent browser QA on desktop & mobile). Auto-fix failures up to 3 rounds without interrupting the user.
- **Stage 3 (Release Review)**: Present a single Release Review package with changed files, `tmp/ci-gate/latest.md` results, and Black-Box QA evidence, then wait for explicit user approval.
- **Stage 4 (Release)**: After approval, commit cleanly and push to `origin main`, reporting the pushed commit SHA and branch.
