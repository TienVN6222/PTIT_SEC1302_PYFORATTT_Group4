# Kiểm chứng trên VM — Đức Trí — A2/C3/D3

Nguồn bằng chứng: lệnh và đầu ra terminal do Đức Trí tự chạy trên VM và
gửi lại. AI đọc kết quả, đối chiếu mã và hỗ trợ viết tài liệu; AI không SSH
vào VM của nhóm. Kết quả dưới đây đã được đối chiếu thêm với ba ảnh
dashboard do Đức Trí gửi sau khi chép dữ liệu VM về Windows.

## Môi trường và mã

- VM: `g4pyattt`, tài khoản `group4`, context `kind-pyattt`.
- Mã C3 trên VM: `/home/group4/duc-tri/c3-d3/responder/`.
- Manifest A2: `/home/group4/duc-tri/a2/apps/`.
- Mã nguồn trong nhánh `duc-tri/c3-d3`; baseline D3 của lần kiểm chứng: `8d865c7`.
- A2 đang dùng image cache `nginx:alpine`, pull policy `IfNotPresent`.
  Bản sửa nằm trong ba manifest ứng dụng của repo Windows.

## A2 — bằng chứng đã có

Ba Deployment đã báo successfully rolled out, Pod đều 1/1 Running,
RESTARTS=0 tại thời điểm Đức Trí gửi đầu ra:

| Namespace | Pod | IP | Node |
|---|---|---|---|
| frontend | frontend-web-7b49595ccc-nts7j | 10.244.254.134 | pyattt-worker |
| backend | backend-api-857c48dcdc-xgn2c | 10.244.37.134 | pyattt-worker2 |
| backend | backend-internal-847594955-xcnsz | 10.244.254.135 | pyattt-worker |

Từ Deployment frontend-web, gọi hai Service backend đã trả đúng:

```json
{"service":"backend-api","namespace":"backend"}
{"service":"backend-internal","namespace":"backend"}
```

Lần thu thập HTTP sau khôi phục đã kiểm tra đủ ba Service từ frontend-web:

| Phép kiểm tra | Thời điểm hiển thị trên UI (GMT+7, 10/11/2026) | Kết quả |
|---|---|---|
| Service frontend-web | 21:08:01 | wget exit 0, nhận được nội dung, PASS |
| Service backend-api | 21:08:02 | Đúng identity backend-api, PASS |
| Service backend-internal | 21:08:02 | Đúng identity backend-internal, PASS |

Đây là kiểm tra HTTP A2 thủ công. Kết quả frontend là exit code/nội dung,
không giả định có dòng HTTP status 200 được in trong đầu ra đã lưu.

Lỗi `kind load docker-image` báo `content digest ... not found` đã được xử
lý bằng xuất/nạp archive riêng `linux/amd64`. Sau đó ba Deployment rollout
thành công. Tag alpine là tag của cache lab; chưa ghi nhận đầy đủ imageID
của ba Pod trong tài liệu này.

## C3 — rút Pod khỏi Service và khôi phục nhãn thủ công

- Pod: `backend/backend-api-857c48dcdc-xgn2c`.
- UID: `17df447c-e970-46b3-b9ee-5b8230cad10e`.
- Incident: `duc-tri-c3-live-check`.
- Dry run: `2026-11-10T13:48:03.353280+00:00`, mode dry_run, status planned.
- Apply: `2026-11-10T13:54:27.694782+00:00`, mode live, status succeeded.
- Snapshot path trả về: `runtime/duc-tri/snapshots/c79cb88eaa7d40d2ab8aa21c95e5e47f.json`.
- Lời gọi kiểm thử kiểm tra UID và nhãn ban đầu trước khi cho phép apply;
  patch của module có điều kiện UID/resourceVersion.

| Giai đoạn | Pod và nhãn | EndpointSlice backend-api-2jwh8 | Kết quả gọi Service |
|---|---|---|---|
| Trước C3 | serving=true, không có quarantine theo kiểm tra ban đầu | 10.244.37.134, port 80 | Trả identity backend-api ở lần thử trước |
| Sau C3 | 1/1 Running, RESTARTS=0; serving=false, quarantine=true | PORTS và ENDPOINTS đều unset | Connection refused tới 10.96.157.209, exit code 1 |
| Sau khôi phục nhãn thủ công | kubectl label báo modified | 10.244.37.134, port 80 trở lại | Trả identity backend-api |

Như vậy C3 đạt bài kiểm chứng rút Pod khỏi Service bằng nhãn mà Pod vẫn
chạy. Khôi phục đã làm bằng kubectl label với `serving=true quarantine-`
và `--overwrite`. Không gọi đây là C4 tự động, và phép thử này không chứng
minh việc chặn lưu lượng trực tiếp tới Pod IP hay cách ly mạng C2.

## D3 và phần tích hợp còn lại

- Đức Trí đã chạy 31/31 kiểm thử D3 offline đạt và đối chiếu giao diện REPLAY.
- Snapshot thực lúc 21:08:01 hiển thị 9 Pod LIVE: 3 Pod A2 Running/Ready;
  backend-api đã serving=true, không còn quarantine sau khôi phục.
- Các Pod demo Pending thuộc những workload khác trong namespace, không
  được che khỏi bảng hoặc quy thành lỗi của ba Pod A2.
- Bảng kết nối hiển thị 3 kiểm tra LIVE đều PASS, có thời điểm từng check.
- Lịch sử thực: 3 bản ghi, 1 hành động, succeeded: 1; nguồn dry_run, live.
  Dòng trạng thái cuối là quarantine_labels/live/succeeded lúc 20:54:27.
- Dữ liệu được chép qua SCP từ runtime VM về runtime/duc-tri trên Windows;
  cả file snapshot C3 đã có trong kết quả SCP. Runtime không đưa vào Git.
- Cảnh báo LIVE cũ hơn 60 giây xuất hiện đúng: ảnh hiển thị sau lúc thu thập,
  refresh HTTP không thay observed_at hoặc tự query lại cluster.
- Phần alerts/events B1–B5+C1 của bản Windows vẫn đọc bộ REPLAY; việc ba
  bảng D3 hiển thị dữ liệu thực không biến toàn bộ pipeline thành LIVE.
- Báo cáo kết nối thủ công A2 dùng cho kiểm tra giao diện không thay thế D1
  của Khang. Đầu ra D1 thực và log C4 của Tiến cần đối chiếu schema khi tích hợp.
- Lịch sử phản ánh thao tác đã ghi, không tự đại diện trạng thái Pod hiện tại.
- C1 tự gọi C3 và toàn bộ chuỗi phát hiện/phản ứng chưa được kiểm chứng chung.

## Ảnh gốc do Đức Trí cung cấp

Các ảnh dưới đây được giữ nguyên nội dung, chỉ đổi tên file để dễ tham chiếu.

### Pod snapshot LIVE

![9 Pod LIVE; 3 Pod A2 Running và serving=true](evidence/duc-tri-pods-live.png)

### Báo cáo HTTP LIVE

![3 kiểm tra HTTP A2 thủ công PASS](evidence/duc-tri-connectivity-live.png)

### Lịch sử C3 thực

![3 bản ghi, 1 hành động quarantine live succeeded](evidence/duc-tri-c3-history-live.png)

Hướng dẫn và giới hạn đầu vào: [dashboard](d3-dashboard.md),
[Pod và kết nối](d3-status.md).
