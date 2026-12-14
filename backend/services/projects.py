from __future__ import annotations

import sqlite3
from typing import Any

from ..audit import append_event
from ..db import dump, load, new_id, now
from ..security import sha256

REQUIREMENT_CLASSIFICATIONS = {"functional", "nonfunctional", "constraint", "acceptance", "unknown"}
REQUIREMENT_STATUSES = {"proposed", "approved", "rejected", "needs_clarification", "implemented", "verified"}
COMPONENT_STATUSES = {"not_started", "ready", "in_progress", "awaiting_review", "blocked", "completed", "failed", "rejected"}
COMPLEXITIES = {"low", "medium", "high", "unknown"}
REVIEW_CLASSIFICATIONS = {"standard", "specialized", "research", "review_required", "unsupported"}


def snapshot_project(connection: sqlite3.Connection, project_id: str, actor: str = "system") -> dict[str, Any]:
    project = connection.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone()
    if not project:
        raise KeyError("Project not found")
    components = [dict(row) for row in connection.execute("SELECT id,component_key,name,category,status,version FROM components WHERE project_id=? ORDER BY component_key", (project_id,))]
    requirements = [dict(row) for row in connection.execute("SELECT id,requirement_key,description,classification,status FROM requirements WHERE project_id=? ORDER BY requirement_key", (project_id,))]
    dependencies = [dict(row) for row in connection.execute("SELECT component_id,dependency_component_id,rationale,confidence,approved FROM component_dependencies WHERE project_id=? ORDER BY component_id,dependency_component_id", (project_id,))]
    specs = [dict(row) for row in connection.execute("SELECT s.id,s.component_id,s.version,s.status,s.content_hash FROM specifications s JOIN components c ON c.id=s.component_id WHERE c.project_id=? ORDER BY s.component_id,s.version", (project_id,))]
    content = dump({"project": dict(project), "components": components, "requirements": requirements, "dependencies": dependencies, "specifications": specs})
    content_hash = sha256(content)
    last = connection.execute("SELECT id,version FROM project_versions WHERE project_id=? ORDER BY version DESC LIMIT 1", (project_id,)).fetchone()
    version = (last["version"] if last else 0) + 1
    version_id = new_id()
    connection.execute(
        "INSERT INTO project_versions(id,project_id,version,snapshot_json,content_hash,previous_version_id,created_at) VALUES(?,?,?,?,?,?,?)",
        (version_id, project_id, version, content, content_hash, last["id"] if last else None, now()),
    )
    append_event(connection, project_id, "project.snapshot_created", "project_version", version_id, {"version": version}, content_hash, str(last["version"] if last else ""), str(version), actor)
    return {"id": version_id, "version": version, "content_hash": content_hash}


def edit_requirement(connection: sqlite3.Connection, requirement_id: str, changes: dict) -> dict:
    row = connection.execute("SELECT * FROM requirements WHERE id=?", (requirement_id,)).fetchone()
    if not row:
        raise KeyError("Requirement not found")
    editable = {"description", "classification", "confidence", "status", "validation_method"}
    if not isinstance(changes, dict) or not changes or set(changes) - editable:
        raise ValueError("Only description, classification, confidence, status, and validation_method are editable")
    if "description" in changes and (not isinstance(changes["description"], str) or not changes["description"].strip() or len(changes["description"]) > 3000):
        raise ValueError("Requirement description must contain 1–3,000 characters")
    if "classification" in changes and changes["classification"] not in REQUIREMENT_CLASSIFICATIONS:
        raise ValueError("Unknown requirement classification")
    if "confidence" in changes and changes["confidence"] not in {"high", "medium", "low"}:
        raise ValueError("Confidence must be high, medium, or low")
    if "status" in changes and changes["status"] not in REQUIREMENT_STATUSES:
        raise ValueError("Unknown requirement status")
    if "validation_method" in changes and (not isinstance(changes["validation_method"], str) or len(changes["validation_method"]) > 2000):
        raise ValueError("Validation method is too long")
    old_status = row["status"]
    values = {**dict(row), **changes, "updated_at": now()}
    connection.execute(
        "UPDATE requirements SET description=?,classification=?,confidence=?,status=?,validation_method=?,updated_at=? WHERE id=?",
        (values["description"], values["classification"], values["confidence"], values["status"], values["validation_method"], values["updated_at"], requirement_id),
    )
    append_event(connection, row["project_id"], "requirement.updated", "requirement", requirement_id, {"changed_fields": sorted(changes)}, sha256(dump(changes)), old_status, values["status"])
    affected_specs = []
    from .specifications import create_specification
    for component in connection.execute("SELECT id,fields_json FROM components WHERE project_id=?", (row["project_id"],)):
        fields = load(component["fields_json"], {})
        if row["requirement_key"] in fields.get("source_requirement_keys", []):
            affected_specs.append(create_specification(connection, component["id"])["id"])
    updated = dict(connection.execute("SELECT * FROM requirements WHERE id=?", (requirement_id,)).fetchone())
    updated["affected_specifications"] = affected_specs
    return updated


def update_component(connection: sqlite3.Connection, component_id: str, changes: dict) -> tuple[dict, dict | None]:
    row = connection.execute("SELECT * FROM components WHERE id=?", (component_id,)).fetchone()
    if not row:
        raise KeyError("Component not found")
    editable = {"name", "category", "purpose", "description", "fields", "status", "assigned_to", "implementation_notes", "limitations", "complexity", "review_classification", "review_note"}
    if not isinstance(changes, dict) or not changes or set(changes) - editable:
        raise ValueError("Component update contains unsupported fields")
    current = dict(row)
    updates = dict(changes)
    spec_affecting = bool({"name", "category", "purpose", "description", "fields", "limitations", "complexity", "review_classification", "review_note"} & set(updates))
    if "fields" in updates:
        if not isinstance(updates["fields"], dict):
            raise ValueError("Component fields must be an object")
        updates["fields_json"] = dump(updates.pop("fields"))
    if "status" in updates:
        if updates["status"] not in COMPONENT_STATUSES:
            raise ValueError("Unknown component status")
        if updates["status"] == "ready":
            blockers = connection.execute(
                "SELECT c.name FROM component_dependencies d JOIN components c ON c.id=d.dependency_component_id WHERE d.component_id=? AND d.approved=1 AND c.status<>'completed'",
                (component_id,),
            ).fetchall()
            if blockers:
                raise ValueError("Component is blocked by incomplete approved dependencies: " + ", ".join(item["name"] for item in blockers))
        if updates["status"] == "completed":
            evidence = connection.execute("SELECT 1 FROM task_deliverables WHERE component_id=? AND result_status='accepted' LIMIT 1", (component_id,)).fetchone()
            if not evidence:
                raise ValueError("Completion requires an accepted deliverable or recorded manual verification")
            blockers = connection.execute(
                "SELECT c.name FROM component_dependencies d JOIN components c ON c.id=d.dependency_component_id WHERE d.component_id=? AND d.approved=1 AND c.status<>'completed'",
                (component_id,),
            ).fetchall()
            if blockers:
                raise ValueError("Completion is blocked by incomplete approved dependencies: " + ", ".join(item["name"] for item in blockers))
    if "complexity" in updates and updates["complexity"] not in COMPLEXITIES:
        raise ValueError("Unknown complexity value")
    if "review_classification" in updates and updates["review_classification"] not in REVIEW_CLASSIFICATIONS:
        raise ValueError("Unknown review classification")
    fields = {
        "name": str(updates.get("name", current["name"])).strip(),
        "category": str(updates.get("category", current["category"])).strip(),
        "purpose": str(updates.get("purpose", current["purpose"])),
        "description": str(updates.get("description", current["description"])),
        "fields_json": updates.get("fields_json", current["fields_json"]),
        "status": updates.get("status", current["status"]),
        "assigned_to": str(updates.get("assigned_to", current["assigned_to"]))[:200],
        "implementation_notes": str(updates.get("implementation_notes", current["implementation_notes"]))[:10_000],
        "limitations": str(updates.get("limitations", current["limitations"]))[:5000],
        "complexity": updates.get("complexity", current["complexity"]),
        "review_classification": updates.get("review_classification", current["review_classification"]),
        "review_note": str(updates.get("review_note", current["review_note"]))[:2000],
    }
    if not fields["name"] or len(fields["name"]) > 160 or not fields["category"] or len(fields["category"]) > 80 or len(fields["purpose"]) > 2000 or len(fields["description"]) > 10_000:
        raise ValueError("Component name, category, purpose, or description is empty or too long")
    started = now() if fields["status"] == "in_progress" and not current["started_at"] else current["started_at"]
    completed = now() if fields["status"] == "completed" else (None if current["status"] == "completed" else current["completed_at"])
    version = current["version"] + (1 if spec_affecting else 0)
    timestamp = now()
    connection.execute(
        """UPDATE components SET name=?,category=?,purpose=?,description=?,fields_json=?,status=?,assigned_to=?,started_at=?,completed_at=?,implementation_notes=?,limitations=?,complexity=?,review_classification=?,review_note=?,version=?,updated_at=? WHERE id=?""",
        (fields["name"], fields["category"], fields["purpose"], fields["description"], fields["fields_json"], fields["status"], fields["assigned_to"], started, completed, fields["implementation_notes"], fields["limitations"], fields["complexity"], fields["review_classification"], fields["review_note"], version, timestamp, component_id),
    )
    append_event(connection, current["project_id"], "component.updated", "component", component_id, {"changed_fields": sorted(changes)}, sha256(dump(changes)), str(current["version"]), str(version))
    specification = None
    if spec_affecting:
        from .specifications import create_specification
        specification = create_specification(connection, component_id)
    return dict(connection.execute("SELECT * FROM components WHERE id=?", (component_id,)).fetchone()), specification
