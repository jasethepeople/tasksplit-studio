# Delivery status and roadmap

## Implemented in this build

- Local project database with migrations, persistent jobs, project/source records, requirements, components, dependency edges, spec versions, tasks, approvals, validation, audit, exports, backups, and settings.
- Passive ingestion for text/Markdown/JSON/YAML, DOCX, PDF (when `pdftotext` exists), and ZIP repository snapshots; SHA-256 provenance and safe archive inventory.
- Deterministic requirement/component decomposition, source references, review flags, explicit unknowns, additive re-analysis, generated specifications, editable drafts, and approval history.
- Directed dependency checks and ordering; task profile packaging, task approvals, downloads, result imports, and evidence-based completion.
- Optional OpenAI-compatible provider setup, model list, connection test, explicit remote consent, and proposal-only model analysis.
- Validation record ingestion, structured exports/manifests, audit verification/export, and source-inclusive opt-in project backup/restore.
- Responsive UI, dashboard, project workspaces, global search, keyboard command palette, and theme selection.

## Not implemented yet

- True PDF parsing for encrypted/scanned PDFs or OCR; Git protocol/repository synchronization; streaming file upload; arbitrary Markdown rendering; full YAML schema validation without optional PyYAML.
- Dedicated Anthropic/Gemini native API adapters, provider-specific reasoning/context controls, model comparison/consensus, or automatic cost accounting. The current adapter uses OpenAI-compatible chat completions only.
- Sandboxed execution, container orchestration, build/test command runner, multi-user authentication, remote deployment, plugin system, migration rollback, and cryptographic secret-at-rest storage.
- Full accessibility audit, browser automation suite, large-scale stress testing, formal threat modeling, and independent security review.

## Next steps

1. Expand parser/fixture coverage and add browser-driven end-to-end tests.
2. Add native model adapters behind the existing provider boundary, with provider-specific request/response tests.
3. Add portable encrypted secret storage and a restore workflow that can re-enter keys safely.
4. Add an isolated runner based on a supported container/sandbox runtime, disabled until explicit configuration and permissions.
5. Add repository sync, architecture comparison, specification drift, research notes, and plugin contracts.

A local provider cannot be considered verified until the user configures a reachable endpoint and the connection diagnostic succeeds. No external model endpoint is assumed to be available by default.
