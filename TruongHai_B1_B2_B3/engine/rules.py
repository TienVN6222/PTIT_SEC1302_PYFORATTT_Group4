"""Pure-Python detections B2/B3 for the Kubernetes security lab.

No Kubernetes client dependency here: these rules accept plain dicts, making
unit tests and integration with the team's decision engine straightforward.
"""
from __future__ import annotations

import posixpath
import re
from typing import Any, Mapping
from urllib.parse import parse_qs, unquote, urlsplit


EXEC_URI_RE = re.compile(r"^/api/v1/namespaces/([^/]+)/pods/([^/]+)/exec(?:$|/)")


def _dict(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, dict) else {}


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _dangerous_host_path(value: Any) -> bool:
    if not isinstance(value, str) or not value.startswith("/"):
        return False
    path = posixpath.normpath(value)
    return path == "/var/run/docker.sock" or path == "/etc" or path.startswith("/etc/")


def detect_privileged_pod(pod: Mapping[str, Any]) -> dict[str, Any] | None:
    """B2: detect explicit privileged containers or dangerous hostPath volumes.

    Includes initContainers and ephemeralContainers because they also run in a
    Pod and may introduce privilege. Returns None when the Pod is benign.
    """
    metadata = _dict(pod.get("metadata"))
    spec = _dict(pod.get("spec"))
    if not spec:
        return None
    violations: list[str] = []
    for field in ("initContainers", "containers", "ephemeralContainers"):
        for container in _list(spec.get(field)):
            c = _dict(container)
            sec = _dict(c.get("securityContext"))
            if sec.get("privileged") is True:
                violations.append(f"{field}/{c.get('name', 'unknown')}: privileged=true")
    for volume in _list(spec.get("volumes")):
        v = _dict(volume)
        host_path = _dict(v.get("hostPath"))
        path = host_path.get("path")
        if _dangerous_host_path(path):
            violations.append(f"volumes/{v.get('name', 'unknown')}: hostPath={path}")
    if not violations:
        return None

    namespace = str(metadata.get("namespace") or "default")
    pod_name = str(metadata.get("name") or "unknown")
    return {
        "rule_id": "B2",
        "event_type": "PRIVILEGED_POD",
        "source": "K8S_POD_WATCH",
        "namespace": namespace,
        "pod": pod_name,
        "pod_uid": str(metadata.get("uid") or ""),
        "actor": None,  # Pod watch does not prove which user created the Pod.
        "risk_hint": "HIGH",  # C1 owns final threat score and response.
        "reason": "Unsafe Pod configuration: " + "; ".join(violations),
        "evidence": {"violations": violations},
    }


def get_exec_target(audit: Mapping[str, Any]) -> tuple[str, str] | None:
    obj_ref = _dict(audit.get("objectRef"))
    uri = str(audit.get("requestURI") or "")
    path = urlsplit(uri).path
    match = EXEC_URI_RE.match(path)
    if obj_ref.get("resource") == "pods" and obj_ref.get("subresource") == "exec":
        namespace = obj_ref.get("namespace") or (unquote(match.group(1)) if match else None)
        pod = obj_ref.get("name") or (unquote(match.group(2)) if match else None)
        if namespace and pod:
            return str(namespace), str(pod)
    if match:
        return unquote(match.group(1)), unquote(match.group(2))
    return None


def detect_unauthorized_exec(
    audit: Mapping[str, Any],
    *,
    protected_namespaces: tuple[str, ...] = ("backend",),
    allowed_users: tuple[str, ...] = (),
    interactive_only: bool = True,
) -> dict[str, Any] | None:
    """B3: flag successful exec API requests to a protected backend Pod.

    'Unauthorized' here means the Kubernetes username is not in an explicitly
    configured lab allowlist. The heuristic is not a full IAM authorization
    policy and does not infer real production permissions.
    """
    if audit.get("verb") not in ("create", "get"):
        return None
    if audit.get("stage") not in ("ResponseStarted", "ResponseComplete"):
        return None
    status = _dict(audit.get("responseStatus"))
    try:
        code = int(status.get("code"))
    except (TypeError, ValueError):
        return None
    # WebSocket exec frequently returns HTTP 101 (Switching Protocols).
    if not (code == 101 or 200 <= code < 400):
        return None

    target = get_exec_target(audit)
    if not target:
        return None
    namespace, pod = target
    if namespace not in protected_namespaces:
        return None

    user = str(_dict(audit.get("user")).get("username") or "unknown")
    if user in allowed_users:
        return None

    uri = str(audit.get("requestURI") or "")
    params = parse_qs(urlsplit(uri).query, keep_blank_values=True)
    interactive = any(
        value.lower() == "true"
        for key in ("stdin", "tty")
        for value in params.get(key, [])
    )
    if interactive_only and not interactive:
        return None

    return {
        "rule_id": "B3",
        "event_type": "UNAUTHORIZED_EXEC",
        "source": "K8S_API_AUDIT",
        "namespace": namespace,
        "pod": pod,
        "pod_uid": str(_dict(audit.get("objectRef")).get("uid") or ""),
        "actor": user,
        "risk_hint": "HIGH",
        "reason": f"Exec API request into protected Pod {namespace}/{pod} by {user}",
        "evidence": {
            "audit_id": str(audit.get("auditID") or ""),
            "http_status": code,
            "stage": str(audit.get("stage")),
            "interactive": interactive,
            # Intentionally omit requestURI: may include commands or sensitive parameters.
        },
        "observed_at": audit.get("stageTimestamp") or audit.get("requestReceivedTimestamp"),
    }


# Keep compatibility with the original private helper name.
_get_exec_target = get_exec_target
