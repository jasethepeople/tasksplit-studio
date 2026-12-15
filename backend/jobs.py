from __future__ import annotations

import re
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from . import db
from .audit import append_event
from .config import db_path
from .security import redact, sha256
from .services.analyzer import build_analysis
from .services.analysis_ai import analyze_with_provider, create_proposal
from .services.projects import snapshot_project
from .services.specifications import create_specification

EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="tasksplit-job")
_CANCEL = threading.Event()


def recover_interrupted_jobs() -> None:
    connection = db.connect()
    try:
        with db.transaction(connection):
            rows = connection.execute("SELECT id,project_id,status FROM jobs WHERE status IN ('queued','running')").fetchall()
            for row in rows:
                connection.execute("UPDATE jobs SET status='failed',message='Interrupted by application restart; prior results retained.',error='Job interrupted by restart',updated_at=? WHERE id=?", (db.now(), row["id"]))
                append_event(connection, row["project_id"], "job.interrupted", "job", row["id"], {"prior_status": row["status"]})
    finally:
        connection.close()


def create_job_record(connection, project_id: str, kind: str, params: dict) -> dict:
    project = connection.execute("SELECT id FROM projects WHERE id=?", (project_id,)).fetchone()
    if not project:
        raise KeyError("Project not found")
    job_id = db.new_id()
    timestamp = db.now()
    connection.execute(
        "INSERT INTO jobs(id,project_id,kind,status,progress,message,result_json,created_at,updated_at) VALUES(?,?,?,'queued',0,'Queued',?,?,?)",
        (job_id, project_id, kind, db.dump({"params": params}), timestamp, timestamp),
    )
    append_event(connection, project_id, "job.queued", "job", job_id, {"kind": kind})
    return dict(connection.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone())


def submit_job(job_id: str) -> None:
    EXECUTOR.submit(_run_job, job_id)


def _job_update(job_id: str, status: str | None = None, progress: int | None = None, message: str | None = None, error: str | None = None, result: dict | None = None) -> None:
    connection = db.connect()
    try:
        with db.transaction(connection):
            current = connection.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
            if not current:
                return
            values = {
                "status": status or current["status"], "progress": progress if progress is not None else current["progress"],
                "message": message if message is not None else current["message"], "error": error if error is not None else current["error"],
                "result_json": db.dump(result) if result is not None else current["result_json"], "updated_at": db.now(),
            }
            connection.execute("UPDATE jobs SET status=?,progress=?,message=?,error=?,result_json=?,updated_at=? WHERE id=?", (*values.values(), job_id))
    finally:
        connection.close()


def _cancel_requested(job_id: str) -> bool:
    connection = db.connect()
    try:
        row = connection.execute("SELECT cancel_requested FROM jobs WHERE id=?", (job_id,)).fetchone()
        return not row or bool(row[0])
    finally:
        connection.close()


def cancel_job(connection, job_id: str) -> dict:
    row = connection.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    if not row:
        raise KeyError("Job not found")
    if row["status"] in {"completed", "failed", "cancelled"}:
        return dict(row)
    connection.execute("UPDATE jobs SET cancel_requested=1,message='Cancellation requested',updated_at=? WHERE id=?", (db.now(), job_id))
    append_event(connection, row["project_id"], "job.cancel_requested", "job", job_id, {"kind": row["kind"]})
    return dict(connection.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone())


def _save_analysis(project_id: str, analysis: dict[str, Any], catalog_name: str | None = None) -> dict[str, Any]:
    connection = db.connect()
    try:
        with db.transaction(connection):
            project_row = connection.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone()
            if not project_row:
                raise KeyError("Project not found")
            project = dict(project_row)
            existing_requirements = [dict(row) for row in connection.execute("SELECT * FROM requirements WHERE project_id=? ORDER BY requirement_key", (project_id,))]
            normalized = {re.sub(r"\W+", " ", row["description"].casefold()).strip(): row for row in existing_requirements}
            next_number = max([int(match.group(1)) for row in existing_requirements if (match := re.fullmatch(r"REQ-(\d+)", row["requirement_key"]))] or [0]) + 1
            requirement_key_map: dict[str, str] = {}
            added_requirements = 0
            for candidate in analysis["requirements"]:
                norm = re.sub(r"\W+", " ", candidate["description"].casefold()).strip()
                prior = normalized.get(norm)
                if prior:
                    requirement_key_map[candidate["requirement_key"]] = prior["requirement_key"]
                    continue
                requirement_key = f"REQ-{next_number:04d}"
                next_number += 1
                identifier = db.new_id()
                source_ref = candidate.get("source_ref", {})
                connection.execute(
                    """INSERT INTO requirements(id,project_id,source_id,requirement_key,description,classification,confidence,status,source_ref_json,related_components_json,validation_method,created_at,updated_at)
                    VALUES(?,?,?,?,?,?,?,?,?,'[]',?,?,?)""",
                    (identifier, project_id, source_ref.get("source_id"), requirement_key, candidate["description"], candidate["classification"], candidate["confidence"], candidate.get("status", "proposed"), db.dump(source_ref), candidate.get("validation_method", ""), db.now(), db.now()),
                )
                requirement_key_map[candidate["requirement_key"]] = requirement_key
                normalized[norm] = {"id": identifier, "requirement_key": requirement_key, "description": candidate["description"]}
                added_requirements += 1

            existing_components = {row["component_key"]: dict(row) for row in connection.execute("SELECT * FROM components WHERE project_id=?", (project_id,))}
            component_key_map: dict[str, str] = {key: value["id"] for key, value in existing_components.items()}
            added_components = 0
            new_component_ids = []
            for candidate in analysis["components"]:
                component_key = candidate["component_key"]
                if component_key in component_key_map:
                    continue
                fields = {key: value for key, value in candidate.items() if key not in {"component_key", "name", "category", "purpose", "description", "complexity", "review_classification", "review_note", "limitations"}}
                fields["source_requirement_keys"] = list(dict.fromkeys(requirement_key_map.get(key, key) for key in fields.get("source_requirement_keys", [])))
                fields["source_refs"] = candidate.get("source_refs", [])
                component_id = db.new_id()
                timestamp = db.now()
                connection.execute(
                    """INSERT INTO components(id,project_id,component_key,name,category,purpose,description,fields_json,limitations,complexity,review_classification,review_note,created_at,updated_at)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (component_id, project_id, component_key, candidate["name"], candidate["category"], candidate["purpose"], candidate["description"], db.dump(fields), candidate.get("limitations", ""), candidate.get("complexity", "medium"), candidate.get("review_classification", "standard"), candidate.get("review_note", ""), timestamp, timestamp),
                )
                component_key_map[component_key] = component_id
                new_component_ids.append(component_id)
                added_components += 1
                connection.execute(
                    "INSERT OR IGNORE INTO architecture_nodes(id,project_id,node_key,name,category,description,source_references_json,created_at) VALUES(?,?,?,?,?,?,?,?)",
                    (db.new_id(), project_id, component_key, candidate["name"], candidate["category"], candidate["purpose"], db.dump(candidate.get("source_refs", [])), timestamp),
                )

            all_requirement_rows = {row["requirement_key"]: row for row in connection.execute("SELECT id,requirement_key,related_components_json FROM requirements WHERE project_id=?", (project_id,))}
            for candidate in analysis["requirements"]:
                actual_key = requirement_key_map.get(candidate["requirement_key"])
                if not actual_key or actual_key not in all_requirement_rows:
                    continue
                row = all_requirement_rows[actual_key]
                current_links = db.load(row["related_components_json"], [])
                if current_links:
                    continue
                related = [component_key_map[key] for key in candidate.get("related_component_keys", []) if key in component_key_map]
                if related:
                    connection.execute("UPDATE requirements SET related_components_json=? WHERE id=?", (db.dump(related), row["id"]))

            for component_id in new_component_ids:
                create_specification(connection, component_id)
            connection.execute("UPDATE projects SET summary=CASE WHEN summary='' THEN ? ELSE summary END,analysis_state='completed',updated_at=? WHERE id=?", (analysis["summary"], db.now(), project_id))
            append_event(connection, project_id, "analysis.completed", "project", project_id, {"method": analysis["method"], "catalog": analysis.get("catalog"), "catalog_name": catalog_name or "Generic built-in", "requirements_added": added_requirements, "components_added": added_components, "warnings": analysis["warnings"]}, sha256(db.dump(analysis)), "", "analysis-v1")
            snapshot = snapshot_project(connection, project_id)
            return {"requirements_added": added_requirements, "components_added": added_components, "component_ids": new_component_ids, "warnings": analysis["warnings"], "summary": analysis["summary"], "catalog": analysis.get("catalog"), "catalog_name": catalog_name or "Generic built-in", "snapshot_version": snapshot["version"]}
    finally:
        connection.close()


def _run_job(job_id: str) -> None:
    connection = db.connect()
    try:
        job_row = connection.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        if not job_row:
            return
        project_id = job_row["project_id"]
        kind = job_row["kind"]
        initial = db.load(job_row["result_json"], {})
        params = initial.get("params", {}) if isinstance(initial, dict) else {}
    finally:
        connection.close()
    try:
        if _cancel_requested(job_id):
            _job_update(job_id, "cancelled", message="Cancelled before processing")
            return
        _job_update(job_id, "running", progress=5, message="Loading project inputs")
        if kind == "deterministic_analysis":
            connection = db.connect()
            try:
                sources = [dict(row) for row in connection.execute("SELECT * FROM project_sources WHERE project_id=? ORDER BY created_at", (project_id,))]
                project = connection.execute("SELECT name FROM projects WHERE id=?", (project_id,)).fetchone()
            finally:
                connection.close()
            if not sources:
                raise ValueError("Add at least one source before analysis")
            if _cancel_requested(job_id):
                _job_update(job_id, "cancelled", message="Cancelled before analysis")
                return
            _job_update(job_id, progress=25, message=f"Inspecting {len(sources)} source(s); original files remain local")
            analysis = build_analysis(sources, project["name"] if project else "", params.get("catalog"))
            _job_update(job_id, progress=65, message="Saving proposed requirements and component specifications")
            if _cancel_requested(job_id):
                _job_update(job_id, "cancelled", message="Cancelled before saving analysis")
                return
            result = _save_analysis(project_id, analysis, params.get("catalog_name"))
            _job_update(job_id, "completed", progress=100, message="Analysis complete; all generated items remain proposals for review", result={"kind": kind, **result})
            return
        if kind == "provider_analysis":
            _job_update(job_id, progress=15, message="Preparing the explicitly approved source selection")
            connection = db.connect()
            try:
                proposal = analyze_with_provider(connection, project_id, params["provider_id"], params["model_id"], params["source_ids"], params["preview_hash"])
            finally:
                connection.close()
            if _cancel_requested(job_id):
                _job_update(job_id, "cancelled", message="Cancelled after provider response; response not adopted")
                return
            connection = db.connect()
            try:
                with db.transaction(connection):
                    stored = create_proposal(connection, project_id, params["provider_id"], proposal["model"], params["preview_hash"], proposal)
                    append_event(connection, project_id, "provider.analysis_response", "analysis_proposal", stored["id"], {"job_id": job_id, "provider": proposal["provider"], "model": proposal["model"], "source_ids": params["source_ids"], "accepted_requirement_proposals": len(proposal["requirements"]), "component_proposals": len(proposal["components"])}, stored["content_hash"], "", "pending")
            finally:
                connection.close()
            _job_update(job_id, "completed", progress=100, message="Model returned review-only proposals; nothing was adopted automatically", result={"kind": kind, "proposal_id": stored["id"], "proposal": proposal})
            return
        raise ValueError(f"Unsupported background job kind: {kind}")
    except Exception as exc:
        error = redact(str(exc))[:2000] or type(exc).__name__
        try:
            connection = db.connect()
            try:
                with db.transaction(connection):
                    current = connection.execute("SELECT status,project_id FROM jobs WHERE id=?", (job_id,)).fetchone()
                    if current and current["status"] != "cancelled":
                        append_event(connection, current["project_id"], "job.failed", "job", job_id, {"error": error})
            finally:
                connection.close()
            _job_update(job_id, "failed", progress=100, message="Job failed; existing project data was preserved", error=error)
        except Exception:
            pass
