"""Tests for responder.py using a fake Kubernetes API (no cluster needed).
Run:  python -m unittest test_responder -v
"""
import unittest
from types import SimpleNamespace as NS

import responder
from responder import Responder, ANNOTATION_PREV


class FakeApps:
    """Mimics the two AppsV1Api calls the responder uses."""

    def __init__(self, replicas=2, fail=False):
        self.replicas = replicas
        self.annotations = {}
        self.fail = fail
        self.patches = []

    def read_namespaced_deployment(self, name, ns, **kw):
        if self.fail:
            raise RuntimeError("403 Forbidden")
        return NS(
            metadata=NS(annotations=dict(self.annotations) or None),
            spec=NS(replicas=self.replicas),
            status=NS(ready_replicas=self.replicas),
        )

    def patch_namespaced_deployment(self, name, ns, body, **kw):
        if self.fail:
            raise RuntimeError("403 Forbidden")
        self.patches.append((name, ns, body))
        for k, v in body.get("metadata", {}).get("annotations", {}).items():
            if v is None:
                self.annotations.pop(k, None)   # merge-patch: null deletes
            else:
                self.annotations[k] = v
        if "replicas" in body.get("spec", {}):
            self.replicas = body["spec"]["replicas"]


def make(demo=True, replicas=2, fail=False):
    apps = FakeApps(replicas, fail)
    return Responder(apps=apps, db_path=":memory:", demo_mode=demo), apps


class ResponderTests(unittest.TestCase):
    def test_high_alert_demo_on_pauses(self):
        r, apps = make(demo=True, replicas=3)
        out = r.handle_alert({"id": "A1", "severity": "high", "reason": "exec"})
        self.assertEqual(out["result"], "ok")
        self.assertEqual(apps.replicas, 0)
        self.assertEqual(apps.annotations[ANNOTATION_PREV], "3")

    def test_demo_off_is_dry_run(self):
        r, apps = make(demo=False, replicas=2)
        out = r.handle_alert({"id": "A2", "severity": "HIGH"})
        self.assertEqual(out["result"], "dry-run")
        self.assertEqual(apps.replicas, 2)
        self.assertEqual(apps.patches, [])

    def test_low_severity_ignored(self):
        r, apps = make()
        out = r.handle_alert({"id": "A3", "severity": "MEDIUM"})
        self.assertEqual(out["result"], "ignored")
        self.assertEqual(apps.replicas, 2)

    def test_other_workload_refused(self):
        r, apps = make()
        out = r.handle_alert({"id": "A4", "severity": "HIGH",
                              "namespace": "kube-system", "deployment": "coredns"})
        self.assertEqual(out["result"], "refused")
        self.assertEqual(apps.patches, [])

    def test_second_alert_does_not_overwrite_saved_replicas(self):
        r, apps = make(replicas=3)
        r.handle_alert({"id": "A5", "severity": "HIGH"})
        out = r.handle_alert({"id": "A6", "severity": "HIGH"})
        self.assertEqual(out["result"], "noop")
        self.assertEqual(apps.annotations[ANNOTATION_PREV], "3")
        r.recover()
        self.assertEqual(apps.replicas, 3)

    def test_recover_restores_and_clears_annotations(self):
        r, apps = make(replicas=2)
        r.handle_alert({"id": "A7", "severity": "HIGH"})
        out = r.recover()
        self.assertEqual(out["result"], "ok")
        self.assertEqual(apps.replicas, 2)
        self.assertEqual(apps.annotations, {})

    def test_recover_when_not_paused_is_noop(self):
        r, apps = make()
        self.assertEqual(r.recover()["result"], "noop")
        self.assertEqual(apps.patches, [])

    def test_api_error_is_logged_not_raised(self):
        r, _ = make(fail=True)
        out = r.handle_alert({"id": "A8", "severity": "HIGH"})
        self.assertEqual(out["result"], "error")
        self.assertIn("403", out["detail"])

    def test_history_records_everything_in_order(self):
        r, _ = make()
        r.handle_alert({"id": "A9", "severity": "HIGH"})
        r.recover()
        rows = r.history(10)
        self.assertEqual([x["action"] for x in rows], ["recover", "pause"])
        self.assertEqual(rows[1]["alert_id"], "A9")
        self.assertEqual(rows[1]["prev_replicas"], 2)

    def test_status(self):
        r, _ = make(replicas=2)
        self.assertFalse(r.status()["paused"])
        r.handle_alert({"id": "A10", "severity": "HIGH"})
        st = r.status()
        self.assertTrue(st["paused"])
        self.assertEqual(st["paused_from_replicas"], "2")


if __name__ == "__main__":
    unittest.main()
