"""Read C3 action history without contacting or changing Kubernetes."""
import json
from collections import Counter, deque
from pathlib import Path


def load_incidents(path, limit=300):
    """Keep recent valid rows and the last recorded state for each action.

    Counts describe the loaded log window, not the current cluster state.
    File append order determines the last recorded state.
    """
    if limit <= 0:
        raise ValueError("limit must be positive")

    result = {
        "file_exists": False,
        "records": [],
        "latest_actions": [],
        "counts": {},
        "invalid_lines": [],
    }
    try:
        stream = Path(path).open("r", encoding="utf-8-sig")
    except FileNotFoundError:
        return result

    result["file_exists"] = True
    rows = deque(maxlen=limit)
    required = ("observed_at", "incident_id", "action", "status", "execution_mode")

    with stream:
        for number, line in enumerate(stream, start=1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except ValueError:
                result["invalid_lines"].append(number)
                continue

            valid = isinstance(row, dict) and all(
                isinstance(row.get(key), str) and row[key] for key in required
            )
            if not valid:
                result["invalid_lines"].append(number)
                continue
            rows.append(row)

    latest = {}
    for row in rows:
        key = (
            row["incident_id"],
            row["action"],
            str(row.get("namespace") or ""),
            str(row.get("pod_uid") or row.get("pod") or ""),
        )
        latest[key] = row

    result["records"] = list(rows)
    result["latest_actions"] = list(latest.values())
    result["counts"] = dict(Counter(row["status"] for row in latest.values()))
    return result


if __name__ == "__main__":
    data = load_incidents("fixtures/duc-tri/incidents.jsonl")
    print(json.dumps(data, indent=2, ensure_ascii=False))

    assert data["file_exists"] is True
    assert len(data["records"]) == 2
    assert len(data["latest_actions"]) == 1
    assert data["counts"] == {"succeeded": 1}
    assert data["invalid_lines"] == []
    print("History checks: PASS (REPLAY ONLY)")
