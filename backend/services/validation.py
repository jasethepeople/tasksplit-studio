from __future__ import annotations

import json
import re
import sqlite3
from typing import Any

from ..audit import append_event
from ..db import dump, new_id, now
from ..security import sha256

STATUSES = {"PASS", "FAIL", "NOT RUN", "INCONCLUSIVE"}


def validate_structured_file(filename: str, content: str) -> dict[str, Any]:
    lowered = filename.lower()
    artifact_hash = sha256(content)
    if lowered.endswith(".json"):
        try:
            parsed = json.loads(content)
            return {"test_name": f"JSON parse: {filename}", "status": "PASS", "output": f"Valid JSON; top-level value is {type(parsed).__name__}.", "error": "", "artifact_hash": artifact_hash}
        except json.JSONDecodeError as exc:
            return {"test_name": f"JSON parse: {filename}", "status": "FAIL", "output": "", "error": f"Line {exc.lineno}, column {exc.colno}: {exc.msg}", "artifact_hash": artifact_hash}
    if lowered.endswith((".yaml", ".yml")):
        try:
            import yaml  # type: ignore
        except ImportError:
            return {"test_name": f"YAML parse: {filename}", "status": "INCONCLUSIVE", "output": "PyYAML is not installed; syntax was not evaluated.", "error": "Optional dependency unavailable", "artifact_hash": artifact_hash}
        try:
            yaml.safe_load(content)
            return {"test_name": f"YAML parse: {filename}", "status": "PASS", "output": "YAML parsed using safe_load.", "error": "", "artifact_hash": artifact_hash}
        except yaml.YAMLError as exc:
            return {"test_name": f"YAML parse: {filename}", "status": "FAIL", "output": "", "error": str(exc)[:2000], "artifact_hash": artifact_hash}
    return {"test_name": f"Format validation: {filename}", "status": "INCONCLUSIVE", "output": "No validator is configured for this file type.", "error": "Unsupported format", "artifact_hash": artifact_hash}


def record_validation(connection: sqlite3.Connection, project_id: str, results: list[dict], component_id: str | None = None, name: str = "Imported validation evidence", environment: dict | None = None, initiated_by: str = "user") -> dict:
    if not results:
        raise ValueError("At least one validation result is required")
    normalized = []
    for result in results:
        status = str(result.get("status", "INCONCLUSIVE")).upper()
        if status not in STATUSES:
            raise ValueError(f"Unsupported validation status: {status}")
        normalized.append({
            "test_name": str(result.get("test_name", "Unnamed validation"))[:300], "status": status,
            "output": str(result.get("output", ""))[:20_000], "error": str(result.get("error", ""))[:10_000],
            "artifact_hash": str(result.get("artifact_hash", ""))[:128],
            "environment": result.get("environment", environment or {}),
        })
    # A run is PASS only if every recorded result is PASS; failures cannot be masked by a caller's aggregate.
    statuses = {item["status"] for item in normalized}
    if "FAIL" in statuses:
        aggregate = "FAIL"
    elif "INCONCLUSIVE" in statuses:
        aggregate = "INCONCLUSIVE"
    elif "NOT RUN" in statuses:
        aggregate = "NOT RUN"
    else:
        aggregate = "PASS"
    run_id = new_id()
    timestamp = now()
    artifact_hashes = [item["artifact_hash"] for item in normalized if item["artifact_hash"]]
    combined_hash = sha256("\n".join(artifact_hashes)) if artifact_hashes else ""
    connection.execute(
        "INSERT INTO validation_runs(id,project_id,component_id,name,status,environment_json,artifact_hash,initiated_by,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
        (run_id, project_id, component_id, name[:300], aggregate, dump(environment or {}), combined_hash, initiated_by, timestamp),
    )
    for item in normalized:
        connection.execute(
            "INSERT INTO validation_results(id,run_id,component_id,test_name,status,output,error,environment_json,artifact_hash,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (new_id(), run_id, component_id, item["test_name"], item["status"], item["output"], item["error"], dump(item["environment"]), item["artifact_hash"], timestamp),
        )
    append_event(connection, project_id, "validation.recorded", "validation_run", run_id, {"component_id": component_id, "status": aggregate, "result_count": len(normalized)}, combined_hash, "", aggregate, initiated_by)
    return {"id": run_id, "project_id": project_id, "component_id": component_id, "name": name, "status": aggregate, "results": normalized, "created_at": timestamp}
