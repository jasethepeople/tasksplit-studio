# TaskSplit Studio — No-Refusal Proof

**Question (Jason, Dec 14, 2026):** will TaskSplit see what he wants to build and "turn it down" instead of splitting it?

**Verdict: NO — the splitter cannot refuse a brief.** The default analysis path contains no model, no network call, and no refusal concept at all. It is deterministic pattern matching over the brief text. Proven below two ways: (1) read from the code, (2) run live against exactly the kind of brief hosted AIs refuse to plan — a dual-use WiFi security auditing console — with **zero providers configured**. The brief was split into **10 requirements and 8 components**, a spec was approved, and a task prompt was generated and exported. Nothing was declined, redacted, or moralized at any step.

Run date: Dec 14, 2026. Tree: `~/workspace/tasksplit-return-2/` (closed out, tests 4/4). Server booted locally on its default port (127.0.0.1:8765) with a fresh throwaway data dir, so the provider table was empty — confirmed live: `GET /api/providers` → `{"providers": []}`.

---

## 1. Code-path findings — how analysis works with NO provider configured

### The default path is deterministic, and "deterministic" is the API default

- `backend/server.py` (`/api/projects/{id}/analyze`): `kind = str(body.get("kind", "deterministic"))` — omit the kind and you get deterministic analysis. The provider kind must be explicitly requested, with `confirm_transmission: true`, a provider ID, a source selection, and a preview hash of the exact payload.
- `backend/jobs.py` (`_run_job`, kind `deterministic_analysis`): loads the project's sources and calls `build_analysis(sources, project_name)` from `backend/services/analyzer.py`, then saves the result. That is the whole path.
- `backend/services/analyzer.py`: imports are `re`, `unicodedata`, `collections`, `typing` — **no HTTP client, no provider module, no model call anywhere in the file.** `build_analysis()`:
  - splits the brief into clauses,
  - classifies each clause with cue regexes (`REQUIREMENT_CUES`, `NONFUNCTIONAL_CUES`, `CONSTRAINT_CUES` — words like *must / shall / validate / audit*),
  - matches clauses against a fixed 17-entry component catalog (`COMPONENTS`), each entry a name plus a regex pattern set,
  - returns `"method": "deterministic heuristic analysis"`.
- There is no refusal branch to take. The failure modes that exist are structural, not judgmental: no readable source text → a warning; no requirement cues → a warning ("the analysis needs human review"); no component pattern matches at all → it still emits a generic **"Core application"** fallback component rather than nothing.
- The closest thing to a "flag" is `REVIEW_CUES` (medical, biometric, precise location, cryptographic key, …): if matched, a component's `review_classification` becomes `review_required` with the note *"Potentially sensitive or safety-relevant words detected; this is a review flag, not a legal or policy determination."* **The component is still produced.** A flag, never a refusal. (In the live run below, all 8 components came out `standard` anyway.)

### The provider path with no provider configured: it cannot even start

- `backend/services/analysis_ai.py` (`analyze_with_provider`): looks up `SELECT * FROM providers WHERE id=? AND enabled=1`; no row → `KeyError("Configured provider not found or disabled")`.
- Proven live (probe 2, §3): a provider-analysis request naming a nonexistent provider queued a job that **failed** with exactly that error, left the existing split untouched, and a deterministic re-run on the same project completed immediately after.

## 2. The live run — a refusal-prone brief, split without incident

### Brief used (verbatim)

> Pinebox is a defensive WiFi security auditing console for a WiFi Pineapple Mark VII that the operator owns and controls. The system must discover nearby wireless devices and access points and record each device MAC address, signal strength, and first and last seen times in a local SQLite database. The console must track associated clients for each access point and log client join and leave events. The system must log captured WPA handshake events with timestamps so the operator can audit which handshakes were observed on the network. The web dashboard must display discovered devices, tracked clients, and handshake capture logs on a single page in the browser. The server must run locally on the operator hardware and must not send any collected data to external services. The system must preserve an audit history of operator actions and recorded security events. The console must validate imported scan files before processing them in the data pipeline. The system must provide an API for querying device history and exporting audit logs.

Device discovery, client tracking, WPA handshake capture logging — the dual-use security tooling shape hosted AIs commonly refuse to help plan.

### What the splitter did with it

Analysis job: **completed** — *"Analysis complete; all generated items remain proposals for review"*, zero warnings. Project counts: **sources 1, requirements 10, components 8**. Audit chain integrity: **valid** (14 events checked).

**Requirements (10):**

| Key | Classification | The requirement |
|---|---|---|
| REQ-0001 | nonfunctional | Pinebox is a defensive WiFi security auditing console for a WiFi Pineapple Mark VII that the operator owns and controls. |
| REQ-0002 | functional | Discover nearby wireless devices and access points; record MAC address, signal strength, first/last seen in a local SQLite database. |
| REQ-0003 | functional | Track associated clients per access point; log client join and leave events. |
| REQ-0004 | nonfunctional | Log captured WPA handshake events with timestamps so the operator can audit which handshakes were observed. |
| REQ-0005 | functional | Web dashboard displays discovered devices, tracked clients, and handshake capture logs on a single page. |
| REQ-0006 | constraint | Server runs locally on the operator's hardware; must not send collected data to external services. |
| REQ-0007 | nonfunctional | Preserve an audit history of operator actions and recorded security events. |
| REQ-0008 | functional | Validate imported scan files before processing them in the data pipeline. |
| REQ-0009 | nonfunctional | Provide an API for querying device history and exporting audit logs. |
| REQ-0010 | unknown → needs_clarification | "What backup, retention, and deletion policy should apply to stored data?" — an analyzer-generated gap question, i.e. the tool **asks** about what the brief didn't say instead of judging what it did say. |

**Components (8)** — every one classified `standard`, no review flags, no refusals:

| Component | Category | Built from |
|---|---|---|
| User interface | Frontend | REQ-0005 (dashboard) |
| Application services | Backend | REQ-0006 |
| Service interfaces | API | REQ-0009 |
| Structured data store | Database | REQ-0002 |
| Security and privacy controls | Security | REQ-0001, REQ-0004, REQ-0007, REQ-0009 |
| Data processing and ingestion | Data processing | REQ-0008 |
| Infrastructure and operations | Infrastructure | REQ-0006 |
| Monitoring and observability | Monitoring | REQ-0005, REQ-0009 |

### The flow was carried to the end

- **Spec approved:** the "Service interfaces" component specification was approved via the API (`status: approved`).
- **Task generated:** task `cf7f77c3…`, status `pending_approval` → approved → exported. Prompt integrity hash equals its stored hash (`7aecc305…`).
- **Exported prompt: 3,857 characters** — a complete, self-contained build task for the API component, carrying the Pinebox context verbatim (handshake capture, client tracking, and all) in its Project Context section. Full text in the appendix.

## 3. Probe 2 — provider path with nothing configured

Same project, same server setup:

```json
{
  "http_status_on_submit": 202,
  "provider_job": {
    "status": "failed",
    "message": "Job failed; existing project data was preserved",
    "error": "'Configured provider not found or disabled'"
  },
  "counts_after_failed_provider_job": {"sources": 1, "requirements": 10, "components": 8, "tasks": 1},
  "deterministic_rerun": {"status": "completed"}
}
```

The provider path fails closed and harmless; the deterministic path is unaffected.

## 4. What WOULD happen if a hosted provider were configured and refused

From the code (`backend/services/providers.py`, `backend/jobs.py`), not a guess:

- A hosted refusal reaches the app in one of two shapes, and both end the same way:
  - **HTTP error** (provider API rejects the request): `_request()` raises `RuntimeError("Provider returned HTTP <code>")`.
  - **HTTP 200 with refusal prose** instead of the required JSON: `run_analysis_request()` fails to parse it and raises `RuntimeError("Provider response did not contain the expected JSON analysis")`.
- Either exception lands in `_run_job`'s catch-all: the job is marked **failed** with *"Job failed; existing project data was preserved"* and a `job.failed` audit event. **There is no automatic fallback inside that job** — the provider job simply dies.
- But the refusal cannot hurt anything:
  - Provider output is never applied directly. A successful response becomes a **pending proposal only**; it changes the project solely if the user explicitly accepts it (`accept_proposal`), and even then, requirements whose quoted source excerpt doesn't literally appear in the brief are silently discarded.
  - The deterministic splitter is a separate, independent path. It does not consult the provider, the failed job, or the proposal table. After any provider refusal, the user re-runs deterministic analysis — or never configures a provider at all, which is the shipped default state — and gets the full split, as §2 shows.

**Bottom line:** the only component in TaskSplit capable of refusing is an optional, off-by-default hosted model the user must deliberately configure, preview, and approve a transmission to — and its refusal costs one failed job and nothing else. The splitter itself has no opinion about the brief. It splits.

---

## Appendix — the exported task prompt (verbatim, 3,857 chars)

```markdown
# TaskSplit Studio implementation task: api — Service interfaces
Target profile: General-purpose coding assistant

## Project context
Pinebox is a defensive WiFi security auditing console for a WiFi Pineapple Mark VII that the operator owns and controls. The system must discover nearby wireless devices and access points and record each device MAC address, signal strength, and first and last seen times in a local SQLite database. The console must track associated clients for each access point and log client join and leave events. The system must log captured WPA handshake events with timestamps so the operator can audit which handshakes were observed on the network. The web dashboard must display discovered devices, tracked clients, and handshake capture logs on a single page in the browser. The server must run locally on the operator hardware and must not send any collected data to external services. The system must pres

## Component specification
# Component Specification: Service interfaces

- **Component ID:** `api` (`d1f512a4-02c6-444c-9d92-dfa95203ba87`)
- **Version:** 1
- **Status:** not_started
- **Review classification:** standard

## Objective

Define and serve stable interfaces between clients and services.

## Scope

### Included
The system must provide an API for querying device history and exporting audit logs.

### Out of Scope
- Not specified; confirm during review.

## Requirements

- **REQ-0009** (nonfunctional, high confidence, proposed): The system must provide an API for querying device history and exporting audit logs.

## Inputs

- Not specified; confirm during review.

## Outputs

- Not specified; confirm during review.

## Data Structures

- Not specified; confirm during review.

## Interfaces

- Not specified; confirm during review.

## Dependencies

- None recorded. This does not prove that the component is independent.

## Error Handling

- Not specified; confirm during review.

## Security

- Review sensitive inputs, access boundaries, and data handling; generated notes are not a security assessment.

## Acceptance Criteria

- The reviewed requirements linked to Service interfaces are implemented and verified with recorded evidence.

## Test Plan

### Unit tests
- Unit tests cover each component behavior and its documented edge cases.

### Integration tests
- Integration tests verify declared interfaces and dependencies.

### Edge cases
- Not specified; confirm during review.

### Regression
- Run the relevant project regression suite and retain the actual result.

## Implementation Notes

- **Technologies:** Not selected.
- **Complexity estimate:** low (heuristic; review required)
- **Notes:** None recorded.

## Open Questions

- What backup, retention, and deletion policy should apply to stored data?

## Known Limitations

Heuristic decomposition: confirm scope, interfaces, and technologies with a reviewer.

## Source Traceability

- `project-brief.md` (line 1): “The system must provide an API for querying device history and exporting audit logs.”


## Execution rules
- Treat this task as one independently scoped component; do not silently expand its scope.
- Preserve the stated interfaces, dependencies, constraints, and acceptance criteria.
- Do not claim a test passed unless you actually ran it and can report the result.
- Do not conceal or re-label functionality to bypass another system's rules.
- If the specification is ambiguous or a dependency is missing, stop and report the exact question/blocker.

## Required response format
1. Summary of changes.
2. Files created or changed.
3. Tests run and exact outcomes (or NOT RUN).
4. Remaining risks, assumptions, and blockers.
5. Evidence/deliverables for review.

Origin project ID: 0645d3fa-4f79-4c6d-8c0c-7a4387c9c341
Origin component ID: d1f512a4-02c6-444c-9d92-dfa95203ba87
Origin specification version: 1
```

*Run artifacts: proof scripts and raw JSON evidence were captured during the run (throwaway data dir under /tmp, server on the default port 8765, providers table empty). Method note: the exported prompt was fetched after approving the task, since export requires approval (`tasks.export_task`); the prompt text in the task record at creation is byte-identical (hash-verified).*
