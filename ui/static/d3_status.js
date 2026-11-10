/* Pod/check reports have their own source modes and collection timestamps. */
(() => {
  'use strict';
  const element = id => document.getElementById(id);
  let timer = null;
  let reading = false;
  const text = value => value === null || value === undefined || value === '' ? '—' : String(value);
  function time(value) {
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? text(value) : date.toLocaleString('vi-VN', {hour12: false});
  }
  function cell(row, value, className = '') {
    const node = document.createElement('td');
    node.className = className;
    node.textContent = text(value);
    row.appendChild(node);
    return node;
  }
  function empty(id, columns, message) {
    const body = element(id);
    body.replaceChildren();
    const row = document.createElement('tr');
    cell(row, message, 'empty').colSpan = columns;
    body.appendChild(row);
  }
  function metadata(report, id, label) {
    const node = element(id);
    node.className = 'meta';
    if (report.error) {
      node.textContent = label + ': không đọc được dữ liệu. ' + report.error;
      node.className = 'meta error';
      return false;
    }
    if (!report.configured || !report.file_exists) {
      node.textContent = label + ': chưa có tệp dữ liệu tại đường dẫn đã cấu hình.';
      return false;
    }
    const data = report.data;
    const freshness = report.clock_skew ? ' · Thời gian nguồn ở tương lai; kiểm tra đồng hồ' :
      report.stale ? ' · Dữ liệu LIVE đã cũ hơn 60 giây' : '';
    node.textContent = `${data.execution_mode} · ${label}: ${time(data.observed_at)}${freshness}`;
    if (report.stale || report.clock_skew) node.className = 'meta error';
    return true;
  }
  function renderPods(report) {
    element('d3PodsErrors').textContent = '';
    if (!metadata(report, 'd3PodsMeta', 'Ảnh chụp Pod')) {
      empty('d3PodsBody', 7, 'Chưa có dữ liệu Pod hợp lệ.');
      return;
    }
    const data = report.data;
    const errors = data.errors || [];
    const scope = (data.namespaces || []).join(', ') || 'chưa đọc thành công namespace nào';
    element('d3PodsErrors').textContent = `Context: ${text(data.context)} · Namespace đọc thành công: ${scope}` +
      (errors.length ? ' · Lỗi thu thập: ' + errors.map(error => `${text(error.namespace)}: ${error.message}`).join('; ') : '');
    if (!data.pods.length) {
      empty('d3PodsBody', 7, errors.length ? 'Thu thập có lỗi; chưa thể kết luận không có Pod.' : 'Không có Pod trong phạm vi đã thu thập.');
      return;
    }
    const body = element('d3PodsBody');
    body.replaceChildren();
    for (const pod of data.pods) {
      const row = document.createElement('tr');
      cell(row, pod.namespace, 'mono'); cell(row, pod.pod, 'mono');
      cell(row, pod.phase); cell(row, pod.ready, 'mono');
      cell(row, pod.pod_ready === true ? 'Có' : pod.pod_ready === false ? 'Không' : 'Chưa rõ');
      cell(row, pod.serving, 'mono'); cell(row, pod.quarantine, 'mono');
      body.appendChild(row);
    }
  }
  function renderChecks(report) {
    if (!metadata(report, 'd3ChecksMeta', 'Báo cáo kết nối')) {
      empty('d3ChecksBody', 8, 'Chưa có báo cáo kết nối hợp lệ.');
      return;
    }
    if (!report.data.checks.length) {
      empty('d3ChecksBody', 8, 'Báo cáo chưa có phép kiểm tra nào.');
      return;
    }
    const body = element('d3ChecksBody');
    body.replaceChildren();
    for (const check of report.data.checks) {
      const row = document.createElement('tr');
      cell(row, time(check.checked_at), 'muted'); cell(row, check.name);
      cell(row, check.source, 'mono'); cell(row, check.target, 'mono');
      cell(row, check.expected); cell(row, check.observed);
      const status = document.createElement('td');
      const badge = document.createElement('span');
      badge.className = 'pill ' + ({PASS: 'ok', FAIL: 'high', UNKNOWN: 'medium'}[check.result] || 'info');
      badge.textContent = check.result;
      status.appendChild(badge); row.appendChild(status);
      cell(row, check.message, 'reason'); body.appendChild(row);
    }
  }
  async function refreshStatus() {
    if (reading) return;
    reading = true;
    try {
      const response = await fetch('/api/status', {cache: 'no-store'});
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const data = await response.json();
      renderPods(data.pods); renderChecks(data.connectivity);
    } catch (error) {
      element('d3PodsMeta').textContent = 'Không lấy được dữ liệu mới: ' + error.message;
      element('d3ChecksMeta').textContent = 'Không lấy được báo cáo mới: ' + error.message;
      element('d3PodsErrors').textContent = '';
      empty('d3PodsBody', 7, 'Chưa xác định trạng thái Pod.');
      empty('d3ChecksBody', 8, 'Chưa xác định kết quả kết nối.');
    } finally {
      reading = false;
    }
  }
  function scheduleRefresh() {
    if (timer) clearInterval(timer);
    const seconds = Number(element('refresh').value);
    if (seconds > 0) timer = setInterval(refreshStatus, seconds * 1000);
  }
  element('reload').addEventListener('click', refreshStatus);
  element('refresh').addEventListener('change', scheduleRefresh);
  refreshStatus(); scheduleRefresh();
})();
