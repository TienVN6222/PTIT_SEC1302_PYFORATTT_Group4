"""B5: Phat hien service account doc Secret/ConfigMap nhieu lan."""
from datetime import datetime

# Cau hinh DEMO: doi theo Secret va ServiceAccount that cua nhom.
SENSITIVE = {
    "secrets": ["db-credentials"],
    "configmaps": ["db-config"],
}
ALLOWED_ACCOUNTS = ["system:serviceaccount:backend:api-sa"]


def detect_b5(event, history, limit=3, seconds=60):
    """Moi lan nhan 1 event -> tra ve alert hoac None.

    history la dict rong {} khi bat dau, giu nguyen giua cac event.
    Doc duoc JSON export (flat) va JSON Kubernetes Audit (objectRef/user).
    """
    obj = event.get("objectRef") or event
    user = event.get("user") or {}
    status = event.get("responseStatus") or {}

    resource = obj.get("resource")
    namespace = obj.get("namespace")
    name = obj.get("name")
    actor = event.get("actor") or user.get("username", "")
    code = event.get("status_code", status.get("code"))
    verb = event.get("verb")

    if event.get("stage") != "ResponseComplete":
        return None
    if namespace != "backend" or resource not in SENSITIVE:
        return None
    if verb not in ("get", "list"):
        return None
    if not actor.startswith("system:serviceaccount:"):
        return None
    if actor in ALLOWED_ACCOUNTS:
        return None

    # get phai dung ten nhay cam; list la liet ke ca nhom tai nguyen.
    if verb == "get" and name not in SENSITIVE[resource]:
        return None

    try:
        if not (200 <= int(code) < 300):
            return None
    except (TypeError, ValueError):
        return None

    time_text = (event.get("timestamp") or event.get("stageTimestamp")
                 or event.get("requestReceivedTimestamp"))
    if not time_text:
        return None
    try:
        now = datetime.fromisoformat(time_text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if now.tzinfo is None:
        return None

    # Dem so lan doc trong 'seconds' giay gan nhat, theo tung tai khoan + loai tai nguyen.
    key = (actor, namespace, resource)
    recent = []
    for previous in history.get(key, []):
        age = (now - previous).total_seconds()
        if 0 <= age <= seconds:
            recent.append(previous)
    recent.append(now)
    history[key] = recent

    # Chi canh bao luc dat nguong, khong spam moi su kien tiep theo.
    if len(recent) != limit:
        return None

    return {
        "rule_id": "B5",
        "event_type": "SENSITIVE_ACCESS_BURST",
        "source": "K8S_API_AUDIT",
        "namespace": namespace,
        "resource": resource,
        "actor": actor,
        "reason": "Unauthorized service account read sensitive data repeatedly",
        "confidence": "HIGH" if verb == "get" else "MEDIUM",
        "observed_at": time_text,
        "evidence": {
            "count": len(recent),
            "window_seconds": seconds,
            "resource_name": name,
            "http_status": int(code),
            "audit_id": event.get("auditID"),
        },
    }
