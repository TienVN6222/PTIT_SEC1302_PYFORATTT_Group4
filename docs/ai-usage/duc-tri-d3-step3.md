# Nhật ký AI — Đức Trí — D3 mốc 3

- AI hỗ trợ thiết kế và viết `ui/cluster_status.py`, phần mở rộng server,
  HTML/JS hai bảng, dữ liệu REPLAY và kiểm thử snapshot/HTTP.
- Tái sử dụng mã và giao diện nền của Hải/Vũ Anh thông qua --watcher-root.
  Không chỉnh logic phát hiện B1–B5/C1, không viết lại phần D1/C4.
- Collector Pod dùng GET hai namespace theo context rõ ràng. Web server
  chỉ đọc file. Báo cáo kết nối được trình bày theo format đầu vào D3 đề xuất.
- Ba nguồn Pod, kết nối và lịch sử được gắn mode/timestamp độc lập.
- AI đã chạy 31/31 kiểm thử D3 trên Linux của AI và kiểm tra cú pháp JS đạt.
- AI đã chạy cùng bản dashboard nền thực của Hải/Vũ Anh: 6 cảnh báo B2–B5,
  lịch sử 2 dòng/1 hành động, 3 Pod mẫu và 2 phép kiểm tra PASS/UNKNOWN.
- Kiểm tra JavaScript bằng DOM mô phỏng đạt cho số dòng, UNKNOWN, nguồn
  độc lập, cảnh báo LIVE cũ, report lỗi và lỗi HTTP. Chưa xác nhận bằng
  trình duyệt Windows của Đức Trí.
- Chưa ghi nhận Đức Trí chạy mốc 3 trên Windows tại thời điểm tạo tài liệu.
- Dữ liệu REPLAY không chứng minh chạy live hay cách ly mạng thành công.
- Chưa đối chiếu báo cáo D1 của Khang và log C4 của Tiến; chưa nghiệm thu VM.

## Đức Trí tự kiểm tra trên Windows

- Chạy `py -3.13 -m unittest discover -s tests -p "test_d3_*.py" -v`: 31/31 kiểm thử đạt.
- Dashboard hiển thị báo cáo kết nối REPLAY với PASS và UNKNOWN đúng dữ liệu mẫu.
- Các kiểm thử collector dùng mock; chưa thu thập Pod thật hoặc nghiệm thu trên VM.
