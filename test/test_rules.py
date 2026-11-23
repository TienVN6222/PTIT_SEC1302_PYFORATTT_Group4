"""Unit test don gian: chay python tests/test_rules.py tu thu muc goc."""

import json
import os
import sys
import time

# Cho phep chay test truc tiep ma khong can cai package.
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from detection_engine.rules import detect_log


def sample(payload, endpoint="/api/ping", source_ip="10.1.2.3"):
    return {
        "timestamp": "2026-11-23T08:00:00+00:00",
        "source_ip": source_ip,
        "endpoint": endpoint,
        "input": payload,
        "status_code": 400,
    }


# 1. Request binh thuong va input sai khong gay canh bao.
assert detect_log(sample("127.0.0.1"), {}) is None
assert detect_log(sample("not-an-ip"), {}) is None
assert detect_log(sample("valid"), {}) is None   # khong nham 'id' trong 'valid'
assert detect_log(sample("identity"), {}) is None
assert detect_log(sample("127.0.0.1;whoami", "/health"), {}) is None

# 2. Payload mau tao HIGH va co rule/evidence.
alert = detect_log(sample("127.0.0.1;whoami"), {})
assert alert["severity"] == "HIGH"
assert alert["rule_ids"] == ["CMDI-001", "CMDI-002"]
assert alert["evidence"] == "127.0.0.1;whoami"
assert detect_log(sample("127.0.0.1&&id"), {})["severity"] == "HIGH"
assert detect_log(sample("127.0.0.1$(id)"), {})["severity"] == "HIGH"
assert detect_log(sample("whoami"), {})["rule_ids"] == ["CMDI-002"]

# 3. Log hong khong lam chuong trinh crash.
assert detect_log("khong phai json", {}) is None
assert detect_log("[]", {}) is None
assert detect_log({"endpoint": "/api/ping", "input": 123}, {}) is None

# 4. Doc duoc JSON log tu Flask.
line = json.dumps(sample("127.0.0.1;whoami"))
assert detect_log(line, {})["severity"] == "HIGH"

# 5. Chong trung trong 60 giay; IP khac van bao.
seen = {}
event = sample("127.0.0.1;whoami")
assert detect_log(event, seen) is not None
assert detect_log(event, seen) is None
assert detect_log(sample("127.0.0.1;whoami", source_ip="10.1.2.4"), seen) is not None
for key in seen:
    seen[key] = time.time() - 61
assert detect_log(event, seen) is not None

print("PASS: Tat ca kiem thu deu thanh cong")
