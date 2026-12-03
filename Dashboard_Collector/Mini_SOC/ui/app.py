"""Enterprise-inspired, read-only Streamlit SOC dashboard for Mini SIEM.

Launch from Truong_Hai_Mini_SIEM/:
    SIEM_DB=data/mini_siem.db streamlit run ui/app.py --server.address 127.0.0.1

No Kubernetes write APIs are called here. All operational widgets query SQLite;
synthetic lab records must be kept in a separate demo database.
"""

from __future__ import annotations

import html
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import altair as alt
import pandas as pd
import streamlit as st

from mini_siem import storage
from ui import dashboard_data as data

st.set_page_config(
    page_title="Mini SOC | Kubernetes Security",
    page_icon="🛡️",
    layout="wide",
    initial_sidebar_state="expanded",
)

CSS = """
<style>
:root {--navy:#071b35;--blue:#147bd1;--cyan:#12afe4;--muted:#617a93;--line:#dce7f2;--surface:#fff;}
html, body, [class*="css"], [data-testid="stAppViewContainer"] {font-family: Inter, "Segoe UI", sans-serif;}
[data-testid="stAppViewContainer"] {background: radial-gradient(circle at 98% 0%, #e7f5ff 0%, #f3f7fc 35%, #f6f8fc 100%);color:#142c48;}
[data-testid="stHeader"] {background:transparent;}
[data-testid="stSidebar"] {background:linear-gradient(180deg,#07172e 0%,#0b2241 54%,#07172d 100%);border-right:1px solid #153757;}
[data-testid="stSidebar"] * {color:#dbeeff;}
[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p {color:#b2c9df;}
[data-testid="stSidebar"] input, [data-testid="stSidebar"] [data-baseweb="select"] > div {background:#102c4c!important;color:white!important;border-color:#244767!important;}
[data-testid="stSidebar"] [role="radiogroup"] label {background:transparent;border-radius:10px;padding:6px 8px;}
[data-testid="stSidebar"] [role="radiogroup"] label:hover {background:#1d4469;}
[data-testid="stSidebar"] [data-testid="stWidgetLabel"] p {color:#c5def2!important;}
.block-container {padding-top:1.45rem;padding-bottom:2.5rem;max-width:1610px;}
h1,h2,h3 {color:#0b2a4b!important;letter-spacing:-.025em;}
h1 {font-size:2rem!important;font-weight:800!important;}
h2 {font-size:1.35rem!important;}
h3 {font-size:1.08rem!important;}
[data-testid="stMetric"] {background:var(--surface);border:1px solid var(--line);border-radius:16px;padding:19px 20px;box-shadow:0 10px 25px rgba(21,70,111,.06);position:relative;overflow:hidden;min-height:125px;}
[data-testid="stMetric"]::before {content:"";position:absolute;top:0;left:0;width:100%;height:4px;background:linear-gradient(90deg,#1681d1,#25b4e7);}
[data-testid="stMetricLabel"] p {color:#658098!important;font-size:.8rem;font-weight:700;letter-spacing:.04em;text-transform:uppercase;}
[data-testid="stMetricValue"] {color:#093156;font-weight:800;font-size:2.05rem;letter-spacing:-.05em;}
[data-testid="stMetricDelta"] {color:#2b789c;}
[data-testid="stVerticalBlockBorderWrapper"] > div[style*="border"] {border-color:#dbe7f3!important;border-radius:16px!important;background:#fff;box-shadow:0 8px 22px rgba(24,64,97,.03);}
[data-testid="stDataFrame"] {border:1px solid #e1e9f1;border-radius:12px;overflow:hidden;}
[data-testid="stMarkdownContainer"] p, [data-testid="stMarkdownContainer"] li {line-height:1.6;}
.stButton>button, [data-testid="stDownloadButton"] button {border-radius:9px;font-weight:600;}
div[data-baseweb="select"] > div, .stTextInput input {border-radius:10px;}
.soc-brand {display:flex;align-items:center;gap:11px;padding:10px 3px 21px;border-bottom:1px solid #244564;margin-bottom:18px;}
.soc-brand-icon {width:38px;height:38px;display:flex;align-items:center;justify-content:center;border-radius:10px;background:linear-gradient(145deg,#0288e2,#19c3ec);color:#fff;font-size:23px;font-weight:800;box-shadow:0 9px 20px #008bd64d;}
.soc-brand-name {font-weight:800;color:#fff;letter-spacing:.02em;font-size:19px;}
.soc-brand-sub {font-size:10px;letter-spacing:.19em;color:#7db0d0;text-transform:uppercase;}
.side-kicker {color:#76c9ed;font-size:10px;letter-spacing:.20em;font-weight:800;text-transform:uppercase;margin:15px 0 4px;}
.side-note {font-size:12px;line-height:1.6;color:#98b6d0;background:#0b2b4b;border:1px solid #244965;border-radius:10px;padding:11px;}
.soc-hero {background:linear-gradient(105deg,#071c3a 0%,#103e68 68%,#0876b8 100%);border:1px solid #174f7c;border-radius:18px;padding:24px 29px;margin-bottom:18px;box-shadow:0 13px 25px rgba(8,42,83,.17);position:relative;overflow:hidden;}
.soc-hero::after {content:"";position:absolute;width:310px;height:310px;border:1px solid #a4e8ff30;border-radius:50%;right:-80px;top:-170px;box-shadow:0 0 0 50px #6cd8ff0a,0 0 0 100px #6cd8ff08;}
.soc-eyebrow {font-size:10px;letter-spacing:.22em;text-transform:uppercase;font-weight:800;color:#6de2ff;margin-bottom:9px;}
.soc-title {font-size:30px;font-weight:800;color:#fff;letter-spacing:-.035em;margin:0 0 6px;line-height:1.15;}
.soc-lead {color:#b4d0e5;font-size:13px;margin:0;max-width:690px;}
.soc-health-row {display:flex;flex-wrap:wrap;gap:10px;margin-top:17px;}
.health-pill {display:inline-flex;align-items:center;gap:8px;border-radius:999px;background:#ffffff12;padding:6px 11px;color:#d7efff;font-size:11px;border:1px solid #ffffff28;}
.health-dot {width:7px;height:7px;border-radius:100%;background:#94a3b8;display:inline-block;}
.health-dot.ok {background:#37d9a2;box-shadow:0 0 0 3px #37d9a224;}
.health-dot.error {background:#ff657e;}
.health-dot.stale {background:#ffca57;}
.section-label {display:flex;justify-content:space-between;align-items:flex-end;margin-top:14px;margin-bottom:10px;}
.section-label h3 {margin:0;color:#12385c;font-size:17px;font-weight:800;}
.section-sub {color:#7390a9;font-size:12px;margin-top:2px;}
.tag {display:inline-block;padding:5px 9px;border-radius:8px;font-size:10px;font-weight:800;letter-spacing:.09em;}
.tag.blue {color:#097ab2;background:#e6f6ff;}.tag.red {color:#be314a;background:#ffecf0;}.tag.amber{color:#966400;background:#fff6d9;}
.hint {background:#e8f6ff;border:1px solid #cceafc;border-left:4px solid #1491d2;border-radius:9px;padding:12px 14px;font-size:12px;color:#264e70;margin:11px 0;}
.demo-warning {background:#fff8e6;border:1px solid #ffe0a4;border-left:4px solid #f2a900;border-radius:9px;padding:12px 14px;font-size:12px;color:#7f570c;margin:11px 0;}
.small-muted {color:#7d97ac;font-size:12px;}
.soc-footer {font-size:11px;color:#8096a8;margin-top:25px;padding-top:11px;border-top:1px solid #dce7f2;}
@media(max-width:850px){.block-container{padding:1.05rem}.soc-hero{padding:20px}.soc-title{font-size:23px}.soc-brand-name{font-size:17px}}
</style>
"""
st.markdown(CSS, unsafe_allow_html=True)


def safe(value: object) -> str:
    return html.escape(str(value), quote=True)


def title_and_caption(title: str, subtitle: str, tag: str = "") -> None:
    label = f'<span class="tag blue">{safe(tag)}</span>' if tag else ""
    st.markdown(
        f'<div class="section-label"><div><h3>{safe(title)}</h3>'
        f'<div class="section-sub">{safe(subtitle)}</div></div>{label}</div>',
        unsafe_allow_html=True,
    )


def muted_chart(chart: alt.Chart) -> alt.Chart:
    return (chart.configure_view(stroke=None)
            .configure_axis(labelColor="#6f869f", titleColor="#53748e", gridColor="#e5eef7", domain=False,
                            tickColor="#dee8f1", labelFontSize=11, titleFontSize=11)
            .configure_legend(labelColor="#56718b", titleColor="#56718b", labelFontSize=11)
            .configure_title(color="#103b61"))


def csv_bytes(records: list[dict], *, omit: tuple[str, ...] = ()) -> bytes:
    if not records:
        return b""
    filtered = [{k: v for k, v in row.items() if k not in omit} for row in records]
    # Excel-safe export: prefix dangerous spreadsheet-formula prefixes.
    for record in filtered:
        for key, value in record.items():
            if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
                record[key] = "'" + value
    return pd.DataFrame(filtered).to_csv(index=False).encode("utf-8-sig")


def show_table(records: list[dict], columns: list[str], empty_message: str = "Chưa có dữ liệu trong khoảng thời gian đã chọn.") -> None:
    if not records:
        st.info(empty_message)
        return
    frame = pd.DataFrame(records)
    selected = [col for col in columns if col in frame.columns]
    st.dataframe(frame[selected], use_container_width=True, hide_index=True, height=min(580, 64 + len(frame)*35))


def render_timeline(db_path: str, hours: int, namespace: str) -> None:
    points = data.timeline(db_path, hours, namespace)
    frame = pd.DataFrame(points)
    if frame.empty or (frame["Nhật ký"].sum() == 0 and frame["Cảnh báo"].sum() == 0):
        st.info("Chưa có sự kiện trong khoảng thời gian này.")
        return
    melted = frame.melt(id_vars="time", var_name="Loại", value_name="Số lượng")
    melted["time"] = pd.to_datetime(melted["time"], utc=True)
    chart = alt.Chart(melted).mark_line(point=True, strokeWidth=2.5).encode(
        x=alt.X("time:T", title="Thời gian (UTC)", axis=alt.Axis(format="%d/%m %H:%M" if hours <= 24 else "%d/%m")),
        y=alt.Y("Số lượng:Q", title="Số sự kiện", scale=alt.Scale(zero=True)),
        color=alt.Color("Loại:N", scale=alt.Scale(domain=["Nhật ký", "Cảnh báo"], range=["#1484cc", "#ed667a"]), title=""),
        tooltip=[alt.Tooltip("time:T", title="UTC"), "Loại:N", "Số lượng:Q"],
    ).properties(height=260)
    st.altair_chart(muted_chart(chart), use_container_width=True)


def render_severity(buckets: dict[str, int]) -> None:
    values = [{"Mức độ": key, "Số lượng": int(buckets.get(key, 0))}
              for key in data.SEVERITIES if buckets.get(key, 0)]
    if not values:
        st.info("Chưa ghi nhận cảnh báo.")
        return
    chart = alt.Chart(pd.DataFrame(values)).mark_arc(innerRadius=62, outerRadius=99, cornerRadius=4).encode(
        theta=alt.Theta("Số lượng:Q"),
        color=alt.Color("Mức độ:N", scale=alt.Scale(
            domain=["CRITICAL", "HIGH", "MEDIUM", "LOW"],
            range=["#a53bed", "#f16379", "#f2b64f", "#1bb9d9"]), title=""),
        tooltip=["Mức độ:N", "Số lượng:Q"],
    ).properties(height=260)
    st.altair_chart(muted_chart(chart), use_container_width=True)


def render_sources(records: list[dict]) -> None:
    ranked = data.top_sources(records)
    if not ranked:
        st.info("Chưa có IP nguồn trong các cảnh báo gần nhất.")
        return
    frame = pd.DataFrame(ranked)
    chart = alt.Chart(frame).mark_bar(cornerRadiusEnd=5, color="#118cc8", size=17).encode(
        x=alt.X("count:Q", title="Số cảnh báo", scale=alt.Scale(zero=True)),
        y=alt.Y("name:N", sort="-x", title=None),
        tooltip=[alt.Tooltip("name:N", title="IP nguồn"), alt.Tooltip("count:Q", title="Cảnh báo")],
    ).properties(height=190)
    st.altair_chart(muted_chart(chart), use_container_width=True)


st.sidebar.markdown(
    '<div class="soc-brand"><div class="soc-brand-icon">◇</div><div>'
    '<div class="soc-brand-name">MINI SOC</div><div class="soc-brand-sub">KUBERNETES SECURITY</div>'
    '</div></div>', unsafe_allow_html=True,
)
st.sidebar.markdown('<div class="side-kicker">TRUNG TÂM ĐIỀU KHIỂN</div>', unsafe_allow_html=True)
page = st.sidebar.radio("Điều hướng", [
    "Tổng quan SOC", "Cảnh báo an ninh", "Truy vấn nhật ký", "Hạ tầng Kubernetes", "Phản ứng & kết nối"
], label_visibility="collapsed")
st.sidebar.markdown('<div class="side-kicker">BỘ LỌC GIÁM SÁT</div>', unsafe_allow_html=True)
window_label = st.sidebar.selectbox("Khoảng thời gian", list(data.WINDOWS), index=0)
hours = data.WINDOWS[window_label]
# The configured path always remains explicit; we do not create test databases on UI startup.
db_path = str(Path(st.sidebar.text_input("Tệp SQLite", os.getenv("SIEM_DB", storage.DEFAULT_DB))).expanduser())

def render_missing_db() -> None:
    st.warning("Chưa tìm thấy cơ sở dữ liệu SQLite. Dashboard không tự tạo dữ liệu hoặc bản ghi giả.")
    st.code("python -m mini_siem.collector --db data/mini_siem.db --namespaces siem-lab --once", language="bash")
    st.caption(f"Đường dẫn đang kiểm tra: {db_path}")

if not Path(db_path).is_file():
    st.markdown('<div class="soc-hero"><div class="soc-eyebrow">SECURITY OPERATIONS CENTER</div><div class="soc-title">Mini SOC Dashboard</div><p class="soc-lead">Chưa có nguồn dữ liệu. Hãy kết nối Collector hoặc chọn file demo riêng.</p></div>', unsafe_allow_html=True)
    render_missing_db()
    st.stop()

try:
    options = ["Tất cả", *data.namespaces(db_path)]
except Exception as exc:
    st.error("Không thể đọc SQLite. Kiểm tra file database và schema.")
    st.code(str(exc))
    st.stop()
namespace = st.sidebar.selectbox("Namespace", options, index=0)
st.sidebar.markdown('<div class="side-kicker">VẬN HÀNH</div>', unsafe_allow_html=True)
st.sidebar.markdown('<div class="side-note">Chỉ đọc dữ liệu SQLite. Không thực hiện cách ly Pod, không thay đổi Deployment và không gọi Kubernetes write API.<br><br>Giao diện tự cập nhật mỗi 8 giây.</div>', unsafe_allow_html=True)


@st.fragment(run_every="8s")
def live_screen() -> None:
    try:
        summary = data.overview(db_path, hours, namespace)
        health = data.collector_status(summary["health"])
    except Exception as exc:
        st.error(f"Không thể truy vấn SQLite: {exc}")
        return

    status_kind = health["kind"]
    st.markdown(
        f'<div class="soc-hero">'
        f'<div class="soc-eyebrow">SECURITY OPERATIONS CENTER / K8S TELEMETRY</div>'
        f'<div class="soc-title">{safe(page)}</div>'
        f'<p class="soc-lead">Giám sát log Kubernetes, cảnh báo Command Injection và trạng thái vận hành trên một màn hình trực quan.</p>'
        f'<div class="soc-health-row">'
        f'<span class="health-pill"><span class="health-dot {safe(status_kind)}"></span>{safe(health["state"])}</span>'
        f'<span class="health-pill">◷ {safe(window_label)}</span>'
        f'<span class="health-pill">⌕ {safe(namespace)}</span>'
        f'<span class="health-pill">● READ ONLY</span>'
        f'</div></div>', unsafe_allow_html=True,
    )
    if summary["demo_log_count"]:
        st.markdown(
            f'<div class="demo-warning">⚠ Có <b>{summary["demo_log_count"]}</b> log gắn nhãn '
            f'<b>DEMO</b> trong bộ lọc hiện tại. Không sử dụng dữ liệu này làm bằng chứng về phát hiện trên Pod thật.</div>',
            unsafe_allow_html=True,
        )
    if health["kind"] != "ok":
        st.caption(f"Collector: {health['detail']}. Có thể xem dữ liệu đã lưu, nhưng chưa chứng minh giám sát đang hoạt động.")

    if page == "Tổng quan SOC":
        cols = st.columns(4, gap="medium")
        for col, label, value, note in zip(
            cols,
            ["Tổng sự kiện log", "Cảnh báo an ninh", "Mức HIGH / CRITICAL", "Pod đang Running"],
            [summary["log_count"], summary["alert_count"], summary["high_alert_count"], summary["running_pods"]],
            ["Trong khoảng thời gian", "Cảnh báo được ghi nhận", "Cần ưu tiên phân tích", "Trạng thái quan sát gần nhất"],
        ):
            with col:
                st.metric(label, f"{value:,}")
                st.caption(note)
        left, right = st.columns([1.78, 1], gap="large")
        with left:
            with st.container(border=True):
                title_and_caption("Xu hướng hoạt động", "Dữ liệu từ log và alert trong SQLite", "LIVE DATA")
                render_timeline(db_path, hours, namespace)
        with right:
            with st.container(border=True):
                title_and_caption("Phân bố mức độ cảnh báo", "Thống kê theo severity", "SEVERITY")
                render_severity(summary["severity"])
        recent = data.alerts(db_path, hours, namespace, limit=300)
        c1, c2 = st.columns([1.35, 1], gap="large")
        with c1:
            with st.container(border=True):
                title_and_caption("Cảnh báo mới nhất", "Các dấu hiệu nghi vấn cần rà soát", "RECENT")
                show_table(recent[:8], ["created_at", "severity", "rule_ids", "namespace", "pod_name", "source_ip", "status"],
                           "Chưa có cảnh báo. Đây không phải bằng chứng hệ thống an toàn tuyệt đối.")
        with c2:
            with st.container(border=True):
                title_and_caption("Nguồn phát sinh cảnh báo", "Top IP trong 300 cảnh báo gần nhất", "TOP SOURCES")
                render_sources(recent)
        with st.container(border=True):
            title_and_caption("Tình trạng vận hành", "Đồng bộ dữ liệu và tính toàn vẹn log", "OPS")
            h1, h2, h3 = st.columns(3)
            h1.metric("Log không parse được", summary["invalid_log_count"])
            h2.metric("Nguồn giả lập", summary["demo_log_count"])
            h3.metric("Heartbeat Collector", health["state"])
            st.caption("Chỉ số HIGH chỉ phản ánh chữ ký phát hiện; không chứng minh có RCE thành công.")

    elif page == "Cảnh báo an ninh":
        with st.container(border=True):
            title_and_caption("Điều tra và phân loại cảnh báo", "Kết quả từ Detection Engine CMDI-001 / CMDI-002", "DETECTION")
            col1, col2 = st.columns([1, 2])
            with col1:
                severity = st.selectbox("Mức độ", ["Tất cả", "CRITICAL", "HIGH", "MEDIUM", "LOW"], key="severity_alerts")
            with col2:
                st.caption("Engine nhận diện payload đáng ngờ trong log JSON /api/ping; đây là dấu hiệu, không phải bằng chứng lệnh đã chạy.")
            found = data.alerts(db_path, hours, namespace, severity=severity, limit=500)
            show_table(found, ["created_at", "severity", "rule_ids", "title", "source_ip", "endpoint", "namespace", "deployment", "pod_name", "evidence", "status", "source"])
            st.download_button("Xuất CSV cảnh báo", csv_bytes(found, omit=("evidence_json",)),
                               file_name="mini_siem_alerts.csv", mime="text/csv", disabled=not found)
        if found:
            with st.container(border=True):
                title_and_caption("Chi tiết bằng chứng", "Dữ liệu gốc đã được chuẩn hóa và redacted")
                selected = st.selectbox("Chọn cảnh báo", range(len(found)),
                                        format_func=lambda i: f"{found[i]['severity']}  |  {found[i]['rule_ids']}  |  {found[i]['id'][:10]}")
                row = found[selected]
                if row["synthetic"]:
                    st.warning("Cảnh báo này đến từ log DEMO, không phải từ workload thật.")
                try:
                    st.json(json.loads(row["evidence_json"]))
                except (json.JSONDecodeError, TypeError):
                    st.code(str(row["evidence_json"]))
        with st.container(border=True):
            title_and_caption("Danh mục quy tắc đã tích hợp", "Chỉ các chữ ký thực sự có trong detection_engine/rules.py")
            st.dataframe(pd.DataFrame([
                {"Rule": "CMDI-001", "Phát hiện": "Ký tự điều khiển shell: ;, &&, ||, |, $(, backtick, newline", "Severity": "HIGH"},
                {"Rule": "CMDI-002", "Phát hiện": "Tên lệnh đáng ngờ: whoami, id, uname, curl, wget, bash, sh, cat", "Severity": "HIGH"},
            ]), hide_index=True, use_container_width=True)

    elif page == "Truy vấn nhật ký":
        with st.container(border=True):
            title_and_caption("Khám phá sự kiện", "Tìm theo IP, Pod, endpoint và input; tối đa 1000 dòng mới nhất", "LOG EXPLORER")
            field1, field2, field3, field4 = st.columns([2.1, 1, 1, 1])
            with field1:
                query = st.text_input("Tìm kiếm", placeholder="Ví dụ: whoami, /api/ping, 10.0.0.1", key="search_logs")
            with field2:
                level = st.selectbox("Level", ["Tất cả", "DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"], key="log_level")
            with field3:
                origin = st.selectbox("Nguồn", ["Tất cả", "K8S", "DEMO"], key="log_origin")
            with field4:
                limit = st.selectbox("Số dòng", [100, 250, 500, 1000], index=2, key="log_limit")
            found_logs = data.logs(db_path, hours, namespace, query, level, origin, limit)
            st.caption(f"Hiển thị {len(found_logs)} dòng thỏa bộ lọc; số đếm tổng quan không bị giới hạn bởi bảng này.")
            show_table(found_logs, ["event_time", "namespace", "pod_name", "container_name", "level", "method", "path", "source_ip", "input", "status_code", "message", "source"])
            st.download_button("Xuất CSV nhật ký", csv_bytes(found_logs),
                               file_name="mini_siem_logs.csv", mime="text/csv", disabled=not found_logs)

    elif page == "Hạ tầng Kubernetes":
        with st.container(border=True):
            title_and_caption("Tài sản đang giám sát", "Trạng thái Pod lấy từ lần Collector truy vấn thành công", "ASSETS")
            all_pods = data.pods(db_path, namespace)
            show_table(all_pods, ["namespace", "pod_name", "trạng thái", "restarts", "last_seen", "pod_uid"],
                       "Chưa ghi nhận Pod. Hãy chạy Collector trong namespace phù hợp.")
            st.caption("Pod không còn xuất hiện có thể do scale/redeploy bình thường; không tự động coi là sự cố.")
        with st.container(border=True):
            title_and_caption("Nguồn thu thập", "Heartbeat và trạng thái của agent", "COLLECTORS")
            show_table(summary["health"], ["collector_id", "last_check", "last_success", "state", "detail"])
            st.caption("Trạng thái ONLINE chỉ hiện khi nhận được heartbeat OK gần đây; dữ liệu lịch sử vẫn xem được khi Collector dừng.")
        with st.container(border=True):
            title_and_caption("Phạm vi giám sát", "Những nguồn hiện có trong SQLite", "SCOPE")
            st.write("Log stdout/stderr qua Kubernetes Python Client, alert do CMDI Engine tạo và metadata Pod.")
            st.info("Chưa triển khai tự động kiểm kê network topology hoặc giám sát mọi loại Audit Event/Kubernetes API. Không hiển thị sơ đồ giả.")

    else:
        with st.container(border=True):
            title_and_caption("Lịch sử phản ứng sự cố", "Chỉ hiển thị hành động đã được ghi vào bảng responses", "RESPONDER")
            actions = data.responses(db_path, namespace)
            show_table(actions, ["created_at", "action", "status", "namespace", "pod_name", "alert_id", "details", "source"],
                       "Chưa có hành động phản ứng được ghi lại. Dashboard không tự thực thi cách ly.")
            st.download_button("Xuất lịch sử phản ứng", csv_bytes(actions),
                               file_name="mini_siem_responses.csv", mime="text/csv", disabled=not actions)
        with st.container(border=True):
            title_and_caption("Kiểm tra kết nối", "Kết quả từ test script / Responder, không suy đoán từ Pod status", "CONNECTIVITY")
            checks = data.connectivity(db_path)
            show_table(checks, ["checked_at", "source_pod", "destination", "phase", "result", "detail"],
                       "Chưa có bản ghi kiểm tra kết nối. Để chứng minh NetworkPolicy có hiệu lực, cần test network thực tế.")
        st.markdown('<div class="hint"><b>Lưu ý nghiệm thu:</b> Isolation/rollback chỉ được xác nhận khi đã đo thực tế lưu lượng mạng và khôi phục thành công. Không đồng nhất cảnh báo HIGH với pod đã bị cách ly.</div>', unsafe_allow_html=True)

    st.markdown('<div class="soc-footer">MINI SOC • Kubernetes Lab • Dữ liệu từ SQLite (read-only) • Dashboard phong cách SOC doanh nghiệp, không liên quan đến NCS và không sử dụng thương hiệu NCS.</div>', unsafe_allow_html=True)


live_screen()
