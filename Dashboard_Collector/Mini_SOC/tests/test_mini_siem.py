"""Run with: python -m pytest -q (does not require a real cluster)."""

import json
import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest

from mini_siem import storage
from mini_siem.cli import seed_demo
from mini_siem.collector import _since_seconds, poll_once
from mini_siem.parser import normalize_time, parse_log_line


def mkpod(name: str, uid: str, phase: str = "Running"):
    return SimpleNamespace(
        metadata=SimpleNamespace(name=name, uid=uid),
        spec=SimpleNamespace(containers=[SimpleNamespace(name="web")]),
        status=SimpleNamespace(phase=phase, container_statuses=[SimpleNamespace(restart_count=1)]),
    )


class FakeApi:
    def __init__(self):
        self.pods = {"frontend": [mkpod("flask-abc", "uid-1")], "backend": []}
        self.calls = []
        self.fail_namespace = None

    def list_namespaced_pod(self, namespace, label_selector=""):
        if namespace == self.fail_namespace:
            raise RuntimeError("Kubernetes API disconnected")
        return SimpleNamespace(items=self.pods[namespace])

    def read_namespaced_pod_log(
        self, *, name, namespace, container, timestamps,
        _request_timeout, since_seconds,
    ):
        self.calls.append({
            "name": name,
            "namespace": namespace,
            "container": container,
            "timestamps": timestamps,
            "_request_timeout": _request_timeout,
            "since_seconds": since_seconds,
        })
        return (
            '2026-11-22T10:00:00.123456789Z '
            '{"timestamp":"2026-11-22T10:00:00Z","level":"INFO",'
            '"path":"/api/ping","source_ip":"10.0.0.2","status_code":200,'
            '"message":"GET ping"}\n'
        )


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "siem.db"
    storage.init_db(path)
    return path


def test_parser_supports_nano_timestamps_and_json():
    line = ('2026-11-22T10:00:00.123456789Z '
            '{"timestamp":"2026-11-22T17:00:00+07:00", "method":"GET",'
            '"path":"/api/ping","status_code":200,"source_ip":"1.2.3.4"}')
    parsed = parse_log_line(line)
    assert parsed["parsed_json"] == 1
    assert parsed["k8s_time"] == "2026-11-22T10:00:00.123456Z"
    assert parsed["event_time"] == "2026-11-22T10:00:00.000000Z"
    assert parsed["status_code"] == 200


def test_parser_redacts_sensitive_json_fields():
    parsed = parse_log_line('2026-11-22T10:00:00Z {"message":"hello", "password":"abc", "headers":{"authorization":"Bearer 123"}}')
    assert "abc" not in parsed["raw_line"]
    assert "Bearer 123" not in parsed["payload_json"]
    assert "[REDACTED]" in parsed["payload_json"]


def test_parser_keeps_non_json_lines():
    parsed = parse_log_line("2026-11-22T10:00:00Z Request GET /api/ping")
    assert parsed["parsed_json"] == 0
    assert "Request GET" in parsed["message"]


def test_insert_deduplicates_replayed_k8s_lines(db):
    raw = '2026-11-22T10:00:00.123456789Z {"message":"ok"}'
    assert storage.insert_log(db, "frontend", "web-1", "uid-1", "web", raw)
    assert not storage.insert_log(db, "frontend", "web-1", "uid-1", "web", raw)
    assert storage.get_summary(db)["log_count"] == 1


def test_poll_reads_pods_and_resume_cursor(db):
    api = FakeApi()
    first = poll_once(api, db, ["frontend", "backend"])
    assert first["new_logs"] == 1
    assert first["errors"] == 0
    assert "since_seconds" in api.calls[0]
    second = poll_once(api, db, ["frontend", "backend"])
    assert second["duplicate_logs"] == 1
    assert "since_seconds" in api.calls[1] and "since_time" not in api.calls[1]
    assert isinstance(api.calls[1]["since_seconds"], int)
    assert api.calls[1]["since_seconds"] >= 1
    assert storage.get_summary(db)["running_pods"] == 1
    assert storage.get_summary(db)["health"][0]["state"] == "OK"


def test_pod_can_disappear_without_deleting_stored_alerts(db):
    api = FakeApi()
    poll_once(api, db, ["frontend"])
    alert_id = storage.record_alert(db, "HIGH", "CI001", "Test", "frontend", "flask-abc", evidence={"match": True})
    api.pods["frontend"] = []
    poll_once(api, db, ["frontend"])
    assert storage.get_summary(db)["running_pods"] == 0
    assert storage.get_summary(db)["alert_count"] == 1
    assert storage.fetch_alerts(db)[0]["id"] == alert_id
    assert storage.fetch_all(db, "SELECT present FROM pods")[0]["present"] == 0
    # Reopen the same persisted db file as another process would.
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT COUNT(*) FROM alerts").fetchone()[0] == 1


def test_failed_api_poll_does_not_falsely_mark_pod_missing(db):
    api = FakeApi()
    poll_once(api, db, ["frontend"])
    api.fail_namespace = "frontend"
    stats = poll_once(api, db, ["frontend"])
    assert stats["errors"] == 1
    assert storage.get_summary(db)["running_pods"] == 1
    assert storage.get_summary(db)["health"][0]["state"] == "ERROR"


def test_records_engine_alert_response_and_connectivity(db):
    alert_id = storage.record_alert(db, "CRITICAL", "RCE001", "Remote code execution", "backend", "api-pod", evidence={"id": 1})
    response_id = storage.record_response(db, "NetworkPolicy deny-all", "ENFORCED", "backend", "api-pod", alert_id)
    storage.record_connectivity(db, "api-pod", "db-pod:5432", "BLOCKED", "AFTER")
    assert alert_id and response_id
    assert storage.get_summary(db)["high_alert_count"] == 1
    assert len(storage.fetch_all(db, "SELECT * FROM responses")) == 1
    assert storage.fetch_all(db, "SELECT result FROM connectivity")[0]["result"] == "BLOCKED"


def test_rejects_invalid_severity(db):
    with pytest.raises(ValueError, match="severity"):
        storage.record_alert(db, "EXTREME", "R1", "Bad", "frontend", "web")


def test_demo_data_is_clearly_labeled(db):
    seed_demo(str(db))
    stats = storage.get_summary(db)
    assert stats["demo_log_count"] == 4
    assert stats["alert_count"] == 1
    assert storage.fetch_alerts(db)[0]["source"] == "DEMO"


def test_timestamp_normalization():
    assert normalize_time("2026-11-22T17:01:02+07:00") == "2026-11-22T10:01:02.000000Z"


def test_relative_cursor_uses_seconds_not_rfc3339_timestamp():
    from datetime import datetime, timedelta, timezone

    current = datetime.now(timezone.utc)
    checkpoint = (current - timedelta(seconds=12)).isoformat().replace("+00:00", "Z")
    since = _since_seconds(checkpoint, 600)
    assert 12 <= since <= 18
    assert _since_seconds(None, 600) == 600
    assert _since_seconds(None, 0) == 1
    future = (current + timedelta(seconds=10)).isoformat().replace("+00:00", "Z")
    assert _since_seconds(future, 600) == 1
