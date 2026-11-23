"""Dashboard contracts: read-only, time-bounded, namespace-filtered, no bogus claims."""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from mini_siem import storage
from ui import dashboard_data as dash


@pytest.fixture
def populated(tmp_path):
    path = tmp_path / "lab.db"
    storage.init_db(path)
    now = datetime.now(timezone.utc)
    def make_event(namespace, source, input_value, minutes):
        ts = (now - timedelta(minutes=minutes)).isoformat().replace("+00:00", "Z")
        raw = f'{ts} ' + json.dumps({
            "timestamp": ts, "endpoint": "/api/ping", "input": input_value,
            "source_ip": "10.0.0.1", "status_code": 400 if ";" in input_value else 200,
        })
        return storage.insert_log(path, namespace, "pod", f"uid-{namespace}", "web", raw, source=source)
    assert make_event("siem-lab", "K8S", "127.0.0.1", 2)
    assert make_event("siem-lab", "DEMO", "127.0.0.1;whoami", 3)
    assert make_event("backend", "K8S", "127.0.0.1", 4)
    assert make_event("backend", "K8S", "127.0.0.1", 60 * 26)
    storage.record_alert(path, "HIGH", "CMDI-001", "Suspicious", "siem-lab", "pod",
                         evidence={"rule_ids": ["CMDI-001", "CMDI-002"], "source_ip": "10.0.0.1",
                                   "evidence": "127.0.0.1;whoami", "log_source": "DEMO"})
    storage.record_alert(path, "LOW", "OTHER", "Other", "backend", "pod", evidence={})
    storage.upsert_pod(path, "siem-lab", "uid-siem-lab", "pod", "Running")
    storage.update_health(path, "collector", "OK", "cycle successful")
    return path


def test_24h_metrics_and_window(populated):
    metrics = dash.overview(populated, 24)
    assert metrics["log_count"] == 3
    assert metrics["alert_count"] == 2
    assert metrics["high_alert_count"] == 1
    assert metrics["demo_log_count"] == 1
    assert metrics["running_pods"] == 1
    assert metrics["severity"] == {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 0, "LOW": 1}
    assert dash.overview(populated, 7*24)["log_count"] == 4


def test_namespace_filter_is_exact_and_not_sql(populated):
    assert dash.overview(populated, 24, "siem-lab")["log_count"] == 2
    assert dash.overview(populated, 24, "backend")["log_count"] == 1
    assert dash.overview(populated, 24, "' OR 1=1 --")["log_count"] == 0
    assert dash.namespaces(populated) == ["backend", "siem-lab"]


def test_search_and_log_source(populated):
    values = dash.logs(populated, 24, "siem-lab", search="whoami", source="DEMO")
    assert len(values) == 1
    assert values[0]["input"] == "127.0.0.1;whoami"
    assert values[0]["source"] == "DEMO"
    assert dash.logs(populated, 24, "siem-lab", search="whoami", source="K8S") == []


def test_alert_exposes_rule_evidence_and_demo_flag(populated):
    items = dash.alerts(populated, 24, "siem-lab", "HIGH")
    assert len(items) == 1
    assert items[0]["rule_ids"] == "CMDI-001, CMDI-002"
    assert items[0]["synthetic"] is True
    assert items[0]["source_ip"] == "10.0.0.1"
    assert dash.alerts(populated, 24, "siem-lab", "LOW") == []
    with pytest.raises(ValueError):
        dash.alerts(populated, 24, severity="ERROR'); DROP TABLE logs;--")


def test_time_series_matches_filtered_count(populated):
    hourly = dash.timeline(populated, 24, "siem-lab")
    assert sum(item["Nhật ký"] for item in hourly) == 2
    assert sum(item["Cảnh báo"] for item in hourly) == 1
    assert len(hourly) >= 24
    daily = dash.timeline(populated, 7*24)
    assert sum(item["Nhật ký"] for item in daily) == 4


def test_collector_status_distinguishes_stale_from_live():
    now = datetime(2026, 11, 23, 10, 0, 0, tzinfo=timezone.utc)
    entry = [{"collector_id": "collector", "state": "OK", "last_check": "2026-11-23T09:59:55Z"}]
    assert dash.collector_status(entry, now)["kind"] == "ok"
    assert dash.collector_status(entry, now + timedelta(minutes=5))["kind"] == "stale"
    assert dash.collector_status([], now)["kind"] == "unknown"
    assert dash.collector_status([{"collector_id": "collector", "state": "ERROR", "last_check": "...", "detail": "failed"}], now)["kind"] == "error"


def test_sqlite_dashboard_must_not_create_missing_file(tmp_path):
    missing = tmp_path / "missing.db"
    with pytest.raises(FileNotFoundError):
        dash.overview(missing, 24)
    assert not missing.exists()


def test_existing_history_unchanged_after_queries(populated):
    before = storage.fetch_all(populated, "SELECT COUNT(*) AS n FROM logs")[0]["n"]
    dash.overview(populated, 24)
    dash.logs(populated, 24)
    dash.alerts(populated, 24)
    dash.pods(populated)
    dash.responses(populated)
    dash.connectivity(populated)
    assert storage.fetch_all(populated, "SELECT COUNT(*) AS n FROM logs")[0]["n"] == before
