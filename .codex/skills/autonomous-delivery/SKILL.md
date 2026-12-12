---
name: autonomous-delivery
description: End-to-end autonomous development, smart Python/cross-repo CI verification, independent black-box QA, and release-review workflow for D:/BoardGameRules (and cross-repo tasks with D:/Boardgame). Activate whenever the user proposes a backend feature, API change, or bug fix so requirements and approval are locked upfront, implementation + testing + black-box QA run without mid-flight interruptions, and the user only reviews once before Release.
---

# Autonomous Delivery Flow (`D:/BoardGameRules`)

This skill mirrors `D:/Boardgame/.agents/skills/autonomous-delivery/SKILL.md` so backend and cross-repo work follow the exact same 4-stage flow: align once upfront, execute & verify autonomously, and pause once for Release Review.

---

## Stage 1: Upfront Requirements & Delivery Contract (Single Confirmation Gate)

1. Clarify genuine ambiguities in **at most one consolidated round** of questions.
2. Present a concise **Delivery Contract**:
   - **Scope**: Backend modules/endpoints (and sibling `D:/Boardgame` files if cross-repo).
   - **Acceptance Criteria (AC-1, AC-2, ...)**: Observable API/CLI/data contracts, error codes, auth boundaries, and UI behavior (if user-facing).
   - **Automated Verification Tier**: Default `.venv\Scripts\python.exe scripts/ci_gate.py` (smart tier: Python syntax compileall + isolated `pytest tests/rule_knowledge`, plus automatic cross-repo `D:/Boardgame` `verify:integration` / `verify:pdf` when API or PDF modules change). Use `--full` when full cross-repo coverage is needed.
   - **Independent Black-Box QA**:
     - For API/backend-only changes: isolated FastAPI server (`tests/rule_knowledge/integration_server.py`) probed from an external black-box caller checking every AC, invalid inputs, auth rejection, and reload/readback persistence without calling paid LLMs or touching `db/rules.db`.
     - For user-facing / cross-repo changes: also run the independent `browser` subagent against `D:/Boardgame` (desktop `1440×900` + mobile `390×844`) with screenshots.
   - **Cost & External Service Impact**: Confirm `$0` (isolated SQLite, no paid Gemini/OpenAI calls, no Cloud Run/Cloud SQL/GCS changes) or wait for explicit user approval before any paid action.
   - **Release Target**: Post-approval `git commit` + `git push origin main` (note: Cloud Run deployment is NOT run unless explicitly requested and approved).
3. Wait **once** for user confirmation (`確認` / `開始` / `Go`).

---

## Stage 2: Autonomous Build, Test & Black-Box QA Loop (Zero User Interruptions)

### 2A. Implement & Add Automated Tests
- Implement production changes in `app.py` / `src/` without touching live production DB (`db/rules.db`) or committing secrets.
- Add isolated `pytest` tests in `tests/rule_knowledge/` covering happy paths, boundary cases, and failure/auth paths.

### 2B. Run Unified Smart CI Gate
- Run `.venv\Scripts\python.exe scripts/ci_gate.py` (or `--full` / `--files <a,b>`).
- Review `tmp/ci-gate/latest.md` and per-step logs in `tmp/ci-gate/logs/`.
- If any step fails: diagnose, fix, and re-run (within the 3-round fix budget). Never weaken assertions or skip failing tests.

### 2C. Independent Black-Box QA
After the CI gate is **PASS**:
1. Spin up the isolated backend (`tests/rule_knowledge/integration_server.py` with fresh temp SQLite & model inference disabled).
2. Verify every AC black-box (HTTP status codes, response schemas, auth/401/403/409 boundaries, read-after-write persistence). If the change impacts the `D:/Boardgame` UI, also run the independent browser QA pass on desktop & mobile without passing implementation code to the QA subagent.
3. Stop temporary servers cleanly. If any AC fails, fix → re-run `scripts/ci_gate.py` → re-verify (up to 3 total fix rounds).

### Hard Stop Conditions
1. **3 consecutive failed fix rounds**: Stop and present exact failures, logs, and attempts for human judgment.
2. **Unapproved cost / external API / cloud resource**: Stop before calling paid LLMs or cloud deployments.
3. **Major requirement contradiction**.

---

## Stage 3: Release Review Package (Wait for User Approval)

Present one structured **Release Review** containing:
1. **Change Summary** (with clickable `file://` links; list both repos if cross-repo).
2. **Automated CI Gate Results** (from `tmp/ci-gate/latest.md`, plus `D:/Boardgame/tmp/ci-gate/latest.md` if cross-repo).
3. **Independent Black-Box QA Evidence** (per-AC verdict + screenshots/HTTP evidence).
4. **Verification Gaps / Known Risks** (explicitly label anything `NOT_RUN`, e.g., live Cloud Run / GCS / paid Gemini).
5. **Release Prompt**:
   > 審核通過請回覆 **Release**（我將執行 `git commit` + `git push origin main`；若需額外部署 Cloud Run 請一併告知），或直接告訴我需要調整的地方。

---

## Stage 4: Release Execution (Post-Approval Only)

1. Verify branch is `main` (report mismatch if not) and preserve unrelated dirty files.
2. Stage and commit only this delivery's files with a clean imperative message.
3. Push to `origin main` (`git push origin main`).
4. Report the pushed commit SHA and branch (for both repos if cross-repo).

---

## Optional Plane Board Sync

When Plane credentials (`PLANE_API_KEY`, `PLANE_WORKSPACE_SLUG`, `PLANE_PROJECT_ID`) are configured in `D:/Boardgame/.env.local`, sync backend and cross-repo tasks through the shared Plane CLI from `D:/Boardgame` (using `--optional` so unconfigured environments skip gracefully):

- **Stage 1 confirmed**: `npm --prefix D:/Boardgame run plane -- create --title "<Task Title>" --stage todo --comment "<AC summary>" --optional`
- **Stage 2 start**: `npm --prefix D:/Boardgame run plane -- stage --stage in_progress --optional`
- **Stage 3 Release Review ready**: `npm --prefix D:/Boardgame run plane -- stage --stage in_review --file D:/BoardGameRules/tmp/ci-gate/latest.md --optional`
- **Stage 4 Released**: `npm --prefix D:/Boardgame run plane -- stage --stage done --comment "Released: <commit SHA> on origin/main" --optional`
