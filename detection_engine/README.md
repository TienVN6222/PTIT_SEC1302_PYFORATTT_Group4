# Detection Engine – Phát hiện Command Injection

## 1. Chức năng

 `rules.py` **không tự đọc HTTP request** mà nhận từng dòng JSON log từ Log Collector, sau đó kiểm tra:

- **CMDI-001:** Có toán tử shell đáng ngờ như `;`, `&&`, `|`, `$(`, backtick...
- **CMDI-002:** Có tên lệnh bất thường như `whoami`, `id`, `curl`, `wget`, `bash`...
- Nếu phát hiện: trả về một **dictionary alert** gồm `severity = HIGH`, `rule_ids`, `evidence`...
- Nếu không phát hiện hoặc log không hợp lệ: trả về `None`.
- Chống trùng: cùng IP + input + namespace + deployment chỉ cảnh báo một lần trong **60 giây**.

**Luồng xử lý:** HTTP request → Flask `/api/ping` → log Pod → Collector (Hải) → `detect_log()` (Vũ Anh) → SQLite/Streamlit (Hải) → Responder (Tiến).

## 2. Cấu trúc thư mục

```text
PTIT_SEC1302_PYFORATTT_Group4/
├── web_service/
│   └── app.py
├── detection_engine/
│   ├── rules.py
│   ├── README.md
│   └── AI_USAGE.md
└── test/
    └── test_rules.py
```

## 3. Input và output

Log JSON từ Flask có dạng (ví dụ minh họa):

```json
{
  "timestamp": "2026-11-23T08:00:00+00:00",
  "source_ip": "10.1.2.3",
  "endpoint": "/api/ping",
  "input": "127.0.0.1;whoami",
  "status_code": 400
}
```

Gọi hàm trong `rules.py`:

```python
from detection_engine.rules import detect_log

recent_alerts = {}  # Tạo một lần, dùng lại cho các log tiếp theo
alert = detect_log(log, recent_alerts)
```

- `alert is None`: không có cảnh báo.
- `alert` là dictionary: có cảnh báo `HIGH`, bằng chứng (`evidence`) và các mã rule (`rule_ids`).
- Các trường `namespace`, `deployment` cần được **Collector bổ sung từ Kubernetes**, không lấy từ input HTTP.

## 4. Cách gọi rule từ Log Collector

Trong file Python của Collector, thêm:

```python
import json
from detection_engine.rules import detect_log

recent_alerts = {}


def check_log(line, namespace, deployment):
    try:
        log = json.loads(line)
    except ValueError:
        return None

    if not isinstance(log, dict):
        return None

    log["namespace"] = namespace
    log["deployment"] = deployment
    return detect_log(log, recent_alerts)
```

Ngay sau khi Collector lấy được **một dòng log mới** từ Pod:

```python
# line là dòng JSON vừa nhận từ Kubernetes Pod.
alert = check_log(line, "demo", "ping-web")

if alert is not None:
    print("ALERT:", alert)
    # Lưu alert vào SQLite bằng hàm của Hải.
    # Dashboard đọc các alert đã lưu để hiển thị.
```

`demo` và `ping-web` chỉ là ví dụ cho ứng dụng hiện tại. Khi theo dõi nhiều Pod, Collector phải gắn đúng namespace/deployment cho từng Pod. Nếu import lỗi, hãy chạy Collector từ thư mục gốc repo hoặc chỉnh đường dẫn import Python cho đúng.

## 5. Đưa alert vào SQLite

**Nếu đã có bảng SQLite thì dùng bảng/hàm lưu hiện tại, không tự tạo bảng trùng.** Đây là ví dụ đơn giản khi chưa có bảng:

```python
import sqlite3

db = sqlite3.connect("alerts.db")
db.execute("""
CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT,
    severity TEXT,
    source_ip TEXT,
    rule_ids TEXT,
    evidence TEXT,
    namespace TEXT,
    deployment TEXT
)
""")
db.commit()


def save_alert(alert):
    db.execute("""
        INSERT INTO alerts
        (timestamp, severity, source_ip, rule_ids, evidence, namespace, deployment)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (
        alert["timestamp"], alert["severity"], alert["source_ip"],
        ", ".join(alert["rule_ids"]), alert["evidence"],
        alert["namespace"], alert["deployment"]
    ))
    db.commit()
```

Tại chỗ có `if alert is not None`, gọi thêm `save_alert(alert)`. Đây là ví dụ cho một tiến trình; khi tích hợp cần dùng kết nối và cấu trúc database thực tế của Collector.

## 6. Hiển thị trên Streamlit Dashboard

Thêm vào giao diện Streamlit của Hải (ví dụ khi dùng bảng SQLite ở mục 5):

```python
import sqlite3
import pandas as pd
import streamlit as st

st.title("Command Injection Alerts")

with sqlite3.connect("alerts.db") as db:
    data = pd.read_sql_query(
        "SELECT timestamp, severity, source_ip, rule_ids, evidence "
        "FROM alerts ORDER BY id DESC LIMIT 100", db
    )

st.dataframe(data)
```

**Quan trọng:** Collector và Dashboard phải đọc/ghi **cùng một file database**. Nếu Dashboard của Hải đã có bảng cảnh báo thì chỉ cần đưa kết quả `detect_log()` vào luồng lưu/hiển thị sẵn có, không cần viết lại Dashboard.

## 7. Kiểm thử

Mở WSL tại thư mục gốc repository:

```bash
python3 test/test_rules.py
```

Kết quả mong đợi:

```text
PASS: Tat ca kiem thu deu thanh cong
```

Có thể tự kiểm tra một payload mẫu mà chưa cần Kubernetes:

```bash
python3 -c 'from detection_engine.rules import detect_log; print(detect_log({"endpoint":"/api/ping", "input":"127.0.0.1;whoami"}, {}))'
```

Kết quả sẽ có `severity: HIGH`, `CMDI-001`, `CMDI-002` và `evidence`.

Khi **đã tích hợp Collector**, kiểm thử tiếp: request thường → không alert; request mẫu nghi ngờ → log Flask → Collector → alert HIGH trong SQLite/Dashboard. Deployment đang có hai replica nên Collector cần nhận log từ cả hai Pod.

## 8. Giới hạn và lưu ý

- `HIGH` là **nghi vấn thử Command Injection**, không có nghĩa RCE đã thành công. Flask có thể trả HTTP `400` mà rule vẫn cảnh báo.
- Rule so khớp chuỗi đơn giản nên có thể bỏ sót mẫu phức tạp hoặc có false positive.
- Không tự động dừng Deployment chỉ dựa trên một alert HIGH từ request bị từ chối: có nguy cơ bị lợi dụng để gây gián đoạn. Nên thử với chế độ chỉ ghi cảnh báo trước.

