from __future__ import annotations

import re
import sqlite3
from typing import Any

from ..db import load
from ..security import sha256
from .providers import prepare_analysis_request, run_analysis_request

_ALLOWED_CLASSIFICATIONS = {"functional", "nonfunctional", "constraint", "acceptance", "unknown"}
_ALLOWED_REVIEW = {"standard", "specialized", "research", "review_required", "unsupported"}


def _text(value: Any, limit: int = 3000) -> str:
    if not isinstance(value, str):
        return ""
    return value.strip()[:limit]


def _source_excerpt(source: dict, excerpt: str) -> bool:
    return bool(excerpt) and excerpt in source.get("extracted_text", "")


def analyze_with_provider(
    connection: sqlite3.Connection,
    project_id: str,
    provider_id: str,
    model_id: str,
    selected_source_ids: list[str],
    preview_hash: str,
) -> dict[str, Any]:
    if not isinstance(selected_source_ids, list) or not selected_source_ids or len(selected_source_ids) > 200:
        raise ValueError("Select between 1 and 200 sources for remote analysis")
    selected = list(dict.fromkeys(str(item) for item in selected_source_ids))
    rows = connection.execute(
        "SELECT id,filename,extracted_text,sha256 FROM project_sources WHERE project_id=? ORDER BY created_at",
        (project_id,),
    ).fetchall()
    source_map = {row["id"]: dict(row) for row in rows}
    if set(selected) - source_map.keys():
        raise ValueError("The source selection contains an item outside this project")
    sources = [source_map[source_id] for source_id in selected]
    if not any(source["extracted_text"].strip() for source in sources):
        raise ValueError("Select at least one source with readable text")
    provider_row = connection.execute("SELECT * FROM providers WHERE id=? AND enabled=1", (provider_id,)).fetchone()
    if not provider_row:
        raise KeyError("Configured provider not found or disabled")
    provider = dict(provider_row)
    model_id = str(model_id or provider.get("default_model", "")).strip()
    if not model_id or len(model_id) > 250:
        raise ValueError("Choose a valid model ID")
    documents = [
        {"id": source["id"], "filename": source["filename"], "sha256": source["sha256"], "text": source["extracted_text"]}
        for source in sources
    ]
    request = prepare_analysis_request(provider, model_id, documents)
    if request["payload_hash"] != preview_hash:
        raise ValueError("The provider, model, or selected sources changed after preview; review the exact transmission again")
    response = run_analysis_request(provider, request)
    requirement_items = response.get("requirements", [])
    component_items = response.get("components", [])
    if not isinstance(requirement_items, list) or len(requirement_items) > 300:
        raise ValueError("Provider returned an invalid or oversized requirement list")
    if not isinstance(component_items, list) or len(component_items) > 100:
        raise ValueError("Provider returned an invalid or oversized component list")

    requirements = []
    seen = set()
    for item in requirement_items:
        if not isinstance(item, dict):
            continue
        description = _text(item.get("description"))
        excerpt = _text(item.get("source_excerpt"), 2000)
        source_id = str(item.get("source_id", ""))
        if not source_id and item.get("source_filename"):
            matches = [source for source in sources if source["filename"] == item["source_filename"] and _source_excerpt(source, excerpt)]
            source_id = matches[0]["id"] if len(matches) == 1 else ""
        source = source_map.get(source_id)
        if not description or not source or source not in sources or not _source_excerpt(source, excerpt):
            continue
        normalized = re.sub(r"\W+", " ", description.casefold()).strip()
        if normalized in seen:
            continue
        seen.add(normalized)
        classification = str(item.get("classification", "functional")).strip().lower()
        if classification in {"open_question", "question", "unknown"}:
            classification = "unknown"
        elif classification in {"technical_constraint", "technical constraint"}:
            classification = "constraint"
        if classification not in _ALLOWED_CLASSIFICATIONS:
            classification = "unknown"
        confidence = str(item.get("confidence", "low")).strip().lower()
        if confidence not in {"high", "medium", "low"}:
            confidence = "low"
        line = None
        if excerpt:
            line = source["extracted_text"][:source["extracted_text"].find(excerpt)].count("\n") + 1
        requirements.append({
            "requirement_key": f"MODEL-REQ-{len(requirements) + 1:04d}",
            "description": description,
            "classification": classification,
            "confidence": confidence,
            "status": "needs_clarification" if classification == "unknown" else "proposed",
            "source_ref": {"source_id": source_id, "filename": source["filename"], "line": line, "excerpt": excerpt[:500], "origin": "model_proposal"},
            "related_component_keys": [],
            "validation_method": "",
        })

    components = []
    used_keys = set()
    for item in component_items:
        if not isinstance(item, dict):
            continue
        name = _text(item.get("name"), 160)
        purpose = _text(item.get("purpose"), 2000)
        if not name or not purpose:
            continue
        description = _text(item.get("description"), 5000)
        review = str(item.get("review_classification", "standard")).strip().lower()
        if review not in _ALLOWED_REVIEW:
            review = "standard"
        base = re.sub(r"[^a-z0-9]+", "-", name.casefold()).strip("-")[:36] or "component"
        key = "ai-" + base
        suffix = 2
        while key in used_keys:
            key = f"ai-{base[:30]}-{suffix}"
            suffix += 1
        used_keys.add(key)
        linked = []
        terms = {word for word in re.findall(r"[a-z0-9]{4,}", (name + " " + purpose).casefold())}
        for req in requirements:
            req_terms = set(re.findall(r"[a-z0-9]{4,}", req["description"].casefold()))
            if terms & req_terms:
                linked.append(req["requirement_key"])
        components.append({
            "component_key": key,
            "name": name,
            "category": _text(item.get("category"), 80) or "Unclassified",
            "purpose": purpose,
            "description": description or purpose,
            "source_requirement_keys": linked,
            "source_refs": [],
            "inputs": [],
            "outputs": [],
            "interfaces": [],
            "data_models": [],
            "error_handling": [],
            "security_considerations": ["Review authentication, authorization, privacy, and secret handling; model output is not a security assessment."],
            "edge_cases": [],
            "acceptance_criteria": [],
            "unit_tests": [],
            "integration_tests": [],
            "technologies": [],
            "limitations": "Provider-generated decomposition proposal; confirm requirements, scope, interfaces, and dependencies before implementation.",
            "complexity": "unknown",
            "review_classification": review,
            "review_note": "Remote analysis proposal; human review required.",
        })
    return {
        "summary": _text(response.get("objective"), 2000),
        "requirements": requirements,
        "components": components,
        "questions": [_text(item, 1000) for item in response.get("questions", [])[:100] if isinstance(item, str)] if isinstance(response.get("questions", []), list) else [],
        "warnings": [_text(item, 1000) for item in response.get("risks", [])[:100] if isinstance(item, str)] if isinstance(response.get("risks", []), list) else [],
        "discarded_requirement_proposals": len(requirement_items) - len(requirements),
        "provider_id": provider_id,
        "provider": provider["name"],
        "model": model_id,
        "source_ids": selected,
        "preview_hash": preview_hash,
        "method": "remote provider proposal; not applied until explicitly accepted",
    }


def load_proposal(connection: sqlite3.Connection, proposal_id: str) -> dict[str, Any]:
    row = connection.execute("SELECT * FROM analysis_proposals WHERE id=?", (proposal_id,)).fetchone()
    if not row:
        raise KeyError("Analysis proposal not found")
    proposal = load(row["response_text"], {})
    if not isinstance(proposal, dict):
        raise ValueError("Stored analysis proposal is invalid")

    proposal["proposal_id"] = row["id"]
    proposal["response_hash"] = row["response_hash"]
    proposal["source_selection_hash"] = row["source_selection_hash"]
    proposal["provider_id"] = row["provider_id"] or ""
    proposal["model"] = row["model_id"]
    proposal["status"] = row["status"]
    proposal["project_id"] = row["project_id"]
    return proposal


def create_proposal(connection: sqlite3.Connection, project_id: str, provider_id: str, model_id: str, selection_hash: str, proposal: dict[str, Any]) -> dict[str, Any]:
    from ..db import dump, new_id, now
    from ..security import sha256
    proposal_id = new_id()
    content = dump(proposal)
    content_hash = sha256(content)
    connection.execute(
        "INSERT INTO analysis_proposals(id,project_id,provider_id,model_id,source_selection_hash,response_text,response_hash,status,created_at) VALUES(?,?,?,?,?,?,?,'pending',?)",
        (proposal_id, project_id, provider_id, model_id, selection_hash, content, content_hash, now()),
    )
    return {"id": proposal_id, "content_hash": content_hash}


def accept_proposal(connection: sqlite3.Connection, proposal_id: str) -> dict[str, Any]:
    from ..audit import append_event
    from ..db import dump, now
    from ..security import sha256
    proposal = load_proposal(connection, proposal_id)
    if proposal["status"] != "pending":
        raise ValueError("Only a pending proposal can be accepted")
    proposal_id = proposal["proposal_id"]
    proposal.pop("proposal_id", None)
    proposal.pop("status", None)
    proposal.pop("project_id", None)
    analysis = {key: proposal[key] for key in ("summary", "requirements", "components", "questions", "warnings", "method") if key in proposal}
    analysis.setdefault("warnings", []).append("Remote proposal was adopted after explicit user approval; verify every requirement, source link, interface, and dependency.")
    from ..jobs import _save_analysis
    # Save in this transaction by sharing the same connection through a local implementation.
    project_id = connection.execute("SELECT project_id FROM analysis_proposals WHERE id=?", (proposal_id,)).fetchone()["project_id"]
    applied = _save_analysis_on_connection(connection, project_id, analysis)
    connection.execute("UPDATE analysis_proposals SET status='accepted',reviewed_at=? WHERE id=?", (now(), proposal_id))
    append_event(connection, project_id, "analysis.proposal_accepted", "analysis_proposal", proposal_id, {"model": proposal.get("model", ""), "provider_id": proposal.get("provider_id", ""), "requirements_added": applied["requirements_added"], "components_added": applied["components_added"]}, sha256(dump(analysis)), "pending", "accepted")
    return {**applied, "proposal_id": proposal_id}


def reject_proposal(connection: sqlite3.Connection, proposal_id: str, note: str = "") -> dict[str, Any]:
    from ..audit import append_event
    from ..db import now
    proposal = load_proposal(connection, proposal_id)
    if proposal["status"] != "pending":
        raise ValueError("Only a pending proposal can be rejected")
    timestamp = now()
    connection.execute("UPDATE analysis_proposals SET status='rejected',reviewed_at=? WHERE id=?", (timestamp, proposal_id))
    content_hash = connection.execute("SELECT response_hash FROM analysis_proposals WHERE id=?", (proposal_id,)).fetchone()["response_hash"]
    append_event(connection, proposal["project_id"], "analysis.proposal_rejected", "analysis_proposal", proposal_id, {"note": str(note)[:1000]}, content_hash, "pending", "rejected")
    return {"id": proposal_id, "status": "rejected", "reviewed_at": timestamp}


def _save_analysis_on_connection(connection: sqlite3.Connection, project_id: str, analysis: dict[str, Any]) -> dict[str, Any]:
    from .. import db
    from ..audit import append_event
    from .projects import snapshot_project
    from .specifications import create_specification
    import re
    project = connection.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone()
    if not project:
        raise KeyError("Project not found")
    existing_requirements = [dict(row) for row in connection.execute("SELECT * FROM requirements WHERE project_id=? ORDER BY requirement_key", (project_id,))]
    existing_by_normalized = {re.sub(r"\W+", " ", row["description"].casefold()).strip(): row for row in existing_requirements}
    next_number = max([int(match.group(1)) for row in existing_requirements if (match := re.fullmatch(r"REQ-(\d+)", row["requirement_key"]))] or [0]) + 1
    requirement_map = {}
    added = 0
    for candidate in analysis["requirements"]:
        normalized = re.sub(r"\W+", " ", candidate["description"].casefold()).strip()
        if normalized in existing_by_normalized:
            requirement_map[candidate["requirement_key"]] = existing_by_normalized[normalized]["requirement_key"]
            continue
        key = f"REQ-{next_number:04d}"
        next_number += 1
        source_ref = candidate.get("source_ref", {})
        connection.execute(
            "INSERT INTO requirements(id,project_id,source_id,requirement_key,description,classification,confidence,status,source_ref_json,related_components_json,validation_method,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,'[]',?,?,?)",
            (db.new_id(), project_id, source_ref.get("source_id"), key, candidate["description"], candidate["classification"], candidate["confidence"], candidate.get("status", "proposed"), db.dump(source_ref), candidate.get("validation_method", ""), db.now(), db.now()),
        )
        requirement_map[candidate["requirement_key"]] = key
        added += 1
    existing_components = {row["component_key"] for row in connection.execute("SELECT component_key FROM components WHERE project_id=?", (project_id,))}
    component_map = {}
    new_components = []
    for candidate in analysis["components"]:
        key = candidate["component_key"]
        if key in existing_components:
            continue
        fields = {key: value for key, value in candidate.items() if key not in {"component_key", "name", "category", "purpose", "description", "complexity", "review_classification", "review_note", "limitations"}}
        fields["source_requirement_keys"] = [requirement_map.get(item, item) for item in fields.get("source_requirement_keys", [])]
        cid = db.new_id()
        connection.execute(
            "INSERT INTO components(id,project_id,component_key,name,category,purpose,description,fields_json,limitations,complexity,review_classification,review_note,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (cid, project_id, key, candidate["name"], candidate["category"], candidate["purpose"], candidate["description"], db.dump(fields), candidate.get("limitations", ""), candidate.get("complexity", "unknown"), candidate.get("review_classification", "standard"), candidate.get("review_note", ""), db.now(), db.now()),
        )
        component_map[key] = cid
        new_components.append(cid)
    rows = {row["requirement_key"]: row for row in connection.execute("SELECT id,requirement_key,related_components_json FROM requirements WHERE project_id=?", (project_id,))}
    for candidate in analysis["requirements"]:
        key = requirement_map.get(candidate["requirement_key"])
        if key not in rows:
            continue
        links = [component_map[item] for item in candidate.get("related_component_keys", []) if item in component_map]
        if links:
            current = load(rows[key]["related_components_json"], [])
            connection.execute("UPDATE requirements SET related_components_json=? WHERE id=?", (db.dump(list(dict.fromkeys(current + links))), rows[key]["id"]))
    for cid in new_components:
        create_specification(connection, cid)
    connection.execute("UPDATE projects SET summary=CASE WHEN summary='' THEN ? ELSE summary END,analysis_state='completed',updated_at=? WHERE id=?", (analysis.get("summary", ""), db.now(), project_id))
    append_event(connection, project_id, "analysis.adopted", "project", project_id, {"requirements_added": added, "components_added": len(new_components), "method": analysis.get("method", "")}, "", "", "adopted")
    snapshot = snapshot_project(connection, project_id, "user")
    return {"requirements_added": added, "components_added": len(new_components), "component_ids": new_components, "warnings": analysis.get("warnings", []), "summary": analysis.get("summary", ""), "snapshot_version": snapshot["version"]}
