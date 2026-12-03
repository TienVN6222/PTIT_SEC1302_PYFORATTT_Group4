# Mini SIEM – chạy toàn bộ hệ thống (bản gộp)

Luồng: **Attack Simulator → Flask Web (RCE) → Pod logs → Log Collector → Detection Engine → SQLite → (HIGH?) Responder dừng Deployment → Streamlit Dashboard**

| Thư mục | Phần | Người phụ trách |
|---|---|---|
| `web_service/` | Flask `/api/ping` có lỗi Command Injection (image `ping-web:2.0`, luôn bật), log JSON | Đức Trí |
| `k8s/ping-web.yaml`, `k8s/responder-rbac.yaml`, `responder/responder.py` | Deployment/Service, Responder dừng/khôi phục Deployment | Hoàng Tiến |
| `responder/bridge.py` | Cầu nối: alert HIGH trong SQLite → Responder → bảng `responses` | Hoàng Tiến |
| `Dashboard_Collector/Mini_SOC/` (`mini_siem/`, `ui/`) | Collector đọc log Pod, lưu SQLite, Dashboard Streamlit | Trường Hải |
| `detection_engine/rules.py` | Rule CMDI-001/002 (giữ nguyên bản gốc) | Vũ Anh |
| `attack/` | Script tấn công/traffic, demo | Duy Khang |
| `attack_sim/simulate.py` | Kiểm thử E2E tự động (attack → log → alert → response → recover) | Hoàng Tiến (bàn giao Duy Khang) |

## Cài đặt (một lần)

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
kubectl apply -f k8s/responder-rbac.yaml
bash k8s/make_kubeconfig.sh https://192.168.15.101:6443 secrets/responder.kubeconfig
kubectl apply -f k8s/ping-web.yaml          # 4 replicas, image ping-web:2.0
```

`secrets/` bị git-ignore. Responder chỉ dùng `secrets/responder.kubeconfig` (ServiceAccount chỉ được get/patch `demo/ping-web`).

## Chạy

```bash
source scripts/env.sh                 # PYTHONPATH cho mini_siem (thư mục của Hải) + detection_engine
DEMO_MODE=on scripts/start_all.sh     # on = thật sự dừng Deployment; mặc định off = dry-run
.venv/bin/python -m attack_sim.simulate e2e
scripts/stop_all.sh
```

Dashboard: `http://127.0.0.1:8502` (dùng `ssh -L 8502:127.0.0.1:8502 <user>@<cp1>` để xem từ máy mình).

Khôi phục thủ công sau khi bị dừng:

```bash
source scripts/env.sh
.venv/bin/python -m responder.bridge recover
```

## Kiểm thử

```bash
.venv/bin/python -m pytest -q tests test Dashboard_Collector/Mini_SOC/tests   # conftest.py lo phần đường dẫn
(cd responder && ../.venv/bin/python -m unittest test_responder)
```

`attack_sim.simulate e2e` chứng minh từng bước bằng dữ liệu thật: traffic bình thường không tạo alert → payload chạy được lệnh trong Pod (`uid=`) → log vào SQLite → alert HIGH → Responder ghi `responses` và Deployment về 0 replica, `/health` ngừng trả lời → log vẫn còn → `recover` đưa dịch vụ chạy lại.

## Lưu ý

- Chỉ dùng trong lab. Image `2.0` luôn có lỗi RCE: ai truy cập được NodePort 30500 đều chạy được lệnh trong container (UID 10001, không phải root). Scale về 0 hoặc dùng image an toàn khi không demo.
- `web_service/app_7e57451_envflag.py.txt` là bản cũ (RCE bật bằng biến `PING_LAB_UNSAFE`), chỉ giữ để tham khảo.
- Bridge chỉ xử lý alert tạo **sau** khi nó khởi động (thêm `--include-existing` nếu muốn xử lý alert cũ).
- `source_ip` trong log là IP node (SNAT của NodePort), không phải IP thật của máy tấn công.
