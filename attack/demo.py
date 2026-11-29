"""request -> log -> alert -> response -> recovery."""

import json
from datetime import datetime, timezone

try:
    from .rules import detect_ping
except ImportError:
    from rules import detect_ping


def make_log(ip):
    status = 200 if ip == "127.0.0.1" else 400
    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "endpoint": "/api/ping",
        "source_ip": "127.0.0.1",
        "input": ip,
        "status_code": status,
    }


def run_demo(show=True):
    logs = []
    alerts = []

    # 1. Traffic bình thường
    for ip in ("127.0.0.1", "not-an-ip", "identity", None):
        log = make_log(ip)
        logs.append(log)
        assert detect_ping(log) is None
        if show:
            print("Request thường:", ip, "-> HTTP", log["status_code"], "-> không alert")

    # 2. Payload tấn công
    log = make_log("127.0.0.1;whoami")
    logs.append(log)
    alert = detect_ping(log)
    assert alert is not None and alert["severity"] == "HIGH"
    alerts.append(alert)

    # 3. Chưa có Responder thật nên cách ly và khôi phục chỉ là mô phỏng.
    blocked = True
    assert blocked
    blocked = False
    assert not blocked

    if show:
        print("\nAttack mô phỏng -> HTTP", log["status_code"])
        print("Log ->", json.dumps(log, ensure_ascii=False))
        print("Detection ->", alert["rule_ids"])
        print("Alert ->", alert["severity"], "| evidence:", alert["evidence"])
        print("Response -> SIMULATED: blocked = True")
        print("Recovery -> SIMULATED: blocked = False")

    return {"logs": len(logs), "alerts": len(alerts), "severity": alert["severity"],
            "blocked_after_recovery": blocked}


if __name__ == "__main__":
    run_demo()
