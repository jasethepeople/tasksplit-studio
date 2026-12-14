# Field Research Collaboration Workspace

Build a privacy-conscious research collaboration workspace for a small team that collects field observations from phones and desktop browsers. Researchers can create a study, define structured observation forms, record notes and optional GPS coordinates, attach photos, and synchronize records when connectivity returns. A web dashboard lets a coordinator review submissions, resolve duplicates, export CSV/JSON, and manage team access. The system should support offline entry, conflict handling, audit history, encrypted transport, and configurable retention. The first release must work with SQLite for a single workstation and leave room for a hosted PostgreSQL deployment later.

## Requirements and constraints

- Researchers can create a study and submit typed observation records with timestamps, optional location, notes, and photo references.
- Submissions made offline must be queued and synchronized later without silently losing edits.
- Coordinators can search, review, correct, and export approved observations.
- Sign-in and role-based permissions distinguish researchers from coordinators.
- Store structured records in SQLite for the initial single-workstation release; document a path to PostgreSQL without implementing it in the first release.
- Do not upload records or photos to a third party by default. Show an explicit review before any remote synchronization.
- Keep an append-oriented record of edits, approvals, exports, and synchronization outcomes.
- Validate imported data and report malformed rows without dropping them silently.
- Include unit, integration, and offline synchronization tests; do not claim a test passed unless a result is recorded.
- Deploy as a local application first. Cloud hosting is a later decision.

## Open decisions

- Which authentication method is appropriate for an initial single-workstation release?
- How long should photos and exported files be retained?
- What conflict policy should apply when two offline devices edit the same observation?
- Is precise GPS required, or should users be able to reduce location precision?
