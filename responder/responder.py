#!/usr/bin/env python3
"""Responder: pause / recover ONE Deployment through the Kubernetes API.

Behaviour
  * handle_alert(): when demo mode is ON and an alert is HIGH, the target
    Deployment is paused (scaled to 0). The previous replica count is stored
    in an annotation on the Deployment itself, so recovery works even if the
    history database is lost.
  * Demo mode OFF = dry-run: the action is only logged, nothing is changed.
  * Scope guard: it only ever touches TARGET_NAMESPACE/TARGET_DEPLOYMENT.
    Alerts that name anything else are refused and logged.
  * Every decision (paused, noop, dry-run, ignored, refused, error, recovered)
    is written to a SQLite action history.

Config (environment variables)
  TARGET_NAMESPACE   default "demo"
  TARGET_DEPLOYMENT  default "ping-web"
  DEMO_MODE          on/off, default off (can be overridden with --demo)
  RESPONDER_DB       default "responder_history.db"
  KUBECONFIG         use the limited kubeconfig made by make_kubeconfig.sh

CLI examples
  python responder.py --demo on alert --id A-1 --severity HIGH --reason "exec into pod"
  python responder.py status
  python responder.py recover
  python responder.py history -n 20
"""
import argparse
import json
import os
import sqlite3
import sys
import threading
from datetime import datetime, timezone

NAMESPACE = os.environ.get("TARGET_NAMESPACE", "demo")
DEPLOYMENT = os.environ.get("TARGET_DEPLOYMENT", "ping-web")
DB_PATH = os.environ.get("RESPONDER_DB", "responder_history.db")

ANNOTATION_PREV = "responder.lab/paused-from-replicas"
ANNOTATION_TS = "responder.lab/paused-at"
API_TIMEOUT = 10  # seconds per API call


def env_demo_mode():
    return os.environ.get("DEMO_MODE", "off").strip().lower() in ("1", "true", "on", "yes")


def make_apps_client():
    """Build the Kubernetes AppsV1Api (imported lazily so tests need no cluster)."""
    from kubernetes import client, config

    try:
        config.load_kube_config()
    except Exception:
        config.load_incluster_config()
    return client.AppsV1Api()


def now_iso():
    return datetime.now(timezone.utc).isoformat()


class Responder:
    def __init__(self, apps=None, db_path=DB_PATH, namespace=NAMESPACE,
                 deployment=DEPLOYMENT, demo_mode=None):
        self.apps = apps if apps is not None else make_apps_client()
        self.namespace = namespace
        self.deployment = deployment
        self.demo_mode = env_demo_mode() if demo_mode is None else bool(demo_mode)
        self._lock = threading.Lock()
        self.db = sqlite3.connect(db_path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute(
            """CREATE TABLE IF NOT EXISTS action_history (
                   id INTEGER PRIMARY KEY AUTOINCREMENT,
                   ts TEXT NOT NULL,
                   alert_id TEXT,
                   severity TEXT,
                   action TEXT NOT NULL,
                   namespace TEXT,
                   deployment TEXT,
                   prev_replicas INTEGER,
                   new_replicas INTEGER,
                   demo_mode INTEGER,
                   result TEXT NOT NULL,
                   detail TEXT
               )"""
        )
        self.db.commit()

    # ---------- history ----------
    def _log(self, action, result, alert_id=None, severity=None, prev=None,
             new=None, detail="", namespace=None, deployment=None):
        with self._lock:
            self.db.execute(
                """INSERT INTO action_history
                   (ts, alert_id, severity, action, namespace, deployment,
                    prev_replicas, new_replicas, demo_mode, result, detail)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (now_iso(), alert_id, severity, action,
                 namespace or self.namespace, deployment or self.deployment,
                 prev, new, int(self.demo_mode), result, detail),
            )
            self.db.commit()
        return {"action": action, "result": result, "prev_replicas": prev,
                "new_replicas": new, "detail": detail}

    def history(self, limit=20):
        with self._lock:
            rows = self.db.execute(
                "SELECT * FROM action_history ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]

    # ---------- kubernetes helpers ----------
    def _read(self):
        return self.apps.read_namespaced_deployment(
            self.deployment, self.namespace, _request_timeout=API_TIMEOUT)

    def _patch(self, body):
        return self.apps.patch_namespaced_deployment(
            self.deployment, self.namespace, body, _request_timeout=API_TIMEOUT)

    @staticmethod
    def _replicas(dep):
        value = dep.spec.replicas
        return 1 if value is None else int(value)

    # ---------- public actions ----------
    def status(self):
        dep = self._read()
        ann = dep.metadata.annotations or {}
        ready = getattr(dep.status, "ready_replicas", None) or 0
        return {
            "namespace": self.namespace,
            "deployment": self.deployment,
            "replicas": self._replicas(dep),
            "ready_replicas": ready,
            "paused": ANNOTATION_PREV in ann,
            "paused_from_replicas": ann.get(ANNOTATION_PREV),
            "paused_at": ann.get(ANNOTATION_TS),
            "demo_mode": self.demo_mode,
        }

    def pause(self, alert_id=None, severity=None, reason=""):
        """Scale the target Deployment to 0 and remember how to undo it."""
        try:
            dep = self._read()
            ann = dep.metadata.annotations or {}
            replicas = self._replicas(dep)

            if ANNOTATION_PREV in ann:
                return self._log("pause", "noop", alert_id, severity, prev=replicas,
                                 new=replicas,
                                 detail=f"already paused (was {ann[ANNOTATION_PREV]}). {reason}")
            if replicas == 0:
                return self._log("pause", "noop", alert_id, severity, prev=0, new=0,
                                 detail=f"replicas already 0, nothing to pause. {reason}")
            if not self.demo_mode:
                return self._log("pause", "dry-run", alert_id, severity, prev=replicas,
                                 new=0,
                                 detail=f"demo mode OFF: would scale {replicas} -> 0. {reason}")

            self._patch({
                "metadata": {"annotations": {
                    ANNOTATION_PREV: str(replicas),
                    ANNOTATION_TS: now_iso(),
                }},
                "spec": {"replicas": 0},
            })
            return self._log("pause", "ok", alert_id, severity, prev=replicas, new=0,
                             detail=f"scaled {replicas} -> 0. {reason}")
        except Exception as exc:  # network error, 403, 404 ...
            return self._log("pause", "error", alert_id, severity, detail=str(exc))

    def recover(self, reason=""):
        """Restore the replica count saved when the Deployment was paused."""
        try:
            dep = self._read()
            ann = dep.metadata.annotations or {}
            current = self._replicas(dep)
            if ANNOTATION_PREV not in ann:
                return self._log("recover", "noop", prev=current, new=current,
                                 detail=f"not paused by responder, nothing to do. {reason}")
            target = int(ann[ANNOTATION_PREV])
            self._patch({
                "metadata": {"annotations": {ANNOTATION_PREV: None, ANNOTATION_TS: None}},
                "spec": {"replicas": target},
            })
            return self._log("recover", "ok", prev=current, new=target,
                             detail=f"scaled {current} -> {target}. {reason}")
        except Exception as exc:
            return self._log("recover", "error", detail=str(exc))

    def handle_alert(self, alert):
        """Entry point for the detection engine.

        alert example: {"id": "A-1", "severity": "HIGH", "reason": "exec into pod"}
        Optional keys "namespace"/"deployment" are checked against the scope guard.
        """
        alert_id = alert.get("id")
        severity = str(alert.get("severity", "")).upper()
        reason = alert.get("reason", "")
        ns = alert.get("namespace", self.namespace)
        dep = alert.get("deployment", self.deployment)

        if (ns, dep) != (self.namespace, self.deployment):
            return self._log("handle_alert", "refused", alert_id, severity,
                             detail=f"out of scope: {ns}/{dep}. Only "
                                    f"{self.namespace}/{self.deployment} may be touched",
                             namespace=ns, deployment=dep)
        if severity != "HIGH":
            return self._log("handle_alert", "ignored", alert_id, severity,
                             detail=f"severity {severity or 'unknown'} is below HIGH. {reason}")
        return self.pause(alert_id, severity, reason)


def build_parser():
    p = argparse.ArgumentParser(description="Responder for the ping-web Deployment")
    p.add_argument("--demo", choices=["on", "off"], help="override DEMO_MODE")
    p.add_argument("--db", default=DB_PATH)
    sub = p.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("alert", help="send an alert to the responder")
    a.add_argument("--id", dest="alert_id", default="manual")
    a.add_argument("--severity", default="HIGH")
    a.add_argument("--reason", default="")
    a.add_argument("--namespace")
    a.add_argument("--deployment")

    sub.add_parser("pause", help="manually pause (needs demo mode on)")
    sub.add_parser("recover", help="restore the paused Deployment")
    sub.add_parser("status", help="show current state")
    h = sub.add_parser("history", help="show action history")
    h.add_argument("-n", type=int, default=20)
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    demo = None if args.demo is None else (args.demo == "on")
    r = Responder(db_path=args.db, demo_mode=demo)

    if args.cmd == "alert":
        alert = {"id": args.alert_id, "severity": args.severity, "reason": args.reason}
        if args.namespace:
            alert["namespace"] = args.namespace
        if args.deployment:
            alert["deployment"] = args.deployment
        out = r.handle_alert(alert)
    elif args.cmd == "pause":
        out = r.pause(reason="manual")
    elif args.cmd == "recover":
        out = r.recover(reason="manual")
    elif args.cmd == "status":
        out = r.status()
    else:
        out = r.history(args.n)
    print(json.dumps(out, indent=2, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
