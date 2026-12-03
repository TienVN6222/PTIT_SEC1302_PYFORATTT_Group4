# Mini SOC - Kubernetes Log Collector & Dashboard

**Phần Trường Hải, Đề tài 10.** Thư mục này dành để đưa trực tiếp vào repository GitHub hiện có. Không cần upload file ZIP. Đây là dự án lab, không phải SIEM thương mại.

![Mini SOC tổng quan](docs/screenshots/05_soc_overview.png)

## Các thành phần

| Thư mục | Chức năng | Nguồn |
|---|---|---|
| `mini_siem/` | Thu thập Pod logs, parse JSON, lưu SQLite, liên kết Detection Engine | Trường Hải |
| `ui/` | Streamlit dashboard: tổng quan, cảnh báo, truy vấn, Kubernetes, lịch sử phản ứng | Trường Hải |
| `detection_engine/rules.py` | Rule CMDI-001 và CMDI-002, bắt buộc cho `detection_bridge.py` | Vũ Anh (giữ nguyên) |
| `tests/` | Test Collector, Dashboard và lớp tích hợp | Bộ kiểm thử tích hợp |
| `docs/screenshots/` | Ảnh thật từ lần demo Kubernetes | Nhóm thực nghiệm |

Flask Web Service do Đức Trí phụ trách **không cần sao chép vào đây** vì Deployment `demo/ping-web` đã hoạt động trên cluster của nhóm. Cần được nhóm đồng ý trước khi đưa mã của thành viên khác lên repo công khai.

## Kiến trúc

```text
HTTP request -> Flask /api/ping (Kubernetes Pod)
                    |
                    v
             Pod stdout JSON
                    |
                    v
    mini_siem.collector (Python Kubernetes Client)
           |                        |
           v                        v
    SQLite: logs, pods    detection_engine/rules.py
                                    |
                                    v
                              SQLite: alerts
                                    |
                                    v
                            ui/app.py (Streamlit)
```

## Cài đặt và kiểm thử

Ở chính thư mục `Mini_SOC`:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pytest -q
```

Đối với server không có Internet, dùng wheelhouse Python 3.12/Linux x86_64 tải từ máy cá nhân rồi chuyển lên server và chạy:

```bash
python -m pip install --no-index --find-links=/duong/dan/wheelhouse -r requirements.txt
```

**Không commit** `.venv`, `wheelhouse`, SQLite, private key hay kubeconfig.

## Chạy trên Kubernetes hiện có

Trước hết kiểm tra `kubectl get pods -n demo` và xác nhận Pod có nhãn `app=ping-web`.

**Terminal 1 - Log Collector liên tục:**

```bash
python -m mini_siem.collector \
  --db data/mini_siem.db \
  --namespaces demo \
  --selector app=ping-web \
  --interval 5
```

**Terminal 2 - Dashboard:**

```bash
SIEM_DB="$PWD/data/mini_siem.db" streamlit run ui/app.py \
  --server.address 127.0.0.1 --server.port 8501
```

Muốn mở trên Windows, dùng SSH local port-forward có xác thực. Không mở trực tiếp cổng 8501 ra Internet.

### Tạo request kiểm thử trong lab

**Terminal riêng trên server** để forward Flask:

```bash
kubectl port-forward -n demo deployment/ping-web 15001:5000 --address 127.0.0.1
```

**Terminal SSH khác trên server**:

```bash
curl -i http://127.0.0.1:15001/health
curl -i -G --data-urlencode 'ip=127.0.0.1' http://127.0.0.1:15001/api/ping
curl -i -G --data-urlencode 'ip=127.0.0.1;whoami' http://127.0.0.1:15001/api/ping
```

Input nghi vấn phải bị Flask từ chối bằng HTTP 400 và ghi JSON log, có thể kích hoạt alert `HIGH` từ engine. **Đây là phát hiện dấu hiệu tấn công, không phải thực thi RCE thành công.**

## Ảnh minh chứng, 23/11/2026

| Tổng quan SOC | Cảnh báo và heartbeat |
|---|---|
| ![Overview](docs/screenshots/05_soc_overview.png) | ![Alerts](docs/screenshots/06_soc_alerts_and_health.png) |

| Bằng chứng Detection Engine | Log Explorer |
|---|---|
| ![Evidence](docs/screenshots/07_detection_evidence.png) | ![Logs](docs/screenshots/08_log_explorer.png) |

Bản đầy đủ trước khi tách mã có kết quả `36 passed` trên server vào ngày 23/11/2026. Bản GitHub tối giản bỏ test phụ thuộc Flask; hãy chạy lại `pytest` và báo cáo kết quả thực tế. Ảnh chỉ là snapshot, không phải dữ liệu khởi tạo.

## Giới hạn và bảo mật

- Collector đọc stdout/stderr của Pod qua Kubernetes API, không phải Kubernetes API-server audit logs.
- Dashboard chỉ đọc SQLite; không tự dừng Deployment, không cách ly Pod, không rollback.
- Các ảnh có thể hiện đường dẫn, username hoặc tên Pod lab. Xem lại trước khi công khai.
- Không ghi đè database SQLite thật khi clone hoặc push GitHub.
