# PTIT_SEC1302_PYFORATTT_Group4

## Đề tài 10 – Mini SIEM: giám sát Kubernetes và phản ứng tự động

🧠 **Sơ đồ tư duy (Xmind):** https://app.xmind.com/share/RF1AMXHH?xid=aoAKGpF6

Một web service Flask có lỗi Command Injection chạy trên cụm Kubernetes. Hệ thống Mini SIEM thu log của Pod, phát hiện dấu hiệu RCE, tạo cảnh báo theo mức độ, tự động dừng Deployment khi có cảnh báo HIGH (chế độ demo) và hiển thị mọi thứ trên Dashboard.

## Kiến trúc

```mermaid
flowchart LR
    A[Python Attack Simulator] --> B[Flask Web Service<br/>RCE]
    B --> C[K8s Pod Logs]
    C --> D[Python Log Collector]
    D --> E[Detection Engine]
    E --> F[(SQLite<br/>Logs & Alerts)]
    E --> G{High severity?}
    G -- "Có (demo mode)" --> H[Responder:<br/>Stop Deployment]
    G -- Không --> I[Tiếp tục giám sát]
    F --> J[Streamlit Dashboard]
    H --> J
```

## Phân công

| # | Phần việc | Người phụ trách | Nhánh |
| :-: | :--- | :--- | :--- |
| 1 | Web service Flask có chức năng ping IP và lỗi Command Injection | Hồ Đức Trí | [`duc-tri/web-flask`](../../tree/duc-tri/web-flask) |
| 2 | Log Collector đọc log Pod của web service trong K8s, lưu vào SQLite | Nguyễn Trường Hải | [`truong-hai/log_collector+dashboard`](../../tree/truong-hai/log_collector+dashboard) |
| 3 | Detection Engine phát hiện dấu hiệu RCE, tạo cảnh báo kèm mức độ (severity) | Nguyễn Vũ Anh | [`vu-anh/detection-engine`](../../tree/vu-anh/detection-engine) |
| 4 | Automated Response: khi có cảnh báo HIGH ở chế độ demo thì dừng Deployment web service; khôi phục thủ công | Lê Hoàng Tiến (Leader) | [`hoang-tien/responder`](../../tree/hoang-tien/responder) |
| 5 | Streamlit SIEM Dashboard: hiển thị log, cảnh báo, mức độ và trạng thái web service | Nguyễn Trường Hải | [`truong-hai/log_collector+dashboard`](../../tree/truong-hai/log_collector+dashboard) |
| 6 | Attack Simulator và kiểm thử end-to-end | Nguyễn Duy Khang | [`khang_attack`](../../tree/khang_attack) |

## Môi trường lab

- Cụm kubeadm 3 node: `k8s-cp1` (192.168.15.101), `k8s-w1` (.111), `k8s-w2` (.112), containerd, Calico.
- Web service: Deployment `demo/ping-web` (image `192.168.15.101:5000/ping-web:2.0`), NodePort `30500`.
- Hướng dẫn chạy toàn bộ hệ thống: `RUN_DEMO.md` trên nhánh `hoang-tien/responder`.

> ⚠️ Chỉ dùng trong lab: web service cố ý có lỗi RCE.

Bảng phân công theo đề cương ban đầu (Audit Logs, NetworkPolicy, cách ly Pod) vẫn còn trong lịch sử git của file này.
