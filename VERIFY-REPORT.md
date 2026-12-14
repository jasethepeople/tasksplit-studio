# TaskSplit Studio — Second Return Verification

**Verdict: PARTIAL** — the Dec 12 gap is closed (frontend and tests are real, the app boots and runs end-to-end as shipped), but the shipped test suite fails 3 of its 4 tests, and the README's documented launch scripts are absent from the tree.

Verified Dec 14, 2026, by running the extracted tree at `~/workspace/tasksplit-return-2/` (57 files, zip tested clean).

---

## 1. Tree completeness vs the Dec 12 gap

| Dec 12 gap | Now | Evidence |
|---|---|---|
| `frontend/` empty | **Filled, real** | `app.js` 105,522 B, `app.css` 29,333 B, `index.html` 4,066 B, `favicon.svg`. app.js is a full SPA: state store, escaped-rendering helpers, modal forms for projects/components/tasks/providers/validation, and a fetch client hitting `/api/projects`, `/api/dashboard`, `/api/health`, `/api/providers`, `/api/settings`, `/api/backups/restore`. index.html loads `/app.css` and `/app.js` (defer). The server implements every route family the frontend calls (25+ regex routes: projects, components, specifications, tasks, dependencies, providers, jobs, proposals, deliverables, exports, backups). |
| `tests/` empty | **Filled, real** | `tests/test_backend.py` 13,901 B — a `unittest` integration suite that boots the real server on an ephemeral port against a temp data dir, plus a mock OpenAI-compatible provider server. 4 test methods (see §2). Not stubs. |
| `scripts/` empty | **Still empty** | Directory present, zero files. README's layout section still describes it as "package-building utility." Worse, the README Quick Start depends on `./start.sh`, `./test.sh`, and `./build.sh` — **none of the three scripts exist anywhere in the tree** (find for `*.sh` returns nothing). The app runs when launched directly (`python3 -m backend.server`), but not by the README's own instructions. Also: README says open `http://127.0.0.1:8787`; `backend/config.py` defaults the port to **8765** (8787 was presumably set by the missing start.sh). |

No TODO/FIXME/stub markers in frontend, tests, or backend — the only "placeholder" hits are HTML form `placeholder=` attributes and a SQL parameter variable.

## 2. Test suite — RUN, 1 of 4 passing

Command: `python3 -m unittest tests.test_backend -v` (Python 3.12.3, stdlib only). **Ran 4 tests: 1 ok, 2 FAIL, 1 ERROR.** The headline failure reproduces in isolation.

- ✅ `test_host_and_origin_checks_reject_cross_site_access` — passes (cross-site Host/Origin requests get 403).
- ❌ `test_local_analysis_task_workflow_integrity_and_export` — FAIL at line 141: after deterministic analysis, `counts["components"]` is **1**, test requires ≥ 2.
- ❌ `test_dependency_cycle_rejected_and_manual_evidence_required_for_completion` — ERROR at line 187: same root cause — the analyzed project has only 1 component, so unpacking two components raises `ValueError`.
- ❌ `test_remote_provider_preview_approval_and_explicit_proposal_adoption` — FAIL at line 214: provider connectivity test returns `ok: False`. The test's own mock provider handler crashes with `IndexError` on the backend's `/test` payload (the mock expects `messages[1]` to contain a `"\n\n"`-separated sources payload; the backend's test call doesn't send that shape) — a test/backend contract mismatch.

Root cause of the two analysis failures, confirmed live (§3): the deterministic analyzer extracts 3 requirements from the test brief but groups them into a **single component** ("Service interfaces"), while the tests were written expecting ≥ 2. Either the analyzer under-produces components or the tests encode behavior the analyzer doesn't have — as shipped, they disagree, and the README's claim that "every item described as working is backed by … the automated tests" is contradicted by its own suite.

## 3. Boot + end-to-end flow — WORKS

Launched as shipped: `TASKSPLIT_DATA_DIR=/tmp/tsboot TASKSPLIT_PORT=8791 python3 -m backend.server` (loopback).

- `GET /api/health` → `{"ok":true,"app":"TaskSplit Studio","version":"0.1.0","storage":"local",…}`
- `GET /api/dashboard` → 200, metrics JSON (0 projects initially).
- `GET /` → 200 text/html, 4,066 B (the real index.html); `GET /app.js` → 200, 105,522 B; `GET /app.css` → 200, 29,333 B — frontend is served by the backend and loads its assets.
- Full product flow over the API:
  - `POST /api/projects` (name + 3-sentence brief) → **201**, brief preserved as 1 source.
  - `POST /api/projects/{id}/analyze` (deterministic) → job **completed**; project shows 3 requirements, **1 component**, audit chain `valid: true` (7 events checked).
  - `POST /api/specifications/{id}/approve` → 200, spec draft → approved.
  - `POST /api/components/{id}/tasks` → **201**, task generated with a 3,031-character prompt.

So the product's core promise — brief in, analyzed components/specs/tasks out, with a valid hash-chained audit — demonstrably runs. The 1-component output is the same behavior the two tests fail on.

## 4. Backend honesty / regression check

No copy of the Dec 12 first-return tree exists in the workspace anymore, so a byte-level diff wasn't possible. Substance spot-check instead: `backend/server.py` is 73,792 B of real HTTP/SQLite code (ThreadingHTTPServer, full route table, JSON validation, problem responses); the 11 service modules run 4–17 KB each (analyzer 16,465 B; analysis_ai 17,147 B; exports 12,813 B; specifications 11,610 B; ingestion 11,094 B; projects 10,994 B; tasks 10,352 B). Migrations, audit hash-chain, security, jobs, and config modules all present and exercised live in §3. Nothing looks removed or hollowed out; functionally the backend does everything the first return claimed. The one behavioral dispute is the analyzer's component count (§2), which the new tests expose rather than a proven regression.

## 5. Secrets & hygiene

- **Secrets: clean.** No `.env`, `.pem`, or `.key` files shipped; no credential values anywhere. The only secret-related code is `backend/security.py`'s legitimate secret-file handling (owner-only files, UUID refs, redaction).
- **Hygiene: sloppy.** 21 compiled `.pyc` files shipped under `backend/__pycache__/` and `backend/services/__pycache__/`, plus `backend/services/providers.py.tmp` — a 36-byte leftover containing only the text "This temporary file will be removed." Harmless, but it shouldn't ship.

## 6. Zip structure ("not zipped right")

The layout itself is fine: a single top-level tree (backend/, frontend/, tests/, docs/, examples/, data/, scripts/), no double-nesting, README at the root. What Jason likely sensed: the tree is missing its three launcher scripts (`start.sh` / `test.sh` / `build.sh`) that the README's Quick Start, test, and packaging instructions all invoke, and `scripts/` — the folder the README says holds the package-building utility — is an empty directory entry. The zip faithfully contains what the builder had; the builder's tree is what's incomplete.

---

## Bottom line

- **Runnable as shipped? Yes** — via `python3 -m backend.server` (default port 8765, loopback only); the full brief→analysis→spec→task flow works and the frontend is served correctly. **No** via the README's documented `./start.sh` path — that file doesn't exist.
- **Still missing / broken:**
  1. `start.sh`, `test.sh`, `build.sh` — absent; `scripts/` still empty.
  2. Test suite fails 3 of 4 (analyzer yields 1 component vs ≥2 expected ×2 tests; provider-test mock contract mismatch ×1).
  3. Hygiene: 21 `.pyc` files + one `.tmp` note file shipped.
- Everything the Dec 12 fix note demanded be *filled in* was filled in with real code. What remains is smaller and specific: ship the launchers, and reconcile the analyzer with its own tests.
