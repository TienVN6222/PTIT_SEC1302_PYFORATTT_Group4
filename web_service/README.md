# Chạy Web Flask bằng Docker

Trong thư mục `web_service`, chạy:

```powershell
docker version
docker build -t ping-web:dev .
docker run --rm --name ping-web -p 127.0.0.1:5001:5000 -e PING_LAB_UNSAFE=1 ping-web:dev
```

`ping-web:dev` là tên và tag của image. Cổng 5001 trên máy nối với cổng 5000 trong container. Dùng cổng 5001 để có thể giữ phiên Flask ở cổng 5000 khi cần.

`PING_LAB_UNSAFE=1` bật chế độ command injection trong container local. Khi input có dấu `;`, phần input được đưa vào lệnh shell `ping` và output được trả về trong JSON. Ví dụ `127.0.0.1;id` hoặc `127.0.0.1;whoami`. Container chạy bằng user thường và port chỉ mở trên localhost. Chế độ này chỉ dành cho lab; không bật khi deploy hoặc mở cổng ra mạng khác.

Giữ container chạy. Mở PowerShell thứ hai để kiểm tra:

```powershell
curl.exe -i 'http://127.0.0.1:5001/health'
curl.exe -i 'http://127.0.0.1:5001/api/ping?ip=127.0.0.1'
curl.exe -i 'http://127.0.0.1:5001/api/ping?ip=not-an-ip'
curl.exe -i 'http://127.0.0.1:5001/api/ping?ip=127.0.0.1%3Bwhoami'
docker logs ping-web
```

Request mẫu `;whoami` trả HTTP 200 với JSON chứa output của lệnh. `docker logs` ghi mỗi request tới `/api/ping` thành một dòng JSON. `source_ip` là địa chỉ kết nối mà web thấy trong container.

Sau khi xem log, chạy `docker stop ping-web`. Tùy chọn `--rm` tự dọn container đó khi dừng.

## Bàn giao cho nhóm

- Image thử nghiệm là `ping-web:dev`. Tiến thống nhất cách đưa image vào cluster và tag dùng khi deploy.
- Container nghe cổng 5000. Có thể kiểm tra web bằng `GET /health`.
- `GET /api/ping?ip=127.0.0.1` kiểm tra địa chỉ nội bộ của container.
- Dòng log JSON của `/api/ping` được in ra stdout. Hải và Tiến cần kiểm tra đọc được log từ Pod sau khi triển khai.
