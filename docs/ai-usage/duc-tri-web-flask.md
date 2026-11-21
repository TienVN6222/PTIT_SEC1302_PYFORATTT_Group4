# Nhật ký AI — Web Flask

- AI sử dụng: ChatGPT trong Codex.
- Mốc 1: hỗ trợ tạo ứng dụng Flask và đường dẫn `/health`, khai báo Flask trong `requirements.txt` và bỏ qua môi trường `.venv` khi dùng Git.
- Kiểm thử bằng Codex trên Windows với Python 3.13.17: `GET /health` trả HTTP 200 và JSON `{"service":"ping-lab","status":"ok"}`. `GET /api/ping` trả HTTP 404 vì dành cho mốc sau.
