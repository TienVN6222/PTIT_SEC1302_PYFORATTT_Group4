"""C1: Cham diem 4 muc, chi DE XUAT xu ly - khong cach ly that."""

# Diem tam thoi cua do an. Dieu chinh khi ghep B2-B5 voi nhom.
BASE_SCORES = {"B2": 60, "B3": 65, "B4": 65, "B5": 60}


def threat_level(score):
    if score < 30:
        return "LOW"
    if score < 55:
        return "MEDIUM"
    if score < 80:
        return "HIGH"
    return "CRITICAL"


def evaluate_threat(alert):
    """Nhan alert dict tu B2/B3/B4/B5, tra ve diem va de xuat."""
    if not isinstance(alert, dict):
        return None

    rule = alert.get("rule_id")
    if rule not in BASE_SCORES:
        return None

    score = BASE_SCORES[rule]
    evidence = alert.get("evidence", {})

    if alert.get("namespace") == "backend":
        score += 10

    if rule == "B4":
        if evidence.get("action") == "DELETED":
            score += 10
        if "allow_all_ingress" in evidence.get("changes", []):
            score += 10
        if "allow_all_egress" in evidence.get("changes", []):
            score += 10

    if rule == "B5" and evidence.get("count", 0) >= 3:
        score += 10

    if rule == "B3" and evidence.get("http_status") in (101, 200):
        score += 10

    score = min(score, 100)

    if rule == "B4":
        action = "RESTORE_POLICY"
        target = alert.get("namespace", "") + "/" + alert.get("policy", "")
    elif rule == "B5":
        action = "INVESTIGATE_ACCOUNT"
        target = alert.get("actor", "")
    else:
        action = "ISOLATE_POD"
        target = alert.get("namespace", "") + "/" + str(alert.get("pod") or "")

    return {
        "rule_id": rule,
        "score": score,
        "threat_level": threat_level(score),
        "confidence": alert.get("confidence", "MEDIUM"),
        "recommended_action": action,
        "target": target,
        "execution_mode": "DRY_RUN",
        "requires_review": True,
    }
