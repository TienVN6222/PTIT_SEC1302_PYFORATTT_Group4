#!/usr/bin/env python3
"""Seven-step OFFLINE simulator using the SAME detection pipeline as LIVE.

No Docker, Kind, Calico, or Kubernetes audit log is queried by this file.
Events are generated at runtime; expected counts serve as acceptance tests only.
"""
from __future__ import annotations

import argparse
from contextlib import nullcontext
from datetime import datetime, timezone
import json
from pathlib import Path
import time
from uuid import uuid4

from watcher import DetectionPipeline, utc_now


def make_pod(name: str, *, namespace: str = "backend", kind: str = "normal") -> dict:
    """Build a Kubernetes-shaped Pod document entirely in memory."""
    container = {
        "name": "app", "image": "busybox:1.36",
        "securityContext": {"privileged": kind == "privileged"},
    }
    spec = {"containers": [container]}
    if kind == "hostpath":
        spec["volumes"] = [{"name": "host-etc", "hostPath": {"path": "/etc/kubernetes"}}]
    return {
        "apiVersion": "v1", "kind": "Pod",
        "metadata": {"namespace": namespace, "name": name, "uid": uuid4().hex},
        "spec": spec,
    }


def make_audit_exec(pod: str, actor: str, *, code: int = 101, interactive: bool = True) -> dict:
    """Generate an illustrative audit event, NOT a record from API Server."""
    yn = str(interactive).lower()
    return {
        "apiVersion": "audit.k8s.io/v1", "kind": "Event",
        "auditID": str(uuid4()),
        "verb": "get",  # WebSocket-style exec; 101 means upgraded connection.
        "stage": "ResponseStarted" if code == 101 else "ResponseComplete",
        "user": {"username": actor},
        "requestURI": (
            f"/api/v1/namespaces/backend/pods/{pod}/exec?"
            f"command=sh&stdin={yn}&tty={yn}"
        ),
        "objectRef": {
            "namespace": "backend", "resource": "pods", "subresource": "exec", "name": pod,
        },
        "responseStatus": {"code": code},
        "stageTimestamp": utc_now(),
    }


def print_progress(current: int, total: int) -> None:
    width = 28
    filled = int(width * current / total)
    print(f"[{current:02d}/{total:02d}] [{'#' * filled}{'-' * (width-filled)}] {current/total:6.1%}", flush=True)


def run_demo(*, output_dir: str | Path = "output/demo", delay: float = 0.2, verbose: bool = True):
    """Run seven actions; report results obtained from the detection functions."""
    if delay < 0:
        raise ValueError("--delay must be >= 0")
    run_dir = Path(output_dir) / f"run_{datetime.now(timezone.utc):%Y%m%d_%H%M%S}_{uuid4().hex[:6]}"
    pipeline = DetectionPipeline(
        run_dir, namespaces=("frontend", "backend"),
        protected_namespaces=("backend",),
        allowed_exec_users=("lab-admin",), execution_mode="OFFLINE_SIMULATION",
        show_alerts=verbose,
    )
    tag = uuid4().hex[:7]
    backend = make_pod("backend-api-" + tag)
    privileged = make_pod("privileged-demo-" + tag, kind="privileged")
    hostpath = make_pod("hostpath-demo-" + tag, namespace="frontend", kind="hostpath")

    actions = [
        ("B1 - Pod binh thuong", "B1", "POD", {"type": "ADDED", "object": backend}),
        ("B2 - Pod privileged=true", "B2", "POD", {"type": "ADDED", "object": privileged}),
        ("B2 - Su kien MODIFIED trung lap", "B2", "POD", {"type": "MODIFIED", "object": privileged}),
        ("B2 - hostPath /etc/kubernetes", "B2", "POD", {"type": "ADDED", "object": hostpath}),
        ("B3 - exec boi lab-admin duoc phep", "B3", "AUDIT", make_audit_exec(backend["metadata"]["name"], "lab-admin")),
        ("B3 - exec boi student-lab khong duoc phep", "B3", "AUDIT", make_audit_exec(backend["metadata"]["name"], "student-lab")),
        ("B3 - yeu cau exec bi API tu choi (403)", "B3", "AUDIT", make_audit_exec(backend["metadata"]["name"], "blocked-user", code=403)),
    ]

    print("\n=== TRUONG HAI: B1 + B2 + B3 | DEMO TU DONG ===")
    print("MODE: OFFLINE_SIMULATION - KHONG DOC SU KIEN KUBERNETES THAT")
    print("EVENT SOURCE: run_demo.py -> make_pod() va make_audit_exec()")
    print("DETECTION: engine/rules.py dung chung voi watcher.py (LIVE)")
    print_progress(0, len(actions))

    for i, (label, rule, kind, data) in enumerate(actions, start=1):
        print(f"\n[ACTION {i}/{len(actions)}] {label}", flush=True)
        before = pipeline.alert_count
        if kind == "POD":
            obj = data["object"]
            print(f"[B1 POD] {data['type']} {obj['metadata']['namespace']}/{obj['metadata']['name']}")
            pipeline.process_pod_event(data)
        else:
            ref = data["objectRef"]
            print(f"[B1 AUDIT] {data['user']['username']} -> {ref['namespace']}/{ref['name']}/exec "
                  f"HTTP {data['responseStatus']['code']}")
            pipeline.process_audit_event(data)
        new_alerts = pipeline.alert_count - before
        print(f"[{rule}] So canh bao moi: {new_alerts}; tong: {pipeline.alert_count}", flush=True)
        print_progress(i, len(actions))
        if i < len(actions) and delay > 0:
            time.sleep(delay)

    counts = {
        "pod_events": pipeline.pod_events,
        "audit_events": pipeline.audit_events,
        "k8s_events": pipeline.k8s_events,
        "events_written": pipeline.event_count,
        "alerts": pipeline.alert_count,
        "b2_alerts": pipeline.by_rule["B2"],
        "b3_alerts": pipeline.by_rule["B3"],
    }
    # These are acceptance conditions; the observed values above come from code execution.
    checks = {
        "received_all_seven_events": counts["pod_events"] + counts["audit_events"] == 7,
        "wrote_seven_event_records": counts["events_written"] == 7,
        "identified_two_b2_violations": counts["b2_alerts"] == 2,
        "identified_one_b3_violation": counts["b3_alerts"] == 1,
        "no_duplicate_alert": counts["alerts"] == 3,
    }
    passed = all(checks.values())
    (run_dir / "acceptance.json").write_text(json.dumps({
        "mode": "OFFLINE_SIMULATION",
        "event_source": "run_demo.py: make_pod() and make_audit_exec()",
        "counts": counts, "checks": checks, "passed": passed,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("\n=== KET QUA TINH TU SU KIEN DUOC XU LY ===")
    for key, value in counts.items():
        print(f"{key}: {value}")
    print("DEMO ACCEPTANCE:", "PASS" if passed else "FAIL")
    print("Output:", run_dir.resolve())
    print("Luu y: Ket qua chi xac nhan MO PHONG, chua phai Kind/Calico that.")
    return passed, run_dir


def main() -> int:
    parser = argparse.ArgumentParser(description="Tu dong kiem thu B1/B2/B3, khong can Kind")
    parser.add_argument("--delay", type=float, default=0.2, help="Thoi gian nghi giua cac buoc (giay)")
    parser.add_argument("--output-dir", default="output/demo")
    args = parser.parse_args()
    try:
        passed, _ = run_demo(output_dir=args.output_dir, delay=args.delay)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
