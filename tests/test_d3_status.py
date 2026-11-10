"""Offline tests: GET collection is mocked and runtime files are temporary."""
import json
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from ui.cluster_status import _read_namespace, collect_pods, load_snapshot, save_snapshot


class D3StatusTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.path = Path(self.temporary.name) / "pods.json"
        self.data = {
            "schema_version": "1.0", "execution_mode": "LIVE",
            "observed_at": datetime.now(timezone.utc).isoformat(),
            "context": "mock-only", "namespaces": ["frontend", "backend"],
            "pods": [], "errors": [],
        }

    def fake_pod(self, namespace):
        return {
            "metadata": {"name": "demo", "namespace": namespace, "uid": "mock-uid", "labels": {"serving": "true"}},
            "spec": {"containers": [{"name": "web", "env": [{"name": "TOKEN", "value": "do-not-store"}]}]},
            "status": {"phase": "Running", "conditions": [{"type": "Ready", "status": "True"}], "containerStatuses": [{"ready": True}]},
        }

    def test_missing_and_invalid_snapshots_remain_distinct(self):
        self.assertFalse(load_snapshot(self.path, "pods")["file_exists"])
        self.path.write_text("{broken", encoding="utf-8")
        result = load_snapshot(self.path, "pods")
        self.assertTrue(result["file_exists"])
        self.assertIsNotNone(result["error"])
        self.assertIsNone(result["data"])

    def test_modes_and_timezone_are_required(self):
        for changes in [{"execution_mode": "UNKNOWN"}, {"observed_at": "2026-11-10T01:00:00"}, {"schema_version": "2.0"}]:
            with self.subTest(changes=changes):
                save_snapshot(self.path, {**self.data, **changes})
                self.assertIsNotNone(load_snapshot(self.path, "pods")["error"])

    def test_old_live_snapshot_is_marked_stale(self):
        self.data["observed_at"] = (datetime.now(timezone.utc) - timedelta(minutes=3)).isoformat()
        save_snapshot(self.path, self.data)
        result = load_snapshot(self.path, "pods")
        self.assertTrue(result["stale"])
        self.assertGreaterEqual(result["age_seconds"], 180)
        self.assertEqual(result["data"]["observed_at"], self.data["observed_at"])

    def test_replay_is_not_promoted_to_live_or_refreshed(self):
        self.data.update(execution_mode="REPLAY", observed_at="2026-01-01T00:00:00Z")
        save_snapshot(self.path, self.data)
        result = load_snapshot(self.path, "pods")
        self.assertEqual(result["data"]["execution_mode"], "REPLAY")
        self.assertFalse(result["stale"])
        self.assertEqual(result["data"]["observed_at"], "2026-01-01T00:00:00Z")

    def test_future_timestamp_reports_clock_skew(self):
        self.data["observed_at"] = (datetime.now(timezone.utc) + timedelta(minutes=3)).isoformat()
        save_snapshot(self.path, self.data)
        self.assertTrue(load_snapshot(self.path, "pods")["clock_skew"])

    def test_collector_queries_only_two_namespaces_and_omits_pod_specs(self):
        calls = []
        def runner(namespace, context):
            calls.append((namespace, context))
            return {"items": [self.fake_pod(namespace)]}
        result = collect_pods("mock-only", runner=runner)
        self.assertEqual(calls, [("frontend", "mock-only"), ("backend", "mock-only")])
        self.assertEqual(len(result["pods"]), 2)
        self.assertEqual(result["pods"][0]["ready"], "1/1")
        self.assertTrue(result["pods"][0]["pod_ready"])
        self.assertNotIn("do-not-store", json.dumps(result))
        self.assertEqual(result["errors"], [])

    def test_failed_namespace_is_not_reported_as_empty_success(self):
        def runner(namespace, context):
            if namespace == "backend":
                raise RuntimeError("mock timeout")
            return {"items": []}
        result = collect_pods("mock-only", runner=runner)
        self.assertEqual(result["namespaces"], ["frontend"])
        self.assertEqual(result["errors"], [{"namespace": "backend", "message": "mock timeout"}])

    def test_replaced_namespace_identity_is_rejected(self):
        result = collect_pods("mock-only", runner=lambda ns, context: {"items": [self.fake_pod("wrong")]})
        self.assertEqual(result["pods"], [])
        self.assertEqual(len(result["errors"]), 2)

    def test_explicit_context_is_required(self):
        with self.assertRaises(ValueError):
            collect_pods("", runner=lambda *args: self.fail("must not call runner"))

    def test_kubectl_command_uses_get_and_no_shell(self):
        with patch("ui.cluster_status.subprocess.run", return_value=SimpleNamespace(stdout='{"items":[]}')) as run:
            self.assertEqual(_read_namespace("backend", "mock-only"), {"items": []})
        self.assertEqual(run.call_args.args[0], ["kubectl", "--context", "mock-only", "--request-timeout=10s", "get", "pods", "-n", "backend", "-o", "json"])
        self.assertFalse(run.call_args.kwargs.get("shell", False))
        self.assertEqual(run.call_args.kwargs["timeout"], 20)

    def test_kubectl_timeout_is_a_collection_error(self):
        with patch("ui.cluster_status.subprocess.run", side_effect=subprocess.TimeoutExpired("kubectl", 20)):
            with self.assertRaisesRegex(RuntimeError, "unknown"):
                _read_namespace("backend", "mock-only")

    def test_unknown_connectivity_result_is_preserved(self):
        report = {
            "schema_version": "1.0", "execution_mode": "REPLAY", "observed_at": self.data["observed_at"],
            "checks": [{"name": "mock", "source": "frontend/demo", "target": "backend", "expected": "blocked", "observed": "timeout", "result": "UNKNOWN", "checked_at": self.data["observed_at"]}],
        }
        save_snapshot(self.path, report)
        result = load_snapshot(self.path, "checks")
        self.assertIsNone(result["error"])
        self.assertEqual(result["data"]["checks"][0]["result"], "UNKNOWN")

    def test_atomic_snapshot_replacement_and_windows_bom(self):
        save_snapshot(self.path, self.data)
        self.path.write_text(self.path.read_text(encoding="utf-8"), encoding="utf-8-sig")
        self.assertIsNone(load_snapshot(self.path, "pods")["error"])
        save_snapshot(self.path, {**self.data, "context": "next"})
        self.assertEqual(load_snapshot(self.path, "pods")["data"]["context"], "next")
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])


if __name__ == "__main__":
    unittest.main()
