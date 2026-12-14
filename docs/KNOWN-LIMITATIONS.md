# Known limitations and roadmap

This document distinguishes implemented behavior from planned work; a visible control is not evidence of an implemented capability.

## Current boundaries

- This is a single-user local application, not a multi-user or network-hardened service.
- Deterministic analysis is heuristic. It helps organize text but is not a semantic guarantee; generated classifications, dependencies, acceptance criteria, and risks require human review.
- Provider support targets OpenAI-compatible chat-completions APIs. Some local servers and commercial endpoints differ; connection testing is the verification step. No provider is preconfigured or assumed to work.
- Provider model discovery is not universal; users can enter model IDs manually.
- PDF text extraction requires `pdftotext`; scanned-image OCR is not built in. YAML syntax checking is inconclusive without optional PyYAML. DOCX text extraction does not preserve complex layout.
- Repository ingestion inventories files, manifests, common entry points, and documentation. It does not parse all source languages, resolve symbols, or run repository commands.
- ZIP uploads are inspected without extraction. Repository file bodies are not bulk-imported as project source documents.
- There is no sandbox runner. The application never executes uploaded code.
- The audit hash chain is local tamper evidence, not cryptographic non-repudiation.
- Secret files rely on OS permissions and are not encrypted at rest.
- API keys are stored separately but there is no OS keychain integration.
- WebSocket progress is not implemented; the browser polls persistent job records.
- External model calls, network deployment, telemetry, automatic task dispatch, plugin loading, and cloud sync are not implemented.

## Next work

1. Add OS-keychain-backed secrets and authenticated remote deployment.
2. Add stronger repository parsers and incremental change impact analysis.
3. Add optional, explicitly configured disposable sandbox execution with resource limits.
4. Add model-specific adapters, capability checks, model discovery, cancellation, and streaming.
5. Add signed audit checkpoints and user-controlled retention/backup scheduling.
6. Add architecture comparison, research notebook, drift detection, and component reuse.
