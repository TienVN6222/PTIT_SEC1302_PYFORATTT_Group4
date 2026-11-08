"""Regression tests for the combined demo + live event pipeline."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from run_demo import make_pod, make_audit_exec, run_demo
from watcher import DetectionPipeline


class MergePipelineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.pipe = DetectionPipeline(self.tmp.name, allowed_exec_users=("lab-admin",),
                                      execution_mode="OFFLINE_SIMULATION", show_alerts=False)

    def test_audit_event_allowlisted_still_logged(self):
        self.assertIsNone(self.pipe.process_audit_event(make_audit_exec("p", "lab-admin")))
        self.assertEqual(self.pipe.audit_events, 1)
        self.assertEqual(self.pipe.alert_count, 0)

    def test_audit_event_rejected_still_logged(self):
        self.assertIsNone(self.pipe.process_audit_event(make_audit_exec("p", "x", code=403)))
        self.assertEqual(self.pipe.audit_events, 1)
        self.assertEqual(self.pipe.alert_count, 0)

    def test_duplicate_audit_stages_log_once(self):
        ev = make_audit_exec("p", "x")
        self.pipe.process_audit_event(ev)
        second = dict(ev, stage="ResponseComplete")
        self.pipe.process_audit_event(second)
        self.assertEqual(self.pipe.audit_events, 1)
        self.assertEqual(self.pipe.by_rule["B3"], 1)

    def test_dangerous_pod_logged_from_same_pipeline(self):
        pod = make_pod("unsafe", kind="privileged")
        self.pipe.process_pod_event({"type": "ADDED", "object": pod})
        self.assertEqual(self.pipe.by_rule["B2"], 1)
        alerts = [json.loads(x) for x in (Path(self.tmp.name) / "alerts.jsonl").read_text().splitlines()]
        self.assertEqual(alerts[0]["execution_mode"], "OFFLINE_SIMULATION")

    def test_pod_delete_then_recreate_has_unique_alert_id(self):
        pod = make_pod("unsafe", kind="privileged")
        self.pipe.process_pod_event({"type": "ADDED", "object": pod})
        self.pipe.process_pod_event({"type": "DELETED", "object": pod})
        self.pipe.process_pod_event({"type": "ADDED", "object": pod})
        alerts = [json.loads(x) for x in (Path(self.tmp.name) / "alerts.jsonl").read_text().splitlines()]
        self.assertEqual(len(alerts), 2)
        self.assertNotEqual(alerts[0]["event_id"], alerts[1]["event_id"])

    def test_non_exec_audit_is_ignored(self):
        ev = make_audit_exec("p", "x")
        ev["objectRef"]["subresource"] = "status"
        ev["requestURI"] = "/api/v1/namespaces/backend/pods/p/status"
        self.pipe.process_audit_event(ev)
        self.assertEqual(self.pipe.audit_events, 0)

    def test_k8s_events_are_written_without_alerts(self):
        self.pipe.process_k8s_event({"type": "ADDED", "object": {
            "metadata": {"namespace": "backend"}, "involvedObject": {"name": "p"}, "reason": "Started"}})
        self.assertEqual(self.pipe.k8s_events, 1)
        self.assertEqual(self.pipe.alert_count, 0)

    def test_demo_runs_from_project(self):
        with contextlib.redirect_stdout(io.StringIO()):
            ok, folder = run_demo(output_dir=self.tmp.name, delay=0, verbose=False)
        self.assertTrue(ok)
        a = json.loads((folder / "acceptance.json").read_text(encoding="utf8"))
        self.assertEqual(a["counts"]["events_written"], 7)
        self.assertEqual(a["counts"]["alerts"], 3)
        self.assertEqual(a["counts"]["b2_alerts"], 2)
        self.assertEqual(a["counts"]["b3_alerts"], 1)
        self.assertTrue(a["passed"])


if __name__ == "__main__":
    unittest.main()
