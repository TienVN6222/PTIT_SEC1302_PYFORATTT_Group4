"""Read D3 snapshots and explicitly collect Pod metadata with GET only."""
import argparse
import json
import os
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path


NAMESPACES = ("frontend", "backend")


def _timestamp(value):
    if not isinstance(value, str) or not value:
        raise ValueError("An ISO timestamp with timezone is required")
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if stamp.tzinfo is None:
        raise ValueError("Timestamp must include a timezone")
    return stamp


def load_snapshot(path, kind):
    """Keep missing, invalid, stale and valid reports distinguishable.

    Pod and connectivity reports have independent modes and collection times.
    Reports are read only; this function never invokes kubectl.
    """
    if kind not in ("pods", "checks"):
        raise ValueError("kind must be pods or checks")
    result = {
        "configured": path is not None,
        "file_exists": False,
        "error": None,
        "data": None,
        "age_seconds": None,
        "stale": False,
        "clock_skew": False,
    }
    if path is None:
        return result
    try:
        stream = Path(path).open("r", encoding="utf-8-sig")
    except FileNotFoundError:
        return result
    except OSError:
        result["error"] = "Cannot open snapshot file"
        return result
    result["file_exists"] = True
    try:
        with stream:
            data = json.load(stream)
        if not isinstance(data, dict) or data.get("schema_version") != "1.0":
            raise ValueError("Snapshot schema_version must be 1.0")
        if data.get("execution_mode") not in ("REPLAY", "LIVE"):
            raise ValueError("Snapshot must declare REPLAY or LIVE")
        stamp = _timestamp(data.get("observed_at"))
        if not isinstance(data.get(kind), list):
            raise ValueError("Snapshot must contain a " + kind + " list")
        for row in data[kind]:
            if not isinstance(row, dict):
                raise ValueError("Snapshot rows must be objects")
            required = ("namespace", "pod", "phase", "ready") if kind == "pods" else (
                "name", "source", "target", "expected", "observed", "result", "checked_at"
            )
            if any(not isinstance(row.get(key), str) or not row[key] for key in required):
                raise ValueError("Snapshot row has missing or invalid fields")
            if kind == "pods" and row.get("pod_ready") is not None and not isinstance(row["pod_ready"], bool):
                raise ValueError("pod_ready must be true, false or null")
            if kind == "checks":
                if row["result"] not in ("PASS", "FAIL", "UNKNOWN"):
                    raise ValueError("Check result must be PASS, FAIL or UNKNOWN")
                _timestamp(row["checked_at"])
        if kind == "pods":
            if not isinstance(data.get("namespaces"), list) or not isinstance(data.get("errors"), list):
                raise ValueError("Pod snapshot needs namespaces and errors lists")
            if any(not isinstance(ns, str) for ns in data["namespaces"]):
                raise ValueError("namespaces must contain strings")
            for error in data["errors"]:
                if not isinstance(error, dict) or not isinstance(error.get("message"), str):
                    raise ValueError("Invalid Pod collection error")
    except (UnicodeError, ValueError, TypeError) as exc:
        result["error"] = "Invalid snapshot: " + str(exc)
        return result

    age = (datetime.now(timezone.utc) - stamp).total_seconds()
    result.update(
        data=data, age_seconds=max(0, int(age)),
        stale=data["execution_mode"] == "LIVE" and age > 60,
        clock_skew=age < -10,
    )
    return result


def _read_namespace(namespace, context):
    command = [
        "kubectl", "--context", context, "--request-timeout=10s",
        "get", "pods", "-n", namespace, "-o", "json",
    ]
    try:
        completed = subprocess.run(
            command, check=True, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=20,
        )
    except FileNotFoundError as exc:
        raise RuntimeError("kubectl was not found") from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Pod GET timed out; current Pod state is unknown") from exc
    except subprocess.CalledProcessError as exc:
        raise RuntimeError("Pod GET failed with exit code " + str(exc.returncode)) from exc
    return json.loads(completed.stdout)


def _pod_summary(pod, namespace):
    if not isinstance(pod, dict) or not isinstance(pod.get("metadata"), dict):
        raise ValueError("Pod metadata must be an object")
    metadata = pod["metadata"]
    if metadata.get("namespace") != namespace or not metadata.get("name"):
        raise ValueError("Pod identity does not match the queried namespace")
    status = pod.get("status") or {}
    labels = metadata.get("labels") or {}
    conditions = status.get("conditions") or []
    ready_condition = next((item.get("status") for item in conditions if item.get("type") == "Ready"), None)
    statuses = status.get("containerStatuses") or []
    containers = (pod.get("spec") or {}).get("containers") or []
    ready = sum(item.get("ready") is True for item in statuses)
    return {
        "namespace": namespace,
        "pod": metadata["name"],
        "pod_uid": metadata.get("uid"),
        "phase": status.get("phase") or "Unknown",
        "ready": str(ready) + "/" + str(len(containers)),
        "pod_ready": {"True": True, "False": False}.get(ready_condition),
        "serving": labels.get("serving"),
        "quarantine": labels.get("quarantine"),
    }


def collect_pods(context, runner=None):
    """Query only frontend/backend, storing summaries rather than full Pod specs."""
    if not isinstance(context, str) or not context.strip():
        raise ValueError("An explicit context is required")
    runner = runner or _read_namespace
    pods, namespaces, errors = [], [], []
    for namespace in NAMESPACES:
        try:
            listing = runner(namespace, context)
            if not isinstance(listing, dict) or not isinstance(listing.get("items"), list):
                raise ValueError("Pod GET did not return an items list")
            summaries = [_pod_summary(pod, namespace) for pod in listing["items"]]
            pods.extend(summaries)
            namespaces.append(namespace)
        except (RuntimeError, ValueError, KeyError, TypeError) as exc:
            errors.append({"namespace": namespace, "message": str(exc)})
    return {
        "schema_version": "1.0",
        "execution_mode": "LIVE",
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "context": context,
        "namespaces": namespaces,
        "pods": pods,
        "errors": errors,
    }


def save_snapshot(path, data):
    """Publish one complete JSON snapshot so readers never see a partial write."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(data, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description="D3: collect frontend/backend Pod summaries using GET only")
    parser.add_argument("--context", required=True)
    parser.add_argument("--output", default="runtime/duc-tri/pods.json")
    args = parser.parse_args()
    data = collect_pods(args.context)
    save_snapshot(args.output, data)
    print(json.dumps(data, ensure_ascii=False, indent=2))
    return 1 if data["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
