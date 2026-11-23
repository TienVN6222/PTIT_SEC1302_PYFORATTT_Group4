"""Offline integration coverage using fake Kubernetes API objects (no cluster writes)."""

import json
import sqlite3
from types import SimpleNamespace

import pytest

from mini_siem import storage
from mini_siem.collector import _deployment, poll_once


def make_pod(name="ping-web-abc123456-xabcd", uid="uid-a", *, template_hash="abc123456"):
    return SimpleNamespace(
        metadata=SimpleNamespace(
            name=name,
            uid=uid,
            labels={"pod-template-hash": template_hash},
            owner_references=[SimpleNamespace(kind="ReplicaSet", name=f"ping-web-{template_hash}")],
        ),
        spec=SimpleNamespace(containers=[SimpleNamespace(name="flask")]),
        status=SimpleNamespace(phase="Running", container_statuses=[]),
    )


def flask_log(ts, input_text, **extra):
    data = {
        "timestamp": ts,
        "source_ip": "10.244.0.7",
        "endpoint": "/api/ping",
        "input": input_text,
        "method": "GET",
        "status_code": 400 if ";" in input_text else 200,
    }
    data.update(extra)
    return f"{ts} {json.dumps(data)}"


class FakeApi:
    def __init__(self, pods, lines_by_pod):
        self.pods = {"demo": pods}
        self.lines_by_pod = lines_by_pod
        self.calls = []

    def list_namespaced_pod(self, namespace, label_selector=""):
        self.calls.append(("list", namespace))
        return SimpleNamespace(items=self.pods.get(namespace, []))

    def read_namespaced_pod_log(self, **kwargs):
        self.calls.append(("read_log", kwargs["name"]))
        return "\n".join(self.lines_by_pod.get(kwargs["name"], [])) + "\n"


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "integrated.db"
    storage.init_db(path)
    return path


def test_engine_receives_real_flask_fields_and_persists_alert(db):
    pod = make_pod()
    api = FakeApi([pod], {
        pod.metadata.name: [
            flask_log("2026-11-23T14:20:01Z", "127.0.0.1"),
            flask_log("2026-11-23T14:20:02Z", "127.0.0.1;whoami"),
        ],
    })
    seen = {}
    stats = poll_once(api, db, ["demo"], recent_alerts=seen)
    assert stats == {"pods": 1, "new_logs": 2, "duplicate_logs": 0, "new_alerts": 1, "errors": 0}
    assert storage.get_summary(db)["log_count"] == 2
    assert storage.get_summary(db)["high_alert_count"] == 1
    alert = storage.fetch_alerts(db)[0]
    assert alert["severity"] == "HIGH"
    assert alert["rule_ids"] == "CMDI-001, CMDI-002"
    assert alert["source"] == "ENGINE"
    assert alert["namespace"] == "demo"
    assert alert["deployment"] == "ping-web"
    assert alert["pod_name"] == pod.metadata.name
    assert alert["source_ip"] == "10.244.0.7"
    assert alert["endpoint"] == "/api/ping"
    assert alert["evidence"] == "127.0.0.1;whoami"
    assert alert["status_code"] == 400
    assert "pods/exec" not in str(api.calls)
    assert not any(c[0] not in {"list", "read_log"} for c in api.calls)

    # Same overlapping Kubernetes log lines are not inserted or re-detected.
    again = poll_once(api, db, ["demo"], recent_alerts=seen)
    assert again["new_logs"] == 0
    assert again["duplicate_logs"] == 2
    assert again["new_alerts"] == 0
    assert storage.get_summary(db)["alert_count"] == 1


def test_same_ip_input_across_replicas_only_alerts_once(db):
    p1 = make_pod(name="ping-web-abc123456-xxxxx", uid="uid-1")
    p2 = make_pod(name="ping-web-abc123456-yyyyy", uid="uid-2")
    api = FakeApi([p1, p2], {
        p1.metadata.name: [flask_log("2026-11-23T14:21:01Z", "127.0.0.1&&id")],
        p2.metadata.name: [flask_log("2026-11-23T14:21:02Z", "127.0.0.1&&id")],
    })
    stats = poll_once(api, db, ["demo"], recent_alerts={})
    assert stats["new_logs"] == 2
    assert stats["new_alerts"] == 1
    assert storage.get_summary(db)["alert_count"] == 1


def test_untrusted_namespace_and_deployment_in_http_log_are_overridden(db):
    pod = make_pod()
    api = FakeApi([pod], {pod.metadata.name: [flask_log(
        "2026-11-23T14:22:00Z", "127.0.0.1;id",
        namespace="attacker", deployment="attacker", path="/fake/path",
    )]})
    stats = poll_once(api, db, ["demo"], recent_alerts={})
    assert stats["new_alerts"] == 1
    alert = storage.fetch_alerts(db)[0]
    assert alert["namespace"] == "demo"
    assert alert["deployment"] == "ping-web"


def test_path_alias_supports_query_params(db):
    pod = make_pod()
    api = FakeApi([pod], {pod.metadata.name: [flask_log(
        "2026-11-23T14:23:00Z", "127.0.0.1|id", endpoint=None,
        path="/api/ping?ip=127.0.0.1", status_code=400,
    )]})
    assert poll_once(api, db, ["demo"])["new_alerts"] == 1
    assert storage.fetch_alerts(db)[0]["endpoint"] == "/api/ping"


def test_non_json_or_other_route_never_alerts(db):
    pod = make_pod()
    api = FakeApi([pod], {pod.metadata.name: [
        '2026-11-23T14:24:00Z this is not json but contains ;whoami',
        flask_log("2026-11-23T14:24:01Z", "127.0.0.1;whoami", endpoint="/health"),
        flask_log("2026-11-23T14:24:02Z", "127.0.0.1"),
    ]})
    stats = poll_once(api, db, ["demo"])
    assert stats["new_logs"] == 3
    assert stats["new_alerts"] == 0
    assert storage.get_summary(db)["alert_count"] == 0


def test_alerts_survive_pod_removal_and_sqlite_reopen(db):
    pod = make_pod()
    api = FakeApi([pod], {pod.metadata.name: [flask_log(
        "2026-11-23T14:25:00Z", "127.0.0.1;whoami"
    )]})
    assert poll_once(api, db, ["demo"])["new_alerts"] == 1
    api.pods["demo"] = []
    assert poll_once(api, db, ["demo"])["pods"] == 0
    assert storage.get_summary(db)["running_pods"] == 0
    assert storage.fetch_all(db, "SELECT present FROM pods")[0]["present"] == 0
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT COUNT(*) FROM alerts WHERE source='ENGINE'").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM logs").fetchone()[0] == 1


def test_no_owner_metadata_does_not_forge_deployment():
    pod = SimpleNamespace(metadata=SimpleNamespace(owner_references=None, labels={}))
    assert _deployment(pod) == ""


def test_existing_manual_alerts_remain_compatible(db):
    storage.record_alert(db, "HIGH", "OTHER-001", "Manual", "frontend", "pod-1",
                         evidence={"custom": "test"}, source="MANUAL")
    row = storage.fetch_alerts(db)[0]
    assert row["rule_ids"] == "OTHER-001"
    assert row["source"] == "MANUAL"
    assert row["source_ip"] == ""
