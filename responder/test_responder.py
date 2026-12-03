"""Test Responder bằng một Kubernetes giả (FakeApps), không cần cụm thật.

Chạy:  .venv/bin/python -m pytest -q responder/test_responder.py
"""
from types import SimpleNamespace as NS

from responder.responder import SAVED, Responder


class FakeApps:
    """Giả lập 2 lời gọi API mà Responder dùng: đọc và patch Deployment."""

    def __init__(self, replicas=4):
        self.replicas = replicas
        self.annotations = {}

    def read_namespaced_deployment(self, name, namespace):
        return NS(metadata=NS(annotations=dict(self.annotations)),
                  spec=NS(replicas=self.replicas))

    def patch_namespaced_deployment(self, name, namespace, body):
        for key, value in body["metadata"]["annotations"].items():
            if value is None:
                self.annotations.pop(key, None)   # None = xóa annotation
            else:
                self.annotations[key] = value
        self.replicas = body["spec"]["replicas"]


def test_pause_scales_to_zero_and_saves_count():
    apps = FakeApps(4)
    assert Responder(demo_mode=True, apps=apps).pause() == ("EXECUTED", "scaled 4 -> 0")
    assert apps.replicas == 0 and apps.annotations[SAVED] == "4"


def test_pause_twice_keeps_original_count():
    apps = FakeApps(4)
    r = Responder(demo_mode=True, apps=apps)
    r.pause()
    assert r.pause()[0] == "NOOP"
    assert apps.annotations[SAVED] == "4"   # không bị ghi đè thành "0"


def test_dry_run_changes_nothing():
    apps = FakeApps(4)
    assert Responder(demo_mode=False, apps=apps).pause()[0] == "DRY_RUN"
    assert apps.replicas == 4 and not apps.annotations


def test_recover_restores_count_and_removes_annotation():
    apps = FakeApps(4)
    r = Responder(demo_mode=True, apps=apps)
    r.pause()
    assert r.recover() == ("EXECUTED", "scaled 0 -> 4")
    assert apps.replicas == 4 and not apps.annotations


def test_recover_does_nothing_if_not_paused_by_responder():
    apps = FakeApps(0)   # ai đó tự scale về 0, không phải Responder
    assert Responder(demo_mode=True, apps=apps).recover()[0] == "NOOP"
    assert apps.replicas == 0


def test_status():
    apps = FakeApps(4)
    r = Responder(demo_mode=True, apps=apps)
    r.pause()
    assert r.status() == {"deployment": "demo/ping-web", "replicas": 0,
                          "paused": True, "saved_replicas": "4"}
