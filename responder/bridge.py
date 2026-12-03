"""Alert -> Responder bridge (connects Detection Engine output to the Responder).

Loop:
  1. read new OPEN HIGH alerts that the Detection Engine stored in the Mini
     SIEM SQLite database (``alerts`` table, source='ENGINE');
  2. hand each one to ``Responder.handle_alert()`` (pause the Deployment in
     demo mode, only log the action in dry-run mode);
  3. write the outcome to the ``responses`` table (shown on the dashboard)
     and move the alert out of OPEN so it is handled exactly once.

Only alerts created *after* the bridge starts are handled, unless
``--include-existing`` is given, so old alerts never stop the service.

Commands
  python -m responder.bridge run [--demo on|off] [--interval 2] [--once]
  python -m responder.bridge recover      # manual recovery (scale back up)
  python -m responder.bridge status

Environment
  SIEM_DB          Mini SIEM database (default data/mini_siem.db)
  RESPONDER_DB     Responder's own action history (default data/responder_history.db)
  KUBECONFIG       defaults to secrets/responder.kubeconfig (least-privilege
                   ServiceAccount that can only get/patch demo/ping-web)
  DEMO_MODE        on/off, default off (dry-run)
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import signal
import time
from pathlib import Path
from typing import Any

from mini_siem import storage
from mini_siem.parser import utc_now

from .responder import Responder

LOG = logging.getLogger("responder.bridge")
ROOT = Path(__file__).resolve().parent.parent
DEFAULT_KUBECONFIG = ROOT / "secrets" / "responder.kubeconfig"

# Responder result -> responses.status shown on the dashboard
RESULT_STATUS = {
    "ok": "EXECUTED",
    "dry-run": "DRY_RUN",
    "noop": "NOOP",
    "refused": "REFUSED",
    "ignored": "IGNORED",
    "error": "FAILED",
}
# responses.status -> new alerts.status (anything not OPEN is never re-handled)
ALERT_STATUS = {
    "EXECUTED": "CONTAINED",
    "NOOP": "CONTAINED",
    "DRY_RUN": "DRY_RUN",
    "FAILED": "RESPONSE_FAILED",
    "REFUSED": "NO_ACTION",
    "IGNORED": "NO_ACTION",
}


def pending_alerts(db_path: str | Path, since: str | None) -> list[dict[str, Any]]:
    """OPEN HIGH alerts from the engine that have no Responder record yet."""
    query = (
        "SELECT * FROM alerts WHERE status='OPEN' AND source='ENGINE' "
        "AND severity='HIGH' "
        "AND id NOT IN (SELECT alert_id FROM responses "
        "               WHERE alert_id IS NOT NULL AND source='RESPONDER')"
    )
    args: tuple[Any, ...] = ()
    if since:
        query += " AND created_at >= ?"
        args = (since,)
    return storage.fetch_all(db_path, query + " ORDER BY created_at ASC", args)


def _evidence(row: dict[str, Any]) -> dict[str, Any]:
    try:
        value = json.loads(row.get("evidence_json") or "{}")
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def _set_alert_status(db_path: str | Path, alert_id: str, status: str) -> None:
    with storage.connect(db_path) as conn:
        conn.execute("UPDATE alerts SET status=? WHERE id=?", (status, alert_id))


def _action_label(kind: str, out: dict[str, Any], responder: Responder) -> str:
    target = f"{responder.namespace}/{responder.deployment}"
    prev, new = out.get("prev_replicas"), out.get("new_replicas")
    label = f"{kind} Deployment {target}"
    if prev is not None and new is not None:
        label += f" ({prev} -> {new})"
    return label


def handle_one(db_path: str | Path, responder: Responder, row: dict[str, Any]) -> str:
    """Send one alert to the Responder and record the result. Returns status."""
    ev = _evidence(row)
    alert = {
        "id": row["id"],
        "severity": row["severity"],
        "reason": f"{row['rule_id']}: {ev.get('evidence', '')}"[:300],
        "namespace": row["namespace"],
        # Deployment comes from Kubernetes metadata (see detection_bridge).
        "deployment": ev.get("deployment") or responder.deployment,
    }
    out = responder.handle_alert(alert)
    status = RESULT_STATUS.get(out.get("result", ""), "FAILED")
    storage.record_response(
        db_path,
        action=_action_label("Pause", out, responder),
        status=status,
        namespace=row["namespace"],
        pod_name=row["pod_name"],
        alert_id=row["id"],
        details=str(out.get("detail", ""))[:1000],
        source="RESPONDER",
    )
    _set_alert_status(db_path, row["id"], ALERT_STATUS.get(status, "NO_ACTION"))
    LOG.info("alert %s -> %s (%s)", row["id"], status, out.get("detail", ""))
    return status


def run_once(db_path: str | Path, responder: Responder, since: str | None) -> int:
    rows = pending_alerts(db_path, since)
    for row in rows:
        handle_one(db_path, responder, row)
    return len(rows)


def recover(db_path: str | Path, responder: Responder) -> dict[str, Any]:
    out = responder.recover(reason="manual recovery via bridge")
    storage.record_response(
        db_path,
        action=_action_label("Recover", out, responder),
        status=RESULT_STATUS.get(out.get("result", ""), "FAILED"),
        namespace=responder.namespace,
        pod_name=responder.deployment,
        alert_id=None,
        details=str(out.get("detail", ""))[:1000],
        source="RESPONDER",
    )
    return out


def _use_default_kubeconfig() -> None:
    if not os.environ.get("KUBECONFIG") and DEFAULT_KUBECONFIG.exists():
        os.environ["KUBECONFIG"] = str(DEFAULT_KUBECONFIG)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Mini SIEM alert -> Responder bridge")
    p.add_argument("--db", default=storage.DEFAULT_DB, help="Mini SIEM SQLite database")
    p.add_argument("--responder-db",
                   default=os.environ.get("RESPONDER_DB", "data/responder_history.db"))
    p.add_argument("--demo", choices=["on", "off"],
                   help="on = really pause the Deployment; off = dry-run (default: DEMO_MODE env)")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="watch for new HIGH alerts and respond")
    r.add_argument("--interval", type=float, default=2.0)
    r.add_argument("--once", action="store_true", help="one pass, then exit")
    r.add_argument("--include-existing", action="store_true",
                   help="also handle OPEN alerts created before the bridge started")
    sub.add_parser("recover", help="restore the Deployment paused by the Responder")
    sub.add_parser("status", help="show Deployment state as seen by the Responder")
    return p


def main(argv: list[str] | None = None) -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    args = build_parser().parse_args(argv)
    _use_default_kubeconfig()
    storage.init_db(args.db)
    Path(args.responder_db).parent.mkdir(parents=True, exist_ok=True)
    demo = None if args.demo is None else args.demo == "on"
    responder = Responder(db_path=args.responder_db, demo_mode=demo)

    if args.cmd == "recover":
        print(json.dumps(recover(args.db, responder), indent=2, ensure_ascii=False))
        return
    if args.cmd == "status":
        print(json.dumps(responder.status(), indent=2, ensure_ascii=False, default=str))
        return

    since = None if args.include_existing else utc_now()
    mode = "DEMO (enforce)" if responder.demo_mode else "DRY-RUN"
    LOG.info("bridge started: mode=%s target=%s/%s db=%s handling alerts since %s",
             mode, responder.namespace, responder.deployment, args.db, since or "the beginning")
    storage.update_health(args.db, "responder_bridge", "OK", f"started, mode={mode}")

    stop = {"flag": False}
    signal.signal(signal.SIGTERM, lambda *_: stop.update(flag=True))
    while not stop["flag"]:
        try:
            handled = run_once(args.db, responder, since)
            storage.update_health(args.db, "responder_bridge", "OK",
                                  f"mode={mode}, handled_this_cycle={handled}")
        except Exception as exc:  # keep running; error is visible on dashboard
            LOG.exception("bridge cycle failed")
            storage.update_health(args.db, "responder_bridge", "ERROR", str(exc))
        if args.once:
            break
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
