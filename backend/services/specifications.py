from __future__ import annotations

import json
import sqlite3
from typing import Any

from ..audit import append_event
from ..db import dump, load, new_id, now
from ..security import sha256


def _as_list(value: Any) -> list:
    return value if isinstance(value, list) else []


def build_specification(connection: sqlite3.Connection, component: dict, requirements: list[dict], edges: list[dict], components: list[dict]) -> dict[str, Any]:
    fields = load(component.get("fields_json", "{}"), {})
    fields = fields if isinstance(fields, dict) else {}
    requirement_map = {item["requirement_key"]: item for item in requirements}
    relevant = [requirement_map[key] for key in fields.get("source_requirement_keys", []) if key in requirement_map]
    open_questions = [item["description"] for item in requirements if item.get("classification") == "unknown" or item.get("status") == "needs_clarification"]
    by_id = {item["id"]: item for item in components}
    dependencies = []
    for edge in edges:
        if edge.get("component_id") == component["id"] and edge.get("dependency_component_id") in by_id:
            dep = by_id[edge["dependency_component_id"]]
            dependencies.append({"component_id": dep["id"], "component_key": dep["component_key"], "name": dep["name"], "rationale": edge.get("rationale", ""), "approved": bool(edge.get("approved"))})
    source_refs = []
    for requirement in relevant:
        reference = load(requirement.get("source_ref_json", "{}"), {})
        if reference:
            source_refs.append({"requirement_id": requirement["id"], "requirement_key": requirement["requirement_key"], **reference})
    source_refs.extend(item for item in fields.get("source_refs", []) if isinstance(item, dict))
    unique_sources = []
    seen_sources = set()
    for ref in source_refs:
        key = (ref.get("source_id"), ref.get("line"), ref.get("excerpt"))
        if key not in seen_sources:
            seen_sources.add(key)
            unique_sources.append(ref)

    return {
        "schema_version": "1.0",
        "component_id": component["id"], "component_key": component["component_key"],
        "component_name": component["name"], "version": component.get("version", 1),
        "status": component.get("status", "not_started"),
        "objective": component.get("purpose", "") or component.get("description", ""),
        "scope": {"included": component.get("description", ""), "out_of_scope": fields.get("out_of_scope", [])},
        "requirements": [{"id": item["requirement_key"], "requirement_uuid": item["id"], "classification": item["classification"], "description": item["description"], "confidence": item["confidence"], "status": item["status"]} for item in relevant],
        "inputs": _as_list(fields.get("inputs")),
        "outputs": _as_list(fields.get("outputs")),
        "data_structures": _as_list(fields.get("data_models")),
        "interfaces": _as_list(fields.get("interfaces")),
        "dependencies": dependencies,
        "error_handling": _as_list(fields.get("error_handling")),
        "security": _as_list(fields.get("security_considerations")),
        "edge_cases": _as_list(fields.get("edge_cases")),
        "acceptance_criteria": _as_list(fields.get("acceptance_criteria")),
        "test_plan": {"unit": _as_list(fields.get("unit_tests")), "integration": _as_list(fields.get("integration_tests")), "edge_cases": _as_list(fields.get("edge_cases")), "regression": ["Run the relevant project regression suite and retain the actual result."]},
        "implementation_notes": {"technologies": _as_list(fields.get("technologies")), "notes": component.get("implementation_notes", ""), "complexity": component.get("complexity", "medium")},
        "open_questions": open_questions,
        "source_traceability": unique_sources,
        "known_limitations": component.get("limitations", ""),
        "review_classification": component.get("review_classification", "standard"),
        "review_note": component.get("review_note", ""),
    }


def specification_markdown(spec: dict[str, Any]) -> str:
    def bullets(values: list, empty: str = "Not specified; confirm during review.") -> str:
        if not values:
            return f"- {empty}"
        lines = []
        for value in values:
            if isinstance(value, dict):
                label = value.get("name") or value.get("component_key") or value.get("id") or "Item"
                detail = value.get("description") or value.get("rationale") or ""
                lines.append(f"- **{label}**" + (f": {detail}" if detail else ""))
            else:
                lines.append(f"- {value}")
        return "\n".join(lines)

    requirements = spec["requirements"]
    req_md = "\n".join(f"- **{item['id']}** ({item['classification']}, {item['confidence']} confidence, {item['status']}): {item['description']}" for item in requirements) or "- No linked requirements yet; review the requirement mapping."
    dependencies = spec["dependencies"]
    dep_md = "\n".join(f"- {item['name']} (`{item['component_key']}`) — {item['rationale'] or 'rationale not recorded'}; {'approved' if item['approved'] else 'proposed'}" for item in dependencies) or "- None recorded. This does not prove that the component is independent."
    trace = []
    for item in spec["source_traceability"]:
        location = f"line {item['line']}" if item.get("line") else "location not available"
        excerpt = item.get("excerpt", "")
        trace.append(f"- `{item.get('filename', item.get('source_id', 'source'))}` ({location})" + (f": “{excerpt}”" if excerpt else ""))
    return f"""# Component Specification: {spec['component_name']}

- **Component ID:** `{spec['component_key']}` (`{spec['component_id']}`)
- **Version:** {spec['version']}
- **Status:** {spec['status']}
- **Review classification:** {spec['review_classification']}

## Objective

{spec['objective'] or 'Define the objective during review.'}

## Scope

### Included
{spec['scope']['included'] or 'Confirm scope during review.'}

### Out of Scope
{bullets(spec['scope']['out_of_scope'])}

## Requirements

{req_md}

## Inputs

{bullets(spec['inputs'])}

## Outputs

{bullets(spec['outputs'])}

## Data Structures

{bullets(spec['data_structures'])}

## Interfaces

{bullets(spec['interfaces'])}

## Dependencies

{dep_md}

## Error Handling

{bullets(spec['error_handling'])}

## Security

{bullets(spec['security'])}

## Acceptance Criteria

{bullets(spec['acceptance_criteria'])}

## Test Plan

### Unit tests
{bullets(spec['test_plan']['unit'])}

### Integration tests
{bullets(spec['test_plan']['integration'])}

### Edge cases
{bullets(spec['test_plan']['edge_cases'])}

### Regression
{bullets(spec['test_plan']['regression'])}

## Implementation Notes

- **Technologies:** {', '.join(spec['implementation_notes']['technologies']) or 'Not selected.'}
- **Complexity estimate:** {spec['implementation_notes']['complexity']} (heuristic; review required)
- **Notes:** {spec['implementation_notes']['notes'] or 'None recorded.'}

## Open Questions

{bullets(spec['open_questions'])}

## Known Limitations

{spec['known_limitations'] or 'None recorded.'}

## Source Traceability

{chr(10).join(trace) if trace else '- No source references recorded.'}
"""


def create_specification(connection: sqlite3.Connection, component_id: str, created_by: str = "user", content_override: dict | None = None) -> dict:
    component_row = connection.execute("SELECT * FROM components WHERE id=?", (component_id,)).fetchone()
    if not component_row:
        raise KeyError("Component not found")
    component = dict(component_row)
    project_id = component["project_id"]
    requirements = [dict(row) for row in connection.execute("SELECT * FROM requirements WHERE project_id=? ORDER BY requirement_key", (project_id,))]
    edges = [dict(row) for row in connection.execute("SELECT * FROM component_dependencies WHERE project_id=?", (project_id,))]
    components = [dict(row) for row in connection.execute("SELECT * FROM components WHERE project_id=?", (project_id,))]
    payload = content_override or build_specification(connection, component, requirements, edges, components)
    md = content_override.get("markdown") if content_override and isinstance(content_override.get("markdown"), str) else specification_markdown(payload)
    version_row = connection.execute("SELECT MAX(version) AS version FROM specifications WHERE component_id=?", (component_id,)).fetchone()
    version = (version_row["version"] or 0) + 1
    previous = connection.execute("SELECT id,status FROM specifications WHERE component_id=? ORDER BY version DESC LIMIT 1", (component_id,)).fetchone()
    if previous and previous["status"] == "draft":
        connection.execute("UPDATE specifications SET status='superseded' WHERE id=?", (previous["id"],))
    spec_id = new_id()
    content_json = dump(payload)
    content_hash = sha256(md + "\n" + content_json)
    connection.execute(
        """INSERT INTO specifications(id,component_id,version,status,format,content_md,content_json,content_hash,created_by,created_at,previous_spec_id)
        VALUES(?,?,?,'draft','markdown',?,?,?,?,?,?)""",
        (spec_id, component_id, version, md, content_json, content_hash, created_by, now(), previous["id"] if previous else None),
    )
    append_event(connection, project_id, "specification.created", "specification", spec_id, {"component_id": component_id, "version": version}, content_hash, str(previous["version"] if previous else ""), str(version), created_by)
    return dict(connection.execute("SELECT * FROM specifications WHERE id=?", (spec_id,)).fetchone())


def approve_specification(connection: sqlite3.Connection, specification_id: str, approved_by: str = "user") -> dict:
    row = connection.execute(
        "SELECT s.*, c.project_id, c.component_key FROM specifications s JOIN components c ON c.id=s.component_id WHERE s.id=?",
        (specification_id,),
    ).fetchone()
    if not row:
        raise KeyError("Specification not found")
    if row["status"] == "superseded":
        raise ValueError("A superseded specification cannot be approved; approve the current draft instead")
    connection.execute("UPDATE specifications SET status='approved' WHERE id=?", (specification_id,))
    connection.execute(
        "INSERT INTO approvals(id,project_id,object_type,object_id,action,approved_by,content_hash,created_at) VALUES(?,?,?,?,?,?,?,?)",
        (new_id(), row["project_id"], "specification", specification_id, "approved", approved_by, row["content_hash"], now()),
    )
    append_event(connection, row["project_id"], "specification.approved", "specification", specification_id, {"component_key": row["component_key"]}, row["content_hash"], str(row["version"]), str(row["version"]), approved_by)
    return dict(connection.execute("SELECT * FROM specifications WHERE id=?", (specification_id,)).fetchone())


def latest_specification(connection: sqlite3.Connection, component_id: str) -> dict | None:
    row = connection.execute("SELECT * FROM specifications WHERE component_id=? ORDER BY version DESC LIMIT 1", (component_id,)).fetchone()
    return dict(row) if row else None


def specification_object(spec: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    value = dict(spec)
    content = load(value.get("content_json", "{}"), {})
    if not isinstance(content, dict):
        content = {}
    content.setdefault("version", value.get("version", 1))
    content.setdefault("status", value.get("status", "draft"))
    content.setdefault("specification_id", value.get("id", ""))
    return content
