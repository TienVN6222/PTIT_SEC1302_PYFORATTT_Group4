# Nhật ký AI — Đức Trí — đưa A2 lên VM

- Bối cảnh: đã vào VM g4pyattt, context kind-pyattt; chưa thấy ba Deployment
  frontend-web, backend-api, backend-internal trong đầu ra đã kiểm tra.
- Đức Trí đã chép đủ 5 manifest A2 vào /home/group4/duc-tri/a2/apps.
- Đầu ra Docker và crictl do Đức Trí cung cấp cho thấy nginx:alpine đã có
  trên Docker host và node pyattt-worker2. Chưa ghi nhận nạp vào mọi node.
- AI sửa 3 manifest ứng dụng: dùng nginx:alpine, imagePullPolicy IfNotPresent.
  Giữ nguyên tên tài nguyên, selector, labels, ConfigMap và port.
- AI đã parse YAML và so sánh cấu trúc: chỉ image và imagePullPolicy thay đổi.
- Chưa ghi nhận kind load, server dry-run, apply hay rollout thành công tại
  thời điểm tạo tài liệu. Đức Trí bổ sung lệnh và kết quả sau khi tự chạy.
- Tag alpine là tag môi trường lab; cần ghi lại imageID của Pod khi nghiệm
  thu để biết chính xác image đã chạy. Đây không phải bằng chứng đang chạy
  phiên bản nginx 1.30.6 đã ghi trong manifest cũ.
- Tài liệu đối chiếu: https://kind.sigs.k8s.io/docs/user/quick-start/#loading-an-image-into-your-cluster
  và https://kubernetes.io/docs/concepts/containers/images/#image-pull-policy

## Đức Trí kiểm chứng trên VM — 10/11/2026

- Xuất riêng image linux/amd64 và nạp bằng kind load image-archive để xử lý lỗi content digest not found.
- Ba Deployment A2 rollout thành công; ba Pod 1/1 Running, không restart tại lần kiểm tra.
- Kiểm tra HTTP thủ công lúc 21:08 GMT+7: frontend có nội dung, hai backend trả đúng identity.json; cả ba PASS.
- Dữ liệu thật đã được chép về và hiển thị trên dashboard Windows.
