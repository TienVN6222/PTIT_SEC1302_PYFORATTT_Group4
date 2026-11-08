#!/usr/bin/env python3
"""B1 Kubernetes watcher with B2/B3 detections.

REPLAY mode requires only Python 3.10+. LIVE mode also needs the official
kubernetes Python client and a lab cluster with Kubernetes API audit enabled.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import logging
from pathlib import Path
import signal
import subprocess
import sys
from threading import Event, Lock, Thread
import time
from typing import Any, Mapping

from engine.rules import detect_privileged_pod, detect_unauthorized_exec, get_exec_target

LOGGER = logging.getLogger("security-watcher")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def to_dict(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, dict) else {}


class DetectionPipeline:
    """Normalize, dedupe, and export security alerts as JSON Lines."""

    def __init__(
        self,
        output_dir: str | Path,
        *,
        namespaces: tuple[str, ...] = ("frontend", "backend"),
        protected_namespaces: tuple[str, ...] = ("backend",),
        allowed_exec_users: tuple[str, ...] = (),
        interactive_only: bool = True,
        execution_mode: str = "UNSPECIFIED",
        show_alerts: bool = True,
        show_events: bool = False,
    ) -> None:
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.alerts_path = self.output_dir / "alerts.jsonl"
        self.events_path = self.output_dir / "events.jsonl"
        self.namespaces = namespaces
        self.protected_namespaces = protected_namespaces
        self.allowed_exec_users = allowed_exec_users
        self.interactive_only = interactive_only
        self.execution_mode = execution_mode
        self.show_alerts = show_alerts
        self.show_events = show_events
        self._lock = Lock()
        self._pod_fingerprints: dict[str, str] = {}
        self._pod_generation: dict[str, int] = {}
        self._audit_ids: set[str] = set()
        self._audit_order: list[str] = []
        self.alert_count = 0
        self.event_count = 0
        self.pod_events = 0
        self.audit_events = 0
        self.k8s_events = 0
        self.by_rule = {"B2": 0, "B3": 0}

    def _write(self, path: Path, record: Mapping[str, Any]) -> None:
        with path.open("a", encoding="utf-8") as fp:
            fp.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")

    def _emit_event(self, record: Mapping[str, Any]) -> None:
        with self._lock:
            self._write(self.events_path, record)
            self.event_count += 1
        if self.show_events and record.get("source") in ("K8S_POD_WATCH", "K8S_API_AUDIT"):
            print(f"[B1 {record['source']}] {record.get('event_type')} "
                  f"{record.get('namespace')}/{record.get('pod')} "
                  f"{record.get('actor', '')}", flush=True)

    def _emit_alert(self, alert: dict[str, Any], key: str) -> None:
        alert = dict(alert)
        alert["schema_version"] = "1.0"
        alert["execution_mode"] = self.execution_mode
        alert["event_id"] = sha256(key.encode("utf-8")).hexdigest()[:24]
        alert["observed_at"] = alert.get("observed_at") or utc_now()
        with self._lock:
            self._write(self.alerts_path, alert)
            self.alert_count += 1
            self.by_rule[alert["rule_id"]] += 1
            if self.show_alerts:
                print(json.dumps(alert, ensure_ascii=False, sort_keys=True), flush=True)

    def process_pod_event(self, event: Mapping[str, Any]) -> dict[str, Any] | None:
        event_type = str(event.get("type") or "")
        if event_type not in ("ADDED", "MODIFIED", "DELETED", "SNAPSHOT"):
            return None
        pod = to_dict(event.get("object"))
        metadata = to_dict(pod.get("metadata"))
        namespace = str(metadata.get("namespace") or "default")
        if self.namespaces and namespace not in self.namespaces:
            return None
        name = str(metadata.get("name") or "unknown")
        uid = str(metadata.get("uid") or "")
        cache_key = f"{namespace}/{name}/{uid}"
        self._emit_event({
            "source": "K8S_POD_WATCH", "execution_mode": self.execution_mode,
            "event_type": event_type, "namespace": namespace, "pod": name,
            "pod_uid": uid, "observed_at": utc_now(),
        })
        with self._lock:
            self.pod_events += 1
        if event_type == "DELETED":
            with self._lock:
                self._pod_fingerprints.pop(cache_key, None)
                self._pod_generation[cache_key] = self._pod_generation.get(cache_key, 0) + 1
            return None

        finding = detect_privileged_pod(pod)
        if finding is None:
            with self._lock:
                self._pod_fingerprints.pop(cache_key, None)
            return None
        fingerprint = sha256(json.dumps(finding["evidence"], sort_keys=True).encode()).hexdigest()
        with self._lock:
            if self._pod_fingerprints.get(cache_key) == fingerprint:
                return None
            self._pod_fingerprints[cache_key] = fingerprint
        self._emit_alert(
            finding,
            f"B2/{cache_key}/{fingerprint}/{self._pod_generation.get(cache_key, 0)}",
        )
        return finding

    def process_audit_event(self, audit: Mapping[str, Any]) -> dict[str, Any] | None:
        """Record relevant exec audit events, including allowed and denied attempts.

        Multiple audit stages with one auditID represent one API request, so do
        not count or alert for the same request twice.
        """
        if audit.get("stage") not in ("ResponseStarted", "ResponseComplete"):
            return None
        target = get_exec_target(audit)
        if target is None:
            return None
        namespace, pod = target
        if self.namespaces and namespace not in self.namespaces:
            return None
        audit_id = str(audit.get("auditID") or "")
        key = audit_id or sha256(json.dumps(audit, sort_keys=True).encode()).hexdigest()
        with self._lock:
            if key in self._audit_ids:
                return None
            self._audit_ids.add(key)
            self._audit_order.append(key)
            if len(self._audit_order) > 10000:
                old = self._audit_order.pop(0)
                self._audit_ids.discard(old)
        user = str(to_dict(audit.get("user")).get("username") or "unknown")
        code = to_dict(audit.get("responseStatus")).get("code")
        self._emit_event({
            "source": "K8S_API_AUDIT", "execution_mode": self.execution_mode,
            "event_type": "EXEC_API_REQUEST", "namespace": namespace, "pod": pod,
            "actor": user, "http_status": code, "audit_id": audit_id,
            "observed_at": audit.get("stageTimestamp") or utc_now(),
        })
        with self._lock:
            self.audit_events += 1
        finding = detect_unauthorized_exec(
            audit,
            protected_namespaces=self.protected_namespaces,
            allowed_users=self.allowed_exec_users,
            interactive_only=self.interactive_only,
        )
        if finding is not None:
            self._emit_alert(finding, f"B3/{key}")
        return finding

    def process_k8s_event(self, event: Mapping[str, Any]) -> None:
        obj = to_dict(event.get("object"))
        metadata = to_dict(obj.get("metadata"))
        namespace = str(metadata.get("namespace") or "default")
        if self.namespaces and namespace not in self.namespaces:
            return
        involved = to_dict(obj.get("involvedObject"))
        self._emit_event({
            "source": "K8S_EVENT_STREAM", "execution_mode": self.execution_mode,
            "event_type": str(event.get("type") or ""),
            "namespace": namespace, "pod": involved.get("name"),
            "reason": obj.get("reason"), "observed_at": utc_now(),
        })
        with self._lock:
            self.k8s_events += 1


def _jsonl_records(path: str | Path):
    with Path(path).open("r", encoding="utf-8") as stream:
        for number, line in enumerate(stream, start=1):
            if not line.strip():
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError as exc:
                LOGGER.warning("Skip invalid JSON at %s:%s: %s", path, number, exc)
                continue
            if isinstance(obj, dict):
                yield obj


def run_replay(args: argparse.Namespace, pipeline: DetectionPipeline) -> None:
    if not args.pod_events and not args.audit_events:
        raise ValueError("Replay needs --pod-events and/or --audit-events")
    if args.pod_events:
        for pod_event in _jsonl_records(args.pod_events):
            pipeline.process_pod_event(pod_event)
    if args.audit_events:
        for audit_event in _jsonl_records(args.audit_events):
            pipeline.process_audit_event(audit_event)
    LOGGER.info("Replay completed: alerts=%s events=%s", pipeline.alert_count, pipeline.event_count)


def _load_client():
    try:
        from kubernetes import client, config, watch  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError("LIVE mode requires: pip install -r requirements.txt") from exc
    try:
        config.load_kube_config()
    except config.config_exception.ConfigException:
        config.load_incluster_config()
    return client, watch


def watch_pod_api(pipeline: DetectionPipeline, stopped: Event) -> None:
    """List + watch with resourceVersion, retry on transient watch closures."""
    client, watch = _load_client()
    api = client.CoreV1Api()
    serializer = client.ApiClient()
    resource_version: str | None = None
    while not stopped.is_set():
        try:
            if not resource_version:
                snapshot = api.list_pod_for_all_namespaces(_request_timeout=30)
                for pod in snapshot.items:
                    pipeline.process_pod_event({
                        "type": "SNAPSHOT", "object": serializer.sanitize_for_serialization(pod),
                    })
                resource_version = snapshot.metadata.resource_version
            stream = watch.Watch()
            for event in stream.stream(
                api.list_pod_for_all_namespaces,
                resource_version=resource_version,
                timeout_seconds=30,
                _request_timeout=45,
            ):
                if stopped.is_set():
                    stream.stop()
                    break
                obj = event.get("object")
                if obj is None:
                    continue
                rv = getattr(getattr(obj, "metadata", None), "resource_version", None)
                if rv:
                    resource_version = rv
                pipeline.process_pod_event({
                    "type": event.get("type"),
                    "object": serializer.sanitize_for_serialization(obj),
                })
        except Exception as exc:
            if getattr(exc, "status", None) == 410:  # expired resourceVersion
                resource_version = None
            LOGGER.error("Pod watch failure: %s; retrying", exc)
            stopped.wait(3)


def watch_k8s_events(pipeline: DetectionPipeline, stopped: Event) -> None:
    client, watch = _load_client()
    api = client.CoreV1Api()
    serializer = client.ApiClient()
    rv: str | None = None
    while not stopped.is_set():
        try:
            if not rv:
                listed = api.list_event_for_all_namespaces(_request_timeout=30)
                rv = listed.metadata.resource_version
            stream = watch.Watch()
            for event in stream.stream(
                api.list_event_for_all_namespaces, resource_version=rv,
                timeout_seconds=30, _request_timeout=45,
            ):
                if stopped.is_set():
                    stream.stop()
                    break
                obj = event.get("object")
                if obj is None:
                    continue
                new_rv = getattr(getattr(obj, "metadata", None), "resource_version", None)
                if new_rv:
                    rv = new_rv
                pipeline.process_k8s_event({
                    "type": event.get("type"),
                    "object": serializer.sanitize_for_serialization(obj),
                })
        except Exception as exc:
            if getattr(exc, "status", None) == 410:
                rv = None
            LOGGER.error("K8s Event watch failure: %s; retrying", exc)
            stopped.wait(3)


def _parse_audit_line(line: str, pipeline: DetectionPipeline) -> None:
    try:
        record = json.loads(line)
    except json.JSONDecodeError:
        return  # Docker command stderr or incomplete/non-JSON line.
    if isinstance(record, dict):
        pipeline.process_audit_event(record)


def follow_audit_file(path: str, pipeline: DetectionPipeline, stopped: Event) -> None:
    """Follow a host-visible audit JSONL file; requires file to pre-exist."""
    while not stopped.is_set():
        try:
            with open(path, "r", encoding="utf-8") as fp:
                fp.seek(0, 2)  # only new audit events after watcher launch
                while not stopped.is_set():
                    line = fp.readline()
                    if line:
                        _parse_audit_line(line, pipeline)
                    else:
                        stopped.wait(0.2)
        except OSError as exc:
            LOGGER.error("Audit file unavailable: %s; retrying", exc)
            stopped.wait(3)


def follow_audit_docker(node: str, pipeline: DetectionPipeline, stopped: Event) -> None:
    """Stream Kind's audit log without needing host OS mount paths."""
    command = [
        "docker", "exec", node, "tail", "-n", "0", "-F",
        "/var/log/kubernetes/kube-apiserver-audit.log",
    ]
    while not stopped.is_set():
        try:
            process = subprocess.Popen(
                command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, encoding="utf-8", errors="replace", bufsize=1,
            )
            assert process.stdout is not None
            for line in process.stdout:
                if stopped.is_set():
                    break
                _parse_audit_line(line, pipeline)
            if stopped.is_set():
                process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            error = process.stderr.read().strip() if process.stderr else ""
            if not stopped.is_set():
                LOGGER.error("Audit Docker stream stopped (code %s): %s", process.returncode, error)
        except OSError as exc:
            LOGGER.error("Cannot run Docker audit stream: %s", exc)
        stopped.wait(3)


def _run_worker(label: str, target, stopped: Event, failed: Event) -> None:
    try:
        target()
    except Exception:
        LOGGER.exception("Fatal error in %s", label)
        failed.set()
        stopped.set()


def run_live(args: argparse.Namespace, pipeline: DetectionPipeline) -> bool:
    stopped = Event()
    failed = Event()
    signal.signal(signal.SIGINT, lambda *_: stopped.set())
    signal.signal(signal.SIGTERM, lambda *_: stopped.set())

    targets = [("pod", lambda: watch_pod_api(pipeline, stopped))]
    if not args.no_k8s_events:
        targets.append(("events", lambda: watch_k8s_events(pipeline, stopped)))
    if args.audit_source == "docker":
        targets.append(("audit", lambda: follow_audit_docker(args.audit_node, pipeline, stopped)))
    elif args.audit_source == "file":
        if not args.audit_file:
            raise ValueError("--audit-source file requires --audit-file")
        targets.append(("audit", lambda: follow_audit_file(args.audit_file, pipeline, stopped)))
    else:
        LOGGER.warning("--audit-source none: B3 cannot be detected in LIVE mode")

    workers = [
        Thread(target=_run_worker, args=(label, target, stopped, failed), name=label, daemon=True)
        for label, target in targets
    ]
    LOGGER.info("LIVE watcher: namespaces=%s protected=%s audit=%s",
                pipeline.namespaces, pipeline.protected_namespaces, args.audit_source)
    for worker in workers:
        worker.start()
    while not stopped.wait(0.3):
        pass
    LOGGER.info("Stopping watcher; alerts=%s events=%s", pipeline.alert_count, pipeline.event_count)
    return not failed.is_set()


def split_csv(value: str) -> tuple[str, ...]:
    return tuple(x.strip() for x in value.split(",") if x.strip())


def main() -> int:
    parser = argparse.ArgumentParser(description="B1/B2/B3 Kubernetes Security Watcher")
    parser.add_argument("--mode", choices=("replay", "live"), default="replay")
    parser.add_argument("--output-dir", default="output")
    parser.add_argument("--namespaces", default="frontend,backend")
    parser.add_argument("--protected-namespaces", default="backend")
    parser.add_argument("--allow-exec-users", default="", help="Comma-separated allowlist of Kubernetes usernames")
    parser.add_argument("--detect-all-exec", action="store_true", help="B3 also flags noninteractive exec")
    parser.add_argument("--pod-events", help="JSONL Pod watch events (replay mode)")
    parser.add_argument("--audit-events", help="JSONL Kubernetes API audit events (replay mode)")
    parser.add_argument("--audit-source", choices=("docker", "file", "none"), default="docker")
    parser.add_argument("--audit-node", default="kind-control-plane")
    parser.add_argument("--audit-file", help="Host-visible JSONL audit file for --audit-source file")
    parser.add_argument("--no-k8s-events", action="store_true")
    parser.add_argument("--quiet-events", action="store_true", help="Do not print B1 event summary lines")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s", stream=sys.stderr)
    pipeline = DetectionPipeline(
        args.output_dir,
        namespaces=split_csv(args.namespaces),
        protected_namespaces=split_csv(args.protected_namespaces),
        allowed_exec_users=split_csv(args.allow_exec_users),
        interactive_only=not args.detect_all_exec,
        execution_mode=args.mode.upper(),
        show_events=args.mode == "live" and not args.quiet_events,
    )
    try:
        if args.mode == "replay":
            run_replay(args, pipeline)
        else:
            if not run_live(args, pipeline):
                return 1
    except (ValueError, OSError, RuntimeError) as exc:
        LOGGER.error("Cannot start watcher: %s", exc)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
