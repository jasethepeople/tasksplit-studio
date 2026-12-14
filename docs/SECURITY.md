# Security and privacy

## Defaults

- Binds to `127.0.0.1`; non-loopback clients and unexpected Host/Origin values are rejected.
- No telemetry, analytics, cloud sync, automatic provider calls, or external script/font loads.
- Remote model processing starts disabled and requires explicit user action after an exact-content preview.
- Task prompts are generated locally and never auto-submitted to a coding assistant.
- Project ZIP exports exclude original sources by default. Including a source requires explicit per-source approval and selection.
- Provider credentials are written to separate owner-only files and redacted from API views, diagnostics, and ordinary logs.
- Imported repositories and model outputs are untrusted data. The app never executes uploaded code.

## Upload controls

Requests and files have size limits. Filenames are reduced to safe basenames; server-generated UUIDs determine storage names. ZIP entries are checked for absolute paths, traversal, links, excessive file counts, and expanded-size limits. Repository files are inspected as text/configuration, never extracted to executable locations or run. DOCX is read from its document XML. PDF extraction uses `pdftotext` when installed and otherwise records that text was unavailable.

## Provider credentials

Do not put credentials in source code or project notes. Keys are stored outside SQLite under `data/secrets/` with mode `0600` and the directory is mode `0700`. This is filesystem permission protection only—not cryptographic encryption. Backups and exports intentionally omit secret files. After restoring a backup, providers that depended on omitted keys must be configured again. Avoid using this application on a multi-user account or network-exposed machine.

## Network and browser model

The service is a local personal tool, not a hosted multi-user system. It does not implement account authentication, TLS termination, or safe reverse-proxy deployment. CSRF defenses check loopback clients, Host, and same-origin writes; do not expose the port through a tunnel or proxy. It has no CORS allowlist because cross-origin access is not a supported deployment mode.

## Validation and sandboxing

Validation results are user/provider-supplied evidence; the app records them without executing their contents. Test output remains untrusted text and is escaped in the UI. There is currently no sandbox runner. Never enable host execution by adding an ad hoc shell endpoint.

## Integrity and deletion

Source content has SHA-256 provenance. Audit events form a per-project hash chain with update/delete guards. This detects accidental or partial alteration but cannot stop an administrator with filesystem/database access from rewriting all records. A project can be archived and source records can be deleted; events are retained. Whole-project purge is intentionally not exposed because it would conflict with append-only provenance. Protect `data/` with normal OS backups and access controls.
