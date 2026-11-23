"""Normalize Kubernetes container log lines and redact sensitive JSON fields."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any

PREFIX_RE = re.compile(r"^(\S+)\s+(.+)$", re.DOTALL)
NANO_RE = re.compile(r"(\.\d{6})\d+(?=Z|[+-]\d{2}:\d{2}$)")
SENSITIVE_KEYS = {
    "authorization", "password", "passwd", "secret", "api_key", "apikey",
    "access_token", "refresh_token", "token", "cookie", "set_cookie",
    "client_secret", "private_key", "credentials",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def normalize_time(value: Any, default: str | None = None) -> str:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            return datetime.fromtimestamp(value, tz=timezone.utc).isoformat(
                timespec="microseconds"
            ).replace("+00:00", "Z")
        except (ValueError, OverflowError, OSError):
            pass
    if isinstance(value, str):
        raw = NANO_RE.sub(r"\1", value.strip())
        if raw.endswith("Z"):
            raw = raw[:-1] + "+00:00"
        try:
            parsed = datetime.fromisoformat(raw)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed.astimezone(timezone.utc).isoformat(
                timespec="microseconds"
            ).replace("+00:00", "Z")
        except ValueError:
            pass
    return default or utc_now()


def redact(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {
            str(k): "[REDACTED]" if str(k).lower().replace("-", "_") in SENSITIVE_KEYS else redact(v)
            for k, v in obj.items()
        }
    if isinstance(obj, list):
        return [redact(item) for item in obj]
    return obj


def pick(payload: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        value = payload.get(key)
        if value is not None and value != "":
            return value
    return None


def parse_log_line(raw_line: str) -> dict[str, Any]:
    """Parse a line produced with Kubernetes timestamps=True.

    Stores the kubelet timestamp separately for restart-safe polling cursors.
    Unknown/malformed records are retained, with parsed_json=False.
    """
    line = raw_line.strip("\r\n")
    kube_ts = None
    body = line
    candidate = PREFIX_RE.match(line)
    if candidate:
        possible_ts, rest = candidate.groups()
        if possible_ts[:4].isdigit() and "T" in possible_ts:
            verified = normalize_time(possible_ts, default="INVALID")
            if verified != "INVALID":
                kube_ts = verified
                body = rest

    try:
        item = json.loads(body)
        if not isinstance(item, dict):
            raise ValueError("Expected a JSON object")
        payload = redact(item)
        is_json = True
    except (json.JSONDecodeError, ValueError):
        payload = {"message": body[:8192]}
        is_json = False

    ts = normalize_time(
        pick(payload, "timestamp", "time", "ts"), default=kube_ts or utc_now()
    )
    status = pick(payload, "status_code", "http_status", "status")
    try:
        status_code = int(status) if status is not None else None
    except (TypeError, ValueError):
        status_code = None

    message = pick(payload, "message", "event", "action", "description")
    if isinstance(message, (dict, list)):
        message = json.dumps(message, ensure_ascii=False)

    return {
        "event_time": ts,
        "k8s_time": kube_ts,
        "level": str(pick(payload, "level", "severity") or "INFO").upper(),
        "method": str(pick(payload, "method", "http_method") or ""),
        "path": str(pick(payload, "path", "endpoint", "url") or ""),
        "source_ip": str(pick(payload, "source_ip", "client_ip", "remote_addr", "ip") or ""),
        "status_code": status_code,
        "message": str(message or (body[:512] if not is_json else "")),
        "payload_json": json.dumps(payload, ensure_ascii=False, sort_keys=True),
        "raw_line": (
            json.dumps(payload, ensure_ascii=False, sort_keys=True)
            if is_json else body[:8192]
        ),
        "parsed_json": int(is_json),
    }
