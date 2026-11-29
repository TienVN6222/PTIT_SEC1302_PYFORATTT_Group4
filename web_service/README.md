# Chạy Web Flask bằng Docker

## Chạy mặc định trên máy cá nhân

Trong thư mục `web_service`, chạy:

```powershell
docker version
docker build -t ping-web:dev .
docker run --rm --name ping-web -p 127.0.0.1:5001:5000 ping-web:dev
```

`ping-web:dev` là tên và tag của image. Cổng 5001 trên máy nối với cổng 5000 trong container. Dùng cổng 5001 để có thể giữ phiên Flask ở cổng 5000 khi cần.

Giữ container chạy. Mở PowerShell thứ hai để kiểm tra:

```powershell
curl.exe -i 'http://127.0.0.1:5001/health'
curl.exe -i 'http://127.0.0.1:5001/api/ping?ip=127.0.0.1'
curl.exe -i 'http://127.0.0.1:5001/api/ping?ip=not-an-ip'
docker logs ping-web
```

Mong đợi lần lượt HTTP 200, 200 với `reachable: true`, và 400. `docker logs` phải có hai dòng JSON của các request ping với `status_code` tương ứng. `source_ip` là địa chỉ kết nối mà web thấy trong container.

Sau khi xem log, chạy `docker stop ping-web`. Tùy chọn `--rm` tự dọn container đó khi dừng.

## Đối chiếu một sự kiện mô phỏng

Mặc định, `POST /api/lab/simulate` trả HTTP 404. Để tạo dữ liệu cho buổi demo, mở PowerShell và chạy một container riêng từ image vừa build. Container demo dùng cổng 5002 nên có thể chạy cùng bản mặc định.

```powershell
docker run -d --rm --name ping-web-demo -p 127.0.0.1:5002:5000 -e PING_LAB_SIMULATE=1 ping-web:dev
$demoEvent = Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:5002/api/lab/simulate'
$demoEvent
docker logs ping-web-demo | Select-String -SimpleMatch $demoEvent.event_id
docker stop ping-web-demo
```

Mỗi lần gọi tạo một `event_id` mới. Phản hồi HTTP 200 và dòng log JSON có cùng mã này, cùng nhãn `simulated: true` và `event_type: command_injection_simulation`. Web chỉ tạo dữ liệu mẫu cho tình huống command injection. Khi báo cáo, ghi lại mã và thời gian trong log. Hải có thể tìm cùng mã ở hệ thống thu log để xác nhận sự kiện đã đến đó.

## Bàn giao cho nhóm

- Image thử nghiệm là `ping-web:dev`. Tiến thống nhất cách đưa image vào cluster và tag dùng khi deploy.
- Container nghe cổng 5000. Có thể kiểm tra web bằng `GET /health`.
- `GET /api/ping?ip=127.0.0.1` kiểm tra địa chỉ nội bộ của container.
- Dòng log JSON của `/api/ping` được in ra stdout. Hải và Tiến cần kiểm tra đọc được log từ Pod sau khi triển khai.
