import json
import subprocess
def quarantine_labels(labels):
    result = labels.copy()
    result["quarantine"] = "true"
    result["serving"] = "false"
    return result

def build_plan(pod):
    metadata = pod["metadata"]
    labels_before = (metadata.get("labels") or {}).copy()
    labels_after = quarantine_labels(labels_before)

    return {
        "namespace": metadata["namespace"],
        "pod": metadata["name"],
        "pod_uid": metadata["uid"],
        "resource_version": metadata["resourceVersion"],
        "labels_before": labels_before,
        "labels_after": labels_after,
        "changed": labels_before != labels_after,
    }
def build_patch(plan):
    if not plan["changed"]:
        return []

    return [
        {
            "op": "test",
            "path": "/metadata/uid",
            "value": plan["pod_uid"],
        },
        {
            "op": "test",
            "path": "/metadata/resourceVersion",
            "value": plan["resource_version"],
        },
        {
            "op": "add",
            "path": "/metadata/labels",
            "value": plan["labels_after"].copy(),
        },
    ]
def run_kubectl(arguments, context):
    if not context:
        raise ValueError("A Kubernetes context is required")

    command = [
        "kubectl",
        "--context", context,
        "--request-timeout=10s",
    ] + arguments

    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
        )
    except FileNotFoundError as exc:
        raise RuntimeError("kubectl was not found") from exc
    except subprocess.TimeoutExpired as exc:
        raise TimeoutError(
            "kubectl timed out; verify the cluster state"
        ) from exc

    if completed.returncode != 0:
        raise RuntimeError(
            completed.stderr.strip()
            or completed.stdout.strip()
            or "kubectl failed"
        )

    return completed.stdout

def preview_quarantine(namespace, pod_name, context, runner=run_kubectl):
    if namespace not in ("frontend", "backend"):
        raise ValueError("Only frontend/backend are supported in this lab")

    if not pod_name or pod_name.startswith("-"):
        raise ValueError("A valid Pod name is required")

    if not context:
        raise ValueError("A Kubernetes context is required")

    arguments = [
        "get", "pod", pod_name,
        "-n", namespace,
        "-o", "json",
    ]

    pod = json.loads(runner(arguments, context))
    plan = build_plan(pod)

    if plan["namespace"] != namespace or plan["pod"] != pod_name:
        raise ValueError(
            "The returned Pod does not match the requested Pod"
        )

    return {
        "execution_mode": "dry_run",
        "plan": plan,
        "patch": build_patch(plan),
    }
if __name__ == "__main__":
    original_labels = {
        "app": "backend-api",
        "serving": "true",
    }

    new_labels = quarantine_labels(original_labels)

    print("Before:", original_labels)
    print("After:", new_labels)

    assert original_labels["serving"] == "true"
    assert new_labels["app"] == original_labels["app"]
    assert new_labels["serving"] == "false"
    assert new_labels["quarantine"] == "true"
    assert quarantine_labels(new_labels) == new_labels

    print("Offline checks: PASS")
    sample_pod = {
        "metadata": {
            "name": "backend-api-demo",
            "namespace": "backend",
            "uid": "00000000-0000-4000-8000-000000000001",
            "resourceVersion": "42",
            "labels": {
                "app": "backend-api",
                "serving": "true",
            },
        },
    }

    plan = build_plan(sample_pod)

    print("OFFLINE Pod plan:")
    print(json.dumps(plan, indent=2))

    assert plan["labels_before"]["serving"] == "true"
    assert plan["labels_after"]["serving"] == "false"
    assert sample_pod["metadata"]["labels"]["serving"] == "true"
    assert plan["pod_uid"] == sample_pod["metadata"]["uid"]

    print("Pod plan checks: PASS")
    patch = build_patch(plan)

    print("OFFLINE JSON Patch:")
    print(json.dumps(patch, indent=2))

    assert patch[0] == {
        "op": "test",
        "path": "/metadata/uid",
        "value": plan["pod_uid"],
    }

    assert patch[1] == {
        "op": "test",
        "path": "/metadata/resourceVersion",
        "value": plan["resource_version"],
    }

    assert patch[2]["path"] == "/metadata/labels"
    assert patch[2]["value"] == plan["labels_after"]
    assert patch[2]["value"] is not plan["labels_after"]
    assert plan["labels_before"]["serving"] == "true"

    isolated_metadata = sample_pod["metadata"].copy()
    isolated_metadata["labels"] = plan["labels_after"].copy()
    isolated_plan = build_plan({"metadata": isolated_metadata})

    assert isolated_plan["changed"] is False
    assert build_patch(isolated_plan) == []
    assert sample_pod["metadata"]["labels"]["serving"] == "true"

    print("JSON Patch checks: PASS")
    mock_calls = []

    def fake_runner(arguments, context):
        mock_calls.append(arguments)
        assert context == "kind-pyattt"
        return json.dumps(sample_pod)

    preview = preview_quarantine(
        "backend",
        "backend-api-demo",
        "kind-pyattt",
        runner=fake_runner,
    )

    assert mock_calls == [
        [
            "get", "pod", "backend-api-demo",
            "-n", "backend",
            "-o", "json",
        ]
    ]

    assert preview["execution_mode"] == "dry_run"
    assert preview["patch"][2]["value"]["serving"] == "false"
    assert sample_pod["metadata"]["labels"]["serving"] == "true"

    print("OFFLINE MOCK: no kubectl command was executed")
    print(json.dumps(preview, indent=2))
    print("Dry-run checks: PASS")