from __future__ import annotations

import json
import mimetypes
import os
import re
import sqlite3
import sys
import threading
import traceback
import urllib.parse
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from . import db
from .audit import append_event, verify_chain
from .config import FRONTEND_DIR, MAX_REQUEST_BYTES, MAX_UPLOAD_BYTES, data_dir, host, port
from .security import delete_secret, ensure_within, load_secret, redact, safe_filename, sha256, write_secret
from .services import analysis_ai, backups, dependencies, exports, ingestion, projects, providers, specifications, tasks, validation
from .services.catalogs import catalog_options, find_catalog
from .jobs import cancel_job, create_job_record, recover_interrupted_jobs, submit_job

APP_VERSION = "0.1.0"
ALLOWED_DEPENDENCY_TYPES = {"prerequisite", "shared_service", "data_flow", "api", "integration"}


class HTTPProblem(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def _parse_json(raw: bytes) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        value = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise HTTPProblem(400, "Request body must be valid UTF-8 JSON") from None
    if not isinstance(value, dict):
        raise HTTPProblem(400, "Request body must be a JSON object")
    return value


def _rows(connection: sqlite3.Connection, query: str, params: tuple = ()) -> list[dict[str, Any]]:
    return [dict(row) for row in connection.execute(query, params).fetchall()]


def _require_project(connection: sqlite3.Connection, project_id: str) -> sqlite3.Row:
    row = connection.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone()
    if not row:
        raise HTTPProblem(404, "Project not found")
    return row


def _require_provider(connection: sqlite3.Connection, provider_id: str) -> sqlite3.Row:
    row = connection.execute("SELECT * FROM providers WHERE id=?", (provider_id,)).fetchone()
    if not row:
        raise HTTPProblem(404, "Provider not found")
    return row


def _public_source(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    value = dict(row)
    inventory = db.load(value.pop("inventory_json", "{}"), {})
    value.pop("storage_path", None)
    value.pop("extracted_text", None)
    value["export_approved"] = bool(value.get("export_approved", False))
    value["inventory"] = inventory
    return value


def _public_requirement(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    value = dict(row)
    value["source_ref"] = db.load(value.pop("source_ref_json", "{}"), {})
    value["related_components"] = db.load(value.pop("related_components_json", "[]"), [])
    return value


def _public_component(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    value = dict(row)
    value["fields"] = db.load(value.pop("fields_json", "{}"), {})
    return value


def _job_view(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    value = dict(row)
    result = db.load(value.pop("result_json", "{}"), {})
    if isinstance(result, dict):
        result.pop("params", None)
        value["result"] = result
    else:
        value["result"] = {}
    return value


def _project_detail(connection: sqlite3.Connection, project_id: str) -> dict[str, Any]:
    project = dict(_require_project(connection, project_id))
    sources = [_public_source(row) for row in connection.execute("SELECT * FROM project_sources WHERE project_id=? ORDER BY created_at", (project_id,))]
    requirements_list = [_public_requirement(row) for row in connection.execute("SELECT * FROM requirements WHERE project_id=? ORDER BY requirement_key", (project_id,))]
    component_rows = [_public_component(row) for row in connection.execute("SELECT * FROM components WHERE project_id=? ORDER BY component_key", (project_id,))]
    edges = _rows(connection, "SELECT * FROM component_dependencies WHERE project_id=? ORDER BY created_at", (project_id,))
    spec_rows = _rows(connection, "SELECT s.* FROM specifications s JOIN components c ON c.id=s.component_id WHERE c.project_id=? ORDER BY s.component_id,s.version DESC", (project_id,))
    by_component: dict[str, list[dict[str, Any]]] = {}
    for spec in spec_rows:
        spec["content"] = db.load(spec.pop("content_json"), {})
        by_component.setdefault(spec["component_id"], []).append(spec)
    for component in component_rows:
        component["specifications"] = by_component.get(component["id"], [])
        component["latest_specification"] = component["specifications"][0] if component["specifications"] else None
        component["deliverables"] = _rows(connection, "SELECT id,task_id,name,kind,sha256,result_status,notes,created_at FROM task_deliverables WHERE component_id=? ORDER BY created_at DESC", (component["id"],))
    task_rows = _rows(connection, "SELECT * FROM tasks WHERE project_id=? ORDER BY created_at DESC", (project_id,))
    for task in task_rows:
        task["deliverables"] = _rows(connection, "SELECT id,name,kind,sha256,result_status,notes,created_at FROM task_deliverables WHERE task_id=? ORDER BY created_at", (task["id"],))
    runs = _rows(connection, "SELECT * FROM validation_runs WHERE project_id=? ORDER BY created_at DESC", (project_id,))
    for run in runs:
        run["environment"] = db.load(run.pop("environment_json", "{}"), {})
        run["results"] = _rows(connection, "SELECT * FROM validation_results WHERE run_id=? ORDER BY created_at", (run["id"],))
        for result in run["results"]:
            result["environment"] = db.load(result.pop("environment_json", "{}"), {})
    events = _rows(connection, "SELECT * FROM audit_events WHERE project_id=? ORDER BY sequence DESC LIMIT 100", (project_id,))
    for event in events:
        event["payload"] = db.load(event.pop("payload_json", "{}"), {})
    versions = _rows(connection, "SELECT id,version,content_hash,previous_version_id,created_at FROM project_versions WHERE project_id=? ORDER BY version DESC LIMIT 100", (project_id,))
    project["sources"] = sources
    project["requirements"] = requirements_list
    project["components"] = component_rows
    project["dependencies"] = edges
    project["dependency_graph"] = dependencies.analyze_graph(component_rows, edges)
    project["tasks"] = task_rows
    project["validation_runs"] = runs
    project["audit_events"] = events
    project["audit_integrity"] = verify_chain(connection, project_id)
    project["versions"] = versions
    project["proposals"] = _rows(connection, "SELECT id,provider_id,model_id,source_selection_hash,response_hash,status,created_at,reviewed_at FROM analysis_proposals WHERE project_id=? ORDER BY created_at DESC", (project_id,))
    project["exports"] = _rows(connection, "SELECT id,format,selected_json,approval_status,manifest_json,created_at FROM exports WHERE project_id=? ORDER BY created_at DESC", (project_id,))
    for item in project["exports"]:
        item["selected"] = db.load(item.pop("selected_json"), {})
        item["manifest"] = db.load(item.pop("manifest_json"), {})
    project["jobs"] = [_job_view(row) for row in connection.execute("SELECT * FROM jobs WHERE project_id=? ORDER BY created_at DESC LIMIT 25", (project_id,))]
    project["counts"] = {
        "sources": len(sources), "requirements": len(requirements_list), "components": len(component_rows),
        "completed_components": sum(item["status"] == "completed" for item in component_rows),
        "tasks": len(task_rows), "validation_runs": len(runs),
    }
    return project


def _insert_source(connection: sqlite3.Connection, source: dict[str, Any], project_id: str) -> None:
    connection.execute(
        """INSERT INTO project_sources(id,project_id,filename,media_type,source_kind,size_bytes,sha256,storage_path,extracted_text,inspected_status,inventory_json,created_at)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
        (source["id"], project_id, source["filename"], source["media_type"], source["source_kind"], source["size_bytes"], source["sha256"], source["storage_path"], source["extracted_text"], source["inspected_status"], source["inventory_json"], source["created_at"]),
    )


def _storage_file(relative: str) -> Path:
    rel = Path(relative)
    if rel.is_absolute() or ".." in rel.parts:
        raise ValueError("Stored file path is invalid")
    return ensure_within(data_dir(), data_dir() / rel)


def _provider_with_models(connection: sqlite3.Connection, row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    value = providers.public_provider(row)
    value["models"] = providers.list_models(connection, value["id"])
    return value


def _create_provider(connection: sqlite3.Connection, data: dict[str, Any]) -> dict[str, Any]:
    clean = providers.validate_provider_input(data)
    if clean["auth_type"] == "none" and clean["api_key"]:
        raise ValueError("Remove the bearer token or choose bearer authentication")
    secret_ref = write_secret(data_dir(), clean["api_key"]) if clean["auth_type"] == "bearer" else ""
    try:
        provider_id = providers.add_provider(connection, clean, secret_ref)
        if clean["default_model"]:
            connection.execute("INSERT OR IGNORE INTO provider_models(id,provider_id,model_id,display_name,capabilities_json,max_context,created_at) VALUES(?,?,?,?,?,?,?)", (db.new_id(), provider_id, clean["default_model"], clean["default_model"], db.dump(["chat", "analysis"]), clean["max_context"], db.now()))
        return _provider_with_models(connection, connection.execute("SELECT * FROM providers WHERE id=?", (provider_id,)).fetchone())
    except Exception:
        if secret_ref:
            delete_secret(data_dir(), secret_ref)
        raise


def _update_provider(connection: sqlite3.Connection, provider_id: str, data: dict[str, Any]) -> dict[str, Any]:
    current = dict(_require_provider(connection, provider_id))
    editable = {"name", "endpoint", "kind", "auth_type", "timeout_seconds", "max_context", "default_model", "enabled"}
    clean_input = {key: current[key] for key in editable}
    clean_input.update({key: value for key, value in data.items() if key in editable})
    secret_provided = "api_key" in data
    old_secret_ref = current.get("secret_ref") or ""
    if secret_provided:
        clean_input["api_key"] = data["api_key"]
    elif clean_input["auth_type"] == "bearer":
        if not old_secret_ref:
            raise ValueError("Provide a bearer credential before enabling bearer authentication")
        clean_input["api_key"] = "existing-credential-placeholder"
    else:
        clean_input["api_key"] = ""
    clean = providers.validate_provider_input(clean_input)
    if clean["auth_type"] == "none" and clean["api_key"]:
        raise ValueError("Remove the bearer token or choose bearer authentication")
    new_secret_ref = old_secret_ref
    if clean["auth_type"] == "none":
        new_secret_ref = ""
    elif secret_provided:
        new_secret_ref = write_secret(data_dir(), clean["api_key"])
    created_secret = new_secret_ref if new_secret_ref and new_secret_ref != old_secret_ref else ""
    try:
        connection.execute(
            """UPDATE providers SET name=?,endpoint=?,kind=?,auth_type=?,secret_ref=?,default_model=?,timeout_seconds=?,max_context=?,is_local=?,enabled=?,updated_at=? WHERE id=?""",
            (clean["name"], clean["endpoint"], clean["kind"], clean["auth_type"], new_secret_ref or None, clean["default_model"], clean["timeout_seconds"], clean["max_context"], int(clean["is_local"]), int(clean["enabled"]), db.now(), provider_id),
        )
        if clean["default_model"]:
            connection.execute("INSERT OR IGNORE INTO provider_models(id,provider_id,model_id,display_name,capabilities_json,max_context,created_at) VALUES(?,?,?,?,?,?,?)", (db.new_id(), provider_id, clean["default_model"], clean["default_model"], db.dump(["chat", "analysis"]), clean["max_context"], db.now()))
        return _provider_with_models(connection, connection.execute("SELECT * FROM providers WHERE id=?", (provider_id,)).fetchone())
    except Exception:
        if created_secret:
            delete_secret(data_dir(), created_secret)
        raise


def _parse_provider_for_call(connection: sqlite3.Connection, provider_id: str) -> dict[str, Any]:
    row = _require_provider(connection, provider_id)
    value = dict(row)
    if not value["enabled"]:
        raise ValueError("This provider is disabled")
    return value


class TaskSplitHandler(BaseHTTPRequestHandler):
    server_version = "TaskSplitStudio/0.1"
    sys_version = ""

    def log_message(self, format: str, *args: Any) -> None:
        try:
            sys.stderr.write(f"{self.log_date_time_string()} {self.command} {urllib.parse.urlsplit(self.path).path} {args[1] if len(args) > 1 else ''}\n")
        except Exception:
            pass

    def _headers(self, content_type: str, length: int, download: bool = False) -> None:
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(length))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
        if download:
            self.send_header("Content-Disposition", download)
        self.end_headers()

    def _send(self, status: int, payload: bytes, content_type: str, download: str = "") -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
        if download:
            self.send_header("Content-Disposition", download)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(payload)

    def _send_json(self, status: int, value: Any) -> None:
        payload = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self._send(status, payload, "application/json; charset=utf-8")

    def _check_host(self) -> None:
        raw_host = self.headers.get("Host", "")
        try:
            parsed_host = urllib.parse.urlsplit("http://" + raw_host)
            target_host = (parsed_host.hostname or "").lower()
            target_port = parsed_host.port
        except ValueError:
            raise HTTPProblem(400, "Invalid Host header") from None
        if target_host not in {"127.0.0.1", "localhost"} or target_port not in {None, self.server.server_port}:
            raise HTTPProblem(403, "TaskSplit Studio accepts local browser requests only")
        origin = self.headers.get("Origin")
        if origin:
            try:
                parsed_origin = urllib.parse.urlsplit(origin)
                origin_host = (parsed_origin.hostname or "").lower()
                origin_port = parsed_origin.port or (443 if parsed_origin.scheme == "https" else 80)
            except ValueError:
                raise HTTPProblem(403, "Cross-origin requests are not allowed") from None
            if parsed_origin.scheme != "http" or origin_host != target_host or origin_port != self.server.server_port:
                raise HTTPProblem(403, "Cross-origin requests are not allowed")
        fetch_site = self.headers.get("Sec-Fetch-Site", "")
        if fetch_site and fetch_site not in {"same-origin", "none"}:
            # A top-level page navigation is how a user legitimately arrives
            # from another app (a chat link, a bookmark manager, a search
            # result): the browser marks it Sec-Fetch-Site: cross-site with
            # Sec-Fetch-Mode: navigate. Blocking it locks the owner out of
            # the home page while stopping nothing — navigation is a GET,
            # it carries no request body and changes no state. Cross-site
            # checks stay fully in force for API calls and every
            # non-navigation request.
            fetch_mode = self.headers.get("Sec-Fetch-Mode", "")
            is_navigation = fetch_mode == "navigate" and self.command in {"GET", "HEAD"}
            if not is_navigation:
                raise HTTPProblem(403, "Cross-site requests are not allowed")

    def _read_body(self, limit: int = MAX_REQUEST_BYTES) -> bytes:
        if self.headers.get("Transfer-Encoding"):
            raise HTTPProblem(411, "Chunked request bodies are not supported")
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            raise HTTPProblem(400, "Invalid Content-Length") from None
        if length < 0 or length > limit:
            raise HTTPProblem(413, f"Request body exceeds the {limit // (1024 * 1024)} MiB limit")
        return self.rfile.read(length) if length else b""

    def _method(self) -> str:
        self._check_host()
        route = urllib.parse.urlsplit(self.path)
        if route.path.startswith("/api/") or route.path == "/api":
            self._api(self.command, route.path, urllib.parse.parse_qs(route.query, keep_blank_values=True))
            return "api"
        if self.command not in {"GET", "HEAD"}:
            raise HTTPProblem(405, "Method not allowed")
        self._serve_static(route.path)
        return "static"

    def _dispatch(self) -> None:
        try:
            self._method()
        except HTTPProblem as error:
            self._send_json(error.status, {"error": redact(error.message)})
        except KeyError as error:
            message = str(error).strip("'") or "Item not found"
            self._send_json(404, {"error": redact(message)})
        except ValueError as error:
            self._send_json(400, {"error": redact(str(error))})
        except sqlite3.IntegrityError as error:
            self._send_json(409, {"error": "The change conflicts with existing project data."})
        except BrokenPipeError:
            pass
        except Exception as error:
            sys.stderr.write(f"TaskSplit request failure: {type(error).__name__} at {urllib.parse.urlsplit(self.path).path}\n")
            self._send_json(500, {"error": "TaskSplit could not complete this request. Existing saved data was preserved."})

    def do_GET(self) -> None:
        self._dispatch()

    def do_HEAD(self) -> None:
        self._dispatch()

    def do_POST(self) -> None:
        self._dispatch()

    def do_PATCH(self) -> None:
        self._dispatch()

    def do_PUT(self) -> None:
        self._dispatch()

    def do_DELETE(self) -> None:
        self._dispatch()

    def _serve_static(self, route: str) -> None:
        mapping = {"/": "index.html", "/index.html": "index.html", "/app.css": "app.css", "/app.js": "app.js", "/favicon.svg": "favicon.svg"}
        filename = mapping.get(route)
        if not filename:
            self._send_json(404, {"error": "Page not found"})
            return
        path = FRONTEND_DIR / filename
        if not path.is_file():
            self._send_json(503, {"error": "The TaskSplit web interface has not been built yet."})
            return
        payload = path.read_bytes()
        content_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
        self._send(200, payload, content_type + ("; charset=utf-8" if content_type.startswith("text/") or "javascript" in content_type else ""))

    def _api(self, method: str, route: str, query: dict[str, list[str]]) -> None:
        if method == "GET" and route == "/api/catalogs":
            catalogs, warnings = catalog_options()
            self._send_json(200, {"catalogs": catalogs, "warnings": warnings})
            return
        if method == "GET" and route == "/api/health":
            self._send_json(200, {"ok": True, "app": "TaskSplit Studio", "version": APP_VERSION, "storage": "local", "remote_transmission": "explicit preview and approval"})
            return
        if method == "GET" and route == "/api/dashboard":
            connection = db.connect()
            try:
                metrics = {
                    "projects": connection.execute("SELECT COUNT(*) FROM projects WHERE status<>'archived'").fetchone()[0],
                    "active_projects": connection.execute("SELECT COUNT(*) FROM projects WHERE status='active'").fetchone()[0],
                    "requirements": connection.execute("SELECT COUNT(*) FROM requirements").fetchone()[0],
                    "components": connection.execute("SELECT COUNT(*) FROM components").fetchone()[0],
                    "pending_tasks": connection.execute("SELECT COUNT(*) FROM tasks WHERE status='pending_approval'").fetchone()[0],
                    "awaiting_review": connection.execute("SELECT COUNT(*) FROM components WHERE status='awaiting_review'").fetchone()[0],
                    "failed_validation": connection.execute("SELECT COUNT(*) FROM validation_runs WHERE status='FAIL'").fetchone()[0],
                    "running_jobs": connection.execute("SELECT COUNT(*) FROM jobs WHERE status IN ('queued','running')").fetchone()[0],
                }
                recent = _rows(connection, "SELECT id,name,summary,status,analysis_state,created_at,updated_at FROM projects WHERE status<>'archived' ORDER BY updated_at DESC LIMIT 8")
                self._send_json(200, {"metrics": metrics, "recent_projects": recent})
            finally:
                connection.close()
            return
        if method == "GET" and route == "/api/projects":
            term = (query.get("q", [""])[0] or "").strip()[:200]
            connection = db.connect()
            try:
                if term:
                    pattern = f"%{term}%"
                    rows = _rows(connection, "SELECT * FROM projects WHERE name LIKE ? OR summary LIKE ? ORDER BY updated_at DESC LIMIT 200", (pattern, pattern))
                else:
                    rows = _rows(connection, "SELECT * FROM projects ORDER BY updated_at DESC LIMIT 200")
                for item in rows:
                    item["counts"] = {
                        "sources": connection.execute("SELECT COUNT(*) FROM project_sources WHERE project_id=?", (item["id"],)).fetchone()[0],
                        "requirements": connection.execute("SELECT COUNT(*) FROM requirements WHERE project_id=?", (item["id"],)).fetchone()[0],
                        "components": connection.execute("SELECT COUNT(*) FROM components WHERE project_id=?", (item["id"],)).fetchone()[0],
                    }
                self._send_json(200, {"projects": rows})
            finally:
                connection.close()
            return
        if method == "POST" and route == "/api/projects":
            body = _parse_json(self._read_body())
            name = str(body.get("name", "")).strip()
            brief = str(body.get("brief", body.get("summary", ""))).strip()
            if not name or len(name) > 160:
                raise ValueError("Project name must contain 1–160 characters")
            if len(brief.encode("utf-8")) > 1_000_000:
                raise ValueError("Project brief exceeds the 1 MB limit")
            project_id = db.new_id()
            source = None
            if brief:
                source = ingestion.persist_source(project_id, "project-brief.md", brief.encode("utf-8"))
            connection = db.connect()
            try:
                with db.transaction(connection):
                    connection.execute("INSERT INTO projects(id,name,summary,status,analysis_state,created_at,updated_at) VALUES(?,?,?,'active','not_started',?,?)", (project_id, name, brief[:4000], db.now(), db.now()))
                    if source:
                        _insert_source(connection, source, project_id)
                    append_event(connection, project_id, "project.created", "project", project_id, {"name": name, "brief_sha256": source["sha256"] if source else ""}, source["sha256"] if source else "", "", "1")
                    projects.snapshot_project(connection, project_id)
                created = _project_detail(connection, project_id)
            except Exception:
                if source:
                    _storage_file(source["storage_path"]).unlink(missing_ok=True)
                raise
            finally:
                connection.close()
            self._send_json(201, {"project": created})
            return
        match = re.fullmatch(r"/api/projects/([0-9a-f-]{36})", route)
        if match and method == "GET":
            connection = db.connect()
            try:
                self._send_json(200, {"project": _project_detail(connection, match.group(1))})
            finally:
                connection.close()
            return
        if match and method in {"PATCH", "PUT"}:
            body = _parse_json(self._read_body())
            allowed = {"name", "summary", "status"}
            if not body or set(body) - allowed:
                raise ValueError("Project update supports name, summary, and status")
            name = str(body.get("name", "")).strip() if "name" in body else None
            summary = str(body.get("summary", "")) if "summary" in body else None
            status = body.get("status")
            if name is not None and (not name or len(name) > 160):
                raise ValueError("Project name must contain 1–160 characters")
            if summary is not None and len(summary) > 10_000:
                raise ValueError("Project summary exceeds 10,000 characters")
            if status is not None and status not in {"active", "paused", "archived"}:
                raise ValueError("Project status must be active, paused, or archived")
            connection = db.connect()
            try:
                with db.transaction(connection):
                    current = _require_project(connection, match.group(1))
                    values = {"name": name if name is not None else current["name"], "summary": summary if summary is not None else current["summary"], "status": status if status is not None else current["status"]}
                    connection.execute("UPDATE projects SET name=?,summary=?,status=?,updated_at=? WHERE id=?", (values["name"], values["summary"], values["status"], db.now(), match.group(1)))
                    append_event(connection, match.group(1), "project.updated", "project", match.group(1), {"changed_fields": sorted(body)}, sha256(db.dump(body)), current["status"], values["status"])
                    projects.snapshot_project(connection, match.group(1))
                self._send_json(200, {"project": _project_detail(connection, match.group(1))})
            finally:
                connection.close()
            return
        match = re.fullmatch(r"/api/projects/([0-9a-f-]{36})/sources", route)
        if match and method == "POST":
            project_id = match.group(1)
            filename = query.get("filename", [self.headers.get("X-Filename", "upload")])[0]
            filename = urllib.parse.unquote(filename)
            raw = self._read_body(MAX_UPLOAD_BYTES)
            if not raw:
                raise ValueError("Uploaded file is empty")
            connection = db.connect()
            try:
                _require_project(connection, project_id)
            finally:
                connection.close()
            source = ingestion.persist_source(project_id, filename, raw)
            connection = db.connect()
            try:
                with db.transaction(connection):
                    _insert_source(connection, source, project_id)
                    append_event(connection, project_id, "source.added", "source", source["id"], {"filename": source["filename"], "size_bytes": source["size_bytes"], "source_kind": source["source_kind"], "inspected_status": source["inspected_status"]}, source["sha256"], "", "1")
                    projects.snapshot_project(connection, project_id)
                self._send_json(201, {"source": _public_source(connection.execute("SELECT * FROM project_sources WHERE id=?", (source["id"],)).fetchone())})
            except Exception:
                _storage_file(source["storage_path"]).unlink(missing_ok=True)
                raise
            finally:
                connection.close()
            return
        match = re.fullmatch(r"/api/projects/([0-9a-f-]{36})/analysis-preview", route)
        if match and method == "POST":
            body = _parse_json(self._read_body())
            connection = db.connect()
            try:
                _require_project(connection, match.group(1))
                provider = _parse_provider_for_call(connection, str(body.get("provider_id", "")))
                source_ids = body.get("source_ids", [])
                if not isinstance(source_ids, list) or not source_ids:
                    raise ValueError("Select at least one source for remote analysis")
                ids = list(dict.fromkeys(str(item) for item in source_ids))
                if len(ids) > 200:
                    raise ValueError("Select no more than 200 sources for remote analysis")
                placeholders = ",".join("?" for _ in ids)
                fetched = connection.execute(f"SELECT id,filename,sha256,extracted_text FROM project_sources WHERE project_id=? AND id IN ({placeholders})", (match.group(1), *ids)).fetchall()
                by_id = {row["id"]: row for row in fetched}
                if len(by_id) != len(ids):
                    raise ValueError("The source selection contains a file outside this project")
                rows = [by_id[source_id] for source_id in ids]
                model_id = str(body.get("model_id") or provider.get("default_model", "")).strip()
                request = providers.prepare_analysis_request(provider, model_id, [{"id": row["id"], "filename": row["filename"], "sha256": row["sha256"], "text": row["extracted_text"]} for row in rows])
                preview = {"provider_id": provider["id"], "provider": provider["name"], "endpoint": request["url"], "model_id": model_id, "source_ids": ids, "sources": [{"id": row["id"], "filename": row["filename"], "sha256": row["sha256"], "characters": len(row["extracted_text"]), "text": row["extracted_text"]} for row in rows], "payload_hash": request["payload_hash"], "request_body": request["body"], "notice": "No network request has been made. The listed source text and prompt are shown so you can approve or cancel transmission."}
                self._send_json(200, {"preview": preview})
            finally:
                connection.close()
            return
        match = re.fullmatch(r"/api/projects/([0-9a-f-]{36})/analyze", route)
        if match and method == "POST":
            body = _parse_json(self._read_body())
            project_id = match.group(1)
            kind = str(body.get("kind", "deterministic"))
            if kind not in {"deterministic", "provider"}:
                raise ValueError("Analysis kind must be deterministic or provider")
            params: dict[str, Any] = {}
            job_kind = "deterministic_analysis"
            if kind == "deterministic":
                requested_catalog = body.get("catalog")
                if requested_catalog not in (None, ""):
                    if not isinstance(requested_catalog, str):
                        raise ValueError("Catalog must be a string id or null")
                    selected_catalog, _catalog_warnings = find_catalog(requested_catalog)
                    if selected_catalog is None:
                        raise ValueError(f"Unknown or invalid catalog {requested_catalog!r}; choose an id from GET /api/catalogs")
                    params["catalog"] = selected_catalog["id"]
                    params["catalog_name"] = selected_catalog["name"]
            if kind == "provider":
                if body.get("confirm_transmission") is not True:
                    raise ValueError("Explicitly approve the exact remote transmission preview before starting analysis")
                params = {"provider_id": str(body.get("provider_id", "")), "model_id": str(body.get("model_id", "")), "source_ids": body.get("source_ids", []), "preview_hash": str(body.get("preview_hash", ""))}
                if not params["provider_id"] or not params["preview_hash"]:
                    raise ValueError("Provider, model, source selection, and preview hash are required")
                job_kind = "provider_analysis"
            connection = db.connect()
            try:
                with db.transaction(connection):
                    _require_project(connection, project_id)
                    job = create_job_record(connection, project_id, job_kind, params)
                    connection.execute("UPDATE projects SET analysis_state='queued',updated_at=? WHERE id=?", (db.now(), project_id))
                    append_event(connection, project_id, "analysis.started", "job", job["id"], {"kind": kind, "provider_id": params.get("provider_id", ""), "source_ids": params.get("source_ids", []), "catalog": params.get("catalog"), "catalog_name": params.get("catalog_name", "Generic built-in" if kind == "deterministic" else "")})
                submit_job(job["id"])
            finally:
                connection.close()
            self._send_json(202, {"job": _job_view(job)})
            return
        match = re.fullmatch(r"/api/projects/([0-9a-f-]{36})/validate-sources", route)
        if match and method == "POST":
            connection = db.connect()
            try:
                project_id = match.group(1)
                _require_project(connection, project_id)
                source_rows = connection.execute("SELECT * FROM project_sources WHERE project_id=? ORDER BY filename", (project_id,)).fetchall()
                results = []
                for source in source_rows:
                    suffix = Path(source["filename"]).suffix.lower()
                    if suffix in {".json", ".yaml", ".yml"}:
                        result = validation.validate_structured_file(source["filename"], source["extracted_text"])
                        result["environment"] = {"source_id": source["id"], "source_sha256": source["sha256"], "mode": "static validation only"}
                        results.append(result)
                if not results:
                    raise ValueError("No JSON or YAML project sources were found to validate")
                with db.transaction(connection):
                    run = validation.record_validation(connection, project_id, results, name="Static validation of project sources", environment={"execution": "none", "source": "local files"})
                self._send_json(201, {"run": run})
            finally:
                connection.close()
            return
        match = re.fullmatch(r"/api/projects/([0-9a-f-]{36})/validation", route)
        if match and method == "POST":
            body = _parse_json(self._read_body())
            results = body.get("results", [])
            if not isinstance(results, list) or len(results) > 1000:
                raise ValueError("Validation results must be a list of at most 1,000 records")
            connection = db.connect()
            try:
                with db.transaction(connection):
                    _require_project(connection, match.group(1))
                    component_id = body.get("component_id") or None
                    if component_id:
                        component = connection.execute("SELECT project_id FROM components WHERE id=?", (component_id,)).fetchone()
                        if not component or component["project_id"] != match.group(1):
                            raise ValueError("Validation component must belong to this project")
                    run = validation.record_validation(connection, match.group(1), results, component_id, str(body.get("name", "Imported validation evidence")), body.get("environment", {}), "user-reported")
                self._send_json(201, {"run": run})
            finally:
                connection.close()
            return
        match = re.fullmatch(r"/api/projects/([0-9a-f-]{36})/exports", route)
        if match and method == "POST":
            options = _parse_json(self._read_body())
            connection = db.connect()
            try:
                with db.transaction(connection):
                    _require_project(connection, match.group(1))
                    result = exports.create_project_export(connection, match.group(1), options)
                    append_event(connection, match.group(1), "project.export_created", "export", result["id"], {"include_sources": bool(options.get("include_sources")), "source_ids": options.get("source_ids", []), "include_tasks": bool(options.get("include_tasks", True)), "file_count": result["file_count"]}, result["sha256"], "", "created")
                self._send_json(201, {"export": result})
            finally:
                connection.close()
            return
        match = re.fullmatch(r"/api/projects/([0-9a-f-]{36})/backup", route)
        if match and method == "POST":
            connection = db.connect()
            try:
                _require_project(connection, match.group(1))
                running = connection.execute("SELECT COUNT(*) FROM jobs WHERE status IN ('queued','running')").fetchone()[0]
                if running:
                    raise ValueError("Wait for running jobs to finish before creating a backup")
                result = backups.create_backup(connection)
                with db.transaction(connection):
                    append_event(connection, match.group(1), "project.backup_created", "backup", Path(result["path"]).name, {"size_bytes": result["size_bytes"], "sha256": result["sha256"]}, result["sha256"], "", "created")
                self._send_json(201, {"backup": {"filename": Path(result["path"]).name, "size_bytes": result["size_bytes"], "sha256": result["sha256"], "created_at": result["manifest"]["created_at"]}})
            finally:
                connection.close()
            return
        match = re.fullmatch(r"/api/projects/([0-9a-f-]{36})/audit/verify", route)
        if match and method == "GET":
            connection = db.connect()
            try:
                _require_project(connection, match.group(1))
                self._send_json(200, {"audit": verify_chain(connection, match.group(1))})
            finally:
                connection.close()
            return
        match = re.fullmatch(r"/api/projects/([0-9a-f-]{36})/versions", route)
        if match and method == "GET":
            connection = db.connect()
            try:
                _require_project(connection, match.group(1))
                versions = _rows(connection, "SELECT id,version,content_hash,previous_version_id,created_at FROM project_versions WHERE project_id=? ORDER BY version DESC", (match.group(1),))
                self._send_json(200, {"versions": versions})
            finally:
                connection.close()
            return
        match = re.fullmatch(r"/api/projects/([0-9a-f-]{36})/versions/([0-9a-f-]{36})", route)
        if match and method == "GET":
            connection = db.connect()
            try:
                row = connection.execute("SELECT * FROM project_versions WHERE id=? AND project_id=?", (match.group(2), match.group(1))).fetchone()
                if not row:
                    raise HTTPProblem(404, "Project version not found")
                version = dict(row)
                version["snapshot"] = db.load(version.pop("snapshot_json"), {})
                self._send_json(200, {"version": version})
            finally:
                connection.close()
            return
        match = re.fullmatch(r"/api/projects/([0-9a-f-]{36})/dependencies/layers", route)
        if match and method == "GET":
            connection = db.connect()
            try:
                _require_project(connection, match.group(1))
                components = _rows(connection, "SELECT id,component_key,name,status FROM components WHERE project_id=?", (match.group(1),))
                edges = _rows(connection, "SELECT * FROM component_dependencies WHERE project_id=?", (match.group(1),))
                self._send_json(200, {"layers": dependencies.topological_layers(components, edges), "graph": dependencies.analyze_graph(components, edges)})
            finally:
                connection.close()
            return
        match = re.fullmatch(r"/api/projects/([0-9a-f-]{36})/proposals", route)
        if match and method == "GET":
            connection = db.connect()
            try:
                _require_project(connection, match.group(1))
                self._send_json(200, {"proposals": _rows(connection, "SELECT id,provider_id,model_id,source_selection_hash,response_hash,status,created_at,reviewed_at FROM analysis_proposals WHERE project_id=? ORDER BY created_at DESC", (match.group(1),))})
            finally:
                connection.close()
            return
        if method == "GET" and route == "/api/providers":
            connection = db.connect()
            try:
                items = [_provider_with_models(connection, row) for row in connection.execute("SELECT * FROM providers ORDER BY name")]
                self._send_json(200, {"providers": items})
            finally:
                connection.close()
            return
        if method == "POST" and route == "/api/providers":
            body = _parse_json(self._read_body())
            connection = db.connect()
            secret_ref = ""
            try:
                with db.transaction(connection):
                    provider = _create_provider(connection, body)
                    secret_ref = connection.execute("SELECT secret_ref FROM providers WHERE id=?", (provider["id"],)).fetchone()[0] or ""
                    append_event_for_all(connection, "provider.created", provider["id"], {"name": provider["name"], "kind": provider["kind"], "endpoint": provider["endpoint"], "has_secret": provider["has_secret"]})
                self._send_json(201, {"provider": provider})
            except Exception:
                if secret_ref:
                    delete_secret(data_dir(), secret_ref)
                raise
            finally:
                connection.close()
            return
        match = re.fullmatch(r"/api/providers/([0-9a-f-]{36})", route)
        if match and method in {"PATCH", "PUT"}:
            body = _parse_json(self._read_body())
            connection = db.connect()
            new_secret = ""
            old_secret = ""
            try:
                with db.transaction(connection):
                    old_secret = (connection.execute("SELECT secret_ref FROM providers WHERE id=?", (match.group(1),)).fetchone() or {"secret_ref": ""})["secret_ref"] or ""
                    provider = _update_provider(connection, match.group(1), body)
                    new_secret = connection.execute("SELECT secret_ref FROM providers WHERE id=?", (match.group(1),)).fetchone()[0] or ""
                    append_event_for_all(connection, "provider.updated", provider["id"], {"changed_fields": sorted(key for key in body if key != "api_key"), "secret_updated": "api_key" in body})
                if old_secret and old_secret != new_secret:
                    delete_secret(data_dir(), old_secret)
                self._send_json(200, {"provider": provider})
            except Exception:
                if new_secret and new_secret != old_secret:
                    delete_secret(data_dir(), new_secret)
                raise
            finally:
                connection.close()
            return
        if match and method == "DELETE":
            connection = db.connect()
            try:
                with db.transaction(connection):
                    row = _require_provider(connection, match.group(1))
                    secret_ref = row["secret_ref"] or ""
                    connection.execute("DELETE FROM providers WHERE id=?", (match.group(1),))
                    append_event_for_all(connection, "provider.deleted", match.group(1), {"name": row["name"], "kind": row["kind"]})
                if secret_ref:
                    delete_secret(data_dir(), secret_ref)
                self._send_json(200, {"deleted": True})
            finally:
                connection.close()
            return
        match = re.fullmatch(r"/api/providers/([0-9a-f-]{36})/discover", route)
        if match and method == "POST":
            connection = db.connect()
            try:
                provider = _parse_provider_for_call(connection, match.group(1))
                discovered = providers.discover_models(provider)
                with db.transaction(connection):
                    for item in discovered:
                        connection.execute("INSERT INTO provider_models(id,provider_id,model_id,display_name,capabilities_json,max_context,last_discovered_at,created_at) VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(provider_id,model_id) DO UPDATE SET display_name=excluded.display_name,capabilities_json=excluded.capabilities_json,max_context=excluded.max_context,last_discovered_at=excluded.last_discovered_at", (db.new_id(), provider["id"], item["model_id"], item["model_id"], db.dump(item.get("capabilities", [])), item.get("max_context"), db.now(), db.now()))
                self._send_json(200, {"models": providers.list_models(connection, provider["id"])})
            finally:
                connection.close()
            return
        match = re.fullmatch(r"/api/providers/([0-9a-f-]{36})/test", route)
        if match and method == "POST":
            body = _parse_json(self._read_body())
            connection = db.connect()
            try:
                provider = _parse_provider_for_call(connection, match.group(1))
                result = providers.test_provider(provider, body.get("model_id"))
                with db.transaction(connection):
                    connection.execute("UPDATE providers SET last_test_at=?,last_test_status=? WHERE id=?", (db.now(), "ok" if result["ok"] else "failed", provider["id"]))
                self._send_json(200, {"test": result})
            finally:
                connection.close()
            return
        match = re.fullmatch(r"/api/providers/([0-9a-f-]{36})/models", route)
        if match and method == "GET":
            connection = db.connect()
            try:
                _require_provider(connection, match.group(1))
                self._send_json(200, {"models": providers.list_models(connection, match.group(1))})
            finally:
                connection.close()
            return
        match = re.fullmatch(r"/api/sources/([0-9a-f-]{36})", route)
        if match and method == "GET":
            connection = db.connect()
            try:
                row = connection.execute("SELECT * FROM project_sources WHERE id=?", (match.group(1),)).fetchone()
                if not row:
                    raise HTTPProblem(404, "Source not found")
                source = dict(row)
                source["inventory"] = db.load(source.pop("inventory_json"), {})
                source.pop("storage_path", None)
                source.pop("extracted_text", None)
                self._send_json(200, {"source": source, "text": row["extracted_text"]})
            finally:
                connection.close()
            return
        if match and method in {"PATCH", "PUT"}:
            body = _parse_json(self._read_body())
            if set(body) != {"export_approved"} or not isinstance(body["export_approved"], bool):
                raise ValueError("Only the explicit source export-approval flag can be changed")
            connection = db.connect()
            try:
                with db.transaction(connection):
                    row = connection.execute("SELECT project_id,filename,sha256,export_approved FROM project_sources WHERE id=?", (match.group(1),)).fetchone()
                    if not row:
                        raise HTTPProblem(404, "Source not found")
                    status = int(body["export_approved"])
                    connection.execute("UPDATE project_sources SET export_approved=? WHERE id=?", (status, match.group(1)))
                    if status:
                        connection.execute("INSERT INTO approvals(id,project_id,object_type,object_id,action,approved_by,note,content_hash,created_at) VALUES(?,?,?,?,?,?,?,?,?)", (db.new_id(), row["project_id"], "source", match.group(1), "approved", "user", "Approved original source for inclusion in project exports", row["sha256"], db.now()))
                    append_event(connection, row["project_id"], "source.export_approval_changed", "source", match.group(1), {"approved": bool(status), "filename": row["filename"]}, row["sha256"], str(row["export_approved"]), str(status))
                self._send_json(200, {"source": _public_source(connection.execute("SELECT * FROM project_sources WHERE id=?", (match.group(1),)).fetchone())})
            finally:
                connection.close()
            return
        match = re.fullmatch(r"/api/sources/([0-9a-f-]{36})/download", route)
        if match and method == "GET":
            connection = db.connect()
            try:
                row = connection.execute("SELECT filename,media_type,sha256,storage_path FROM project_sources WHERE id=?", (match.group(1),)).fetchone()
                if not row:
                    raise HTTPProblem(404, "Source not found")
                path = _storage_file(row["storage_path"])
                payload = path.read_bytes()
                if sha256(payload) != row["sha256"]:
                    raise ValueError("Source integrity check failed")
                self._send(200, payload, row["media_type"], f'attachment; filename="{safe_filename(row["filename"])}"')
            finally:
                connection.close()
            return
        match = re.fullmatch(r"/api/tasks/([0-9a-f-]{36})", route)
        if match and method == "GET":
            connection = db.connect()
            try:
                row = connection.execute("SELECT * FROM tasks WHERE id=?", (match.group(1),)).fetchone()
                if not row:
                    raise HTTPProblem(404, "Task not found")
                task_record = dict(row)
                task_record["prompt_integrity"] = sha256(task_record["prompt"])
                self._send_json(200, {"task": task_record})
            finally:
                connection.close()
            return
        match = re.fullmatch(r"/api/jobs/([0-9a-f-]{36})", route)
        if match and method == "GET":
            connection = db.connect()
            try:
                row = connection.execute("SELECT * FROM jobs WHERE id=?", (match.group(1),)).fetchone()
                if not row:
                    raise HTTPProblem(404, "Job not found")
                self._send_json(200, {"job": _job_view(row)})
            finally:
                connection.close()
            return
        match = re.fullmatch(r"/api/jobs/([0-9a-f-]{36})", route)
        if match and method == "POST":
            body = _parse_json(self._read_body())
            if body.get("action") != "cancel":
                raise ValueError("Supported job action is cancel")
            connection = db.connect()
            try:
                with db.transaction(connection):
                    job = cancel_job(connection, match.group(1))
                self._send_json(200, {"job": _job_view(job)})
            finally:
                connection.close()
            return
        match = re.fullmatch(r"/api/jobs/([0-9a-f-]{36})/proposal", route)
        if match and method == "GET":
            connection = db.connect()
            try:
                row = connection.execute("SELECT result_json FROM jobs WHERE id=? AND kind='provider_analysis'", (match.group(1),)).fetchone()
                if not row:
                    raise HTTPProblem(404, "Provider analysis job not found")
                result = db.load(row["result_json"], {})
                self._send_json(200, {"proposal": result.get("proposal", {})})
            finally:
                connection.close()
            return
        match = re.fullmatch(r"/api/proposals/([0-9a-f-]{36})", route)
        if match and method == "GET":
            connection = db.connect()
            try:
                proposal = analysis_ai.load_proposal(connection, match.group(1))
                self._send_json(200, {"proposal": proposal})
            finally:
                connection.close()
            return
        match = re.fullmatch(r"/api/proposals/([0-9a-f-]{36})/accept", route)
        if match and method == "POST":
            _parse_json(self._read_body())
            connection = db.connect()
            try:
                with db.transaction(connection):
                    result = analysis_ai.accept_proposal(connection, match.group(1))
                self._send_json(200, {"result": result})
            finally:
                connection.close()
            return
        match = re.fullmatch(r"/api/proposals/([0-9a-f-]{36})/reject", route)
        if match and method == "POST":
            body = _parse_json(self._read_body())
            connection = db.connect()
            try:
                with db.transaction(connection):
                    proposal = connection.execute("SELECT * FROM analysis_proposals WHERE id=?", (match.group(1),)).fetchone()
                    if not proposal:
                        raise HTTPProblem(404, "Analysis proposal not found")
                    if proposal["status"] != "pending":
                        raise ValueError("Only a pending proposal can be rejected")
                    connection.execute("UPDATE analysis_proposals SET status='rejected',reviewed_at=? WHERE id=?", (db.now(), match.group(1)))
                    append_event(connection, proposal["project_id"], "analysis.proposal_rejected", "analysis_proposal", match.group(1), {"note": str(body.get("note", ""))[:1000]}, proposal["response_hash"], "pending", "rejected")
                self._send_json(200, {"rejected": True})
            finally:
                connection.close()
            return
        match = re.fullmatch(r"/api/components/([0-9a-f-]{36})", route)
        if match and method in {"PATCH", "PUT"}:
            body = _parse_json(self._read_body())
            connection = db.connect()
            try:
                with db.transaction(connection):
                    component_row = connection.execute("SELECT project_id FROM components WHERE id=?", (match.group(1),)).fetchone()
                    if not component_row:
                        raise HTTPProblem(404, "Component not found")
                    updated, spec = projects.update_component(connection, match.group(1), body)
                    if spec:
                        projects.snapshot_project(connection, component_row["project_id"])
                updated = _public_component(updated)
                updated["latest_specification"] = dict(spec) if spec else None
                self._send_json(200, {"component": updated})
            finally:
                connection.close()
            return
        match = re.fullmatch(r"/api/components/([0-9a-f-]{36})/specifications", route)
        if match and method == "POST":
            body = _parse_json(self._read_body())
            connection = db.connect()
            try:
                with db.transaction(connection):
                    component = connection.execute("SELECT project_id FROM components WHERE id=?", (match.group(1),)).fetchone()
                    if not component:
                        raise HTTPProblem(404, "Component not found")
                    spec = specifications.create_specification(connection, match.group(1), "user", body.get("content"))
                    projects.snapshot_project(connection, component["project_id"])
                self._send_json(201, {"specification": {**spec, "content": db.load(spec["content_json"], {})}})
            finally:
                connection.close()
            return
        match = re.fullmatch(r"/api/specifications/([0-9a-f-]{36})/approve", route)
        if match and method == "POST":
            body = _parse_json(self._read_body())
            connection = db.connect()
            try:
                with db.transaction(connection):
                    spec = specifications.approve_specification(connection, match.group(1))
                    row = connection.execute("SELECT project_id FROM components WHERE id=?", (spec["component_id"],)).fetchone()
                    projects.snapshot_project(connection, row["project_id"])
                self._send_json(200, {"specification": {**spec, "content": db.load(spec["content_json"], {})}})
            finally:
                connection.close()
            return
        match = re.fullmatch(r"/api/requirements/([0-9a-f-]{36})", route)
        if match and method in {"PATCH", "PUT"}:
            body = _parse_json(self._read_body())
            connection = db.connect()
            try:
                with db.transaction(connection):
                    req = connection.execute("SELECT project_id FROM requirements WHERE id=?", (match.group(1),)).fetchone()
                    if not req:
                        raise HTTPProblem(404, "Requirement not found")
                    updated = projects.edit_requirement(connection, match.group(1), body)
                    projects.snapshot_project(connection, req["project_id"])
                self._send_json(200, {"requirement": _public_requirement(updated)})
            finally:
                connection.close()
            return
        match = re.fullmatch(r"/api/components/([0-9a-f-]{36})/dependencies", route)
        if match and method == "POST":
            body = _parse_json(self._read_body())
            dependency_id = str(body.get("dependency_id", ""))
            edge_type = str(body.get("edge_type", "prerequisite"))
            if edge_type not in ALLOWED_DEPENDENCY_TYPES:
                raise ValueError("Unknown dependency type")
            connection = db.connect()
            try:
                with db.transaction(connection):
                    component = connection.execute("SELECT * FROM components WHERE id=?", (match.group(1),)).fetchone()
                    dependency = connection.execute("SELECT * FROM components WHERE id=?", (dependency_id,)).fetchone()
                    if not component or not dependency or component["project_id"] != dependency["project_id"]:
                        raise ValueError("Both components must belong to the same project")
                    current_edges = _rows(connection, "SELECT * FROM component_dependencies WHERE project_id=?", (component["project_id"],))
                    same_project_components = _rows(connection, "SELECT id,component_key,name,status FROM components WHERE project_id=?", (component["project_id"],))
                    dependencies.ensure_no_cycle(same_project_components, current_edges, component["id"], dependency["id"])
                    edge_id = db.new_id()
                    connection.execute("INSERT INTO component_dependencies(id,project_id,component_id,dependency_component_id,edge_type,rationale,confidence,approved,created_at) VALUES(?,?,?,?,?,?,?,0,?)", (edge_id, component["project_id"], component["id"], dependency["id"], edge_type, str(body.get("rationale", ""))[:2000], str(body.get("confidence", "medium")), db.now()))
                    append_event(connection, component["project_id"], "dependency.proposed", "dependency", edge_id, {"component_id": component["id"], "dependency_component_id": dependency["id"], "edge_type": edge_type}, "", "", "proposed")
                    projects.snapshot_project(connection, component["project_id"])
                self._send_json(201, {"dependency": dict(connection.execute("SELECT * FROM component_dependencies WHERE id=?", (edge_id,)).fetchone())})
            finally:
                connection.close()
            return
        match = re.fullmatch(r"/api/dependencies/([0-9a-f-]{36})", route)
        if match and method == "PATCH":
            body = _parse_json(self._read_body())
            if set(body) != {"approved"} or not isinstance(body["approved"], bool):
                raise ValueError("Dependency approval requires an explicit boolean")
            connection = db.connect()
            try:
                with db.transaction(connection):
                    edge = connection.execute("SELECT * FROM component_dependencies WHERE id=?", (match.group(1),)).fetchone()
                    if not edge:
                        raise HTTPProblem(404, "Dependency not found")
                    components = _rows(connection, "SELECT id,component_key,name,status FROM components WHERE project_id=?", (edge["project_id"],))
                    edges = _rows(connection, "SELECT * FROM component_dependencies WHERE project_id=? AND id<>?", (edge["project_id"], edge["id"]))
                    if body["approved"]:
                        dependencies.ensure_no_cycle(components, edges, edge["component_id"], edge["dependency_component_id"])
                    connection.execute("UPDATE component_dependencies SET approved=? WHERE id=?", (int(body["approved"]), edge["id"]))
                    append_event(connection, edge["project_id"], "dependency.reviewed", "dependency", edge["id"], {"approved": body["approved"]}, "", str(edge["approved"]), str(int(body["approved"])))
                    projects.snapshot_project(connection, edge["project_id"])
                self._send_json(200, {"dependency": dict(connection.execute("SELECT * FROM component_dependencies WHERE id=?", (match.group(1),)).fetchone())})
            finally:
                connection.close()
            return
        match = re.fullmatch(r"/api/components/([0-9a-f-]{36})/tasks", route)
        if match and method == "POST":
            body = _parse_json(self._read_body())
            connection = db.connect()
            try:
                with db.transaction(connection):
                    component = connection.execute("SELECT * FROM components WHERE id=?", (match.group(1),)).fetchone()
                    if not component:
                        raise HTTPProblem(404, "Component not found")
                    task_record = tasks.create_task(connection, match.group(1), str(body.get("profile", "general-coding-assistant")), str(body.get("provider_id", "")), str(body.get("model_id", "")))
                    projects.snapshot_project(connection, component["project_id"])
                task_record["prompt_integrity"] = sha256(task_record["prompt"])
                self._send_json(201, {"task": task_record})
            finally:
                connection.close()
            return
        match = re.fullmatch(r"/api/tasks/([0-9a-f-]{36})/approve", route)
        if match and method == "POST":
            body = _parse_json(self._read_body())
            connection = db.connect()
            try:
                with db.transaction(connection):
                    task_record = tasks.approve_task(connection, match.group(1), str(body.get("note", "")))
                    projects.snapshot_project(connection, task_record["project_id"])
                self._send_json(200, {"task": task_record})
            finally:
                connection.close()
            return
        match = re.fullmatch(r"/api/tasks/([0-9a-f-]{36})/export", route)
        if match and method == "POST":
            _parse_json(self._read_body())
            connection = db.connect()
            try:
                with db.transaction(connection):
                    task_record = tasks.export_task(connection, match.group(1))
                    projects.snapshot_project(connection, task_record["project_id"])
                filename = safe_filename(task_record["title"].replace("—", "-") + ".md")
                self._send(200, task_record["prompt"].encode("utf-8"), "text/markdown; charset=utf-8", f'attachment; filename="{filename}"')
            finally:
                connection.close()
            return
        match = re.fullmatch(r"/api/tasks/([0-9a-f-]{36})/results", route)
        if match and method == "POST":
            body = _parse_json(self._read_body())
            connection = db.connect()
            try:
                with db.transaction(connection):
                    result = tasks.import_result(connection, match.group(1), str(body.get("name", "Imported result")), str(body.get("content", "")), str(body.get("kind", "implementation_note")), str(body.get("notes", "")))
                    task_row = connection.execute("SELECT project_id FROM tasks WHERE id=?", (match.group(1),)).fetchone()
                    projects.snapshot_project(connection, task_row["project_id"])
                self._send_json(201, {"deliverable": result})
            finally:
                connection.close()
            return
        match = re.fullmatch(r"/api/deliverables/([0-9a-f-]{36})", route)
        if match and method == "GET":
            connection = db.connect()
            try:
                row = connection.execute("SELECT * FROM task_deliverables WHERE id=?", (match.group(1),)).fetchone()
                if not row:
                    raise HTTPProblem(404, "Deliverable not found")
                self._send_json(200, {"deliverable": dict(row)})
            finally:
                connection.close()
            return
        match = re.fullmatch(r"/api/deliverables/([0-9a-f-]{36})/review", route)
        if match and method == "POST":
            body = _parse_json(self._read_body())
            if not isinstance(body.get("accept"), bool):
                raise ValueError("Review action requires an accept boolean")
            connection = db.connect()
            try:
                with db.transaction(connection):
                    row = connection.execute("SELECT c.project_id FROM task_deliverables d JOIN components c ON c.id=d.component_id WHERE d.id=?", (match.group(1),)).fetchone()
                    if not row:
                        raise HTTPProblem(404, "Deliverable not found")
                    result = tasks.review_deliverable(connection, match.group(1), body["accept"], str(body.get("note", "")))
                    projects.snapshot_project(connection, row["project_id"])
                self._send_json(200, {"deliverable": result})
            finally:
                connection.close()
            return
        match = re.fullmatch(r"/api/components/([0-9a-f-]{36})/manual-verification", route)
        if match and method == "POST":
            body = _parse_json(self._read_body())
            content = str(body.get("evidence", "")).strip()
            if len(content) < 8 or len(content) > 10_000:
                raise ValueError("Manual verification evidence must contain 8–10,000 characters")
            connection = db.connect()
            try:
                with db.transaction(connection):
                    component = connection.execute("SELECT * FROM components WHERE id=?", (match.group(1),)).fetchone()
                    if not component:
                        raise HTTPProblem(404, "Component not found")
                    result = tasks.import_manual_verification(connection, component["id"], str(body.get("name", "Manual verification")), content, str(body.get("notes", "")))
                    projects.snapshot_project(connection, component["project_id"])
                self._send_json(201, {"deliverable": result})
            finally:
                connection.close()
            return
        match = re.fullmatch(r"/api/search", route)
        if match and method == "GET":
            term = (query.get("q", [""])[0] or "").strip()[:200]
            if len(term) < 2:
                self._send_json(200, {"results": []})
                return
            pattern = f"%{term}%"
            connection = db.connect()
            try:
                results = []
                for row in connection.execute("SELECT id,name,summary,status FROM projects WHERE name LIKE ? OR summary LIKE ? LIMIT 50", (pattern, pattern)):
                    results.append({"type": "project", "id": row["id"], "project_id": row["id"], "title": row["name"], "excerpt": row["summary"][:240]})
                for row in connection.execute("SELECT r.id,r.project_id,r.requirement_key,r.description FROM requirements r JOIN projects p ON p.id=r.project_id WHERE r.requirement_key LIKE ? OR r.description LIKE ? LIMIT 100", (pattern, pattern)):
                    results.append({"type": "requirement", "id": row["id"], "project_id": row["project_id"], "title": row["requirement_key"], "excerpt": row["description"][:240]})
                for row in connection.execute("SELECT c.id,c.project_id,c.component_key,c.name,c.purpose FROM components c JOIN projects p ON p.id=c.project_id WHERE c.name LIKE ? OR c.purpose LIKE ? LIMIT 100", (pattern, pattern)):
                    results.append({"type": "component", "id": row["id"], "project_id": row["project_id"], "title": row["component_key"] + " · " + row["name"], "excerpt": row["purpose"][:240]})
                self._send_json(200, {"results": results[:150]})
            finally:
                connection.close()
            return
        if method == "GET" and route == "/api/settings":
            connection = db.connect()
            try:
                result = {row["key"]: db.load(row["value_json"], {}) for row in connection.execute("SELECT key,value_json FROM settings")}
                self._send_json(200, {"settings": result})
            finally:
                connection.close()
            return
        if method in {"PATCH", "PUT"} and route == "/api/settings":
            body = _parse_json(self._read_body())
            if set(body) - {"privacy", "defaults", "sandbox"}:
                raise ValueError("Settings update contains unsupported keys")
            connection = db.connect()
            try:
                with db.transaction(connection):
                    for key, value in body.items():
                        if not isinstance(value, dict):
                            raise ValueError("Each settings value must be an object")
                        existing = connection.execute("SELECT value_json FROM settings WHERE key=?", (key,)).fetchone()
                        merged = {**(db.load(existing[0], {}) if existing else {}), **value}
                        if key == "privacy":
                            merged["telemetry"] = False
                            merged["analytics"] = False
                            merged["remote_transmission"] = "explicit_approval"
                        if key == "defaults" and merged.get("theme") not in {"dark", "light", "system"}:
                            raise ValueError("Theme must be dark, light, or system")
                        connection.execute("INSERT INTO settings(key,value_json,updated_at) VALUES(?,?,?) ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json,updated_at=excluded.updated_at", (key, db.dump(merged), db.now()))
                self._send_json(200, {"settings": {row["key"]: db.load(row["value_json"], {}) for row in connection.execute("SELECT key,value_json FROM settings")}})
            finally:
                connection.close()
            return
        match = re.fullmatch(r"/api/exports/([0-9a-f-]{36})/download", route)
        if match and method == "GET":
            connection = db.connect()
            try:
                row = connection.execute("SELECT * FROM exports WHERE id=?", (match.group(1),)).fetchone()
                if not row:
                    raise HTTPProblem(404, "Export not found")
                path = _storage_file(row["file_path"])
                payload = path.read_bytes()
                name = f"tasksplit-export-{match.group(1)[:8]}.zip"
                self._send(200, payload, "application/zip", f'attachment; filename="{name}"')
            finally:
                connection.close()
            return
        match = re.fullmatch(r"/api/backups/([A-Za-z0-9T._-]+\.zip)/download", route)
        if match and method == "GET":
            name = safe_filename(match.group(1))
            path = ensure_within(data_dir() / "backups", data_dir() / "backups" / name)
            if not path.is_file():
                raise HTTPProblem(404, "Backup not found")
            self._send(200, path.read_bytes(), "application/zip", f'attachment; filename="{name}"')
            return
        if method == "POST" and route == "/api/backups/restore":
            if self.headers.get("X-Confirm-Restore") != "RESTORE":
                raise HTTPProblem(400, "Type RESTORE in the confirmation dialog before replacing local data")
            raw = self._read_body(300 * 1024 * 1024)
            connection = db.connect()
            try:
                if connection.execute("SELECT COUNT(*) FROM jobs WHERE status IN ('queued','running')").fetchone()[0]:
                    raise ValueError("Wait for background work to finish before restoring a backup")
            finally:
                connection.close()
            # Preserve the current state first so a failed or mistaken restore is recoverable.
            current = db.connect()
            try:
                pre_restore = backups.create_backup(current)
            finally:
                current.close()
            result = backups.restore_backup(raw)
            self._send_json(200, {"restored": True, "files": result["file_count"], "backup_before_restore": Path(pre_restore["path"]).name})
            return
        raise HTTPProblem(404, "API route not found")


def append_event_for_all(connection: sqlite3.Connection, action: str, object_id: str, payload: dict[str, Any]) -> None:
    for row in connection.execute("SELECT id FROM projects WHERE status<>'archived'"):
        append_event(connection, row["id"], action, "provider", object_id, payload)


def create_server(address: str | None = None, listen_port: int | None = None) -> ThreadingHTTPServer:
    db.init_db()
    recover_interrupted_jobs()
    return ThreadingHTTPServer((address or host(), port() if listen_port is None else listen_port), TaskSplitHandler)


def main() -> None:
    server = create_server()
    address, listen_port = server.server_address[:2]
    print(f"TaskSplit Studio {APP_VERSION} listening on http://{address}:{listen_port}", flush=True)
    print(f"Local data directory: {data_dir()}", flush=True)
    try:
        server.serve_forever(poll_interval=0.4)
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
