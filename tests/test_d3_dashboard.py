"""HTTP integration tests against a small fake of the upstream dashboard."""
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from ui.d3_server import create_server
from ui.cluster_status import save_snapshot


FAKE_TEAM = '''from pathlib import Path
from http.server import BaseHTTPRequestHandler
import json
STATIC_DIR = Path(__file__).resolve().parent / "static"
def build_dashboard_data(output_dir):
    return {"mode": "REPLAY", "summary": {"alerts_loaded": 6}, "alerts": [], "events": []}
class DashboardHandler(BaseHTTPRequestHandler):
    def _send(self, status, content_type, body):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def do_GET(self):
        if self.path == "/api/data":
            self._send(200, "application/json", json.dumps(build_dashboard_data(self.server.output_dir)).encode())
        elif self.path == "/api/health":
            self._send(200, "application/json", b'{"status":"ok","read_only":true}')
        else:
            self._send(404, "text/plain", b"Not found")
    def do_POST(self):
        self._send(405, "text/plain", b"Read-only dashboard")
    def log_message(self, *args):
        pass
'''


class D3DashboardTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        root = Path(self.temporary.name)
        self.team = root / "team"
        static = self.team / "ui" / "static"
        static.mkdir(parents=True)
        self.source = self.team / "ui" / "server.py"
        self.source.write_text(FAKE_TEAM, encoding="utf-8")
        self.original_page = '<html><body><h1>B1-B5 + C1</h1><footer class="foot">Team</footer></body></html>'
        self.page = static / "index.html"
        self.page.write_text(self.original_page, encoding="utf-8")
        self.history = root / "history.jsonl"
        self.row = {
            "observed_at": "2026-11-10T01:00:00Z", "incident_id": "demo-1",
            "action": "quarantine_labels", "status": "pending", "execution_mode": "REPLAY",
            "namespace": "backend", "pod": "demo",
        }
        self.history.write_text(json.dumps(self.row) + "\n", encoding="utf-8")
        self.server = create_server(self.team, root / "output", self.history, port=0)
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        self.thread.start()
        self.addCleanup(self.stop_server)
        self.base = "http://127.0.0.1:" + str(self.server.server_port)

    def stop_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)

    def get_json(self, path):
        with urlopen(self.base + path, timeout=3) as response:
            return json.load(response)

    def test_team_endpoints_are_preserved(self):
        self.assertEqual(self.get_json("/api/data")["summary"]["alerts_loaded"], 6)
        self.assertTrue(self.get_json("/api/health")["read_only"])

    def test_page_adds_d3_and_keeps_team_html_unchanged(self):
        with urlopen(self.base + "/", timeout=3) as response:
            html = response.read().decode("utf-8")
        self.assertIn("B1-B5 + C1", html)
        self.assertIn('id="d3History"', html)
        self.assertIn('src="/d3/history.js"', html)
        self.assertEqual(self.page.read_text(encoding="utf-8"), self.original_page)
        self.assertEqual(self.source.read_text(encoding="utf-8"), FAKE_TEAM)

    def test_api_rereads_appended_history_and_counts_latest_action(self):
        self.assertEqual(self.get_json("/api/incidents")["counts"], {"pending": 1})
        with self.history.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps({**self.row, "status": "succeeded"}) + "\n")
        result = self.get_json("/api/incidents")
        self.assertEqual(len(result["records"]), 2)
        self.assertEqual(result["counts"], {"succeeded": 1})
        self.assertEqual(result["latest_actions"][0]["execution_mode"], "REPLAY")

    def test_missing_history_is_reported_without_breaking_team_api(self):
        self.history.unlink()
        self.assertFalse(self.get_json("/api/incidents")["file_exists"])
        self.assertEqual(self.get_json("/api/data")["mode"], "REPLAY")

    def test_unreadable_history_returns_error_not_empty_success(self):
        with self.assertLogs("duc-tri-d3", level="WARNING"), patch("ui.d3_server.load_incidents", side_effect=PermissionError("denied")):
            with self.assertRaises(HTTPError) as caught:
                self.get_json("/api/incidents")
        self.assertEqual(caught.exception.code, 500)
        caught.exception.close()

    def test_script_is_served_and_arbitrary_paths_are_rejected(self):
        with urlopen(self.base + "/d3/history.js", timeout=3) as response:
            self.assertIn("text/javascript", response.headers["Content-Type"])
            self.assertIn(b"textContent", response.read())
        with self.assertRaises(HTTPError) as caught:
            urlopen(self.base + "/d3/not-a-file", timeout=3)
        self.assertEqual(caught.exception.code, 404)
        caught.exception.close()

    def test_post_remains_rejected(self):
        request = Request(self.base + "/api/incidents", data=b"{}", method="POST")
        with self.assertRaises(HTTPError) as caught:
            urlopen(request, timeout=3)
        self.assertEqual(caught.exception.code, 405)
        caught.exception.close()

    def test_status_without_configuration_is_explicit(self):
        result = self.get_json("/api/status")
        self.assertFalse(result["pods"]["configured"])
        self.assertFalse(result["connectivity"]["configured"])
        self.assertIsNone(result["pods"]["data"])

    def test_status_sources_have_independent_modes(self):
        root = Path(self.temporary.name)
        pods_path, checks_path = root / "pods.json", root / "checks.json"
        pods = {
            "schema_version": "1.0", "execution_mode": "LIVE",
            "observed_at": "2026-11-10T01:00:00Z", "namespaces": [], "pods": [], "errors": [],
        }
        checks = {"schema_version": "1.0", "execution_mode": "REPLAY", "observed_at": "2026-11-10T01:00:00Z", "checks": []}
        save_snapshot(pods_path, pods)
        save_snapshot(checks_path, checks)
        self.server.pods_path = pods_path
        self.server.checks_path = checks_path
        result = self.get_json("/api/status")
        self.assertEqual(result["pods"]["data"]["execution_mode"], "LIVE")
        self.assertEqual(result["connectivity"]["data"]["execution_mode"], "REPLAY")

    def test_invalid_pod_report_does_not_hide_valid_checks(self):
        root = Path(self.temporary.name)
        pods_path, checks_path = root / "pods.json", root / "checks.json"
        pods_path.write_text("{incomplete", encoding="utf-8")
        checks = {"schema_version": "1.0", "execution_mode": "REPLAY", "observed_at": "2026-11-10T01:00:00Z", "checks": []}
        save_snapshot(checks_path, checks)
        self.server.pods_path = pods_path
        self.server.checks_path = checks_path
        result = self.get_json("/api/status")
        self.assertIsNotNone(result["pods"]["error"])
        self.assertEqual(result["connectivity"]["data"]["checks"], [])


if __name__ == "__main__":
    unittest.main()
