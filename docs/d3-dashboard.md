# D3 — lịch sử C3, trạng thái Pod và kết quả kết nối trên dashboard chung

Mốc 3 bổ sung hai bảng Pod và kết nối. Hướng dẫn, schema đầu vào và lệnh
thu thập Pod thực: [d3-status.md](d3-status.md). Các lệnh demo bên dưới
minh họa riêng phần lịch sử; dùng hướng dẫn mốc 3 để nạp đủ ba nguồn demo.

## Nguồn và phần đóng góp

- Watcher B1–B3 và dashboard gốc: Trường Hải; phần B4/B5/C1 và dashboard
  tích hợp: Vũ Anh. Bản nền được cung cấp qua `K8S_B1_B5_C1_Watcher_UI_PREVIEW`.
- D3 dùng `ui/incident_history.py` của mốc 1, thêm server mở rộng
  `ui/d3_server.py`, fragment HTML và JavaScript `ui/static/d3_history.*`.
- Không chép mã nguồn nền vào commit này. `--watcher-root` trỏ đến thư mục
  bản tích hợp đã giải nén. Module nạp `ui/server.py` của bản đó và giữ nguyên
  API cảnh báo/sự kiện cùng logic B1–B5/C1.

## Chạy demo trên Windows

Tại thư mục gốc Git repo:

```powershell
py -3.13 -m unittest discover -s tests -p "test_d3_*.py" -v
py -3.13 -m ui.d3_server --watcher-root "D:\k8s-preview\K8S_B1_B5_C1_Watcher_UI_PREVIEW" --output-dir "D:\k8s-preview\K8S_B1_B5_C1_Watcher_UI_PREVIEW\output\replay_b4b5c1" --incidents ".\fixtures\duc-tri\incidents.jsonl" --port 8082
```

Mở http://localhost:8082 và kéo xuống phần **Lịch sử xử lý C3 · Đức Trí**.
Chế độ mặc định hiển thị trạng thái cuối mỗi hành động. Chọn **Toàn bộ bản
ghi** để xem cả pending và succeeded. Tổng là 2 bản ghi, 1 hành động;
nguồn lịch sử hiển thị **REPLAY**. Cảnh báo B2–B5 tiếp tục đọc từ output
đã có trong thư mục preview. Nếu thư mục output chưa được tạo, chạy lại
lệnh replay trong README_TICH_HOP.md của bản nền trước.

Trang 8081 cũ có thể chạy song song. Ctrl+C trong terminal mới dừng 8082.
Không cần thư viện Python ngoài, không cần cài Grafana.

## Chạy với lịch sử thực trên VM

Dùng Python có sẵn trên VM, đặt mã D3 cùng repo, truyền đường dẫn thực:

```bash
python3 -m ui.d3_server --watcher-root /duong/dan/ban-tich-hop --output-dir /duong/dan/output/live --incidents runtime/duc-tri/incidents.jsonl --port 8082
```

Đường dẫn trên chỉ là mẫu, phải thay bằng thư mục đang dùng trên VM.
Server bind localhost; từ Windows có thể dùng SSH forward port 8082.
Mỗi bản ghi giữ nguyên execution_mode; log dry_run và REPLAY không được
coi là thao tác thực. Chế độ của watcher và chế độ lịch sử hiển thị riêng.

## Ý nghĩa và giới hạn

- GET `/api/incidents` trả dữ liệu module mốc 1. Giữ tối đa 300 dòng hợp lệ;
  số hành động chỉ thuộc cửa sổ đang đọc, không phải tổng toàn bộ lịch sử.
- `succeeded` của C3 là API đã chấp nhận đổi nhãn. Không chứng minh việc
  chặn mạng, Service endpoints đã cập nhật hay rollback thành công.
- Không có tệp, tệp rỗng, dòng lỗi và lỗi đọc tệp là các trạng thái riêng.
- Nút làm mới và khoảng thời gian làm mới dùng chung với giao diện gốc.
- Dashboard này không tạo lịch sử mẫu, không tự gọi C3, không gọi kubectl.
- Mốc 3 đã bổ sung bảng Pod theo snapshot và kết quả kết nối theo báo cáo.
  Các bảng hiển thị riêng nguồn và thời điểm. Chưa xác nhận D3 hay A2/C3
  hoạt động live trên VM; chưa đối chiếu schema đầu ra D1/C4 thực của nhóm.

## Giải thích phần code

- `load_team_dashboard`: nạp server nền từ đường dẫn người chạy cung cấp.
- `extend_page`: chèn phần HTML mới vào trang đang có khi phục vụ request.
- `Handler`: phục vụ 2 đường dẫn mới, giữ API nền cho các request khác.
- `d3_history.js`: gọi API, dựng bảng bằng textContent và cập nhật theo timer.
- Test HTTP kiểm tra API, giữ nguồn nền nguyên vẹn và POST bị từ chối.
