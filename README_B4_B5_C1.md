# B4, B5, C1 - Kubernetes Security Detection

Phần việc này gồm **2 rule phát hiện** và **1 hàm đánh giá rủi ro**.

## Các file

| File | Công dụng |
| --- | --- |
| `code_rule&rate/b4.py` | **B4**: phát hiện xóa hoặc một số thay đổi nới lỏng `NetworkPolicy`. |
| `code_rule&rate/b5.py` | **B5**: phát hiện ServiceAccount không có trong allowlist đọc Secret/ConfigMap nhạy cảm nhiều lần. |
| `code_rule&rate/c1.py` | **C1**: tính điểm 0-100, phân loại `LOW`, `MEDIUM`, `HIGH`, `CRITICAL`; đề xuất phản ứng ở chế độ `DRY_RUN`. |

## Dữ liệu đầu vào và cách gọi

Watcher đưa dữ liệu JSON dạng `dict` cho các hàm:

```python
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd() / "code_rule&rate"))

from b4 import detect_b4, detect_b4_audit_delete
from b5 import detect_b5
from c1 import evaluate_threat

history = {}  # Tao 1 lan, giu suot luc Watcher chay

# Khi thay doi NetworkPolicy: old/new la dict chua metadata, spec.
alert = detect_b4(old_policy, new_policy, action="MODIFIED")
# Neu co audit da loc cua viec xoa policy:
# alert = detect_b4_audit_delete(audit_event)
# Khi co Audit Log truy cap Secret/ConfigMap:
# alert = detect_b5(audit_event, history)

if alert:
    decision = evaluate_threat(alert)
    print(alert)
    print(decision)
```

- **B4** cần dữ liệu `NetworkPolicy` **trước/sau** (hoặc Audit Event khi xóa). Watcher cần theo dõi NetworkPolicy và giữ snapshot cũ. Chỉ xem thay đổi có dấu hiệu rủi ro, chưa khẳng định tấn công có chủ ý.
- **B5** cần Audit Log `secrets`/`configmaps` với `stage=ResponseComplete`, thời gian, người thực hiện, namespace, verb, mã phản hồi. `history` phải được giữ giữa các lượt đọc.
- **C1** nhận alert từ B2/B3/B4/B5, chỉ trả về JSON kết quả; người phụ trách Response quyết định xử lý thật.

## Cấu hình cần đổi trước khi ghép vào lab

- Trong `b4.py`: `POLICIES_TO_WATCH` (tên NetworkPolicy bảo vệ).
- Trong `b5.py`: `SENSITIVE`, `ALLOWED_ACCOUNTS`, và có thể chỉnh ngưỡng `limit=3`, `seconds=60`.
- Trong `c1.py`: `BASE_SCORES` và các ngưỡng điểm; có thể thống nhất thay đổi sau.

## Kiểm tra nhanh offline

Đứng ở thư mục gốc repository, chạy:

```bash
python3 -m py_compile "code_rule&rate/b4.py" "code_rule&rate/b5.py" "code_rule&rate/c1.py"

python3 -c "import runpy; f=runpy.run_path('code_rule&rate/c1.py')['evaluate_threat']; print(f({'rule_id':'B4','namespace':'backend','policy':'isolate-web','evidence':{'action':'DELETED','changes':['policy_deleted']}}))"
```

## Chú ý khi tích hợp

1. Giữ nguyên code B1/B2/B3. Watcher chỉ thêm cách gọi B4/B5/C1.
2. Chuẩn hóa alert đầu ra theo `docs/SCHEMA.md` của nhóm; có thể đưa kết quả C1 vào trường `decision`.
3. Đảm bảo Kubernetes Audit Policy có ghi metadata cho NetworkPolicy, Secret, ConfigMap. Không cần lấy **giá trị** Secret.
4. B4 hiện phát hiện một số trường hợp nới lỏng rõ ràng, không thay thế bộ phân tích NetworkPolicy đầy đủ; network policies có tính cộng dồn nên cần test mạng khi demo.
5. Chưa xác nhận bản này chạy end-to-end trên cluster; kiểm thử thật sau khi Watcher được ghép.
