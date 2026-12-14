from __future__ import annotations

import json
import sqlite3
from typing import Any

from .db import dump, new_id, now
from .security import sha256


def canonical_hash(value: Any) -> str:
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")))


def append_event(
    connection: sqlite3.Connection,
    project_id: str,
    action: str,
    object_type: str,
    object_id: str,
    payload: dict[str, Any] | None = None,
    content_hash: str = "",
    previous_version: str | None = None,
    new_version: str | None = None,
    actor: str = "user",
) -> dict[str, Any]:
    payload = payload or {}
    previous = connection.execute("SELECT sequence,event_hash FROM audit_events WHERE project_id=? ORDER BY sequence DESC LIMIT 1", (project_id,)).fetchone()
    sequence = (previous["sequence"] + 1) if previous else 1
    previous_hash = previous["event_hash"] if previous else "0" * 64
    event = {
        "id": new_id(), "project_id": project_id, "sequence": sequence, "timestamp": now(),
        "actor": actor, "action": action, "object_type": object_type, "object_id": object_id,
        "previous_version": previous_version, "new_version": new_version,
        "content_hash": content_hash, "previous_hash": previous_hash, "payload": payload,
    }
    event_hash = canonical_hash(event)
    connection.execute(
        """INSERT INTO audit_events(id,project_id,sequence,timestamp,actor,action,object_type,object_id,previous_version,new_version,content_hash,previous_hash,event_hash,payload_json)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (event["id"], project_id, sequence, event["timestamp"], event["actor"], action, object_type, object_id,
         previous_version, new_version, content_hash, previous_hash, event_hash, dump(payload)),
    )
    return {**event, "event_hash": event_hash}


def verify_chain(connection: sqlite3.Connection, project_id: str) -> dict[str, Any]:
    rows = connection.execute("SELECT * FROM audit_events WHERE project_id=? ORDER BY sequence", (project_id,)).fetchall()
    previous_hash = "0" * 64
    expected_sequence = 1
    for row in rows:
        event = dict(row)
        payload = json.loads(event.pop("payload_json"))
        body = {"id": event["id"], "project_id": event["project_id"], "sequence": event["sequence"], "timestamp": event["timestamp"], "actor": event["actor"], "action": event["action"], "object_type": event["object_type"], "object_id": event["object_id"], "previous_version": event["previous_version"], "new_version": event["new_version"], "content_hash": event["content_hash"], "previous_hash": event["previous_hash"], "payload": payload}
        if event["sequence"] != expected_sequence:
            return {"valid": False, "checked_events": expected_sequence - 1, "failed_sequence": event["sequence"], "reason": "sequence_gap"}
        if event["previous_hash"] != previous_hash:
            return {"valid": False, "checked_events": expected_sequence - 1, "failed_sequence": event["sequence"], "reason": "previous_hash_mismatch"}
        if event["event_hash"] != canonical_hash(body):
            return {"valid": False, "checked_events": expected_sequence - 1, "failed_sequence": event["sequence"], "reason": "event_hash_mismatch"}
        previous_hash = event["event_hash"]
        expected_sequence += 1
    return {"valid": True, "checked_events": len(rows), "head_hash": previous_hash}
