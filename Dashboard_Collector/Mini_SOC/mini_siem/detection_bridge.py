"""Adapt Vu Anh's Detection Engine output to the existing Mini SIEM database.

The teammate's ``detection_engine/rules.py`` is intentionally not modified.
Only structured Flask JSON logs are evaluated. Namespace and Deployment are
obtained from Kubernetes metadata, never from user-supplied HTTP log fields.

This bridge *detects and persists alerts only*. It does not call Kubernetes
remediation APIs or treat a HIGH result as proof of successful RCE.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, MutableMapping

from detection_engine.rules import detect_log

from . import storage
from .parser import parse_log_line

LOG = logging.getLogger("mini_siem.detection_bridge")


def detect_and_store(
    db_path: str | Path,
    namespace: str,
    pod_name: str,
    pod_uid: str,
    container_name: str,
    raw_line: str,
    deployment: str = "",
    recent_alerts: MutableMapping[tuple[str, str, str, str], float] | None = None,
    log_source: str = "K8S",
) -> str | None:
    """Call the supplied rules once for a *newly collected* Kubernetes log line.

    ``recent_alerts`` must be reused across collector polling cycles so the
    engine's IP/input/namespace/deployment 60-second suppression can work.
    Return a persisted alert ID or ``None`` for ordinary / unsupported logs.
    """
    parsed = parse_log_line(raw_line)
    if not parsed["parsed_json"]:
        return None

    log = json.loads(parsed["payload_json"])
    if not isinstance(log, dict):
        return None

    # Flask variants can emit either `endpoint` or `path`. The engine expects
    # exactly '/api/ping'; strip query params from a route/path, not the input.
    endpoint = log.get("endpoint") or log.get("path")
    if not isinstance(endpoint, str):
        return None
    log["endpoint"] = endpoint.split("?", 1)[0]

    # Kubernetes metadata is authoritative for workload identity. Explicitly
    # override any namespace/deployment strings supplied by the HTTP log.
    log["namespace"] = namespace
    log["deployment"] = deployment
    log.setdefault("timestamp", parsed["event_time"])

    if recent_alerts is None:
        recent_alerts = {}

    alert = detect_log(log, recent_alerts)
    if alert is None:
        return None

    rule_ids = alert.get("rule_ids") or []
    if not isinstance(rule_ids, list) or not all(isinstance(r, str) for r in rule_ids):
        LOG.warning("Ignoring malformed detection result: rule_ids")
        return None
    if not rule_ids:
        return None

    # Preserve the complete list of IDs in evidence_json; old SQLite schema
    # intentionally has a single free-form rule_id column for compatibility.
    evidence: dict[str, Any] = {
        "rule_ids": rule_ids,
        "evidence": alert.get("evidence", ""),
        "timestamp": alert.get("timestamp", ""),
        "source_ip": alert.get("source_ip", ""),
        "endpoint": alert.get("endpoint", ""),
        "status_code": alert.get("status_code"),
        "namespace": namespace,
        "deployment": deployment,
        "pod_name": pod_name,
        "pod_uid": pod_uid,
        "container_name": container_name,
        "engine_message": alert.get("message", ""),
        "log_source": log_source,
    }
    return storage.record_alert(
        db_path=db_path,
        severity=str(alert.get("severity", "HIGH")),
        rule_id=", ".join(rule_ids),
        title="Suspected Command Injection",
        namespace=namespace,
        pod_name=pod_name,
        description=str(alert.get("message", "Suspected Command Injection attempt")),
        evidence=evidence,
        source="ENGINE",
    )
