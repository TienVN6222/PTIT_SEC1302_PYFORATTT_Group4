"""Bridge: nối Detection Engine với Responder, ghi kết quả cho Dashboard.

Cứ 2 giây:
  1. tìm alert HIGH mới trong SQLite (bảng alerts, do Detection Engine ghi);
  2. gọi Responder.pause() để tắt web service;
  3. ghi kết quả vào bảng responses ("Lịch sử phản ứng sự cố" trên Dashboard),
     đổi trạng thái alert khỏi OPEN để không xử lý lại lần hai,
     và ghi nhịp tim "responder_bridge" ("Nguồn thu thập" trên Dashboard).

Lệnh (chạy trong thư mục ~/mini-siem):
  DEMO_MODE=on python -m responder.bridge run   # chạy thật (không có = dry-run)
  python -m responder.bridge recover            # bật lại web service bằng tay
  python -m responder.bridge status             # xem trạng thái Deployment
"""
import argparse
import json
import logging
import os
import time

from mini_siem import storage
from mini_siem.parser import utc_now

from .responder import DEPLOYMENT, NAMESPACE, Responder

LOG = logging.getLogger("responder.bridge")
TARGET = f"{NAMESPACE}/{DEPLOYMENT}"

# Trạng thái mới của alert sau khi xử lý (hiện ở cột status trên Dashboard).
ALERT_STATUS = {
    "EXECUTED": "CONTAINED",        # đã tắt web service
    "NOOP": "CONTAINED",            # web service đã tắt từ trước
    "DRY_RUN": "DRY_RUN",           # chế độ thử, không tắt gì
    "FAILED": "RESPONSE_FAILED",    # gọi Kubernetes bị lỗi
}


def new_high_alerts(db, since):
    """Alert HIGH, còn OPEN, do Detection Engine tạo sau thời điểm `since`."""
    return storage.fetch_all(
        db,
        "SELECT id, pod_name FROM alerts WHERE status='OPEN' AND severity='HIGH' "
        "AND source='ENGINE' AND created_at >= ? ORDER BY created_at",
        (since,))


def handle_alert(db, responder, alert):
    """Xử lý một alert: tắt web service, ghi kết quả. Trả về trạng thái."""
    try:
        status, detail = responder.pause()
    except Exception as exc:  # mất mạng, 403 Forbidden...: ghi lỗi, bridge vẫn chạy
        status, detail = "FAILED", str(exc)

    storage.record_response(db, action=f"Pause Deployment {TARGET}", status=status,
                            namespace=NAMESPACE, pod_name=alert["pod_name"],
                            alert_id=alert["id"], details=detail, source="RESPONDER")
    with storage.connect(db) as conn:
        conn.execute("UPDATE alerts SET status=? WHERE id=?",
                     (ALERT_STATUS[status], alert["id"]))
    LOG.info("alert %s -> %s (%s)", alert["id"], status, detail)
    return status


def recover(db, responder):
    """Bật lại web service và ghi vào bảng responses."""
    try:
        status, detail = responder.recover()
    except Exception as exc:
        status, detail = "FAILED", str(exc)
    storage.record_response(db, action=f"Recover Deployment {TARGET}", status=status,
                            namespace=NAMESPACE, pod_name=DEPLOYMENT,
                            details=detail, source="RESPONDER")
    return {"result": status, "detail": detail}


def run(db, responder):
    """Vòng lặp chính. Chỉ xử lý alert tạo SAU khi bridge khởi động,
    để alert cũ trong DB không bất ngờ tắt dịch vụ."""
    since = utc_now()
    mode = "DEMO (enforce)" if responder.demo_mode else "DRY-RUN"
    LOG.info("bridge started: mode=%s target=%s db=%s", mode, TARGET, db)
    storage.update_health(db, "responder_bridge", "OK", f"started, mode={mode}")
    while True:
        try:
            alerts = new_high_alerts(db, since)
            for alert in alerts:
                handle_alert(db, responder, alert)
            storage.update_health(db, "responder_bridge", "OK",
                                  f"mode={mode}, handled_this_cycle={len(alerts)}")
        except Exception as exc:  # lỗi SQLite...: hiện ERROR trên Dashboard, thử lại sau
            LOG.exception("bridge cycle failed")
            storage.update_health(db, "responder_bridge", "ERROR", str(exc))
        time.sleep(2)


def main():
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    p = argparse.ArgumentParser(description="Alert HIGH -> Responder")
    p.add_argument("--db", default=storage.DEFAULT_DB, help="file SQLite của Mini SIEM")
    p.add_argument("cmd", choices=["run", "recover", "status"])
    args = p.parse_args()

    storage.init_db(args.db)
    responder = Responder(demo_mode=os.environ.get("DEMO_MODE") == "on")
    if args.cmd == "run":
        run(args.db, responder)
    elif args.cmd == "recover":
        print(json.dumps(recover(args.db, responder), ensure_ascii=False, indent=2))
    else:
        print(json.dumps(responder.status(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
