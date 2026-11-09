def quarantine_labels(labels):
    result = labels.copy()
    result["quarantine"] = "true"
    result["serving"] = "false"
    return result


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