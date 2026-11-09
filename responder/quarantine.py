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