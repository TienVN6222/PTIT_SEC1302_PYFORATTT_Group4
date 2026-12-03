# AI_USAGE – Detection Engine

## 1. Công cụ AI

- **Công cụ:** ChatGPT (OpenAI).
- **Mục đích:** Hỗ trợ phân tích yêu cầu, đề xuất các rule Command Injection, viết code Python, tạo file .md tích hợp và hướng dẫn bàn giao.
- **Phạm vi:** `detection_engine/rules.py`, `test/test_rules.py`, tài liệu Detection Engine.


## 2. Kết quả code

- `rules.py`: hàm `detect_log(log, recent_alerts)` kiểm tra JSON log của endpoint `/api/ping`.
- `CMDI-001`: vòng lặp `for` tìm toán tử shell đáng ngờ.
- `CMDI-002`: dùng `.replace()` và `.split()` để tách từ rồi so với danh sách tên lệnh.
- Nếu phát hiện: trả về dictionary alert có mức `HIGH`; nếu không thì trả `None`.
- `recent_alerts`: lưu thời gian cảnh báo trong dictionary để hạn chế báo trùng.
- `test_rules.py`: kiểm thử bằng `assert`, không dùng thư viện test bên ngoài.

