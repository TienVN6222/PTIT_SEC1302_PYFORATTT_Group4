# Kiểm thử và nghiệm thu phần Trường Hải

- `python -m pytest -q`: bộ kiểm thử phần Collector, Dashboard, tích hợp rule; không có yêu cầu kết nối cluster trong test.
- `kubectl get pods -n demo`: đảm bảo Pod nguồn đã Running.
- `python -m mini_siem.collector --db data/mini_siem.db --namespaces demo --selector app=ping-web --once`: phải báo `errors: 0`.
- Với request bình thường, chỉ sinh log mới, không tạo cảnh báo.
- Với request có `;whoami` trong lab, Flask trả HTTP 400; Collector đọc JSON và sinh alert HIGH nếu engine nhận diện.
- Dashboard đọc cùng database `data/mini_siem.db`, hiển thị alert và evidence.

## Bằng chứng đã được cung cấp

Lần chạy trên server 23/11/2026 có `36 passed`, Collector polling 5 giây, log mới và cảnh báo HIGH; Dashboard hiển thị dữ liệu SQLite thật. Bản GitHub này chưa triển khai riêng lên server và phải được kiểm thử lại nếu có chỉnh sửa.

## Giới hạn

Alert HIGH không chứng minh lệnh thực thi. Phần cách ly Pod, NetworkPolicy, rollback không thuộc bộ code tối giản này.
