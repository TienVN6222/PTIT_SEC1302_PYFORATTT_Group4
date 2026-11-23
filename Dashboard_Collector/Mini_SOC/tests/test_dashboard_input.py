import json
from datetime import datetime, timezone

from mini_siem import storage


def test_dashboard_can_view_flask_input_after_persistence(tmp_path):
    db = tmp_path / 'siem.db'
    storage.init_db(db)
    payload = {'timestamp': '2026-11-23T10:00:00Z', 'input': '127.0.0.1;whoami',
               'endpoint': '/api/ping', 'status_code': 400, 'source_ip': '10.0.0.2'}
    raw = '2026-11-23T10:00:00Z ' + json.dumps(payload)
    assert storage.insert_log(db, 'siem-lab', 'ping-web-abc', 'uid-1', 'flask', raw)
    rows = storage.fetch_logs(db, 'siem-lab')
    assert rows[0]['input'] == '127.0.0.1;whoami'
    assert rows[0]['path'] == '/api/ping'
    assert rows[0]['status_code'] == 400
