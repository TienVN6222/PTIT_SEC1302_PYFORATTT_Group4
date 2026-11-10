# D3 mốc 3 — Pod snapshots và báo cáo kết nối

Mục tiêu là hiển thị dữ liệu thu thập được, cùng thời điểm và nguồn của từng
loại. Watcher alerts không được dùng để suy ra Pod đang Running hay Ready.

Đức Trí đã kiểm chứng dữ liệu thực từ VM và hiển thị trên Windows ngày
10/11/2026: 9 Pod, 3 phép kiểm tra A2 PASS, lịch sử C3 live/succeeded.
Chi tiết: [biên bản A2/C3/D3](duc-tri-live-verification.md).

## Chạy trên Windows

Tại repo của Đức Trí, sau khi có mốc 1 và 2:

```powershell
py -3.13 -m unittest discover -s tests -p "test_d3_*.py" -v
$d3WatcherRoot = "D:\k8s-preview\K8S_B1_B5_C1_Watcher_UI_PREVIEW"
py -3.13 -m ui.d3_server --watcher-root $d3WatcherRoot --output-dir "$d3WatcherRoot\output\replay_b4b5c1" --incidents fixtures/duc-tri/incidents.jsonl --pods fixtures/duc-tri/pods.json --checks fixtures/duc-tri/connectivity.json --port 8082
```

Mở http://localhost:8082. Bên dưới phần sự kiện có 3 bảng D3:

1. **Trạng thái Pod**: 3 Pod mẫu, có Phase/Container Ready/Pod Ready và hai
   nhãn serving/quarantine. Nguồn REPLAY, context REPLAY_SAMPLE.
2. **Kết quả kiểm tra kết nối**: 2 phép kiểm tra mẫu. Một PASS, một UNKNOWN
   do timeout chưa xác định nguyên nhân. Nguồn REPLAY.
3. **Lịch sử C3**: 2 bản ghi của 1 hành động; nguồn REPLAY.

Thời gian mẫu: kiểm tra kết nối trước thời điểm C3 đổi nhãn, snapshot Pod
sau thời điểm đó. Đây là dữ liệu minh họa, không phải bằng chứng test VM.
Giữ terminal chạy server mở. Muốn nạp mã mới thì Ctrl+C và chạy lại.

## Thu thập Pod thực trên VM

Chỉ chạy lệnh này khi mã D3 đã có trên VM và đã xác nhận kubeconfig/context:

```bash
kubectl config current-context
python3 -m ui.cluster_status --context kind-pyattt --output runtime/duc-tri/pods.json
```

Collector chỉ gọi `kubectl get pods -n frontend/backend -o json`, yêu cầu
context rõ ràng, timeout và không chạy qua shell. Nó không PATCH Pod,
không thay NetworkPolicy và không chạy thử kết nối. Chỉ lưu summary,
không lưu toàn bộ Pod spec/env. Lỗi một namespace được ghi trong errors,
không coi là namespace không có Pod. Chỉ namespaces đã đọc thành công mới
được ghi trong danh sách coverage. File được thay thế sau khi ghi hoàn chỉnh.

Khi chạy server trên VM, dùng đường dẫn thật của bản tích hợp và output:

```bash
python3 -m ui.d3_server --watcher-root /duong/dan/preview --output-dir /duong/dan/output/live --incidents runtime/duc-tri/incidents.jsonl --pods runtime/duc-tri/pods.json --checks runtime/duc-tri/connectivity.json --port 8082
```

Các đường dẫn `/duong/dan/...` là mẫu, phải thay trước khi chạy. Collector
chạy một lần. Cần chạy lại khi muốn snapshot mới; refresh trình duyệt chỉ
đọc lại file, không tự truy vấn Kubernetes. LIVE cũ hơn 60 giây được đánh
dấu cũ; thời gian ở tương lai cũng được báo. Không thay thời điểm thu thập
bằng thời điểm server trả HTTP. Có thể dùng SSH forwarding để xem từ Windows.

## Hợp đồng đầu vào cho kết quả D1

D3 đọc báo cáo JSON; không viết lại phép kiểm tra D1 của Khang. Đây là định
dạng đầu vào D3 đề xuất, chưa xác nhận file D1 thực đã dùng định dạng này.
Khi có file của Khang, thêm adapter nếu tên trường khác, giữ nguyên bằng
chứng và phân biệt LIVE/REPLAY. Ví dụ đầy đủ: `fixtures/duc-tri/connectivity.json`.

| Trường | Ý nghĩa |
|---|---|
| schema_version | "1.0" |
| execution_mode | LIVE hoặc REPLAY, bắt buộc |
| observed_at | Thời điểm báo cáo, ISO 8601 có múi giờ |
| checks | Danh sách phép kiểm tra |
| checks[].name | Tên phép kiểm tra |
| checks[].source / target | Nguồn và đích |
| checks[].expected / observed | Mong đợi và quan sát thực tế |
| checks[].result | PASS, FAIL hoặc UNKNOWN do báo cáo cung cấp |
| checks[].checked_at | Thời điểm chạy phép kiểm tra, có múi giờ |
| checks[].message | Giải thích/bằng chứng bổ sung, tùy chọn |

Không tự đổi timeout thành PASS cho kịch bản chặn mạng. Cần bằng chứng
và đánh giá của phép kiểm tra D1 để kết luận; UI chỉ trình bày báo cáo.

Báo cáo LIVE đã thử ngày 10/11 là kiểm tra HTTP thủ công của Đức Trí,
`source_report=duc-tri-manual-a2-health`: frontend có phản hồi và hai backend
trả đúng identity.json. Nó được ghi rõ trên UI là A2 manual, không phải
bằng chứng D1/D2 của Khang hoặc phép kiểm tra cô lập bằng NetworkPolicy.

## Nối lịch sử khôi phục C4

Module lịch sử đã hỗ trợ action/status tổng quát theo schema mốc 1. Tuy
nhiên log C4 thực chưa được cung cấp: cần thống nhất tên trường với Tiến
và đối chiếu file thật trước khi tuyên bố đã tích hợp lịch sử khôi phục.
Không tạo bản ghi rollback thành công để thay cho việc kiểm chứng C4.
Kết quả C3 đã được khôi phục bằng kubectl label thủ công; nhật ký C3 giữ
thao tác quarantine trước đó, còn snapshot Pod mới thể hiện serving=true.

## Kiểm tra và giới hạn

- 31 kiểm thử D3: đọc lịch sử, HTTP, snapshot, nguồn độc lập, lỗi, dữ liệu
  cũ và collector GET mô phỏng. Không truy cập cluster thật khi chạy tests.
- Nguồn Pod, kết nối và C3 tách biệt; watcher LIVE không tự biến dữ liệu
  REPLAY ở các bảng khác thành LIVE.
- `/api/status` trả riêng lỗi từng report; hỏng Pod report không che báo cáo
  kết nối còn đọc được. Tất cả giá trị được dựng bằng textContent trên UI.
- Labels serving=false/quarantine=true và Pod Ready không chứng minh
  NetworkPolicy đã chặn traffic hoặc Service endpoints đã cập nhật.
- A2/C3 đã kiểm chứng riêng trên VM và D3 đã hiển thị dữ liệu VM thật trên
  Windows. Các hình chụp trong biên bản xác nhận nguồn và tuổi dữ liệu.
- Tích hợp toàn nhóm còn cần C1 tự gọi C3, báo cáo D1 thật và log C4 thật;
  không đồng nhất bài kiểm chứng riêng với toàn bộ chuỗi tự động.

## Tự giải thích code

- `load_snapshot`: kiểm tra schema/mode/thời gian, giữ thiếu/lỗi/cũ riêng.
- `collect_pods`: GET hai namespace, biến Pod JSON thành summary.
- `save_snapshot`: ghi file tạm rồi os.replace để tránh JSON đang ghi dở.
- `d3_server`: thêm /api/status, giữ API nền và lịch sử C3.
- `d3_status.js`: dựng hai bảng, dùng timestamp của dữ liệu và timer chung.
