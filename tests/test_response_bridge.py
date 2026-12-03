"""Test bridge: alert trong SQLite -> Responder -> bảng responses.

Dùng Kubernetes giả và file SQLite tạm, không cần cụm thật.
"""
import pytest

from mini_siem import storage
from mini_siem.detection_bridge import detect_and_store
from mini_siem.parser import utc_now
from responder import Responder, bridge
from responder.test_responder import FakeApps


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "siem.db"
    storage.init_db(path)
    return path


def engine_alert(db, ip_input="127.0.0.1;id"):
    """Cho Detection Engine thật xử lý một dòng log, như collector làm."""
    line = ('{"timestamp": "%s", "source_ip": "10.0.0.9", "endpoint": "/api/ping", '
            '"input": "%s", "status_code": 200}' % (utc_now(), ip_input))
    return detect_and_store(db, "demo", "ping-web-abc-1", "uid-1", "ping-web",
                            line, "ping-web", {})


def handle_all(db, responder, since=""):
    return [bridge.handle_alert(db, responder, a) for a in bridge.new_high_alerts(db, since)]


def responses(db):
    return storage.fetch_all(db, "SELECT * FROM responses ORDER BY created_at")


def alert_status(db, alert_id):
    return storage.fetch_all(db, "SELECT status FROM alerts WHERE id=?", (alert_id,))[0]["status"]


def test_high_alert_stops_service_and_is_recorded(db):
    apps = FakeApps(4)
    alert_id = engine_alert(db)
    assert handle_all(db, Responder(demo_mode=True, apps=apps)) == ["EXECUTED"]
    assert apps.replicas == 0
    (row,) = responses(db)
    assert row["alert_id"] == alert_id and row["details"] == "scaled 4 -> 0"
    assert alert_status(db, alert_id) == "CONTAINED"


def test_each_alert_is_handled_once(db):
    r = Responder(demo_mode=True, apps=FakeApps())
    engine_alert(db)
    handle_all(db, r)
    assert handle_all(db, r) == []
    assert len(responses(db)) == 1


def test_dry_run_changes_nothing(db):
    apps = FakeApps(4)
    alert_id = engine_alert(db)
    assert handle_all(db, Responder(demo_mode=False, apps=apps)) == ["DRY_RUN"]
    assert apps.replicas == 4 and alert_status(db, alert_id) == "DRY_RUN"


def test_alerts_before_bridge_start_are_skipped(db):
    apps = FakeApps(4)
    engine_alert(db)
    assert handle_all(db, Responder(demo_mode=True, apps=apps), since=utc_now()) == []
    assert apps.replicas == 4


def test_manual_alerts_are_ignored(db):
    storage.record_alert(db, "HIGH", "CI-001", "manual", "demo", "p", "", {}, source="MANUAL")
    assert handle_all(db, Responder(demo_mode=True, apps=FakeApps())) == []


def test_benign_input_creates_no_alert(db):
    assert engine_alert(db, ip_input="127.0.0.1") is None


def test_recover_is_recorded(db):
    apps = FakeApps(4)
    r = Responder(demo_mode=True, apps=apps)
    engine_alert(db)
    handle_all(db, r)
    assert bridge.recover(db, r) == {"result": "EXECUTED", "detail": "scaled 0 -> 4"}
    assert apps.replicas == 4
    assert responses(db)[-1]["action"] == "Recover Deployment demo/ping-web"


class BrokenApps(FakeApps):
    """Giả lập Kubernetes trả lỗi (vd 403 Forbidden)."""

    def read_namespaced_deployment(self, name, namespace):
        raise RuntimeError("403 Forbidden")


def test_kubernetes_error_is_recorded_not_crashing(db):
    alert_id = engine_alert(db)
    assert handle_all(db, Responder(demo_mode=True, apps=BrokenApps())) == ["FAILED"]
    assert responses(db)[0]["details"] == "403 Forbidden"
    assert alert_status(db, alert_id) == "RESPONSE_FAILED"
