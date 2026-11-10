"""Offline reader tests; all generated history stays in temporary directories."""
import json
import tempfile
import unittest
from pathlib import Path

from ui.incident_history import load_incidents


class IncidentHistoryTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.path = Path(self.temporary.name) / "incidents.jsonl"
        self.base = {
            "observed_at": "2026-11-10T01:00:00Z",
            "incident_id": "demo-1",
            "namespace": "backend",
            "pod": "backend-api-demo",
            "pod_uid": "demo-uid-1",
            "action": "quarantine_labels",
            "status": "pending",
            "execution_mode": "REPLAY",
        }

    def write_rows(self, *rows):
        self.path.write_text(
            "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
        )

    def test_missing_file_is_distinct_from_empty_file(self):
        self.assertFalse(load_incidents(self.path)["file_exists"])
        self.path.write_text("", encoding="utf-8")
        result = load_incidents(self.path)
        self.assertTrue(result["file_exists"])
        self.assertEqual(result["counts"], {})

    def test_pending_and_success_are_one_action(self):
        final = {**self.base, "status": "succeeded"}
        self.write_rows(self.base, final)
        result = load_incidents(self.path)
        self.assertEqual(len(result["records"]), 2)
        self.assertEqual(result["latest_actions"], [final])
        self.assertEqual(result["counts"], {"succeeded": 1})

    def test_different_pod_uids_do_not_merge(self):
        other = {**self.base, "pod_uid": "demo-uid-2"}
        self.write_rows(self.base, other)
        self.assertEqual(len(load_incidents(self.path)["latest_actions"]), 2)

    def test_different_actions_and_incidents_do_not_merge(self):
        other_action = {**self.base, "action": "restore_labels"}
        other_incident = {**self.base, "incident_id": "demo-2"}
        self.write_rows(self.base, other_action, other_incident)
        self.assertEqual(len(load_incidents(self.path)["latest_actions"]), 3)

    def test_invalid_rows_are_reported_and_reading_continues(self):
        lines = [json.dumps(self.base), "bad", "[]", "{}", "", json.dumps(self.base), '{"incident_id":']
        self.path.write_text("\n".join(lines), encoding="utf-8")
        result = load_incidents(self.path)
        self.assertEqual(result["invalid_lines"], [2, 3, 4, 7])
        self.assertEqual(len(result["records"]), 2)

    def test_windows_bom_is_supported(self):
        self.path.write_text(json.dumps(self.base) + "\n", encoding="utf-8-sig")
        self.assertEqual(load_incidents(self.path)["records"], [self.base])

    def test_limit_applies_to_valid_rows(self):
        final = {**self.base, "status": "unknown"}
        self.write_rows(self.base, final)
        result = load_incidents(self.path, limit=1)
        self.assertEqual(result["records"], [final])
        self.assertEqual(result["counts"], {"unknown": 1})

    def test_execution_mode_is_preserved_and_source_is_unchanged(self):
        row = {**self.base, "execution_mode": "dry_run", "status": "planned"}
        self.write_rows(row)
        before = self.path.read_bytes()
        result = load_incidents(self.path)
        self.assertEqual(result["latest_actions"][0]["execution_mode"], "dry_run")
        self.assertEqual(self.path.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
