"""Poll Kubernetes Pod stdout/stderr through the read-only Kubernetes API.

Uses a per-(namespace,pod UID,container) persisted cursor plus a short overlap.
The event hash avoids duplicate rows when replaying the overlap.
"""

from __future__ import annotations

import argparse
import logging
import time
from datetime import datetime, timezone
from math import ceil
from pathlib import Path
from typing import Any

from . import storage
from .detection_bridge import detect_and_store

LOG = logging.getLogger("mini_siem.collector")


def _since_seconds(last_timestamp: str | None, lookback_seconds: int) -> int:
    """Compute a supported relative Kubernetes log cursor.

    The Python client accepts ``since_seconds`` but not ``since_time``.
    Keep a 2-second overlap and let SQLite's event_id deduplicate records.
    """
    if last_timestamp is None:
        return max(1, int(lookback_seconds))
    parsed = datetime.fromisoformat(last_timestamp.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    age_seconds = (datetime.now(timezone.utc) - parsed).total_seconds()
    return max(1, ceil(age_seconds) + 2)


def _containers(pod: Any) -> list[str]:
    return [container.name for container in (getattr(pod.spec, "containers", None) or [])]


def _deployment(pod: Any) -> str:
    """Derive a Deployment name from Kubernetes owner/Pod metadata, if known.

    Deployment -> ReplicaSet -> Pod is the common path. The pod-template-hash
    label lets us remove the exact suffix, without guessing a Deployment from
    the HTTP request or arbitrary log fields. An empty name means unknown.
    """
    metadata = getattr(pod, "metadata", None)
    owners = getattr(metadata, "owner_references", None) or []
    labels = getattr(metadata, "labels", None) or {}
    for owner in owners:
        kind = getattr(owner, "kind", "")
        owner_name = getattr(owner, "name", "") or ""
        if kind == "Deployment":
            return owner_name
        if kind == "ReplicaSet":
            pod_hash = labels.get("pod-template-hash", "")
            if pod_hash and owner_name.endswith("-" + pod_hash):
                return owner_name[: -(len(pod_hash) + 1)]
    return ""


def poll_once(
    api: Any,
    db_path: str | Path,
    namespaces: list[str],
    label_selector: str = "",
    lookback_seconds: int = 600,
    recent_alerts: dict[tuple[str, str, str, str], float] | None = None,
) -> dict[str, int]:
    totals = {"pods": 0, "new_logs": 0, "duplicate_logs": 0, "new_alerts": 0, "errors": 0}
    if recent_alerts is None:
        recent_alerts = {}
    for namespace in namespaces:
        try:
            result = api.list_namespaced_pod(namespace=namespace, label_selector=label_selector)
        except Exception as exc:
            LOG.error("Cannot list pods namespace=%s: %s", namespace, exc)
            storage.update_health(db_path, "collector", "ERROR", f"list {namespace}: {exc}")
            totals["errors"] += 1
            continue

        current_uids: set[str] = set()
        for pod in result.items:
            name = pod.metadata.name
            uid = pod.metadata.uid or name
            deployment = _deployment(pod)
            current_uids.add(uid)
            totals["pods"] += 1
            phase = getattr(pod.status, "phase", "Unknown") or "Unknown"
            statuses = getattr(pod.status, "container_statuses", None) or []
            restarts = sum(int(getattr(status, "restart_count", 0) or 0) for status in statuses)
            storage.upsert_pod(db_path, namespace, uid, name, phase, restarts)

            for container in _containers(pod):
                last = storage.latest_k8s_timestamp(db_path, namespace, uid, container)
                kwargs: dict[str, Any] = {
                    "name": name,
                    "namespace": namespace,
                    "container": container,
                    "timestamps": True,
                    "_request_timeout": 20,
                }
                kwargs["since_seconds"] = _since_seconds(last, lookback_seconds)
                try:
                    output = api.read_namespaced_pod_log(**kwargs) or ""
                    if isinstance(output, bytes):
                        output = output.decode("utf-8", errors="replace")
                    for line in output.splitlines():
                        if not line.strip():
                            continue
                        added = storage.insert_log(db_path, namespace, name, uid, container, line)
                        totals["new_logs" if added else "duplicate_logs"] += 1
                        if added:
                            try:
                                alert_id = detect_and_store(
                                    db_path, namespace, name, uid, container,
                                    line, deployment, recent_alerts,
                                )
                                if alert_id is not None:
                                    totals["new_alerts"] += 1
                                    LOG.warning("Detected suspicious request: alert_id=%s ns=%s pod=%s",
                                                alert_id, namespace, name)
                            except Exception:
                                totals["errors"] += 1
                                LOG.exception("Detection/persistence failed: ns=%s pod=%s",
                                              namespace, name)
                except Exception as exc:
                    LOG.warning("Cannot read logs %s/%s (%s): %s", namespace, name, container, exc)
                    totals["errors"] += 1

        # Only mark missing after a *successful* namespace list.
        storage.mark_missing_pods(db_path, namespace, current_uids)

    state = "OK" if totals["errors"] == 0 else "ERROR"
    storage.update_health(db_path, "collector", state, f"cycle={totals}")
    return totals


def create_client(kubeconfig: str | None = None) -> Any:
    try:
        from kubernetes import client, config
    except ImportError as exc:
        raise RuntimeError("Install dependencies: pip install -r requirements.txt") from exc
    if kubeconfig:
        config.load_kube_config(config_file=kubeconfig)
    else:
        try:
            config.load_incluster_config()
        except config.ConfigException:
            config.load_kube_config()
    return client.CoreV1Api()


def main() -> None:
    parser = argparse.ArgumentParser(description="Kubernetes log collector for Mini SIEM")
    parser.add_argument("--db", default=storage.DEFAULT_DB)
    parser.add_argument("--namespaces", default="frontend,backend")
    parser.add_argument("--selector", default="", help="Optional pod label selector")
    parser.add_argument("--kubeconfig", default=None)
    parser.add_argument("--interval", type=float, default=5.0)
    parser.add_argument("--lookback-seconds", type=int, default=600)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    namespaces = [n.strip() for n in args.namespaces.split(",") if n.strip()]
    if not namespaces:
        parser.error("--namespaces needs at least one namespace")
    if args.interval < 1:
        parser.error("--interval must be >= 1 second")
    storage.init_db(args.db)
    api = create_client(args.kubeconfig)
    recent_alerts: dict[tuple[str, str, str, str], float] = {}
    LOG.info("Starting collector namespaces=%s db=%s", namespaces, args.db)
    try:
        while True:
            totals = poll_once(
                api, args.db, namespaces, args.selector, args.lookback_seconds,
                recent_alerts=recent_alerts,
            )
            LOG.info("Poll: %s", totals)
            if args.once:
                break
            time.sleep(args.interval)
    except KeyboardInterrupt:
        LOG.info("Collector stopped by user")


if __name__ == "__main__":
    main()
