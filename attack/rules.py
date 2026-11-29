import re

SHELL_CHARS = ";&|`<>\r\n"
COMMANDS = {"whoami", "id", "uname", "curl", "wget", "bash", "sh", "cat"}


def detect_ping(event):
    if not isinstance(event, dict) or event.get("endpoint") != "/api/ping":
        return None
    value = event.get("input")
    if not isinstance(value, str) or not value:
        return None

    rule_ids = []
    if any(char in value for char in SHELL_CHARS) or "$(" in value:
        rule_ids.append("ATTACK-001")
    words = re.findall(r"[a-zA-Z]+", value.lower())
    if any(word in COMMANDS for word in words):
        rule_ids.append("ATTACK-002")
    if not rule_ids:
        return None
    return {
        "severity": "HIGH",
        "rule_ids": rule_ids,
        "evidence": value,
        "endpoint": "/api/ping",
        "source_ip": event.get("source_ip"),
    }
