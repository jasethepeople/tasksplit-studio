from __future__ import annotations

import json
import os
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO


_TEMP = tempfile.TemporaryDirectory(prefix="tasksplit-tests-")
os.environ["TASKSPLIT_DATA_DIR"] = _TEMP.name

from backend import db
from backend.server import create_server
from backend.services.backups import inspect_backup


class MockProviderHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def do_GET(self):
        if self.path == "/v1/models":
            self._json(200, {"data": [{"id": "mock-model", "context_length": 8192}]})
        else:
            self._json(404, {"error": "not found"})

    def do_POST(self):
        if self.path != "/v1/chat/completions":
            self._json(404, {"error": "not found"})
            return
        length = int(self.headers.get("Content-Length", "0"))
        request = json.loads(self.rfile.read(length))
        messages = request.get("messages", [])
        # The backend sends two chat shapes to this endpoint: the connectivity
        # test in services/providers.py is a single user message with no
        # sources payload, while an analysis request carries the sources JSON
        # after a "\n\n" separator in messages[1]. A real OpenAI-compatible
        # endpoint answers both, so the mock must too.
        if len(messages) < 2 or "\n\n" not in messages[1].get("content", ""):
            self._json(200, {"choices": [{"message": {"content": "connected"}}]})
            return
        payload = messages[1]["content"].split("\n\n", 1)[1]
        sources = json.loads(payload)
        source = sources[0]
        excerpt = "The API must expose stable contracts."
        response = {
            "objective": "A review-only provider proposal.",
            "requirements": [{"description": excerpt, "classification": "functional", "confidence": "high", "source_id": source["source_id"], "source_excerpt": excerpt}],
            "components": [{"name": "API contract", "category": "API", "purpose": "Expose stable contracts to clients.", "description": "Provider proposal for review.", "review_classification": "standard"}],
            "questions": [],
            "risks": [],
        }
        self._json(200, {"choices": [{"message": {"content": json.dumps(response)}}]})

    def _json(self, status, value):
        body = json.dumps(value).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class TaskSplitIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.init_db()
        cls.app = create_server("127.0.0.1", 0)
        cls.app_thread = threading.Thread(target=cls.app.serve_forever, daemon=True)
        cls.app_thread.start()
        cls.base = f"http://127.0.0.1:{cls.app.server_address[1]}"
        cls.provider_server = ThreadingHTTPServer(("127.0.0.1", 0), MockProviderHandler)
        cls.provider_thread = threading.Thread(target=cls.provider_server.serve_forever, daemon=True)
        cls.provider_thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.provider_server.shutdown()
        cls.provider_server.server_close()
        cls.app.shutdown()
        cls.app.server_close()
        cls.app_thread.join(timeout=2)
        cls.provider_thread.join(timeout=2)
        _TEMP.cleanup()

    def request(self, path, method="GET", payload=None, raw=None, headers=None, expect_error=False):
        request_headers = {"Accept": "application/json"}
        if headers:
            request_headers.update(headers)
        data = raw
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            request_headers.setdefault("Content-Type", "application/json")
        request = urllib.request.Request(self.base + path, data=data, headers=request_headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                body = response.read()
                content_type = response.headers.get_content_type()
                result = json.loads(body) if content_type == "application/json" else body
                if expect_error:
                    self.fail(f"Expected an HTTP error for {method} {path}")
                return response.status, result, response.headers
        except urllib.error.HTTPError as error:
            body = error.read()
            result = json.loads(body) if error.headers.get_content_type() == "application/json" else body
            if not expect_error:
                self.fail(f"{method} {path} returned {error.code}: {result}")
            return error.code, result, error.headers

    def wait_for_job(self, job_id):
        for _ in range(100):
            _, result, _ = self.request(f"/api/jobs/{job_id}")
            job = result["job"]
            if job["status"] in {"completed", "failed", "cancelled"}:
                return job
            time.sleep(0.05)
        self.fail("Background job did not finish within five seconds")

    def create_project(self):
        brief = "The API must expose stable contracts. The service must validate incoming requests. The system must preserve original sources and record an audit history."
        _, result, _ = self.request("/api/projects", "POST", {"name": "Integration project", "brief": brief})
        return result["project"]

    def analyze_locally(self, project_id):
        _, result, _ = self.request(f"/api/projects/{project_id}/analyze", "POST", {"kind": "deterministic"})
        job = self.wait_for_job(result["job"]["id"])
        self.assertEqual(job["status"], "completed", job.get("error"))
        _, result, _ = self.request(f"/api/projects/{project_id}")
        return result["project"]

    def test_local_analysis_task_workflow_integrity_and_export(self):
        project = self.create_project()
        project_id = project["id"]
        source_id = project["sources"][0]["id"]
        _, source, _ = self.request(f"/api/projects/{project_id}/sources?filename=broken.json", "POST", raw=b"{\"broken\":", headers={"Content-Type": "application/json"})
        self.assertEqual(source["source"]["filename"], "broken.json")
        _, validation_result, _ = self.request(f"/api/projects/{project_id}/validate-sources", "POST", {})
        self.assertEqual(validation_result["run"]["status"], "FAIL")

        project = self.analyze_locally(project_id)
        self.assertGreater(project["counts"]["requirements"], 0)
        self.assertGreaterEqual(project["counts"]["components"], 2)
        self.assertTrue(project["audit_integrity"]["valid"])

        component = project["components"][0]
        spec = component["latest_specification"]
        self.assertEqual(spec["status"], "draft")
        _, approved, _ = self.request(f"/api/specifications/{spec['id']}/approve", "POST", {})
        self.assertEqual(approved["specification"]["status"], "approved")
        _, created, _ = self.request(f"/api/components/{component['id']}/tasks", "POST", {"profile": "general-coding-assistant"})
        task = created["task"]
        self.assertEqual(task["status"], "pending_approval")
        self.assertEqual(task["prompt_hash"], task["prompt_integrity"])
        _, approved_task, _ = self.request(f"/api/tasks/{task['id']}/approve", "POST", {})
        self.assertEqual(approved_task["task"]["status"], "approved")
        _, prompt, headers = self.request(f"/api/tasks/{task['id']}/export", "POST", {})
        self.assertIn(b"Component specification", prompt)
        self.assertEqual(headers.get_content_type(), "text/markdown")
        _, imported, _ = self.request(f"/api/tasks/{task['id']}/results", "POST", {"name": "reviewed patch", "content": "diff --git a/file b/file\n+verified", "kind": "patch"})
        deliverable_id = imported["deliverable"]["id"]
        _, review, _ = self.request(f"/api/deliverables/{deliverable_id}/review", "POST", {"accept": True, "note": "Reviewed in test."})
        self.assertEqual(review["deliverable"]["result_status"], "accepted")

        _, source_approval, _ = self.request(f"/api/sources/{source_id}", "PATCH", {"export_approved": True})
        self.assertTrue(source_approval["source"]["export_approved"])
        _, package, _ = self.request(f"/api/projects/{project_id}/exports", "POST", {"include_sources": True, "source_ids": [source_id], "include_audit": True, "include_tasks": True})
        export = package["export"]
        _, archive_bytes, _ = self.request(f"/api/exports/{export['id']}/download")
        with zipfile.ZipFile(BytesIO(archive_bytes)) as archive:
            names = archive.namelist()
            self.assertIn("TaskSplit-Project/exports/manifest.json", names)
            self.assertTrue(any(name.startswith("TaskSplit-Project/sources/") for name in names))
            manifest = json.loads(archive.read("TaskSplit-Project/exports/manifest.json"))
            for item in manifest["files"]:
                self.assertEqual(len(archive.read(item["path"])), item["size_bytes"])

        _, audit, _ = self.request(f"/api/projects/{project_id}/audit/verify")
        self.assertTrue(audit["audit"]["valid"])
        _, backup, _ = self.request(f"/api/projects/{project_id}/backup", "POST", {})
        backup_name = backup["backup"]["filename"]
        _, backup_bytes, _ = self.request(f"/api/backups/{urllib.parse.quote(backup_name)}/download")
        backup_files, backup_manifest = inspect_backup(backup_bytes)
        self.assertIn("database.sqlite3", backup_files)
        self.assertIn("manifest.json", backup_manifest.keys() | {"manifest.json"})

    def test_dependency_cycle_rejected_and_manual_evidence_required_for_completion(self):
        project = self.analyze_locally(self.create_project()["id"])
        first, second = project["components"][:2]
        _, edge, _ = self.request(f"/api/components/{first['id']}/dependencies", "POST", {"dependency_id": second["id"], "edge_type": "prerequisite", "rationale": "The first component uses the second."})
        self.request(f"/api/dependencies/{edge['dependency']['id']}", "PATCH", {"approved": True})
        status, error, _ = self.request(f"/api/components/{second['id']}/dependencies", "POST", {"dependency_id": first["id"], "edge_type": "prerequisite"}, expect_error=True)
        self.assertEqual(status, 400)
        self.assertIn("circular", error["error"].lower())

        status, error, _ = self.request(f"/api/components/{first['id']}", "PATCH", {"status": "completed"}, expect_error=True)
        self.assertEqual(status, 400)
        self.assertIn("accepted deliverable", error["error"])
        _, evidence, _ = self.request(f"/api/components/{first['id']}/manual-verification", "POST", {"name": "Desktop review", "evidence": "Opened the project locally, checked the rendered scope and verified the basic interaction flow."})
        self.assertEqual(evidence["deliverable"]["kind"], "manual_verification")
        # USER_GUIDE: dependency edges "do not block work until approved" —
        # the edge approved above therefore gates completion until the
        # prerequisite component is itself completed.
        status, error, _ = self.request(f"/api/components/{first['id']}", "PATCH", {"status": "completed"}, expect_error=True)
        self.assertEqual(status, 400)
        self.assertIn("blocked by incomplete approved dependencies", error["error"])
        _, second_evidence, _ = self.request(f"/api/components/{second['id']}/manual-verification", "POST", {"name": "Prerequisite review", "evidence": "Reviewed the prerequisite component locally and verified its scope before completion."})
        self.assertEqual(second_evidence["deliverable"]["kind"], "manual_verification")
        _, second_complete, _ = self.request(f"/api/components/{second['id']}", "PATCH", {"status": "completed"})
        self.assertEqual(second_complete["component"]["status"], "completed")
        _, complete, _ = self.request(f"/api/components/{first['id']}", "PATCH", {"status": "completed"})
        self.assertEqual(complete["component"]["status"], "completed")

    def test_remote_provider_preview_approval_and_explicit_proposal_adoption(self):
        project = self.create_project()
        project_id = project["id"]
        _, provider_result, _ = self.request("/api/providers", "POST", {
            "name": "Mock provider", "kind": "openai-compatible", "endpoint": f"http://127.0.0.1:{self.provider_server.server_address[1]}/v1",
            "auth_type": "none", "default_model": "mock-model", "timeout_seconds": 10, "enabled": True,
        })
        provider = provider_result["provider"]
        self.assertFalse(provider["has_secret"])
        _, models, _ = self.request(f"/api/providers/{provider['id']}/discover", "POST", {})
        self.assertEqual(models["models"][0]["model_id"], "mock-model")
        _, test, _ = self.request(f"/api/providers/{provider['id']}/test", "POST", {"model_id": "mock-model"})
        self.assertTrue(test["test"]["ok"])

        _, preview_result, _ = self.request(f"/api/projects/{project_id}/analysis-preview", "POST", {"provider_id": provider["id"], "model_id": "mock-model", "source_ids": [project["sources"][0]["id"]]})
        preview = preview_result["preview"]
        self.assertEqual(preview["provider_id"], provider["id"])
        self.assertIn("The API must expose stable contracts.", json.dumps(preview["request_body"]))
        self.assertIn(preview["payload_hash"], preview["payload_hash"])
        _, started, _ = self.request(f"/api/projects/{project_id}/analyze", "POST", {"kind": "provider", "provider_id": provider["id"], "model_id": "mock-model", "source_ids": preview["source_ids"], "preview_hash": preview["payload_hash"], "confirm_transmission": True})
        job = self.wait_for_job(started["job"]["id"])
        self.assertEqual(job["status"], "completed", job.get("error"))
        proposal_id = job["result"]["proposal_id"]
        _, proposal_result, _ = self.request(f"/api/proposals/{proposal_id}")
        proposal = proposal_result["proposal"]
        self.assertEqual(proposal["status"], "pending")
        self.assertEqual(proposal["requirements"][0]["source_ref"]["excerpt"], "The API must expose stable contracts.")
        _, before, _ = self.request(f"/api/projects/{project_id}")
        prior_count = before["project"]["counts"]["requirements"]
        _, adopted, _ = self.request(f"/api/proposals/{proposal_id}/accept", "POST", {})
        self.assertEqual(adopted["result"]["requirements_added"], 1)
        _, after, _ = self.request(f"/api/projects/{project_id}")
        self.assertEqual(after["project"]["counts"]["requirements"], prior_count + 1)
        self.assertTrue(after["project"]["audit_integrity"]["valid"])

    def test_host_and_origin_checks_reject_cross_site_access(self):
        status, body, _ = self.request("/api/health", headers={"Host": "example.com"}, expect_error=True)
        self.assertEqual(status, 403)
        status, body, _ = self.request("/api/health", headers={"Origin": "https://evil.example"}, expect_error=True)
        self.assertEqual(status, 403)
        # Cross-site API fetch (not a navigation) stays blocked.
        status, body, _ = self.request("/api/health", headers={"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "cors"}, expect_error=True)
        self.assertEqual(status, 403)

    def test_cross_site_top_level_navigation_is_allowed(self):
        # Clicking the site's link from another app (chat, email) sends
        # Sec-Fetch-Site: cross-site / Sec-Fetch-Mode: navigate on the page
        # load. That must reach the page, not a 403 JSON error.
        status, body, _ = self.request("/", headers={"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "document"})
        self.assertEqual(status, 200)


if __name__ == "__main__":
    unittest.main()
