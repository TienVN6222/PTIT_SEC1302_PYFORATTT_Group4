"""2 rule don gian phat hien nghi van Command Injection trong log Flask."""

import json
import time


def detect_log(log, recent_alerts):
    # Log co the la chuoi JSON (tu Collector) hoac dictionary.
    if isinstance(log, str):
        try:
            log = json.loads(log)
        except ValueError:
            return None

    if not isinstance(log, dict):
        return None
    if log.get("endpoint") != "/api/ping":
        return None

    user_input = log.get("input")
    if not isinstance(user_input, str) or not user_input:
        return None

    rules = []

    # Rule 1: kiem tra ky tu dac biet cua shell.
    for symbol in [";", "&&", "||", "|", "$(", "`", "\n", "\r"]:
        if symbol in user_input:
            rules.append("CMDI-001")
            break

    # Rule 2: tim ten lenh bat thuong, khong match mot phan tu.
    text = user_input.lower()
    for symbol in [";", "&", "|", "$", "(", ")", "`", "\n", "\r", "\t"]:
        text = text.replace(symbol, " ")
    words = text.split()

    for command in ["whoami", "id", "uname", "curl", "wget", "bash", "sh", "cat"]:
        if command in words:
            rules.append("CMDI-002")
            break

    if not rules:
        return None

    # Chong trung: 1 IP gui cung input trong 60 giay chi bao 1 lan.
    source_ip = log.get("source_ip", "")
    if not isinstance(source_ip, str):
        source_ip = ""
    namespace = log.get("namespace", "")
    deployment = log.get("deployment", "")
    if not isinstance(namespace, str):
        namespace = ""
    if not isinstance(deployment, str):
        deployment = ""

    now = time.time()
    for key in list(recent_alerts):
        if now - recent_alerts[key] >= 60:
            del recent_alerts[key]

    key = (source_ip, user_input, namespace, deployment)
    if key in recent_alerts:
        return None
    recent_alerts[key] = now

    # Alert gui cho Dashboard / Responder.
    return {
        "severity": "HIGH",
        "rule_ids": rules,
        "evidence": user_input,
        "timestamp": log.get("timestamp", ""),
        "source_ip": source_ip,
        "endpoint": "/api/ping",
        "status_code": log.get("status_code"),
        "namespace": namespace,
        "deployment": deployment,
        "message": "Suspected Command Injection attempt",
    }
