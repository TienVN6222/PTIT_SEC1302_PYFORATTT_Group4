"""Local CLI and integration bridge for the teammate's Detection Engine."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from . import storage
from .parser import utc_now


def seed_demo(db_path: str) -> None:
    """Label all synthetic observations as DEMO; never impersonate real telemetry."""
    pod_uid = "DEMO-flask-pod-001"
    storage.upsert_pod(db_path, "frontend", pod_uid, "flask-web-demo", "Running", 0)
    samples = [
        {"level": "INFO", "method": "GET", "path": "/api/ping?ip=127.0.0.1", "source_ip": "10.0.0.20", "status_code": 200, "message": "Ping request"},
        {"level": "INFO", "method": "GET", "path": "/health", "source_ip": "10.0.0.20", "status_code": 200, "message": "Health check OK"},
        {"level": "WARNING", "method": "GET", "path": "/api/ping?ip=127.0.0.1%3Bid", "source_ip": "10.0.0.44", "status_code": 400, "message": "Suspicious input (synthetic sample)"},
        {"level": "INFO", "method": "GET", "path": "/api/ping?ip=8.8.8.8", "source_ip": "10.0.0.20", "status_code": 200, "message": "Ping request"},
    ]
    for n, item in enumerate(samples):
        item["timestamp"] = utc_now()
        line = f"{utc_now()} {json.dumps(item)}"
        # Unique synthetic timestamp+index for demonstration of deduplication.
        storage.insert_log(db_path, "frontend", "flask-web-demo", pod_uid, "web", line + " " * n, source="DEMO")
    alert_id = storage.record_alert(
        db_path, "HIGH", "CI-001", "Possible command injection (DEMO)",
        "frontend", "flask-web-demo", "Synthetic alert for UI rehearsal",
        {"path": "/api/ping", "note": "Synthetic; NOT evidence of a real attack"}, source="DEMO",
    )
    storage.record_response(db_path, "Proposed quarantine", "DRY_RUN", "frontend", "flask-web-demo",
                            alert_id, "Only a synthetic demonstration - no cluster actions", source="DEMO")
    storage.record_connectivity(db_path, "flask-web-demo", "backend-demo:8080", "PASS", "BEFORE",
                                "Synthetic connection test")
    storage.update_health(db_path, "demo_seed", "OK", "Sample data inserted; not connected to Kubernetes")


def main() -> None:
    parser = argparse.ArgumentParser(description="Mini SIEM SQLite integration CLI")
    parser.add_argument("--db", default=storage.DEFAULT_DB, help="Path to the SQLite database")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init-db")
    sub.add_parser("seed-demo")
    sub.add_parser("stats")
    alert = sub.add_parser("alert", help="Called by Detection Engine to add one alert")
    alert.add_argument("--severity", required=True, choices=["LOW", "MEDIUM", "HIGH", "CRITICAL"])
    alert.add_argument("--rule-id", required=True)
    alert.add_argument("--title", required=True)
    alert.add_argument("--namespace", required=True)
    alert.add_argument("--pod", required=True)
    alert.add_argument("--description", default="")
    alert.add_argument("--evidence", default="{}", help="JSON object with rule evidence")
    alert.add_argument("--source", choices=["MANUAL", "ENGINE"], default="MANUAL")
    response = sub.add_parser("response", help="Called by Responder to record an action")
    response.add_argument("--action", required=True)
    response.add_argument("--status", required=True)
    response.add_argument("--namespace", required=True)
    response.add_argument("--pod", required=True)
    response.add_argument("--alert-id", default=None)
    response.add_argument("--details", default="")
    response.add_argument("--source", choices=["MANUAL", "RESPONDER"], default="MANUAL")
    connectivity = sub.add_parser("connectivity", help="Record a measured connectivity result")
    connectivity.add_argument("--source", required=True)
    connectivity.add_argument("--destination", required=True)
    connectivity.add_argument("--result", required=True)
    connectivity.add_argument("--phase", required=True)
    connectivity.add_argument("--detail", default="")
    args = parser.parse_args()
    storage.init_db(args.db)
    if args.command == "init-db":
        print(f"Database initialized: {Path(args.db).resolve()}")
    elif args.command == "seed-demo":
        seed_demo(args.db)
        print("DEMO data added (not real Kubernetes/Detection Engine events)")
    elif args.command == "stats":
        print(json.dumps(storage.get_summary(args.db), indent=2))
    elif args.command == "alert":
        evidence = json.loads(args.evidence)
        alert_id = storage.record_alert(args.db, args.severity, args.rule_id, args.title,
                                        args.namespace, args.pod, args.description, evidence, source=args.source)
        print(alert_id)
    elif args.command == "response":
        response_id = storage.record_response(args.db, args.action, args.status, args.namespace,
                                              args.pod, args.alert_id, args.details, source=args.source)
        print(response_id)
    elif args.command == "connectivity":
        storage.record_connectivity(args.db, args.source, args.destination, args.result,
                                    args.phase, args.detail)
        print("Connectivity result recorded")


if __name__ == "__main__":
    main()
