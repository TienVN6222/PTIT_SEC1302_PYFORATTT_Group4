import json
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