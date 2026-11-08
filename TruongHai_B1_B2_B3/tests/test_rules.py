import json
from pathlib import Path
import tempfile
import unittest

from engine.rules import detect_privileged_pod, detect_unauthorized_exec
from watcher import DetectionPipeline


def pod(*, name="backend-api", namespace="backend", spec=None, uid="pod-01"):
    return {
        "metadata": {"name": name, "namespace": namespace, "uid": uid},
        "spec": spec or {"containers": [{"name": "web", "image": "nginx"}]},
    }


def audit(*, namespace="backend", pod_name="backend-api", user="attacker", code=101,
          stage="ResponseComplete", interactive=True, audit_id="audit-01"):
    return {
        "auditID": audit_id,
        "stage": stage,
        "verb": "create",
        "requestURI": f"/api/v1/namespaces/{namespace}/pods/{pod_name}/exec?command=sh&stdin={'true' if interactive else 'false'}&tty={'true' if interactive else 'false'}",
        "objectRef": {"resource": "pods", "subresource": "exec", "namespace": namespace, "name": pod_name},
        "user": {"username": user},
        "responseStatus": {"code": code},
        "stageTimestamp": "2026-11-05T00:00:00Z",
    }


class RuleTests(unittest.TestCase):
    def test_privileged_container(self):
        p = pod(spec={"containers": [{"name": "api", "securityContext": {"privileged": True}}]})
        result = detect_privileged_pod(p)
        self.assertEqual(result["rule_id"], "B2")
        self.assertIn("privileged=true", result["reason"])

    def test_init_container_privileged(self):
        p = pod(spec={"initContainers": [{"name": "init", "securityContext": {"privileged": True}}]})
        self.assertIsNotNone(detect_privileged_pod(p))

    def test_ephemeral_container_privileged(self):
        p = pod(spec={"ephemeralContainers": [{"name": "debug", "securityContext": {"privileged": True}}]})
        self.assertIsNotNone(detect_privileged_pod(p))

    def test_docker_sock_hostpath(self):
        p = pod(spec={"volumes": [{"name": "sock", "hostPath": {"path": "/var/run/docker.sock"}}]})
        self.assertIsNotNone(detect_privileged_pod(p))

    def test_etc_subdirectory_hostpath(self):
        p = pod(spec={"volumes": [{"name": "config", "hostPath": {"path": "/etc/kubernetes"}}]})
        self.assertIsNotNone(detect_privileged_pod(p))

    def test_no_false_positive_etc_suffix(self):
        p = pod(spec={"volumes": [{"name": "config", "hostPath": {"path": "/etc-backup"}}]})
        self.assertIsNone(detect_privileged_pod(p))

    def test_benign_pod(self):
        self.assertIsNone(detect_privileged_pod(pod()))

    def test_string_privileged_false_not_true(self):
        p = pod(spec={"containers": [{"securityContext": {"privileged": "false"}}]})
        self.assertIsNone(detect_privileged_pod(p))

    def test_interactive_success(self):
        result = detect_unauthorized_exec(audit())
        self.assertEqual(result["rule_id"], "B3")
        self.assertEqual(result["actor"], "attacker")
        self.assertNotIn("requestURI", json.dumps(result))

    def test_exec_failed_authorization_not_alerted(self):
        self.assertIsNone(detect_unauthorized_exec(audit(code=403)))

    def test_unprotected_namespace_not_alerted(self):
        self.assertIsNone(detect_unauthorized_exec(audit(namespace="frontend")))

    def test_allowlisted_user_not_alerted(self):
        self.assertIsNone(detect_unauthorized_exec(audit(user="lab-admin"), allowed_users=("lab-admin",)))

    def test_noninteractive_ignored_by_default(self):
        self.assertIsNone(detect_unauthorized_exec(audit(interactive=False)))

    def test_noninteractive_optional_flag(self):
        self.assertIsNotNone(detect_unauthorized_exec(audit(interactive=False), interactive_only=False))

    def test_requestreceived_not_alerted(self):
        self.assertIsNone(detect_unauthorized_exec(audit(stage="RequestReceived")))

    def test_responsestarted_counts(self):
        self.assertIsNotNone(detect_unauthorized_exec(audit(stage="ResponseStarted")))

    def test_missing_code_not_alerted(self):
        a = audit()
        a["responseStatus"] = {}
        self.assertIsNone(detect_unauthorized_exec(a))

    def test_exec_target_from_uri_fallback(self):
        a = audit()
        a["objectRef"] = {}
        self.assertIsNotNone(detect_unauthorized_exec(a))


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.pipeline = DetectionPipeline(self.dir.name)
        self.unsafe = pod(spec={"containers": [{"name": "bad", "securityContext": {"privileged": True}}]})

    def test_pod_status_modified_deduplicated(self):
        self.pipeline.process_pod_event({"type": "ADDED", "object": self.unsafe})
        self.pipeline.process_pod_event({"type": "MODIFIED", "object": self.unsafe})
        self.assertEqual(self.pipeline.alert_count, 1)

    def test_benign_then_unsafe_generates_new_alert(self):
        self.pipeline.process_pod_event({"type": "ADDED", "object": pod()})
        self.pipeline.process_pod_event({"type": "MODIFIED", "object": self.unsafe})
        self.assertEqual(self.pipeline.alert_count, 1)

    def test_pod_deleted_resets_dedup(self):
        self.pipeline.process_pod_event({"type": "ADDED", "object": self.unsafe})
        self.pipeline.process_pod_event({"type": "DELETED", "object": self.unsafe})
        self.pipeline.process_pod_event({"type": "ADDED", "object": self.unsafe})
        self.assertEqual(self.pipeline.alert_count, 2)

    def test_audit_stage_deduplicated_by_auditid(self):
        self.pipeline.process_audit_event(audit(stage="ResponseStarted"))
        self.pipeline.process_audit_event(audit(stage="ResponseComplete"))
        self.assertEqual(self.pipeline.alert_count, 1)

    def test_other_namespaces_ignored(self):
        p = pod(namespace="kube-system", spec={"containers": [{"securityContext": {"privileged": True}}]})
        self.pipeline.process_pod_event({"type": "ADDED", "object": p})
        self.assertEqual(self.pipeline.alert_count, 0)

    def test_jsonl_schema(self):
        self.pipeline.process_pod_event({"type": "ADDED", "object": self.unsafe})
        lines = Path(self.dir.name, "alerts.jsonl").read_text(encoding="utf-8").splitlines()
        obj = json.loads(lines[0])
        for field in ("event_id", "schema_version", "rule_id", "source", "namespace", "pod", "risk_hint", "evidence", "observed_at"):
            self.assertIn(field, obj)


if __name__ == "__main__":
    unittest.main()
