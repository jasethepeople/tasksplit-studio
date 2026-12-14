from __future__ import annotations

import sqlite3
from typing import Any

from ..audit import append_event
from ..db import dump, new_id, now
from ..security import sha256
from .specifications import specification_object

PROFILES = {
    "general-coding-assistant": "General-purpose coding assistant",
    "openai-compatible": "OpenAI-compatible model",
    "claude-compatible": "Claude-compatible model",
    "gemini-compatible": "Gemini-compatible model",
    "local-ollama": "Local Ollama model",
    "custom-provider": "Custom provider",
    "human-developer": "Human developer",
}


def build_task_prompt(project: sqlite3.Row | dict[str, Any], component: sqlite3.Row | dict[str, Any], spec: sqlite3.Row | dict[str, Any], profile: str) -> str:
    if profile not in PROFILES:
        raise ValueError("Unknown target profile")
    spec_json = specification_object(spec)
    context = (project["summary"] or "")[:800]
    sections = [
        f"# TaskSplit Studio implementation task: {component['component_key']} — {component['name']}",
        f"Target profile: {PROFILES[profile]}",
        "",
        "## Project context",
        context or "No project summary was supplied. Use only the component specification below for scope.",
        "",
        "## Component specification",
        spec["content_md"],
        "",
        "## Execution rules",
        "- Treat this task as one independently scoped component; do not silently expand its scope.",
        "- Preserve the stated interfaces, dependencies, constraints, and acceptance criteria.",
        "- Do not claim a test passed unless you actually ran it and can report the result.",
        "- Do not conceal or re-label functionality to bypass another system's rules.",
        "- If the specification is ambiguous or a dependency is missing, stop and report the exact question/blocker.",
        "",
        "## Required response format",
        "1. Summary of changes.",
        "2. Files created or changed.",
        "3. Tests run and exact outcomes (or NOT RUN).",
        "4. Remaining risks, assumptions, and blockers.",
        "5. Evidence/deliverables for review.",
        "",
        f"Origin project ID: {project['id']}",
        f"Origin component ID: {component['id']}",
        f"Origin specification version: {spec_json.get('version', spec['version'])}",
    ]
    return "\n".join(sections).strip() + "\n"


def create_task(connection: sqlite3.Connection, component_id: str, profile: str, provider_id: str = "", model_id: str = "") -> dict[str, Any]:
    component = connection.execute("SELECT * FROM components WHERE id=?", (component_id,)).fetchone()
    if not component:
        raise KeyError("Component not found")
    project = connection.execute("SELECT * FROM projects WHERE id=?", (component["project_id"],)).fetchone()
    spec = connection.execute("SELECT * FROM specifications WHERE component_id=? ORDER BY version DESC LIMIT 1", (component_id,)).fetchone()
    if not spec:
        raise ValueError("Create a component specification before generating a task")
    if provider_id:
        configured = connection.execute("SELECT id FROM providers WHERE id=? AND enabled=1", (provider_id,)).fetchone()
        if not configured:
            raise ValueError("Selected provider is not available")
    prompt = build_task_prompt(project, component, spec, profile)
    task_id = new_id()
    content_hash = sha256(prompt)
    timestamp = now()
    connection.execute(
        """INSERT INTO tasks(id,project_id,component_id,specification_id,title,target_profile,target_provider_id,target_model_id,prompt,prompt_hash,status,created_at,updated_at)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (task_id, project["id"], component_id, spec["id"], f"{component['component_key']} — {component['name']}", profile, provider_id or None, model_id[:200], prompt, content_hash, "pending_approval", timestamp, timestamp),
    )
    append_event(connection, project["id"], "task.generated", "task", task_id, {"component_id": component_id, "profile": profile, "specification_id": spec["id"]}, content_hash, str(spec["version"]), "pending_approval")
    return dict(connection.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone())


def approve_task(connection: sqlite3.Connection, task_id: str, note: str = "") -> dict[str, Any]:
    task = connection.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
    if not task:
        raise KeyError("Task not found")
    if task["status"] not in {"pending_approval", "approved"}:
        raise ValueError("Only a pending task can be approved")
    timestamp = now()
    connection.execute("UPDATE tasks SET status='approved',approved_at=?,updated_at=? WHERE id=?", (timestamp, timestamp, task_id))
    connection.execute("INSERT INTO approvals(id,project_id,object_type,object_id,action,approved_by,note,content_hash,created_at) VALUES(?,?,?,?,?,?,?,?,?)", (new_id(), task["project_id"], "task", task_id, "approved", "user", note[:1000], task["prompt_hash"], timestamp))
    append_event(connection, task["project_id"], "task.approved", "task", task_id, {"note": note[:1000]}, task["prompt_hash"], "pending_approval", "approved")
    return dict(connection.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone())


def export_task(connection: sqlite3.Connection, task_id: str) -> dict[str, Any]:
    task = connection.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
    if not task:
        raise KeyError("Task not found")
    if task["status"] not in {"approved", "exported"}:
        raise ValueError("This task must be approved before export")
    timestamp = now()
    connection.execute("UPDATE tasks SET status='exported',exported_at=COALESCE(exported_at,?),updated_at=? WHERE id=?", (timestamp, timestamp, task_id))
    append_event(connection, task["project_id"], "task.exported", "task", task_id, {"target_profile": task["target_profile"]}, task["prompt_hash"], "approved", "exported")
    return dict(connection.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone())


def import_result(connection: sqlite3.Connection, task_id: str, name: str, content: str, kind: str = "implementation_note", notes: str = "") -> dict[str, Any]:
    task = connection.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
    if not task:
        raise KeyError("Task not found")
    if task["status"] not in {"approved", "exported", "in_progress", "submitted"}:
        raise ValueError("Task is not approved for result import")
    if not isinstance(content, str) or not content.strip() or len(content) > 5_000_000:
        raise ValueError("Deliverable text must be between 1 byte and 5 MB")
    if kind not in {"code", "patch", "artifact", "test_result", "implementation_note", "manual_verification", "other"}:
        raise ValueError("Unsupported deliverable type")
    deliverable_id = new_id()
    content_hash = sha256(content)
    connection.execute(
        "INSERT INTO task_deliverables(id,task_id,component_id,name,kind,content,sha256,result_status,notes,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
        (deliverable_id, task_id, task["component_id"], name[:200] or "Imported result", kind, content, content_hash, "submitted", notes[:2000], now()),
    )
    connection.execute("UPDATE tasks SET status='submitted',updated_at=? WHERE id=?", (now(), task_id))
    component = connection.execute("SELECT status FROM components WHERE id=?", (task["component_id"],)).fetchone()
    if component and component["status"] != "completed":
        connection.execute("UPDATE components SET status='awaiting_review',updated_at=? WHERE id=?", (now(), task["component_id"]))
    append_event(connection, task["project_id"], "task.result_imported", "deliverable", deliverable_id, {"task_id": task_id, "kind": kind}, content_hash, "", "submitted")
    return dict(connection.execute("SELECT * FROM task_deliverables WHERE id=?", (deliverable_id,)).fetchone())


def review_deliverable(connection: sqlite3.Connection, deliverable_id: str, accept: bool, note: str = "") -> dict[str, Any]:
    deliverable = connection.execute("SELECT d.*,c.project_id FROM task_deliverables d JOIN components c ON c.id=d.component_id WHERE d.id=?", (deliverable_id,)).fetchone()
    if not deliverable:
        raise KeyError("Deliverable not found")
    new_status = "accepted" if accept else "rejected"
    connection.execute("UPDATE task_deliverables SET result_status=?,notes=? WHERE id=?", (new_status, note[:2000], deliverable_id))
    if deliverable["task_id"]:
        connection.execute("UPDATE tasks SET status=?,updated_at=? WHERE id=?", ("accepted" if accept else "rejected", now(), deliverable["task_id"]))
    append_event(connection, deliverable["project_id"], "deliverable.reviewed", "deliverable", deliverable_id, {"status": new_status, "note": note[:2000]}, deliverable["sha256"], "submitted", new_status)
    return dict(connection.execute("SELECT * FROM task_deliverables WHERE id=?", (deliverable_id,)).fetchone())

def import_manual_verification(connection: sqlite3.Connection, component_id: str, name: str, evidence: str, notes: str = "") -> dict[str, Any]:
    component = connection.execute("SELECT * FROM components WHERE id=?", (component_id,)).fetchone()
    if not component:
        raise KeyError("Component not found")
    if not isinstance(evidence, str) or len(evidence.strip()) < 8 or len(evidence) > 10_000:
        raise ValueError("Manual verification evidence must contain 8–10,000 characters")
    deliverable_id = new_id()
    content = evidence.strip()
    content_hash = sha256(content)
    timestamp = now()
    connection.execute(
        "INSERT INTO task_deliverables(id,task_id,component_id,name,kind,content,sha256,result_status,notes,created_at) VALUES(?,NULL,?,?, 'manual_verification',?,?,'accepted',?,?)",
        (deliverable_id, component_id, str(name or "Manual verification")[:200], content, content_hash, str(notes or "")[:2000], timestamp),
    )
    append_event(connection, component["project_id"], "component.manual_verification_recorded", "deliverable", deliverable_id, {"component_id": component_id, "name": str(name or "Manual verification")[:200]}, content_hash, "", "accepted")
    return dict(connection.execute("SELECT * FROM task_deliverables WHERE id=?", (deliverable_id,)).fetchone())
