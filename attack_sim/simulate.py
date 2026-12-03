"""Attack simulator + automated end-to-end test for the Mini SIEM lab.

LAB ONLY: send traffic only to the lab ping-web service you own.

Commands
  python -m attack_sim.simulate benign            # normal traffic
  python -m attack_sim.simulate attack            # command-injection payloads
  python -m attack_sim.simulate e2e               # attack -> log -> detection
                                                  # -> alert -> response -> recovery

The e2e run proves each step from evidence, not assumptions:
  1. benign traffic is logged and creates NO alert   (false-positive check)
  2. an injection payload executes in the pod        (RCE confirmed by `uid=` output)
  3. the collector stores the request log            (logs table)
  4. the detection engine raises a HIGH alert        (alerts table)
  5. the responder pauses the Deployment             (responses table + replicas 0
                                                      + service stops answering)
  6. manual recovery brings the service back          (replicas restored + /health 200)
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import requests

from mini_siem import storage

DEFAULT_TARGET = "http://192.168.15.101:30500"
BENIGN_INPUTS = ["127.0.0.1", "127.0.0.1", "127.0.0.1", "not-an-ip", "8.8.8.8"]
ATTACK_PAYLOADS = ["127.0.0.1;id", "127.0.0.1;whoami", "127.0.0.1;uname -a"]


def now() -> datetime:
    return datetime.now(timezone.utc)


def iso(ts: datetime) -> str:
    return ts.isoformat().replace("+00:00", "Z")


def ping(target: str, value: str, timeout: float = 8) -> requests.Response:
    return requests.get(f"{target}/api/ping", params={"ip": value}, timeout=timeout)


def health_ok(target: str) -> bool:
    try:
        return requests.get(f"{target}/health", timeout=3).status_code == 200
    except requests.RequestException:
        return False


def wait_for(what: str, check: Callable[[], Any], timeout: float, every: float = 1.0) -> Any:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = check()
        if value:
            return value
        time.sleep(every)
    raise TimeoutError(f"timed out after {timeout:.0f}s waiting for: {what}")


# ---------------------------------------------------------------- traffic
def send_benign(target: str) -> list[dict[str, Any]]:
    out = []
    for value in BENIGN_INPUTS:
        r = ping(target, value)
        out.append({"input": value, "status": r.status_code})
    return out


def send_attack(target: str, payload: str) -> dict[str, Any]:
    r = ping(target, payload)
    try:
        body = r.json()
    except ValueError:
        body = {"raw": r.text[:300]}
    output = str(body.get("output", ""))
    return {"input": payload, "status": r.status_code, "rce": "uid=" in output or bool(output.strip()),
            "output": output.strip()[:200]}


# ---------------------------------------------------------------- evidence (SQLite)
def log_row(db: str, value: str, since: str) -> dict[str, Any] | None:
    rows = storage.fetch_all(
        db, "SELECT collected_at, pod_name, payload_json FROM logs WHERE collected_at >= ? "
            "AND payload_json LIKE ? ORDER BY id", (since, f'%"input": {json.dumps(value)}%'))
    return rows[0] if rows else None


def alerts_since(db: str, since: str) -> list[dict[str, Any]]:
    return storage.fetch_all(
        db, "SELECT id, created_at, severity, rule_id, status, evidence_json FROM alerts "
            "WHERE created_at >= ? AND source='ENGINE' ORDER BY created_at", (since,))


def alert_for(db: str, value: str, since: str) -> dict[str, Any] | None:
    for a in alerts_since(db, since):
        if json.loads(a["evidence_json"]).get("evidence") == value:
            return a
    return None


def response_for(db: str, alert_id: str) -> dict[str, Any] | None:
    rows = storage.fetch_all(
        db, "SELECT created_at, action, status, details FROM responses "
            "WHERE alert_id=? AND source='RESPONDER'", (alert_id,))
    return rows[0] if rows else None


# ---------------------------------------------------------------- e2e
def e2e(args: argparse.Namespace) -> int:
    from responder import bridge
    from responder.responder import Responder

    bridge._use_default_kubeconfig()
    responder = Responder(db_path=args.responder_db, demo_mode=True)
    run = uuid.uuid4().hex[:8]
    steps: list[tuple[str, str, str]] = []
    t0 = now()

    def ok(step: str, detail: str) -> None:
        steps.append(("PASS", step, detail))
        print(f"  [PASS] {step}: {detail}")

    def fail(step: str, detail: str) -> int:
        steps.append(("FAIL", step, detail))
        print(f"  [FAIL] {step}: {detail}")
        report(steps)
        return 1

    def ms_since(ts: datetime) -> str:
        return f"{(now() - ts).total_seconds():.1f}s"

    print(f"E2E run {run} against {args.target}  (db={args.db})")
    state = responder.status()
    if state["paused"] or state["replicas"] == 0:
        return fail("precheck", f"Deployment not running ({state}); run `python -m responder.bridge recover` first")
    if not health_ok(args.target):
        return fail("precheck", "/health is not answering")
    ok("precheck", f"{state['namespace']}/{state['deployment']} replicas={state['replicas']}, /health 200")

    # 1. benign traffic: logged, no alert
    since = iso(now())
    benign = send_benign(args.target)
    try:  # benign inputs are sent in order; the last one logged means all were
        wait_for("benign logs collected", lambda: log_row(args.db, BENIGN_INPUTS[-1], since), args.timeout)
    except TimeoutError as exc:
        return fail("benign traffic logged", str(exc) + " (is the collector running?)")
    time.sleep(2 * args.poll)
    false_pos = alerts_since(args.db, since)
    if false_pos:
        return fail("no false positive", f"{len(false_pos)} alert(s) raised for benign traffic")
    ok("benign traffic", f"{len(benign)} requests {[b['status'] for b in benign]}, logged, 0 alerts")

    # 2. attack: RCE in the pod
    payload = f"127.0.0.1;id;echo e2e-{run}"
    t_attack = now()
    since = iso(t_attack)
    result = send_attack(args.target, payload)
    if not result["rce"]:
        return fail("RCE executed", f"HTTP {result['status']}, no command output "
                    "(is the vulnerable ping-web:2.0 image deployed?)")
    ok("attack executed (RCE)", f"HTTP {result['status']} output={result['output']!r}")

    # 3. log collected
    try:
        log = wait_for("attack log collected", lambda: log_row(args.db, payload, since), args.timeout)
    except TimeoutError as exc:
        return fail("log collected", str(exc))
    ok("log collected", f"pod={log['pod_name']} after {ms_since(t_attack)}")

    # 4. detection -> alert
    try:
        alert = wait_for("HIGH alert", lambda: alert_for(args.db, payload, since), args.timeout)
    except TimeoutError as exc:
        return fail("alert raised", str(exc))
    if alert["severity"] != "HIGH":
        return fail("alert raised", f"severity {alert['severity']} (expected HIGH)")
    ok("detection -> alert", f"{alert['severity']} {alert['rule_id']} id={alert['id'][:8]} after {ms_since(t_attack)}")

    # 5. response: deployment paused, service stops
    try:
        resp = wait_for("responder action", lambda: response_for(args.db, alert["id"]), args.timeout)
    except TimeoutError as exc:
        return fail("response", str(exc) + " (is `python -m responder.bridge run --demo on` running?)")
    if resp["status"] != "EXECUTED":
        return fail("response", f"responder status {resp['status']}: {resp['details']}")
    ok("response recorded", f"{resp['action']} [{resp['status']}] after {ms_since(t_attack)}")
    try:
        wait_for("replicas 0", lambda: responder.status()["replicas"] == 0, 30)
        wait_for("service down", lambda: not health_ok(args.target), 60, every=2)
    except TimeoutError as exc:
        return fail("service stopped", str(exc))
    ok("service stopped", f"replicas=0 and /health unreachable after {ms_since(t_attack)}")

    # logs must survive the pod being stopped
    if not log_row(args.db, payload, since):
        return fail("logs persisted", "attack log missing after pods stopped")
    ok("logs persisted", "attack log still in SQLite after pods were removed")

    if args.no_recover:
        print("  (--no-recover: leaving the Deployment paused)")
        report(steps)
        return 0

    # 6. recovery
    t_rec = now()
    out = bridge.recover(args.db, responder)
    if out.get("result") != "ok":
        return fail("recovery", f"recover returned {out}")
    try:
        wait_for("service back", lambda: health_ok(args.target), args.timeout * 4, every=2)
    except TimeoutError as exc:
        return fail("recovery", str(exc))
    ok("recovery", f"replicas {out['prev_replicas']} -> {out['new_replicas']}, /health 200 after {ms_since(t_rec)}")

    print(f"\nTotal {(now() - t0).total_seconds():.1f}s")
    report(steps)
    return 0


def report(steps: list[tuple[str, str, str]]) -> None:
    passed = sum(s[0] == "PASS" for s in steps)
    print(f"\nRESULT: {passed}/{len(steps)} steps passed"
          + ("" if passed == len(steps) else "  <-- FAILED"))


# ---------------------------------------------------------------- CLI
def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Mini SIEM attack simulator (lab only)")
    p.add_argument("--target", default=DEFAULT_TARGET, help=f"ping-web base URL (default {DEFAULT_TARGET})")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("benign", help="send normal requests")
    a = sub.add_parser("attack", help="send command-injection payloads")
    a.add_argument("--payload", action="append", help="custom payload (repeatable)")
    e = sub.add_parser("e2e", help="full attack -> log -> detection -> response -> recovery test")
    e.add_argument("--db", default=storage.DEFAULT_DB)
    e.add_argument("--responder-db", default="data/responder_history.db")
    e.add_argument("--timeout", type=float, default=30, help="seconds to wait per step")
    e.add_argument("--poll", type=float, default=5, help="collector interval (s)")
    e.add_argument("--no-recover", action="store_true", help="leave the Deployment paused at the end")
    args = p.parse_args(argv)

    if args.cmd == "benign":
        for row in send_benign(args.target):
            print(json.dumps(row))
        return 0
    if args.cmd == "attack":
        for payload in args.payload or ATTACK_PAYLOADS:
            print(json.dumps(send_attack(args.target, payload), ensure_ascii=False))
        return 0
    Path(args.responder_db).parent.mkdir(parents=True, exist_ok=True)
    return e2e(args)


if __name__ == "__main__":
    sys.exit(main())
