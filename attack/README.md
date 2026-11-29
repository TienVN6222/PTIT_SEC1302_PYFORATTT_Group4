# Phần attack của Duy Khang

Đọc theo thứ tự: `rules.py` (phát hiện) → `demo.py` (mô phỏng cả luồng) → `exploit.py` (xem response của web).

Các script gửi HTTP dùng thư viện `requests`. Cài một lần từ thư mục gốc repo:

```bash
python3 -m pip install -r attack/requirements.txt
```

Chạy demo và test:

```bash
python3 attack/demo.py
python3 attack/test_demo.py
```

`demo.py` tạo 4 log bình thường/dữ liệu sai và 1 log có payload `127.0.0.1;whoami`. Hai rule kiểm tra ký tự shell và tên lệnh; payload tạo alert `HIGH` có evidence. Script in từng bước để dễ trình bày.

**Lưu ý:** `demo.py` chỉ mô phỏng request, log, response và recovery trong Python. Nó không gửi HTTP, không đọc log Pod và không cách ly Pod thật. Repo chưa có Responder nên chưa thể chứng minh cách ly/rollback trên Kubernetes.

`demo.py` chỉ mô phỏng các bước để dễ xem. Web thật chạy command injection khi bật `PING_LAB_UNSAFE=1` trong Docker ở localhost. Ví dụ khởi động container có ghi trong `web_service/README.md`.

Khi Docker web đang chạy ở cổng 5001, gửi traffic thường và payload bằng:

```bash
python3 attack/traffic.py
```

Có thể đổi API bằng biến `PING_WEB_URL` nếu chạy ở cổng khác.

Với chế độ lab bật, payload trả HTTP 200 cùng output của shell trong container. Tắt chế độ đó thì payload bị từ chối HTTP 400. Để demo E2E thật, nhóm cần nối log từ Pod tới Detection Engine và bổ sung Responder cùng bước đo kết nối trước/sau rollback.

Script hỏi lệnh muốn thử, rồi in HTTP status và response:

```bash
python3 attack/exploit.py
```

Nhập `id` hoặc `whoami` khi script hỏi. Web cần chạy với `PING_LAB_UNSAFE=1`.
