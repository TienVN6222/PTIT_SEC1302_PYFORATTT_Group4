"""Read-only dashboard queries. All displayed operational values come from SQLite.

This module deliberately does not import Streamlit, making it easy to test
without installing a web stack on the build machine. It never writes to SQLite.
"""

from __future__ import annotations

import json
import sqlite3
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

WINDOWS = {"24 giờ": 24, "7 ngày": 7 * 24, "30 ngày": 30 * 24}
SEVERITIES = ("CRITICAL", "HIGH", "MEDIUM", "LOW")


def _cutoff(hours: int, now: datetime | None = None) -> str:
    if hours not in WINDOWS.values():
        raise ValueError("Unsupported time window")
    now = now or datetime.now(timezone.utc)
    return (now.astimezone(timezone.utc) - timedelta(hours=hours)).isoformat(
        timespec="microseconds"
    ).replace("+00:00", "Z")


def _connect(db_path: str | Path) -> sqlite3.Connection:
    path = Path(db_path).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(f"SQLite database does not exist: {path}")
    connection = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=5)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA query_only=ON")
    connection.execute("PRAGMA busy_timeout=5000")
    return connection


def _rows(connection: sqlite3.Connection, query: str, values: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    return [dict(row) for row in connection.execute(query, values).fetchall()]


def _namespace_clause(namespace: str, *, column: str = "namespace") -> tuple[str, tuple[str, ...]]:
    return ("", ()) if namespace == "Tất cả" else (f" AND {column}=?", (namespace,))


def namespaces(db_path: str | Path) -> list[str]:
    with _connect(db_path) as connection:
        items = _rows(connection, """SELECT namespace FROM logs
          UNION SELECT namespace FROM alerts
          UNION SELECT namespace FROM pods ORDER BY namespace""")
    return [row["namespace"] for row in items]


def overview(db_path: str | Path, hours: int, namespace: str = "Tất cả",
             now: datetime | None = None) -> dict[str, Any]:
    cutoff = _cutoff(hours, now)
    part, ns = _namespace_clause(namespace)
    pod_clause, pod_ns = _namespace_clause(namespace)
    with _connect(db_path) as connection:
        log_count = connection.execute(
            "SELECT COUNT(*) FROM logs WHERE event_time>=?" + part, (cutoff, *ns)
        ).fetchone()[0]
        alert_count = connection.execute(
            "SELECT COUNT(*) FROM alerts WHERE created_at>=?" + part, (cutoff, *ns)
        ).fetchone()[0]
        high_alert_count = connection.execute(
            "SELECT COUNT(*) FROM alerts WHERE created_at>=? AND severity IN ('HIGH','CRITICAL')" + part,
            (cutoff, *ns),
        ).fetchone()[0]
        running_pods = connection.execute(
            "SELECT COUNT(*) FROM pods WHERE present=1 AND phase='Running'" + pod_clause,
            pod_ns,
        ).fetchone()[0]
        demo_logs = connection.execute(
            "SELECT COUNT(*) FROM logs WHERE source='DEMO' AND event_time>=?" + part,
            (cutoff, *ns),
        ).fetchone()[0]
        invalid_logs = connection.execute(
            "SELECT COUNT(*) FROM logs WHERE parsed_json=0 AND event_time>=?" + part,
            (cutoff, *ns),
        ).fetchone()[0]
        severities = _rows(
            connection,
            "SELECT severity, COUNT(*) AS total FROM alerts WHERE created_at>=?" + part +
            " GROUP BY severity", (cutoff, *ns),
        )
        health = _rows(connection, "SELECT * FROM collector_health ORDER BY last_check DESC")
    return {
        "log_count": log_count, "alert_count": alert_count,
        "high_alert_count": high_alert_count, "running_pods": running_pods,
        "demo_log_count": demo_logs, "invalid_log_count": invalid_logs,
        "severity": {s: next((x["total"] for x in severities if x["severity"] == s), 0)
                     for s in SEVERITIES},
        "health": health,
    }


def collector_status(health: list[dict[str, Any]], now: datetime | None = None,
                     stale_after: int = 45) -> dict[str, str]:
    collector = next((h for h in health if h["collector_id"] == "collector"), None)
    if not collector:
        return {"state": "CHƯA KẾT NỐI", "kind": "unknown", "detail": "Chưa nhận được heartbeat"}
    if collector["state"] != "OK":
        return {"state": "LỖI COLLECTOR", "kind": "error", "detail": collector.get("detail") or ""}
    try:
        raw = collector["last_check"].replace("Z", "+00:00")
        last = datetime.fromisoformat(raw)
        if last.tzinfo is None:
            last = last.replace(tzinfo=timezone.utc)
        age = ((now or datetime.now(timezone.utc)) - last).total_seconds()
        if age > stale_after or age < -120:
            return {"state": "MẤT CẬP NHẬT", "kind": "stale", "detail": f"Lần cuối: {collector['last_check']}"}
    except (ValueError, TypeError, KeyError):
        return {"state": "KHÔNG RÕ", "kind": "unknown", "detail": "Heartbeat không hợp lệ"}
    return {"state": "ĐANG GIÁM SÁT", "kind": "ok", "detail": collector["last_check"]}


def timeline(db_path: str | Path, hours: int, namespace: str = "Tất cả",
             now: datetime | None = None) -> list[dict[str, Any]]:
    """Aggregate in SQL, not from a truncated subset of log rows."""
    cutoff = _cutoff(hours, now)
    part, ns = _namespace_clause(namespace)
    fmt = "%Y-%m-%d %H:00" if hours <= 24 else "%Y-%m-%d"
    with _connect(db_path) as conn:
        logs = _rows(conn,
            "SELECT strftime(?, event_time) AS slot, COUNT(*) AS total FROM logs "
            "WHERE event_time>=?" + part + " GROUP BY slot ORDER BY slot", (fmt, cutoff, *ns))
        alerts = _rows(conn,
            "SELECT strftime(?, created_at) AS slot, COUNT(*) AS total FROM alerts "
            "WHERE created_at>=?" + part + " GROUP BY slot ORDER BY slot", (fmt, cutoff, *ns))
    by_time: dict[str, dict[str, Any]] = {}
    for row in logs:
        if row["slot"]:
            by_time.setdefault(row["slot"], {"time": row["slot"], "Nhật ký": 0, "Cảnh báo": 0})["Nhật ký"] += row["total"]
    for row in alerts:
        if row["slot"]:
            by_time.setdefault(row["slot"], {"time": row["slot"], "Nhật ký": 0, "Cảnh báo": 0})["Cảnh báo"] += row["total"]
    # Fill gaps so the timeline conveys inactivity rather than hiding it.
    current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    if hours <= 24:
        start = current.replace(minute=0, second=0, microsecond=0) - timedelta(hours=23)
        for i in range(24):
            key = (start + timedelta(hours=i)).strftime(fmt)
            by_time.setdefault(key, {"time": key, "Nhật ký": 0, "Cảnh báo": 0})
    else:
        days = hours // 24
        start = current.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days - 1)
        for i in range(days):
            key = (start + timedelta(days=i)).strftime(fmt)
            by_time.setdefault(key, {"time": key, "Nhật ký": 0, "Cảnh báo": 0})
    return [by_time[key] for key in sorted(by_time)]


def logs(db_path: str | Path, hours: int, namespace: str = "Tất cả", search: str = "",
         level: str = "Tất cả", source: str = "Tất cả", limit: int = 500,
         now: datetime | None = None) -> list[dict[str, Any]]:
    cutoff = _cutoff(hours, now)
    part, ns = _namespace_clause(namespace)
    clauses = ["event_time>=?" + part]
    args: list[Any] = [cutoff, *ns]
    if level != "Tất cả":
        clauses.append("level=?")
        args.append(level)
    if source != "Tất cả":
        clauses.append("source=?")
        args.append(source)
    if search.strip():
        term = "%" + search.strip()[:160] + "%"
        clauses.append("(source_ip LIKE ? OR pod_name LIKE ? OR path LIKE ? OR payload_json LIKE ?)")
        args.extend([term] * 4)
    args.append(min(1000, max(1, int(limit))))
    query = "SELECT event_time,namespace,pod_name,container_name,level,method,path,source_ip," \
            "status_code,message,source,parsed_json,payload_json FROM logs WHERE " + \
            " AND ".join(clauses) + " ORDER BY event_time DESC, id DESC LIMIT ?"
    with _connect(db_path) as conn:
        result = _rows(conn, query, tuple(args))
    for item in result:
        try:
            payload = json.loads(item.pop("payload_json"))
        except (ValueError, TypeError):
            payload = {}
        value = payload.get("input") if isinstance(payload, dict) else None
        item["input"] = "" if value is None else str(value)[:160]
    return result


def alerts(db_path: str | Path, hours: int, namespace: str = "Tất cả",
           severity: str = "Tất cả", limit: int = 500,
           now: datetime | None = None) -> list[dict[str, Any]]:
    cutoff = _cutoff(hours, now)
    part, ns = _namespace_clause(namespace)
    conditions = ["created_at>=?" + part]
    args: list[Any] = [cutoff, *ns]
    if severity != "Tất cả":
        if severity not in SEVERITIES:
            raise ValueError("Invalid severity")
        conditions.append("severity=?")
        args.append(severity)
    args.append(min(1000, max(1, int(limit))))
    with _connect(db_path) as conn:
        result = _rows(conn, "SELECT * FROM alerts WHERE " + " AND ".join(conditions) +
                       " ORDER BY created_at DESC LIMIT ?", tuple(args))
    for item in result:
        try:
            evidence = json.loads(item.get("evidence_json") or "{}")
        except (ValueError, TypeError):
            evidence = {}
        evidence = evidence if isinstance(evidence, dict) else {}
        rules = evidence.get("rule_ids")
        item["rule_ids"] = ", ".join(rules) if isinstance(rules, list) and all(isinstance(x, str) for x in rules) else item["rule_id"]
        for key in ("source_ip", "endpoint", "deployment", "evidence", "status_code", "log_source"):
            item[key] = evidence.get(key) or ""
        item["synthetic"] = evidence.get("log_source") == "DEMO" or item["source"] == "DEMO"
    return result


def pods(db_path: str | Path, namespace: str = "Tất cả") -> list[dict[str, Any]]:
    part, ns = _namespace_clause(namespace)
    with _connect(db_path) as conn:
        result = _rows(conn, "SELECT namespace,pod_name,pod_uid,phase,restarts,present,last_seen "
                       "FROM pods WHERE 1=1" + part + " ORDER BY present DESC,last_seen DESC", ns)
    for item in result:
        item["trạng thái"] = item["phase"] if item["present"] else "Không còn được ghi nhận"
    return result


def responses(db_path: str | Path, namespace: str = "Tất cả", limit: int = 300) -> list[dict[str, Any]]:
    part, ns = _namespace_clause(namespace)
    with _connect(db_path) as conn:
        return _rows(conn, "SELECT created_at,alert_id,namespace,pod_name,action,status,details,source "
                     "FROM responses WHERE 1=1" + part + " ORDER BY created_at DESC LIMIT ?",
                     (*ns, min(1000, max(1, limit))))


def connectivity(db_path: str | Path, limit: int = 200) -> list[dict[str, Any]]:
    with _connect(db_path) as conn:
        return _rows(conn, "SELECT checked_at,source_pod,destination,phase,result,detail "
                     "FROM connectivity ORDER BY checked_at DESC LIMIT ?", (min(1000, max(1, limit)),))


def top_sources(items: list[dict[str, Any]], key: str = "source_ip", limit: int = 5) -> list[dict[str, Any]]:
    counts = Counter(str(item.get(key) or "Không rõ") for item in items)
    return [{"name": name, "count": count} for name, count in counts.most_common(limit)]
