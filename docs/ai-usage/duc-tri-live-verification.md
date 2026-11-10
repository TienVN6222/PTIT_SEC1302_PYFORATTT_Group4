# Nhật ký AI — kiểm chứng A2/C3/D3 trên VM

- AI hướng dẫn kiểm tra cache image, chuyển manifest và dùng image cache
  nginx:alpine với IfNotPresent trong ba manifest A2.
- Khi kind load docker-image báo content digest not found, AI tra tài liệu
  chính thức Kind/Docker và hướng dẫn xuất linux/amd64 rồi load image-archive.
- Đức Trí tự chạy triển khai; đầu ra xác nhận ba Deployment rollout thành công
  và hai Service backend trả đúng identity.json từ frontend.
- AI soạn lời gọi C3 kiểm tra UID/nhãn ban đầu. Đức Trí tự chạy trên VM:
  dry_run/planned, live/succeeded, Pod giữ Running, endpoint rỗng, Service
  connection refused. Đức Trí khôi phục nhãn thủ công và Service phục hồi.
- AI soạn khối lệnh thu thập Pod và HTTP A2 thủ công. Đức Trí tự chạy:
  9 Pod, errors=[]; cả ba Service PASS. Frontend trả nội dung, backend trả
  đúng identity. File được ghi là LIVE với thời điểm thu thập thực.
- Đức Trí chép 4 file runtime qua SCP về Windows, khởi động dashboard với
  đường dẫn runtime và gửi 3 ảnh: Pod LIVE, kết nối LIVE PASS, lịch sử C3
  có 3 dòng/1 hành động, trạng thái cuối live/succeeded.
- AI đối chiếu ảnh, tổng hợp tại docs/duc-tri-live-verification.md, cập nhật
  hướng dẫn D3 và sao chép nguyên 3 ảnh làm bằng chứng. Không sửa nội dung ảnh.
- Cảnh báo dữ liệu cũ hơn 60 giây là hành vi đúng của snapshot; AI không
  ghi đây là hệ thống tự query cluster theo thời gian thực trên Windows.
- Không ghi nhận đã tích hợp C1 tự gọi C3, D1 thực của Khang hay C4 tự động.
