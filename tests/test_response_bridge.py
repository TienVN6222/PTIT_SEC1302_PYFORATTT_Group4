"""Bridge tests: Detection alert in SQLite -> Responder -> responses table.

Uses a fake AppsV1Api and a temporary SQLite file; no cluster needed.
"""
from types import SimpleNamespace as NS

import pytest

from mini_siem import storage
from mini_siem.detection_bridge import detect_and_store
from mini_siem.parser import utc_now
from responder import Responder
from responder import bridge


class FakeApps:
    def __init__(self, replicas=2):
        self.replicas = replicas
        self.annotations = {}

    def read_namespaced_deployment(self, name, ns, **kw):
        return NS(metadata=NS(annotations=dict(self.annotations) or None),
                  spec=NS(replicas=self.replicas), status=NS(ready_replicas=self.replicas))

    def patch_namespaced_deployment(self, name, ns, body, **kw):
        for k, v in body.get("metadata", {}).get("annotations", {}).items():
            if v is None:
                self.annotations.pop(k, None)
            else:
                self.annotations[k] = v
        if "replicas" in body.get("spec", {}):
            self.replicas = body["spec"]["replicas"]


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "siem.db"
    storage.init_db(path)
    return path


def make_responder(tmp_path, demo=True, replicas=2):
    apps = FakeApps(replicas)
    r = Responder(apps=apps, db_path=str(tmp_path / "resp.db"), demo_mode=demo,
                  namespace="demo", deployment="ping-web")
    return r, apps


def engine_alert(db, ip_input="127.0.0.1;id", deployment="ping-web", namespace="demo"):
    line = ('{"timestamp": "%s", "source_ip": "10.0.0.9", "endpoint": "/api/ping", '
            '"input": "%s", "status_code": 200}' % (utc_now(), ip_input))
    return detect_and_store(db, namespace, "ping-web-abc-1", "uid-1", "ping-web",
                            line, deployment, {})


def responses(db):
    return storage.fetch_all(db, "SELECT * FROM responses ORDER BY created_at")


def alert_status(db, alert_id):
    return storage.fetch_all(db, "SELECT status FROM alerts WHERE id=?", (alert_id,))[0]["status"]


def test_high_alert_pauses_and_is_recorded(db, tmp_path):
    r, apps = make_responder(tmp_path)
    alert_id = engine_alert(db)
    assert alert_id
    assert bridge.run_once(db, r, since=None) == 1
    assert apps.replicas == 0
    (row,) = responses(db)
    assert row["alert_id"] == alert_id and row["status"] == "EXECUTED"
    assert row["source"] == "RESPONDER" and "2 -> 0" in row["action"]
    assert alert_status(db, alert_id) == "CONTAINED"


def test_each_alert_is_handled_once(db, tmp_path):
    r, _ = make_responder(tmp_path)
    engine_alert(db)
    bridge.run_once(db, r, since=None)
    assert bridge.run_once(db, r, since=None) == 0
    assert len(responses(db)) == 1


def test_second_alert_while_paused_is_noop(db, tmp_path):
    r, apps = make_responder(tmp_path)
    engine_alert(db, "127.0.0.1;id")
    engine_alert(db, "127.0.0.1;whoami")
    assert bridge.run_once(db, r, since=None) == 2
    assert [x["status"] for x in responses(db)] == ["EXECUTED", "NOOP"]
    assert apps.annotations  # saved replica count kept from the first pause


def test_dry_run_changes_nothing(db, tmp_path):
    r, apps = make_responder(tmp_path, demo=False)
    alert_id = engine_alert(db)
    bridge.run_once(db, r, since=None)
    assert apps.replicas == 2
    assert responses(db)[0]["status"] == "DRY_RUN"
    assert alert_status(db, alert_id) == "DRY_RUN"


def test_other_workload_is_refused(db, tmp_path):
    r, apps = make_responder(tmp_path)
    engine_alert(db, deployment="payments")
    bridge.run_once(db, r, since=None)
    assert apps.replicas == 2
    assert responses(db)[0]["status"] == "REFUSED"


def test_old_alerts_before_start_are_skipped(db, tmp_path):
    r, apps = make_responder(tmp_path)
    engine_alert(db)
    started = utc_now()
    assert bridge.run_once(db, r, since=started) == 0
    assert apps.replicas == 2


def test_manual_and_demo_alerts_are_ignored(db, tmp_path):
    r, apps = make_responder(tmp_path)
    storage.record_alert(db, "HIGH", "CI-001", "manual", "demo", "p", "", {}, source="MANUAL")
    assert bridge.run_once(db, r, since=None) == 0
    assert apps.replicas == 2


def test_benign_log_creates_no_alert(db):
    assert engine_alert(db, ip_input="127.0.0.1") is None


def test_recover_restores_and_is_recorded(db, tmp_path):
    r, apps = make_responder(tmp_path)
    engine_alert(db)
    bridge.run_once(db, r, since=None)
    out = bridge.recover(db, r)
    assert out["result"] == "ok" and apps.replicas == 2
    assert responses(db)[-1]["action"].startswith("Recover")
