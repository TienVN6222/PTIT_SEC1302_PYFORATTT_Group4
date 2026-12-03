# Nhật ký AI — Web Flask

- AI sử dụng: ChatGPT trong Codex.
- Mốc 1: hỗ trợ tạo ứng dụng Flask và đường dẫn `/health`, khai báo Flask trong `requirements.txt` và bỏ qua môi trường `.venv` khi dùng Git.
- Kiểm thử bằng Codex trên Windows với Python 3.13.17: `GET /health` trả HTTP 200 và JSON `{"service":"ping-lab","status":"ok"}`. `GET /api/ping` trả HTTP 404 vì dành cho mốc sau.

- Mốc 2: hỗ trợ viết `GET /api/ping`, kiểm tra IPv4, giới hạn đích ở `127.0.0.1` và gọi ping bằng danh sách tham số, không qua shell.
- Kiểm thử bằng Codex trên Windows: `/health` và ping nội bộ trả HTTP 200. IP sai, thiếu hoặc trùng trả 400; IP ngoài phạm vi trả 403. Các request bị từ chối không khởi chạy ping.

- Mốc 3: hỗ trợ ghi một dòng JSON ra stdout cho mỗi request đến `/api/ping` với `timestamp`, `source_ip`, `endpoint`, `input` và `status_code`. Đầu vào thiếu được ghi là `null`; tối đa 160 ký tự được lưu.
- Kiểm thử bằng Codex trên Windows: gửi request HTTP thật, đọc lại 5 dòng JSON và đối chiếu mã 200, 400 và 403 với phản hồi tương ứng. `/health` vẫn trả 200.

- Mốc 4: hỗ trợ chuẩn bị Dockerfile, `.dockerignore`, bổ sung Waitress và viết hướng dẫn build, chạy và xem log container.
- Kiểm thử bằng Codex: chạy Flask qua Waitress trên Windows. `/health` và ping nội bộ trả HTTP 200, IP sai trả 400, hai dòng JSON khớp với phản hồi. Chưa build hoặc chạy image vì chưa tìm thấy lệnh Docker trong môi trường kiểm tra.
