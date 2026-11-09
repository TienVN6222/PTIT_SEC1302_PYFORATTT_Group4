"""Execute C3 using the existing preview, with snapshots and JSONL history."""
import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from responder.quarantine import preview_quarantine, run_kubectl


def append_history(path, record):
    """Append one independent JSON record; never replace earlier history."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(record, ensure_ascii=False) + "\n")


def quarantine_pod(namespace, pod_name, context, *, apply=False,
                   incident_id=None, runtime_dir="runtime/duc-tri",
                   runner=run_kubectl):
    """C1 entry point. Default is read/plan only; apply=True permits PATCH.

    A custom runner supports offline tests. Such tests must keep their files
    temporary; their returned statuses simulate live behaviour.
    """
    if not isinstance(apply, bool):
        raise ValueError("apply must be a boolean")

    preview = preview_quarantine(namespace, pod_name, context, runner=runner)
    plan = preview["plan"]
    for field in ("pod_uid", "resource_version"):
        if not isinstance(plan[field], str) or not plan[field]:
            raise ValueError("A nonempty Pod " + field + " is required")

    root = Path(runtime_dir)
    history_path = root / "incidents.jsonl"
    record = {
        "schema_version": "1.0",
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "incident_id": incident_id or uuid4().hex,
        "namespace": namespace,
        "pod": pod_name,
        "pod_uid": plan["pod_uid"],
        "context": context,
        "action": "quarantine_labels",
        "execution_mode": "live" if apply else "dry_run",
        "status": "planned",
        "message": "Preview only; no Pod changes requested",
    }

    if apply and not preview["patch"]:
        record["status"] = "skipped"
        record["message"] = "Pod already has quarantine=true and serving=false"

    elif apply:
        # Persist the original labels BEFORE requesting any Pod change.
        snapshots = root / "snapshots"
        snapshots.mkdir(parents=True, exist_ok=True)
        snapshot_path = snapshots / (uuid4().hex + ".json")
        record["snapshot_path"] = str(snapshot_path)

        snapshot = record.copy()
        snapshot["resource_version"] = plan["resource_version"]
        snapshot["labels_before"] = plan["labels_before"]
        snapshot["labels_after"] = plan["labels_after"]
        with snapshot_path.open("x", encoding="utf-8") as stream:
            json.dump(snapshot, stream, ensure_ascii=False, indent=2)

        # A pending entry remains useful if execution stops before completion.
        record["status"] = "pending"
        record["message"] = "Snapshot saved; requesting Pod label change"
        append_history(history_path, record)

        arguments = [
            "patch", "pod", pod_name,
            "-n", namespace,
            "--type=json",
            "-p", json.dumps(preview["patch"]),
        ]
        try:
            runner(arguments, context)
        except TimeoutError as exc:
            record["status"] = "unknown"
            record["message"] = str(exc)
        except RuntimeError as exc:
            record["status"] = "failed"
            record["message"] = str(exc)
        else:
            record["status"] = "succeeded"
            record["message"] = "API accepted label change; verify Service endpoints"

    record["observed_at"] = datetime.now(timezone.utc).isoformat()
    append_history(history_path, record)
    return record
