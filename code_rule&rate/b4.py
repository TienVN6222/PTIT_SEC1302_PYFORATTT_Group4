"""B4: Phat hien xoa hoac noi long NetworkPolicy (khong can Kubernetes)."""

# Policy nay la ten demo da xuat hien trong audit log cua lab.
# Neu nhom tao policy ten khac, sua danh sach nay.
POLICIES_TO_WATCH = ["isolate-web"]


def policy_info(policy):
    """Lay namespace, ten va spec. Dung duoc voi JSON day du hoac JSON export."""
    meta = policy.get("metadata", policy)
    return meta.get("namespace", "default"), meta.get("name"), policy.get("spec", {})


def policy_types(spec):
    """Neu bo policyTypes, Kubernetes mac dinh Ingress (them Egress neu co egress)."""
    if "policyTypes" in spec:
        return spec["policyTypes"]
    result = ["Ingress"]
    if spec.get("egress"):
        result.append("Egress")
    return result


def has_public_ip(rules, direction):
    """Tim ipBlock 0.0.0.0/0 hoac ::/0 trong allow rules."""
    field = "from" if direction == "ingress" else "to"
    for rule in rules:
        for peer in rule.get(field, []):
            cidr = peer.get("ipBlock", {}).get("cidr")
            if cidr in ("0.0.0.0/0", "::/0"):
                return True
    return False


def detect_b4(old_policy, new_policy=None, action="MODIFIED", actor=None):
    """Tra ve canh bao neu xoa/noi long; neu khong thi tra ve None."""
    if not isinstance(old_policy, dict):
        return None

    namespace, name, before = policy_info(old_policy)
    if namespace != "backend" or not name:
        return None

    changes = []

    if action == "DELETED":
        changes.append("policy_deleted")

    elif action == "MODIFIED" and isinstance(new_policy, dict):
        new_namespace, new_name, after = policy_info(new_policy)
        if (namespace, name) != (new_namespace, new_name):
            return None

        # Selector doi => can xet them label/pod; ban co ban khong tu ket luan.
        if before.get("podSelector", {}) != after.get("podSelector", {}):
            return None

        for direction, title in (("ingress", "Ingress"), ("egress", "Egress")):
            was_isolated = title in policy_types(before)
            now_isolated = title in policy_types(after)

            if was_isolated and not now_isolated:
                changes.append("removed_" + direction + "_isolation")
                continue
            if not was_isolated or not now_isolated:
                continue

            old_rules = before.get(direction, []) or []
            new_rules = after.get(direction, []) or []

            if not old_rules and new_rules:
                changes.append("opened_" + direction + "_from_deny_all")
            elif {} in new_rules and {} not in old_rules:
                changes.append("allow_all_" + direction)
            elif len(new_rules) > len(old_rules) and all(r in new_rules for r in old_rules):
                changes.append("added_allow_rule_" + direction)

            if has_public_ip(new_rules, direction) and not has_public_ip(old_rules, direction):
                changes.append("public_ip_" + direction)
    else:
        return None

    if not changes:
        return None

    return {
        "rule_id": "B4",
        "event_type": "NETWORKPOLICY_TAMPERING",
        "source": "K8S_NETWORKPOLICY_WATCH",
        "namespace": namespace,
        "policy": name,
        "actor": actor,
        "reason": ", ".join(changes),
        "confidence": "HIGH" if action == "DELETED" else "MEDIUM",
        "evidence": {"action": action, "changes": changes},
    }


def detect_b4_audit_delete(event):
    """Doc ban ghi audit da loc: phat hien xoa policy duoc theo doi."""
    if event.get("resource") != "networkpolicies":
        return None
    if event.get("verb") != "delete" or event.get("stage") != "ResponseComplete":
        return None
    if event.get("namespace") != "backend":
        return None
    if event.get("name") not in POLICIES_TO_WATCH:
        return None
    if event.get("status_code") not in (200, 202):
        return None

    return {
        "rule_id": "B4",
        "event_type": "NETWORKPOLICY_DELETED",
        "source": "K8S_API_AUDIT",
        "namespace": event["namespace"],
        "policy": event["name"],
        "actor": event.get("actor"),
        "reason": "Watched NetworkPolicy was deleted",
        # Co log xoa, nhung chua chung minh day la hanh vi trai phep.
        "confidence": "MEDIUM",
        "observed_at": event.get("timestamp"),
        "evidence": {
            "action": "DELETED",
            "changes": ["policy_deleted"],
            "http_status": event["status_code"],
            "audit_id": event.get("auditID"),
        },
    }
