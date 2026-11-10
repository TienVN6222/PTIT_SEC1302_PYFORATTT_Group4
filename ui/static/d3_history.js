/* D3 extension: all log values are rendered as text, never as HTML. */
(() => {
  'use strict';
  const element = id => document.getElementById(id);
  let history = null;
  let timer = null;
  let reading = false;

  function text(value) {
    return value === null || value === undefined || value === '' ? '—' : String(value);
  }

  function addCell(row, value, className = '') {
    const cell = document.createElement('td');
    cell.className = className;
    cell.textContent = text(value);
    row.appendChild(cell);
    return cell;
  }

  function emptyTable(message) {
    const body = element('d3HistoryBody');
    body.replaceChildren();
    const row = document.createElement('tr');
    const cell = addCell(row, message, 'empty');
    cell.colSpan = 7;
    body.appendChild(row);
  }

  function render() {
    if (!history) return;
    const records = history.records || [];
    const actions = history.latest_actions || [];
    const modes = [...new Set(records.map(row => row.execution_mode))];
    const counts = Object.entries(history.counts || {}).map(([key, count]) => `${key}: ${count}`);
    element('d3Summary').textContent = `${records.length} bản ghi · ${actions.length} hành động · ${counts.join(' · ') || 'Chưa có trạng thái'}`;
    element('d3Modes').textContent = 'Nguồn lịch sử: ' + (modes.join(', ') || 'chưa có dữ liệu');
    const invalid = history.invalid_lines || [];
    element('d3ReadStatus').textContent = invalid.length
      ? `Bỏ qua ${invalid.length} dòng lỗi: ${invalid.slice(0, 20).join(', ')}. Đang hiển thị các dòng hợp lệ.`
      : 'Tối đa 300 dòng hợp lệ gần nhất. Nút Làm mới và thời gian tự làm mới dùng chung với dashboard.';
    if (!history.file_exists) {
      emptyTable('Chưa có tệp lịch sử C3 tại đường dẫn đã cấu hình.');
      return;
    }
    const rows = element('d3View').value === 'all' ? [...records].reverse() : actions;
    if (!rows.length) {
      emptyTable(invalid.length ? 'Tệp chưa có bản ghi hợp lệ.' : 'Tệp lịch sử đang rỗng.');
      return;
    }
    const body = element('d3HistoryBody');
    body.replaceChildren();
    for (const record of rows) {
      const row = document.createElement('tr');
      const date = new Date(record.observed_at);
      addCell(row, Number.isNaN(date.getTime()) ? record.observed_at : date.toLocaleString('vi-VN', {hour12: false}), 'muted');
      addCell(row, record.incident_id, 'mono');
      addCell(row, `${text(record.namespace)}/${text(record.pod)}`, 'mono');
      addCell(row, record.action, 'mono');
      const status = document.createElement('td');
      row.appendChild(status);
      const badge = document.createElement('span');
      const kind = {succeeded: 'ok', failed: 'high', unknown: 'medium', pending: 'medium'}[record.status] || 'info';
      badge.className = 'pill ' + kind;
      badge.textContent = record.status;
      status.appendChild(badge);
      addCell(row, record.execution_mode, 'mono');
      addCell(row, record.message, 'reason');
      body.appendChild(row);
    }
  }

  async function refreshHistory() {
    if (reading) return;
    reading = true;
    try {
      const response = await fetch('/api/incidents', {cache: 'no-store'});
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      history = await response.json();
      render();
    } catch (error) {
      history = null;
      element('d3Summary').textContent = 'Chưa đọc được lịch sử C3';
      element('d3Modes').textContent = 'Nguồn lịch sử: không xác định';
      element('d3ReadStatus').textContent = 'Lỗi đọc dữ liệu: ' + error.message;
      emptyTable('Không thể lấy dữ liệu mới. Kiểm tra terminal đang chạy D3.');
    } finally {
      reading = false;
    }
  }

  function scheduleRefresh() {
    if (timer) clearInterval(timer);
    const seconds = Number(element('refresh').value);
    if (seconds > 0) timer = setInterval(refreshHistory, seconds * 1000);
  }

  element('d3View').addEventListener('change', render);
  element('reload').addEventListener('click', refreshHistory);
  element('refresh').addEventListener('change', scheduleRefresh);
  refreshHistory();
  scheduleRefresh();
})();
