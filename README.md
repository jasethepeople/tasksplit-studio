# TaskSplit Studio

**One idea. Every component. A complete engineering roadmap.**

TaskSplit Studio is a local-first engineering workspace for preserving a project brief, turning it into reviewable requirements and independently actionable components, and tracking specifications, tasks, implementation evidence, validation, and provenance.

## Quick start

Requirements: Python 3.12+ (standard library only).

```bash
./start.sh
```

Open <http://127.0.0.1:8765>. The server binds to loopback only. Persistent data is stored in `data/` by default. Override it with `TASKSPLIT_DATA_DIR=/absolute/path`; set `TASKSPLIT_PORT` to choose another port.

Run the test suite:

```bash
./test.sh
```

Create a production ZIP package from the current source tree:

```bash
./build.sh
```

The ZIP is written to `dist/tasksplit-studio.zip` and excludes local databases, secrets, caches, and generated exports.

## First project

1. Create a project and paste a brief or import Markdown, text, JSON, YAML, PDF, DOCX, or a ZIP repository snapshot.
2. Review the source inventory, then run deterministic analysis. No model is required.
3. Edit or accept proposed requirements and review components/specifications. Re-analysis is additive; it does not overwrite prior reviewed work.
4. Add and approve dependency edges, approve a specification, and generate an individual coding task.
5. Approve a task before downloading it. Import returned work as a deliverable; it is not executed.
6. Record validation results or explicit manual verification before marking a component complete.
7. Export a project ZIP, inspect its manifest, and use backup/restore for local state.

## AI providers and privacy

AI is optional. Providers use an OpenAI-compatible chat-completions adapter today; Ollama and llama.cpp can be configured through their compatible endpoints. Each provider is opt-in and can be tested without sending project data. Deterministic analysis remains available offline.

Remote analysis is disabled by default. To use it, explicitly enable remote processing in Settings, choose a provider, inspect the exact source text and payload hash in the preview, and confirm sending. The analyzer does not send project text on its own. Task generation is local and task export is separately approved. Provider keys are kept out of SQLite/API responses and written to owner-only secret files; these files are permission-restricted but **not encrypted at rest**. Do not use this single-user local app as a shared-hosted service.

No telemetry or analytics are implemented.

## Features implemented

- Project/source persistence, SHA-256 provenance, safe ZIP inspection, source viewer and inventory.
- Deterministic extraction of candidate requirements, questions, component candidates, and review classifications.
- Editable requirements and components; versioned, traceable specifications; approval workflow.
- Directed dependency graph, cycle checks, critical path ordering, and manual/proposed edge review.
- Local-first provider configuration and explicit remote-processing preview/consent.
- Component-scoped task prompts, target profiles, separate approval, downloads, and deliverable imports.
- Build coordination with evidence-gated completion; validation records distinguish PASS, FAIL, NOT RUN, and INCONCLUSIVE.
- Per-project append-only hash-chained audit history, integrity verification, snapshots, JSONL export.
- Selectable project ZIP exports with a SHA-256 manifest; local backup and guarded restore.
- Responsive dashboard, project workspaces, search, keyboard command palette, and dark/light theme.

## Limitations and security notes

See [`docs/SECURITY.md`](docs/SECURITY.md), [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md), and [`docs/USER_GUIDE.md`](docs/USER_GUIDE.md). This is a serious local-first foundation, not a claim that every possible repository format or model API has been verified. PDF text extraction uses the optional `pdftotext` executable when available; unsupported or image-only PDFs are marked as not inspected. YAML parsing is optional and validation reports INCONCLUSIVE if PyYAML is unavailable. Repository ZIP contents are inventoried but never executed. Imported implementation artifacts are stored as text and never run by the app.

The local hash chain is tamper-evident, not impossible to alter: an administrator able to rewrite the database can also recompute it. Network binding is loopback-only; there is no multi-user authentication or safe remote deployment mode. Provider secret files have restrictive permissions but no at-rest encryption. Sandbox execution is intentionally not implemented: the app does not execute project code.

## Project layout

```text
backend/       local HTTP API, SQLite layer, domain services, migrations
frontend/      responsive app shell and browser modules
tests/         standard-library automated test suite
examples/      importable sample project brief
docs/          architecture, operations, user, and security documentation
scripts/       package-building utility
data/          ignored runtime database, source files, exports, backups, and secrets
```

## Project status

See [`docs/ROADMAP.md`](docs/ROADMAP.md) for delivered scope and remaining work. Every item described as working is backed by code and the automated tests; integrations that need credentials are not represented as verified.
