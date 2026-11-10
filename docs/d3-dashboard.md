# D3 — lịch sử C3, trạng thái Pod và kết quả kết nối trên dashboard chung

Mốc 3 bổ sung hai bảng Pod và kết nối. Hướng dẫn, schema đầu vào và lệnh
thu thập Pod thực: [d3-status.md](d3-status.md). Các lệnh demo bên dưới
minh họa riêng phần lịch sử; dùng hướng dẫn mốc 3 để nạp đủ ba nguồn demo.

Kết quả chạy thật ngày 10/11/2026: [biên bản A2/C3/D3](duc-tri-live-verification.md).
Đức Trí đã kiểm tra dữ liệu VM hiển thị trên Windows: 9 Pod LIVE, 3 phép
kiểm tra Service PASS và lịch sử C3 live/succeeded. Đây là dữ liệu snapshot
đã thu thập, không phải truy vấn cluster mới mỗi lần refresh.

## Nguồn và phần đóng góp

- Watcher B1–B3 và dashboard gốc: Trường Hải; phần B4/B5/C1 và dashboard
  tích hợp: Vũ Anh. Bản nền được cung cấp qua `K8S_B1_B5_C1_Watcher_UI_PREVIEW`.
- D3 dùng `ui/incident_history.py` của mốc 1, thêm server mở rộng
  `ui/d3_server.py`, fragment HTML và JavaScript `ui/static/d3_history.*`.
- Snapshot Pod/báo cáo kết nối do `ui/cluster_status.py` đọc, hai bảng mới
  dùng `ui/static/d3_status.*`. Báo cáo HTTP thực đã thử là kiểm tra A2
  thủ công; chưa đối chiếu định dạng D1 thực của Khang.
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

## Xem dữ liệu VM thật trên Windows

Tại thư mục gốc repo, chép thư mục runtime đã thu thập trên VM:

```powershell
New-Item -ItemType Directory -Path .\runtime -Force
scp -P 2222 -r group4@100.98.246.115:/home/group4/duc-tri/c3-d3/runtime/duc-tri .\runtime\
$d3WatcherRoot = "D:\k8s-preview\K8S_B1_B5_C1_Watcher_UI_PREVIEW"
py -3.13 -m ui.d3_server --watcher-root $d3WatcherRoot --output-dir "$d3WatcherRoot\output\replay_b4b5c1" --incidents runtime/duc-tri/incidents.jsonl --pods runtime/duc-tri/pods.json --checks runtime/duc-tri/connectivity.json --port 8082
```

Dừng server 8082 cũ bằng Ctrl+C trước khi chạy lệnh mới. Mở
http://localhost:8082. Dữ liệu thực phải được thu thập trước; xem
[d3-status.md](d3-status.md) về collector và schema báo cáo.

Ở cấu hình đã kiểm chứng, alerts/events của watcher vẫn đọc bộ REPLAY
trên ổ D. Pod và báo cáo kết nối là LIVE; lịch sử giữ cả dry_run và live.
Các nguồn độc lập, không đổi nhãn toàn bộ dashboard thành LIVE.
`runtime/duc-tri/` được .gitignore loại khỏi Git; chỉ commit mã và tài liệu.

## Chạy với lịch sử thực trên VM

Dùng Python có sẵn trên VM khi đã chép đầy đủ thư mục ui của D3 và có
bản nền của nhóm. Truyền đường dẫn thực:

```bash
python3 -m ui.d3_server --watcher-root /duong/dan/ban-tich-hop --output-dir /duong/dan/output/live --incidents runtime/duc-tri/incidents.jsonl --pods runtime/duc-tri/pods.json --checks runtime/duc-tri/connectivity.json --port 8082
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
  Các bảng hiển thị riêng nguồn/thời điểm, báo dữ liệu LIVE cũ hơn 60 giây.
- A2 và C3 đã được Đức Trí kiểm chứng trên VM; dữ liệu VM đã hiển thị trên
  dashboard Windows. Chưa đối chiếu đầu ra D1/C4 thực hoặc nối C1 tự gọi C3.
- Khôi phục nhãn sau bài test C3 làm thủ công. Nhật ký quarantine thành công
  vẫn là lịch sử của thao tác trước đó; không suy trạng thái hiện tại từ nó.

## Giải thích phần code

- `load_team_dashboard`: nạp server nền từ đường dẫn người chạy cung cấp.
- `extend_page`: chèn phần HTML mới vào trang đang có khi phục vụ request.
- `Handler`: phục vụ /api/incidents, /api/status và script D3, giữ API nền.
- `d3_history.js`: gọi API, dựng bảng bằng textContent và cập nhật theo timer.
- Test HTTP kiểm tra API, giữ nguồn nền nguyên vẹn và POST bị từ chối.
