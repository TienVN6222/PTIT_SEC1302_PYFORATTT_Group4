# SecurityAlert v1.0 — Contract Trường Hải (B1–B3) ↔ Vũ Anh (C1)

## Dạng dữ liệu

Watcher ghi NDJSON (JSON Lines), file `output/.../alerts.jsonl`. Mỗi dòng chứa **1 đối tượng JSON hoàn chỉnh**, có các trường sau:

| Trường | Kiểu | Ý nghĩa |
|---|---|---|
| `schema_version` | string | `"1.0"` |
| `execution_mode` | string | `"OFFLINE_SIMULATION"`, `"REPLAY"`, `"LIVE"` hoặc `"UNSPECIFIED"` khi kiểm thử trực tiếp pipeline để phân biệt nguồn kiểm thử |
| `event_id` | string | ID theo Pod UID + phiên bản trạng thái + vi phạm (B2), hoặc auditID (B3); dùng để tránh xử lý trùng |
| `observed_at` | string | ISO 8601 UTC (`Z`) |
| `rule_id` | string | `"B2"` hoặc `"B3"` |
| `event_type` | string | `"PRIVILEGED_POD"` hoặc `"UNAUTHORIZED_EXEC"` |
| `source` | string | `"K8S_POD_WATCH"` hoặc `"K8S_API_AUDIT"` |
| `namespace` | string | Kubernetes namespace của Pod |
| `pod` | string | Tên Pod |
| `pod_uid` | string | Có thể rỗng nếu audit event không có UID |
| `actor` | string/null | B3: Kubernetes username; B2: null (không suy đoán) |
| `risk_hint` | string | `"HIGH"`: **gợi ý**, C1 quyết định mức đe dọa cuối |
| `reason` | string | Diễn giải rule khớp |
| `evidence` | object | B2: `violations` list; B3: `audit_id`, `http_status`, `stage`, `interactive` |

### Ví dụ B2

```json
{"schema_version":"1.0","event_id":"example-b2","observed_at":"2026-11-05T00:00:00Z","rule_id":"B2","event_type":"PRIVILEGED_POD","source":"K8S_POD_WATCH","namespace":"backend","pod":"privileged-demo","pod_uid":"uid-001","actor":null,"risk_hint":"HIGH","reason":"Unsafe Pod configuration: containers/shell: privileged=true","evidence":{"violations":["containers/shell: privileged=true"]}}
```

### Ví dụ B3

```json
{"schema_version":"1.0","event_id":"example-b3","observed_at":"2026-11-05T00:01:00Z","rule_id":"B3","event_type":"UNAUTHORIZED_EXEC","source":"K8S_API_AUDIT","namespace":"backend","pod":"backend-api","pod_uid":"","actor":"student-lab","risk_hint":"HIGH","reason":"Exec API request into protected Pod backend/backend-api by student-lab","evidence":{"audit_id":"audit-101","http_status":101,"stage":"ResponseStarted","interactive":true}}
```

## Đề nghị C1

- Parse từng dòng JSON với `json.loads`.
- `rule_id` quyết định luật thuộc nhóm nào; `risk_hint` không phải kết quả chấm nguy cơ chính thức.
- C1 tự tính `threat_level`/mode `DRY_RUN` vs `ENFORCE`, áp dụng NetworkPolicy nếu đã được xác nhận, không cho watcher tự quyết.
- C1 nên đảm bảo idempotency theo `event_id`, vì watcher có thể restart và phát lại trạng thái Pod đã tồn tại.
- Không ghi log dữ liệu Secret hoặc toàn bộ requestURI (requestURI có thể chứa command hoặc dữ liệu nhạy cảm).
- B2 `actor=null` là chủ ý: nếu muốn biết ai tạo Pod thì cần audit sự kiện create Pod và correlation bổ sung; không suy từ tên namespace/Pod.

## Điều kiện nghiệm thu hợp đồng

```bash
python3 verify.py
# MUST see: B2 alerts: 2; B3 alerts: 1; PASS
```

Sau đó mở `output/replay/alerts.jsonl` và chỉ chuyển alert cho C1 nếu `schema_version=="1.0"`.
