# TaskSplit Studio — Closeout Report

**Verdict: COMPLETE.** Every item from VERIFY-REPORT.md's "still missing / broken" list is fixed and re-verified by running the tree. Final state: **test suite 4/4 passing**, app boots via the README's own `./start.sh`, the live brief→analysis→spec→task flow runs end to end, docs and tree agree.

Closed out Dec 14, 2026, on Jason's approval ("Finish TaskSplit yourself — scripts + test fix, re-verified"). Working tree: `~/workspace/tasksplit-return-2/`.

---

## 1. Test failures — diagnosed per side, fixed on the side that was wrong

Baseline reproduced before any change: `Ran 4 tests — 1 ok, 2 FAIL, 1 ERROR`.

### 1a. Analyzer component grouping — BACKEND was wrong (fixed in `backend/services/analyzer.py`)

The two analysis tests expect the brief *"The API must expose stable contracts. The service must validate incoming requests. The system must preserve original sources and record an audit history."* to decompose into ≥ 2 components; the analyzer produced 1 ("Service interfaces").

The analyzer's pattern catalog contradicted the catalog's own definitions:

- The **Data processing and ingestion** component's stated purpose is *"Import, **validate**, transform, and export project data"* — but its match patterns contained no `validat*` token, so "must validate incoming requests" matched nothing.
- The **Security** patterns covered `audit trail` but not `audit history` — the exact phrase used by the test brief *and by the product's own shipped example* (`examples/sample-project.md`: "…conflict handling, **audit history**, encrypted transport…").

The tests encode the product's core promise (README: a brief becomes "independently actionable components"; the dependency-graph features are meaningless with a single component). The patterns were under-broad relative to the product's own vocabulary, so the backend was fixed — two minimal pattern changes:

- data-processing: added `validat\w*` to its patterns.
- security: `audit trail` → `audit\w*`.

Result for the test brief: 3 requirements → **3 components** (Service interfaces / Data processing and ingestion / Security and privacy controls), each linked to exactly its own requirement. Sanity check on the shipped sample brief: 14 requirements → 10 sensible components, no regression.

### 1b. Provider connectivity test — TEST was wrong (fixed in `tests/test_backend.py`)

`test_provider` in `backend/services/providers.py` sends a valid single-message OpenAI-compatible chat-completions ping (`"TaskSplit Studio connection test…"`) — the documented "tested without sending project data" check. The test's mock provider assumed *every* POST was an analysis request and unconditionally read `messages[1].content.split("\n\n", 1)[1]`, crashing with `IndexError` on the ping and making the backend report `ok: False`.

A real OpenAI-compatible endpoint answers both shapes, so the mock was fixed to do the same: single-message / no-separator requests get a plain `"connected"` chat completion; the two-message analysis shape is parsed exactly as before. **No assertion was changed or weakened.**

### 1c. Proposal acceptance 500 — BACKEND bug the mock crash had been masking (fixed in `backend/services/analysis_ai.py`)

With the mock fixed, the provider test advanced to proposal acceptance and hit a 500. Reproduced at the service layer: `_save_analysis_on_connection()` calls `append_event(...)` but never imported it — `NameError`, so **accepting a provider proposal always failed**. Added the missing `from ..audit import append_event` (the function's sibling `accept_proposal` already imported it locally; the helper did not). This was a real product bug, not a test artifact.

### 1d. Dependency test scenario — TEST scenario contradicted the documented product rule (fixed in `tests/test_backend.py`)

After 1a, the dependency test reached its completion step and failed: completing the first component was blocked by its incomplete approved dependency. The docs settle which side is right:

- USER_GUIDE: *"Dependency edges are proposed and **do not block work until approved**. A cycle is rejected."* — approved edges blocking is the documented behavior.
- ARCHITECTURE: *"Edges are proposed until approved… the recommended sequence is calculated from approved edges."*
- The backend implements the gate deliberately, in two transitions (`ready` and `completed`), with distinct messages.

The test approved an edge first→second and then tried to complete `first` while `second` was incomplete — out of order by the product's own rules (this test had never been green in any shipped state; it previously errored at unpacking). The scenario was fixed to follow the documented order, and the test is now **stronger**, not weaker: it additionally asserts that completion with evidence but an incomplete approved prerequisite is rejected with *"blocked by incomplete approved dependencies"*, then completes the prerequisite (with its own manual-verification evidence) and finally the dependent component. Every original assertion is intact.

## 2. Launcher scripts — created

- `start.sh` — `cd` to tree root, `exec python3 -m backend.server` (defaults: loopback, port 8765; `TASKSPLIT_PORT` / `TASKSPLIT_DATA_DIR` overrides per README).
- `test.sh` — runs `python3 -m unittest tests.test_backend -v`.
- `build.sh` — thin wrapper over the packaging utility.
- `scripts/build_package.py` — the package-building utility the README's layout section describes. It writes `dist/tasksplit-studio.zip` excluding `data/` runtime contents (database, sources, exports, backups, secrets — only `data/.gitkeep` ships), `__pycache__`, `*.pyc`, SQLite files, `*.tmp`, and `dist/` itself. All scripts are executable; standard library / bash only, matching the project.

Verified: `./build.sh` produced a 41-file ZIP (118,326 bytes) containing zero caches, databases, or temp files. (`dist/` was removed after verification; it is a gitignored build artifact, regenerable via `./build.sh`.)

## 3. Port contradiction — docs fixed to match code

`backend/config.py` defaults to **8765**; the README Quick Start said 8787. README now reads `http://127.0.0.1:8765`. `start.sh` deliberately sets no port, so the documented URL is the one the code actually binds (proven in §5). The only remaining "8787" in the tree is inside VERIFY-REPORT.md, a historical record, intentionally left untouched.

## 4. Hygiene

Deleted all 21 shipped `.pyc` files / `__pycache__` directories and the `backend/services/providers.py.tmp` leftover. `.gitignore` already covers `__pycache__/`, `*.py[cod]`, and `dist/` — no change needed. Final tree contains 0 `.pyc` / `.tmp` / `__pycache__` entries (verification runs regenerate caches at runtime, as normal; they were cleaned again as the last step).

## 5. Re-verification — all by running

- **Test suite:** `./test.sh` → `Ran 4 tests — OK` (4/4). Previously 1/4.
- **Boot via `./start.sh` itself:** banner `TaskSplit Studio 0.1.0 listening on http://127.0.0.1:8765`; `GET /api/health` → `{"ok": true, "app": "TaskSplit Studio", "version": "0.1.0", …}`; `GET /api/dashboard` → 200.
- **Live flow** (fresh temp data dir): create project (brief = the test brief) → deterministic analysis job **completed** → counts `{sources: 1, requirements: 3, components: 3}`, audit integrity **valid** → specification **approved** → task generated, status `pending_approval`, 3,031-character prompt.
- **Packaging:** `./build.sh` → 41 files, exclusions verified by listing the ZIP.
- **README claim:** Project status states every working item is "backed by code and the automated tests." With the suite at 4/4 and the flows above exercised live, the claim is now true as written — left unchanged.

## Files changed

| File | Change |
|---|---|
| `backend/services/analyzer.py` | `validat\w*` added to data-processing patterns; `audit trail` → `audit\w*` in security patterns |
| `backend/services/analysis_ai.py` | Missing `append_event` import in `_save_analysis_on_connection` (proposal-accept 500 fix) |
| `tests/test_backend.py` | Mock provider answers the connectivity ping as well as analysis requests; dependency test completes in documented dependency order and now also asserts the approved-dependency gate |
| `start.sh`, `test.sh`, `build.sh` | Created (executable) |
| `scripts/build_package.py` | Created — package-building utility |
| `README.md` | Quick Start URL 8787 → 8765 |
| Tree-wide | Removed 21 `.pyc` / `__pycache__` entries and `providers.py.tmp` |

Nothing remains open. No product decision is outstanding for Jason.
