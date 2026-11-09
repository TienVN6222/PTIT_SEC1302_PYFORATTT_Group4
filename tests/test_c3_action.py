"""OFFLINE ONLY: a fake API and temporary files, never a live cluster."""
import copy
import json
import tempfile
import unittest
from pathlib import Path

from responder.quarantine_action import quarantine_pod


class FakeKubectl:
    def __init__(self, root):
        self.root = Path(root)
        self.calls = []
        self.patch_error = None
        self.change_version = False
        self.change_uid = False
        self.pod = {
            "metadata": {
                "name": "backend-api-demo", "namespace": "backend",
                "uid": "00000000-0000-4000-8000-000000000001",
                "resourceVersion": "42",
                "labels": {"app": "backend-api", "serving": "true", "team": "group4"},
            },
            "status": {"phase": "Running"},
        }

    def __call__(self, arguments, context):
        self.calls.append(arguments[0])
        if context != "kind-pyattt":
            raise RuntimeError("Unexpected test context")
        if arguments[0] == "get":
            return json.dumps(self.pod)
        if arguments[0] != "patch":
            raise AssertionError("Unexpected command in fake API")

        # The code must save its snapshot before it reaches PATCH.
        files = list((self.root / "snapshots").glob("*.json"))
        if len(files) != 1:
            raise AssertionError("Expected a saved snapshot before PATCH")
        if self.patch_error:
            raise self.patch_error
        if self.change_version:
            self.pod["metadata"]["resourceVersion"] = "99"
        if self.change_uid:
            self.pod["metadata"]["uid"] = "00000000-0000-4000-8000-000000000002"

        operations = json.loads(arguments[-1])
        for operation in operations[:2]:
            key = operation["path"].split("/")[-1]
            if self.pod["metadata"][key] != operation["value"]:
                raise RuntimeError("JSON Patch test failed in fake API")
        self.pod["metadata"]["labels"] = operations[2]["value"]
        self.pod["metadata"]["resourceVersion"] = "43"
        return json.dumps(self.pod)


class QuarantineActionTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.api = FakeKubectl(self.root)

    def execute(self, apply=False):
        return quarantine_pod(
            "backend", "backend-api-demo", "kind-pyattt",
            apply=apply, incident_id="test-incident-001",
            runtime_dir=self.root, runner=self.api,
        )

    def history(self):
        return [json.loads(line) for line in
                (self.root / "incidents.jsonl").read_text(encoding="utf-8").splitlines()]

    def test_dry_run_only_reads(self):
        before = copy.deepcopy(self.api.pod)
        result = self.execute()
        self.assertEqual(result["status"], "planned")
        self.assertEqual(result["execution_mode"], "dry_run")
        self.assertEqual(self.api.calls, ["get"])
        self.assertEqual(self.api.pod, before)
        self.assertFalse((self.root / "snapshots").exists())
        self.assertEqual(len(self.history()), 1)

    def test_apply_preserves_original_snapshot_and_other_labels(self):
        result = self.execute(apply=True)
        self.assertEqual(result["status"], "succeeded")
        self.assertEqual(self.api.calls, ["get", "patch"])
        labels = self.api.pod["metadata"]["labels"]
        self.assertEqual(labels["serving"], "false")
        self.assertEqual(labels["quarantine"], "true")
        self.assertEqual(labels["app"], "backend-api")
        self.assertEqual(labels["team"], "group4")
        self.assertEqual(self.api.pod["status"]["phase"], "Running")
        saved = json.loads(Path(result["snapshot_path"]).read_text(encoding="utf-8"))
        self.assertEqual(saved["labels_before"]["serving"], "true")
        self.assertEqual([row["status"] for row in self.history()], ["pending", "succeeded"])

    def test_repeat_is_skipped_without_replacing_snapshot(self):
        first = self.execute(apply=True)
        snapshot = Path(first["snapshot_path"])
        original_bytes = snapshot.read_bytes()
        second = self.execute(apply=True)
        self.assertEqual(second["status"], "skipped")
        self.assertEqual(self.api.calls.count("patch"), 1)
        self.assertEqual(len(list((self.root / "snapshots").glob("*.json"))), 1)
        self.assertEqual(snapshot.read_bytes(), original_bytes)

    def test_rejected_patch_is_logged_as_failed(self):
        self.api.patch_error = RuntimeError("Forbidden (fake API)")
        result = self.execute(apply=True)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(self.history()[-1]["status"], "failed")
        self.assertEqual(self.api.pod["metadata"]["labels"]["serving"], "true")

    def test_timeout_is_unknown_not_success(self):
        self.api.patch_error = TimeoutError("Timeout (fake API)")
        result = self.execute(apply=True)
        self.assertEqual(result["status"], "unknown")
        self.assertEqual(self.history()[-1]["status"], "unknown")

    def test_concurrent_change_fails_guard(self):
        self.api.change_version = True
        result = self.execute(apply=True)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(self.api.pod["metadata"]["labels"]["serving"], "true")

    def test_non_boolean_apply_is_rejected(self):
        with self.assertRaises(ValueError):
            self.execute(apply="false")
        self.assertEqual(self.api.calls, [])

    def test_replaced_pod_fails_uid_guard(self):
        self.api.change_uid = True
        result = self.execute(apply=True)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(self.api.pod["metadata"]["labels"]["serving"], "true")

    def test_empty_identity_is_rejected_before_patch(self):
        self.api.pod["metadata"]["uid"] = ""
        with self.assertRaises(ValueError):
            self.execute(apply=True)
        self.assertEqual(self.api.calls, ["get"])


if __name__ == "__main__":
    unittest.main()
