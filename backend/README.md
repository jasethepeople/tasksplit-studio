# Backend notes

TaskSplit Studio's backend uses Python's standard library only. `server.py` exposes the loopback-only REST API; `db.py` applies SQL migrations and configures SQLite; `analyzer.py`, `ingestion.py`, `specifications.py`, `tasks.py`, `providers.py`, `audit.py`, and `services/` contain separate domain services. It does not execute project code. See the root README and `docs/security.md` before exposing or importing data.
