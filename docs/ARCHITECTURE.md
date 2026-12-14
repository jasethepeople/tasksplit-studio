# Architecture and decisions

## Runtime

TaskSplit Studio is a single-user local web application: Python 3.12 standard-library HTTP server, vanilla browser JavaScript, and SQLite. It deliberately avoids package installation and binds to `127.0.0.1`. This keeps the first install small and usable offline. REST endpoints carry durable operations; long analysis jobs are persisted in SQLite and polled by the browser. Jobs recover as failed/interrupted after a process restart instead of being falsely reported as completed.

## Boundaries

- `backend/server.py`: local HTTP/API boundary, validation, routing, request limits, same-origin protections.
- `backend/db.py` and `backend/migrations/`: SQLite connection, migrations, and transactional primitives.
- `backend/services/ingestion.py`: safe source persistence and passive inspection.
- `backend/services/analyzer.py`: deterministic analysis, explicit model-assisted proposal call, and dependency calculations.
- `backend/services/specifications.py`: structured specs and immutable approved-version workflow.
- `backend/services/tasks.py`: component-only coding task generation and approvals.
- `backend/services/providers.py`: OpenAI-compatible endpoint adapter and connection diagnostics.
- `backend/services/exports.py`, `backups.py`: manifest-backed project packages and local recovery.
- `backend/audit.py`: SHA-256 event chain and verifier.
- `frontend/`: no remote scripts, fonts, analytics, or runtime assets.

## Decisions

1. **Deterministic by default.** Structured output is a reviewable heuristic, not a claim of semantic certainty. Requirements retain source excerpts/line references and candidate confidence. Existing user work is not replaced during re-analysis.
2. **Remote processing requires two deliberate steps.** The user enables it in Settings, then previews the exact serialized source payload and hash, then explicitly starts the remote job. Individual task exports and raw-source inclusion in packages have separate approvals.
3. **No project-code execution.** ZIP inspection is metadata/text-only; test results are imported. This avoids silently running hostile uploads. A future sandbox needs an explicit permission model and independently configured isolation.
4. **Approved specs are retained.** Editing a component or requirement creates a new draft spec version; approved versions are never rewritten. Drafts may be edited until approved.
5. **Evidence gates completion.** A component cannot be set to Completed without an accepted deliverable or explicit manual verification record. Generated prompts and imported-but-unreviewed results are not completion evidence.
6. **Audit is tamper-evident, not tamper-proof.** Events hash canonical content and chain to the prior project event; SQLite triggers reject updates/deletes through normal application operations. A privileged operator can still rewrite the database and recompute the chain.
7. **Dependency edges are explicit.** Edges are proposed until approved. Cycles are rejected. The recommended sequence is calculated from approved edges; the user retains control.
8. **Secrets are separate from ordinary records.** Provider credentials are not returned by APIs or placed in logs/exports. Secret files are mode-restricted, not encrypted at rest.

## Data flow

```text
brief/upload -> source bytes + SHA-256 -> passive extraction/inventory
             -> deterministic requirements/components -> editable review
             -> versioned spec drafts -> approval -> task prompt -> approval/export
             -> imported deliverables -> validation evidence -> progress/audit/export
```

Each mutating route records an audit event in the same database transaction as the change. Project packages are generated locally and carry a per-file manifest. Raw sources are excluded unless the user explicitly selects sources whose export permission was approved.
