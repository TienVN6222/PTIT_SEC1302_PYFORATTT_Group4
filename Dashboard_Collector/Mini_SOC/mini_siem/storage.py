"""SQLite schema and safe data access for Mini SIEM.

For a lab on a single host. Multiple processes may read/write through WAL mode.
Do not put sensitive live production logs in this database.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from .parser import parse_log_line, redact, utc_now

DEFAULT_DB = os.environ.get("SIEM_DB", "data/mini_siem.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id TEXT NOT NULL UNIQUE,
    event_time TEXT NOT NULL,
    k8s_time TEXT,
    collected_at TEXT NOT NULL,
    namespace TEXT NOT NULL,
    pod_name TEXT NOT NULL,
    pod_uid TEXT NOT NULL,
    container_name TEXT NOT NULL,
    level TEXT NOT NULL,
    method TEXT NOT NULL,
    path TEXT NOT NULL,
    source_ip TEXT NOT NULL,
    status_code INTEGER,
    message TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    raw_line TEXT NOT NULL,
    parsed_json INTEGER NOT NULL CHECK(parsed_json IN (0, 1)),
    source TEXT NOT NULL DEFAULT 'K8S'
);
CREATE INDEX IF NOT EXISTS idx_logs_event_time ON logs(event_time DESC);
CREATE INDEX IF NOT EXISTS idx_logs_pod ON logs(namespace, pod_uid, k8s_time);
CREATE TABLE IF NOT EXISTS alerts (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    severity TEXT NOT NULL CHECK(severity IN ('LOW','MEDIUM','HIGH','CRITICAL')),
    rule_id TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    namespace TEXT NOT NULL,
    pod_name TEXT NOT NULL,
    evidence_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'OPEN',
    source TEXT NOT NULL DEFAULT 'ENGINE'
);
CREATE INDEX IF NOT EXISTS idx_alerts_created_at ON alerts(created_at DESC);
CREATE TABLE IF NOT EXISTS pods (
    namespace TEXT NOT NULL,
    pod_uid TEXT NOT NULL,
    pod_name TEXT NOT NULL,
    phase TEXT NOT NULL,
    restarts INTEGER NOT NULL,
    last_seen TEXT NOT NULL,
    present INTEGER NOT NULL DEFAULT 1 CHECK(present IN (0,1)),
    PRIMARY KEY(namespace, pod_uid)
);
CREATE TABLE IF NOT EXISTS responses (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    alert_id TEXT,
    namespace TEXT NOT NULL,
    pod_name TEXT NOT NULL,
    action TEXT NOT NULL,
    status TEXT NOT NULL,
    details TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'RESPONDER'
);
CREATE TABLE IF NOT EXISTS connectivity (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    checked_at TEXT NOT NULL,
    source_pod TEXT NOT NULL,
    destination TEXT NOT NULL,
    result TEXT NOT NULL,
    phase TEXT NOT NULL,
    detail TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS collector_health (
    collector_id TEXT PRIMARY KEY,
    last_check TEXT NOT NULL,
    last_success TEXT,
    state TEXT NOT NULL,
    detail TEXT NOT NULL
);
"""


@contextmanager
def connect(db_path: str | Path = DEFAULT_DB) -> Iterator[sqlite3.Connection]:
    path = Path(db_path).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        fd = os.open(path, os.O_CREAT | os.O_WRONLY, 0o600)
        os.close(fd)
    connection = sqlite3.connect(str(path), timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA busy_timeout = 10000")
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def init_db(db_path: str | Path = DEFAULT_DB) -> None:
    with connect(db_path) as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.executescript(SCHEMA)


def insert_log(
    db_path: str | Path,
    namespace: str,
    pod_name: str,
    pod_uid: str,
    container_name: str,
    raw_line: str,
    source: str = "K8S",
) -> bool:
    parsed = parse_log_line(raw_line)
    digest = hashlib.sha256(
        json.dumps([namespace, pod_uid, container_name, raw_line], ensure_ascii=False).encode()
    ).hexdigest()
    fields = {
        "event_id": digest,
        "collected_at": utc_now(),
        "namespace": namespace,
        "pod_name": pod_name,
        "pod_uid": pod_uid,
        "container_name": container_name,
        "source": source,
        **parsed,
    }
    with connect(db_path) as conn:
        cursor = conn.execute(
            """INSERT OR IGNORE INTO logs (
                event_id,event_time,k8s_time,collected_at,namespace,pod_name,pod_uid,
                container_name,level,method,path,source_ip,status_code,message,
                payload_json,raw_line,parsed_json,source
            ) VALUES (
                :event_id,:event_time,:k8s_time,:collected_at,:namespace,:pod_name,:pod_uid,
                :container_name,:level,:method,:path,:source_ip,:status_code,:message,
                :payload_json,:raw_line,:parsed_json,:source
            )""", fields
        )
        return cursor.rowcount == 1


def latest_k8s_timestamp(db_path: str | Path, namespace: str, pod_uid: str, container: str) -> str | None:
    with connect(db_path) as conn:
        row = conn.execute(
            """SELECT MAX(k8s_time) AS last_timestamp FROM logs
            WHERE namespace=? AND pod_uid=? AND container_name=?""",
            (namespace, pod_uid, container),
        ).fetchone()
        return row["last_timestamp"] if row else None


def upsert_pod(
    db_path: str | Path, namespace: str, pod_uid: str, pod_name: str,
    phase: str, restarts: int = 0,
) -> None:
    with connect(db_path) as conn:
        conn.execute(
            """INSERT INTO pods(namespace,pod_uid,pod_name,phase,restarts,last_seen,present)
            VALUES(?,?,?,?,?,?,1)
            ON CONFLICT(namespace,pod_uid) DO UPDATE SET
            pod_name=excluded.pod_name, phase=excluded.phase,
            restarts=excluded.restarts, last_seen=excluded.last_seen, present=1""",
            (namespace, pod_uid, pod_name, phase, restarts, utc_now()),
        )


def mark_missing_pods(db_path: str | Path, namespace: str, current_uids: set[str]) -> None:
    with connect(db_path) as conn:
        if current_uids:
            placeholders = ",".join("?" for _ in current_uids)
            conn.execute(
                f"UPDATE pods SET present=0 WHERE namespace=? AND pod_uid NOT IN ({placeholders})",
                [namespace, *sorted(current_uids)],
            )
        else:
            conn.execute("UPDATE pods SET present=0 WHERE namespace=?", (namespace,))


def record_alert(
    db_path: str | Path, severity: str, rule_id: str, title: str,
    namespace: str, pod_name: str, description: str = "",
    evidence: Any = None, source: str = "ENGINE", alert_id: str | None = None,
) -> str:
    severity = severity.upper()
    if severity not in ("LOW", "MEDIUM", "HIGH", "CRITICAL"):
        raise ValueError("severity must be LOW, MEDIUM, HIGH, or CRITICAL")
    alert_id = alert_id or str(uuid.uuid4())
    with connect(db_path) as conn:
        conn.execute(
            """INSERT OR IGNORE INTO alerts(
                id,created_at,severity,rule_id,title,description,namespace,
                pod_name,evidence_json,status,source
            ) VALUES(?,?,?,?,?,?,?,?,?,'OPEN',?)""",
            (alert_id, utc_now(), severity, rule_id, title, description,
             namespace, pod_name, json.dumps(redact(evidence or {}), ensure_ascii=False), source),
        )
    return alert_id


def record_response(
    db_path: str | Path, action: str, status: str, namespace: str, pod_name: str,
    alert_id: str | None = None, details: str = "", source: str = "RESPONDER",
) -> str:
    response_id = str(uuid.uuid4())
    with connect(db_path) as conn:
        conn.execute(
            """INSERT INTO responses (
                id,created_at,alert_id,namespace,pod_name,action,status,details,source
            ) VALUES(?,?,?,?,?,?,?,?,?)""",
            (response_id, utc_now(), alert_id, namespace, pod_name,
             action, status, details, source),
        )
    return response_id


def record_connectivity(
    db_path: str | Path, source_pod: str, destination: str, result: str,
    phase: str, detail: str = "",
) -> None:
    with connect(db_path) as conn:
        conn.execute(
            """INSERT INTO connectivity(checked_at,source_pod,destination,result,phase,detail)
            VALUES(?,?,?,?,?,?)""",
            (utc_now(), source_pod, destination, result, phase, detail),
        )


def update_health(db_path: str | Path, collector_id: str, state: str, detail: str = "") -> None:
    now = utc_now()
    with connect(db_path) as conn:
        conn.execute(
            """INSERT INTO collector_health(collector_id,last_check,last_success,state,detail)
            VALUES(?,?,?,?,?)
            ON CONFLICT(collector_id) DO UPDATE SET
            last_check=excluded.last_check,
            last_success=COALESCE(excluded.last_success,collector_health.last_success),
            state=excluded.state, detail=excluded.detail""",
            (collector_id, now, now if state == "OK" else None, state, detail[:1000]),
        )


def fetch_all(db_path: str | Path, query: str, args: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    with connect(db_path) as conn:
        return [dict(row) for row in conn.execute(query, args).fetchall()]


def get_summary(db_path: str | Path) -> dict[str, Any]:
    with connect(db_path) as conn:
        return {
            "log_count": conn.execute("SELECT COUNT(*) FROM logs").fetchone()[0],
            "alert_count": conn.execute("SELECT COUNT(*) FROM alerts").fetchone()[0],
            "high_alert_count": conn.execute(
                "SELECT COUNT(*) FROM alerts WHERE severity IN ('HIGH','CRITICAL')"
            ).fetchone()[0],
            "running_pods": conn.execute(
                "SELECT COUNT(*) FROM pods WHERE present=1 AND phase='Running'"
            ).fetchone()[0],
            "demo_log_count": conn.execute(
                "SELECT COUNT(*) FROM logs WHERE source='DEMO'"
            ).fetchone()[0],
            "health": [dict(row) for row in conn.execute(
                "SELECT * FROM collector_health ORDER BY last_check DESC"
            )],
        }


def fetch_logs(db_path: str | Path, namespace: str = "All", level: str = "All", limit: int = 250) -> list[dict[str, Any]]:
    clauses, args = [], []
    if namespace != "All":
        clauses.append("namespace=?")
        args.append(namespace)
    if level != "All":
        clauses.append("level=?")
        args.append(level)
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    args.append(max(1, min(int(limit), 2000)))
    rows = fetch_all(
        db_path,
        "SELECT event_time,namespace,pod_name,container_name,level,method,path,"
        "source_ip,status_code,message,parsed_json,source,payload_json FROM logs" + where +
        " ORDER BY id DESC LIMIT ?", tuple(args),
    )
    # Expose the recorded Flask `input` for dashboard evidence. The parser
    # already redacts sensitive JSON keys before storing payload_json.
    for row in rows:
        try:
            payload = json.loads(row.pop("payload_json"))
        except (TypeError, ValueError):
            payload = {}
        value = payload.get("input") if isinstance(payload, dict) else None
        row["input"] = str(value)[:160] if value is not None else ""
    return rows


def fetch_alerts(db_path: str | Path, severity: str = "All", limit: int = 250) -> list[dict[str, Any]]:
    where = " WHERE severity=?" if severity != "All" else ""
    args = (severity, limit) if severity != "All" else (limit,)
    rows = fetch_all(db_path, "SELECT * FROM alerts" + where + " ORDER BY created_at DESC LIMIT ?", args)
    for row in rows:
        # Expose the extra fields returned by Vu Anh's engine without changing
        # the original SQLite schema used by manual alerts and the Responder.
        try:
            extra = json.loads(row["evidence_json"])
        except (TypeError, ValueError):
            extra = {}
        if not isinstance(extra, dict):
            extra = {}
        rule_ids = extra.get("rule_ids")
        row["rule_ids"] = ", ".join(rule_ids) if isinstance(rule_ids, list) and all(
            isinstance(r, str) for r in rule_ids
        ) else row["rule_id"]
        for field in ("source_ip", "endpoint", "deployment", "evidence", "status_code"):
            row[field] = extra.get(field, "")
    return rows
