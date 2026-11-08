# TRUONG HAI - DE TAI 10 - B1/B2/B3

> **Phạm vi duy nhất:** B1 Security Event Watcher; B2 phát hiện privileged container / hostPath nhạy cảm; B3 phát hiện phiên exec tương tác vào Pod thuộc namespace bảo vệ theo allowlist lab. Không triển khai B4/B5, isolation, rollback, dashboard hoặc Decision Engine.
>
> **Quan trọng:** Demo offline không phải Kind/Calico. Chế độ LIVE vẫn cần kiểm thử thực tế trên cluster do nhóm dựng. Project không tự tạo cluster, không tự cách ly Pod.

## 1. Giải nén và chạy demo ngay (Python 3.10+; KHÔNG cần Docker)

**WSL Ubuntu:**

```bash
cd /mnt/c/Users/LENOVO/Downloads
unzip -q TruongHai_B1_B2_B3_HOP_NHAT.zip
cd TruongHai_B1_B2_B3
python3 run_demo.py
```

Đây là **thư mục source bình thường** (không phải zipapp). Bạn cũng có thể giải nén bằng chuột phải -> Extract rồi mở terminal trong `TruongHai_B1_B2_B3` và chạy `python3 run_demo.py`.

Demo tự sinh 7 sự kiện trong RAM bằng `run_demo.py:make_pod()` / `make_audit_exec()`, sau đó gọi **chính `DetectionPipeline` trong `watcher.py` và các luật trong `engine/rules.py`**. Chương trình xử lý từng tình huống, in thanh tiến độ và cảnh báo mới theo thực tế. Không đọc `fixtures`, không kết nối Kubernetes. Số lượng kỳ vọng chỉ dùng làm điều kiện PASS/FAIL.

Chạy nhanh không chờ giữa các bước:

```bash
python3 run_demo.py --delay 0
```

Mỗi lần chạy tạo thư mục riêng trong `output/demo/run_<time>_<random>/` gồm:

- `events.jsonl`: các bản ghi B1 đã xử lý (gồm cả không vi phạm)
- `alerts.jsonl`: chỉ các cảnh báo B2 hoặc B3 thực sự khớp luật
- `acceptance.json`: số liệu thực tế và kiểm tra PASS/FAIL

**Bảy bước:** (1) normal Pod (B1); (2) privileged Pod (B2); (3) MODIFIED trùng (B2); (4) hostPath `/etc/kubernetes` (B2); (5) exec của `lab-admin` được phép (B3); (6) exec của `student-lab` không được phép (B3); (7) exec bị API từ chối HTTP 403 (B3). Với dữ liệu sinh của 7 tình huống này, dự kiến có 2 cảnh báo B2 và 1 cảnh báo B3.

## 2. Chạy bộ test và chạy lại fixtures gốc

```bash
python3 verify.py
```

`verify.py` chạy unit tests, replay các `fixtures` từ ZIP gốc và demo tự động. **Số test là số thực đo bằng unittest, không in cứng**.

Replay thủ công với dữ liệu mẫu (khác với tự sinh runtime):

```bash
python3 watcher.py --mode replay \
  --pod-events fixtures/pods.jsonl \
  --audit-events fixtures/audit.jsonl \
  --output-dir output/replay
```

`fixtures/pods.jsonl` và `fixtures/audit.jsonl` là **dữ liệu JSONL dựng sẵn** để tái hiện; các cảnh báo vẫn tính bằng rules. Có thể đổi file dữ liệu để tự kiểm thử.

## 3. Dùng với Kind + Calico THẬT khi Tiến chuẩn bị xong

**Tiền đề:** Tiến/A1 đã tạo Kind, Calico nếu dùng NetworkPolicy, bật Kubernetes API Audit Logging và cung cấp phương thức truy cập. Nên chạy cùng Docker host của Kind hoặc thông qua SSH tới máy Tiến. Chỉ có `kubeconfig` remote **không giúp đọc audit file trong Docker node**.

Trên WSL Ubuntu, mở terminal trong thư mục project:

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements.txt
```

Kiểm tra có Kubernetes API, quyền đọc Pod/Event và audit log:

```bash
python3 check_live.py --audit-source docker --audit-node security-lab-control-plane
```

Nếu kiểm tra đạt, chạy watcher trên cluster thật:

```bash
python3 watcher.py --mode live \
  --audit-source docker \
  --audit-node security-lab-control-plane \
  --namespaces frontend,backend \
  --protected-namespaces backend \
  --allow-exec-users lab-admin \
  --output-dir output/live
```

`lab-admin` chỉ là tên mẫu. Hãy thay bằng Kubernetes username thực sự **được nhóm đồng ý cho phép exec**. Nếu để allowlist rỗng, mọi phiên exec tương tác thành công trong namespace bảo vệ đều có thể bị coi là trái phép theo luật lab. Đây là detection policy mẫu, không phải kiểm tra RBAC hoàn chỉnh.

Watcher mặc định theo dõi: (B1) trạng thái Pods bằng Kubernetes Python Client; (B1) Kubernetes Events; (B1) API Audit Logs của `pods/exec`; (B2) privileged + hostPath; (B3) exec tương tác thành công chưa được allowlist. Nhấn Ctrl+C để dừng.

Nếu Tiến cung cấp file audit log được mount local thay vì Docker:

```bash
python3 check_live.py --audit-source file --audit-file /path/to/kube-apiserver-audit.log
python3 watcher.py --mode live --audit-source file \
  --audit-file /path/to/kube-apiserver-audit.log \
  --allow-exec-users lab-admin --output-dir output/live
```

Chú ý: `check_live.py` chỉ kiểm tra **khả năng truy cập**; chưa chứng minh audit policy có ghi được `pods/exec`. Cần làm B3 thật để xác minh.

## 4. Kiểm thử B1, B2, B3 trên cluster riêng của nhóm

> **Chỉ chạy trên cluster Kind lab đã được phép**. Các YAML tạo privileged Pod và hostPath nhạy cảm, không dùng cho máy chủ production. Tên node thay theo cluster thực tế.

**A1/Tiến** cần đưa `integration/audit-policy.yaml` vào cấu hình Kind. Có `integration/example-kind-audit.yaml` để tham khảo và **merge** vào cấu hình Kind+Calico của nhóm, không tự thay cấu hình đang dùng. File này đặt `networking.disableDefaultCNI: true`, nên cluster **cần Calico** (hoặc CNI phù hợp) mới sẵn sàng cấp mạng cho Pod.

Sau khi Tiến xác nhận cluster hoạt động, ở terminal 2:

```bash
kubectl cluster-info
kubectl apply -f integration/lab-namespaces.yaml
kubectl apply -f integration/backend-demo.yaml
kubectl -n backend wait --for=condition=Ready pod/backend-api --timeout=120s
```

- **B1:** khi tạo Pod `backend-api`, terminal watcher ghi `[B1 K8S_POD_WATCH] ...`, và `output/live/events.jsonl` có bản ghi tương ứng.
- **B2:** `kubectl apply -f integration/privileged-demo.yaml`, rồi kiểm tra `output/live/alerts.jsonl` có `rule_id=B2`. Test `kubectl apply -f integration/hostpath-demo.yaml` cho nhánh hostPath. Nếu policy admission từ chối Pod, **Pod Watch không nhận Pod đó**; muốn bắt các *attempt* bị chặn cần xem audit create pod (ngoài nhánh hiện tại).
- **B3:** `kubectl -n backend exec -it backend-api -- sh`, sau đó `exit`. Kiểm tra `output/live/events.jsonl` có audit `EXEC_API_REQUEST` và (nếu username không nằm trong allowlist) `output/live/alerts.jsonl` có `rule_id=B3`. Nếu lệnh exec không được phép ở tầng Kubernetes RBAC, luật này **chỉ ghi nhận attempt trong events, không phát alert B3** vì luật B3 nhắm phiên tương tác thành công.

Dừng watcher bằng `Ctrl+C`. Dọn lab demo (nếu nhóm thống nhất):

```bash
kubectl -n backend delete pod backend-api privileged-demo --ignore-not-found
kubectl -n backend delete pod hostpath-demo --ignore-not-found
```

Lưu ý `hostpath-demo` trong YAML có namespace `backend`. Không xóa namespace của người khác trong cluster dùng chung.

## 5. Nguồn sự kiện và cấu trúc mã

```text
TruongHai_B1_B2_B3/
  run_demo.py           # demo tự sinh sự kiện runtime: 7 bước B1-B3
  watcher.py            # B1 event processing + K8s API live + audit Docker/file + replay
  check_live.py         # kiểm tra live prerequisites (read-only)
  engine/rules.py       # B2, B3 detection rules dùng chung 2 chế độ
  verify.py             # test thực đo: unit + replay + demo
  tests/                # unit tests
  fixtures/             # dữ liệu offline có sẵn (chỉ dùng trong replay)
  integration/          # audit-policy, Kind reference, YAML Pod lab
  docs/SCHEMA.md        # alert JSON handoff cho C1
  docs/COMPARE.md       # chi tiết bổ sung so với ZIP trước
  requirements.txt      # kubernetes client; KHÔNG cần cho demo offline
```

Luồng demo: `run_demo.py → watcher.DetectionPipeline → engine/rules.py → events.jsonl/alerts.jsonl`.

Luồng Live: `Kind API Server → Python client/watch` và `Audit log (Docker hoặc file) → DetectionPipeline → engine/rules.py → events.jsonl/alerts.jsonl`.

Các file `events.jsonl` và `alerts.jsonl` không ghi request body hay giá trị Secret; `actor` trong B2 là null vì Pod Watch không xác định được user tạo Pod. `execution_mode` trong alert và events cho biết dữ liệu đến từ `OFFLINE_SIMULATION`, `REPLAY` hay `LIVE`.

## 6. Các hạn chế còn lại (cần biết khi bảo vệ)

1. **LIVE chưa được kiểm chứng** trên Kind+Calico của nhóm vì môi trường kiểm thử hiện tại không có Docker/Kind/kubectl. Không được báo cáo demo offline là kiểm thử Kubernetes thật.
2. B3 là một **heuristic allowlist** đối với phiên exec tương tác, không phải một công cụ thực thi RBAC hay kiểm tra mọi exec bị từ chối.
3. Watcher không chặn Pod, không tự áp NetworkPolicy và không rollback, đúng phạm vi B1–B3. Phản ứng sự cố của nhóm cần module khác nhận `alerts.jsonl` hoặc giao tiếp tích hợp riêng.
4. Thông số tương thích và quyền `list/watch` K8s phụ thuộc vào cluster thực tế. Nếu giảng viên tạo Pod với cấu hình bị Pod Security Admission từ chối, Pod Watch không có Pod mới để phát hiện; cần nguồn audit cho attempt.
5. Calico không phải điều kiện trực tiếp cho B1/B2/B3 phát hiện, nhưng cần cho phần cách ly NetworkPolicy của toàn đề tài.

**Tài liệu chính thức:**
- https://kind.sigs.k8s.io/docs/user/auditing/
- https://kubernetes.io/docs/tasks/debug/debug-cluster/audit/
- https://kubernetes.io/docs/concepts/architecture/
- https://github.com/kubernetes-client/python
