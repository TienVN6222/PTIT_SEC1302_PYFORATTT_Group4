"""Responder: tắt (pause) và bật lại (recover) web service ping-web.

Tắt  = đưa số Pod (replicas) của Deployment demo/ping-web về 0.
Bật  = trả số Pod về đúng con số trước khi tắt.

Số Pod cũ được ghi vào một annotation (ghi chú key/value) ngay trên
Deployment, nên lúc bật lại luôn biết phải bật bao nhiêu Pod.
"""
from pathlib import Path

from kubernetes import client, config

# Responder chỉ biết đúng MỘT Deployment này, không thể đụng tới thứ khác.
NAMESPACE = "demo"
DEPLOYMENT = "ping-web"

# Tên annotation lưu số Pod trước khi tắt, vd "4".
SAVED = "responder.lab/paused-from-replicas"

# Kubeconfig của ServiceAccount quyền hạn chế: chỉ được get/patch demo/ping-web
# (xem k8s/responder-rbac.yaml). Không dùng tài khoản admin.
KUBECONFIG = Path(__file__).resolve().parent.parent / "secrets" / "responder.kubeconfig"


class Responder:
    def __init__(self, demo_mode=False, apps=None):
        # demo_mode=False -> dry-run: chỉ báo "lẽ ra sẽ tắt", không đụng vào cụm.
        self.demo_mode = demo_mode
        # apps = client gọi Kubernetes API. Test truyền client giả vào đây.
        if apps is None:
            config.load_kube_config(config_file=str(KUBECONFIG))
            apps = client.AppsV1Api()
        self.apps = apps

    def _read(self):
        """Đọc Deployment, trả về (số Pod hiện tại, số Pod đã lưu hoặc None)."""
        dep = self.apps.read_namespaced_deployment(DEPLOYMENT, NAMESPACE)
        saved = (dep.metadata.annotations or {}).get(SAVED)
        return dep.spec.replicas, saved

    def _patch(self, replicas, saved):
        """Sửa Deployment: đặt số Pod và annotation (saved=None là xóa annotation)."""
        body = {"metadata": {"annotations": {SAVED: saved}},
                "spec": {"replicas": replicas}}
        self.apps.patch_namespaced_deployment(DEPLOYMENT, NAMESPACE, body)

    def status(self):
        replicas, saved = self._read()
        return {"deployment": f"{NAMESPACE}/{DEPLOYMENT}", "replicas": replicas,
                "paused": saved is not None, "saved_replicas": saved}

    def pause(self):
        """Tắt web service. Trả về (trạng thái, mô tả)."""
        replicas, saved = self._read()
        # Đã tắt rồi thì thôi, để không ghi đè số Pod gốc bằng 0.
        if saved is not None or replicas == 0:
            return "NOOP", f"already stopped ({replicas} replicas)"
        # Chế độ dry-run: chỉ ghi lại, không làm gì.
        if not self.demo_mode:
            return "DRY_RUN", f"demo mode off: would scale {replicas} -> 0"
        # Một lệnh patch: lưu số Pod cũ VÀ đặt số Pod về 0.
        self._patch(0, str(replicas))
        return "EXECUTED", f"scaled {replicas} -> 0"

    def recover(self):
        """Bật lại web service (chạy tay). Trả về (trạng thái, mô tả)."""
        replicas, saved = self._read()
        # Không có annotation = không phải Responder tắt nó -> không đụng vào.
        if saved is None:
            return "NOOP", "not stopped by responder"
        self._patch(int(saved), None)
        return "EXECUTED", f"scaled {replicas} -> {saved}"
