"""Luồng demo: request -> log -> detect -> alert -> response -> recovery."""

import json
from datetime import datetime, timezone

try:
    from .rules import detect_ping
except ImportError:
    from rules import detect_ping

NORMAL_IPS = ("127.0.0.1", "not-an-ip", "identity", None)
ATTACK_IP = "127.0.0.1;whoami"


def make_log(ip):
    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "endpoint": "/api/ping",
        "source_ip": "127.0.0.1",
        "input": ip,
        "status_code": 200 if ip == "127.0.0.1" else 400,
    }


def run_demo(show=True):
    # 1. Traffic bình thường -> không có alert
    logs = [make_log(ip) for ip in NORMAL_IPS]
    if show:
        for log in logs:
            print("Request thường:", log["input"], "-> HTTP", log["status_code"], "-> không alert")

    # 2. Payload tấn công -> detect -> alert HIGH
    attack = make_log(ATTACK_IP)
    logs.append(attack)
    alert = detect_ping(attack)

    # 3. Response + Recovery (mô phỏng, chưa có Responder thật)
    if show:
        print("\nAttack mô phỏng -> HTTP", attack["status_code"])
        print("Log ->", json.dumps(attack, ensure_ascii=False))
        print("Detection ->", alert["rule_ids"])
        print("Alert ->", alert["severity"], "| evidence:", alert["evidence"])
        print("Response -> SIMULATED: blocked = True")
        print("Recovery -> SIMULATED: blocked = False")

    return {
        "logs": len(logs),
        "alerts": 1,
        "severity": alert["severity"],
        "blocked_after_recovery": False,
    }


if __name__ == "__main__":
    run_demo()
