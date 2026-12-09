let authToken = localStorage.getItem('pydahua_token') || '';
let cachedDevices = [];
let refreshTimer = null;

function notify(msg, type = 'info') {
  const el = document.getElementById('toast');
  const styles = {
    info: 'bg-slate-900 border-indigo-500 text-indigo-200',
    success: 'bg-emerald-950 border-emerald-500 text-emerald-200',
    error: 'bg-rose-950 border-rose-500 text-rose-200',
  };
  el.className = `fixed top-4 right-4 z-50 max-w-md rounded-lg border px-4 py-3 shadow-xl text-xs font-medium ${styles[type] || styles.info}`;
  el.textContent = msg;
  el.classList.remove('hidden');
  setTimeout(() => el.classList.add('hidden'), 4200);
}

async function apiFetch(path, options = {}) {
  const headers = Object.assign({ 'Content-Type': 'application/json' }, options.headers || {});
  if (authToken) headers['Authorization'] = `Bearer ${authToken}`;
  const resp = await fetch(path, Object.assign({}, options, { headers }));
  if (resp.status === 401) {
    logout();
    throw new Error('Session expired. Please sign in again.');
  }
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) throw new Error(data.detail || `HTTP ${resp.status}`);
  return data;
}

function fmtTime(isoStr) {
  if (!isoStr) return '<span class="text-slate-500">Never</span>';
  const d = new Date(isoStr.endsWith('Z') ? isoStr : isoStr + 'Z');
  const diffSec = Math.round((Date.now() - d.getTime()) / 1000);
  let rel = `${diffSec}s ago`;
  if (diffSec >= 3600) rel = `${Math.floor(diffSec / 3600)}h ago`;
  else if (diffSec >= 60) rel = `${Math.floor(diffSec / 60)}m ago`;
  return `<div>${d.toLocaleString()}</div><div class="text-[11px] text-slate-400">${rel}</div>`;
}

document.getElementById('login-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  try {
    const username = document.getElementById('login-user').value.trim();
    const password = document.getElementById('login-pass').value;
    const data = await apiFetch('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ username, password }),
    });
    authToken = data.access_token;
    localStorage.setItem('pydahua_token', authToken);
    enterApp(data.username, data.role);
  } catch (err) {
    notify(err.message, 'error');
  }
});

async function bootstrapAuth() {
  if (!authToken) return;
  try {
    const me = await apiFetch('/api/auth/me');
    enterApp(me.username, me.role);
  } catch (_) {
    logout();
  }
}

function enterApp(username, role) {
  document.getElementById('login-view').classList.add('hidden');
  document.getElementById('app-view').classList.remove('hidden');
  document.getElementById('current-admin-badge').textContent = `${username} (${role})`;
  loadDashboard();
  if (refreshTimer) clearInterval(refreshTimer);
  refreshTimer = setInterval(() => {
    if (document.getElementById('auto-refresh-toggle').checked) {
      const dashVisible = !document.getElementById('tab-dashboard').classList.contains('hidden');
      if (dashVisible) loadDashboard();
    }
  }, 15000);
}

function logout() {
  authToken = '';
  localStorage.removeItem('pydahua_token');
  if (refreshTimer) clearInterval(refreshTimer);
  document.getElementById('app-view').classList.add('hidden');
  document.getElementById('login-view').classList.remove('hidden');
}

function switchTab(tabName) {
  document.querySelectorAll('.tab-panel').forEach((p) => p.classList.add('hidden'));
  document.getElementById(`tab-${tabName}`).classList.remove('hidden');
  document.querySelectorAll('.nav-tab').forEach((btn) => {
    const active = btn.dataset.tab === tabName;
    btn.className = `nav-tab px-4 py-3 text-xs sm:text-sm font-medium border-b-2 ${
      active ? 'border-indigo-500 text-indigo-400' : 'border-transparent text-slate-400 hover:text-slate-200'
    }`;
  });
  if (tabName === 'dashboard') loadDashboard();
  if (tabName === 'punches') loadPunches(1);
  if (tabName === 'employees') loadEmployees();
  if (tabName === 'audit') {
    loadAuditLogs();
    loadAdmins();
  }
}

async function loadDashboard() {
  try {
    const data = await apiFetch('/api/dashboard/summary');
    const k = data.kpis;
    document.getElementById('kpi-total').textContent = k.total_devices;
    document.getElementById('kpi-online').textContent = k.online_devices;
    document.getElementById('kpi-offline').textContent = k.offline_devices;
    document.getElementById('kpi-today').textContent = k.punches_today;
    document.getElementById('kpi-all-punches').textContent = k.total_punches;
    document.getElementById('kpi-errors').textContent = k.errors_24h;

    cachedDevices = data.devices;
    populateDeviceSelectors();

    const tbody = document.getElementById('devices-tbody');
    if (!cachedDevices.length) {
      tbody.innerHTML = `<tr><td colspan="7" class="px-4 py-8 text-center text-slate-400">No Dahua biometric devices configured yet. Click "+ Add Biometric Device" to connect your first terminal.</td></tr>`;
      return;
    }

    tbody.innerHTML = cachedDevices.map((d) => {
      const badge = !d.is_enabled
        ? `<span class="px-2.5 py-1 rounded-full text-xs bg-slate-800 text-slate-400">Disabled</span>`
        : d.is_online
        ? `<span class="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs bg-emerald-950 text-emerald-300 border border-emerald-800"><span class="w-2 h-2 rounded-full bg-emerald-400 animate-pulse"></span>Online</span>`
        : `<span class="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs bg-rose-950 text-rose-300 border border-rose-800"><span class="w-2 h-2 rounded-full bg-rose-400"></span>Offline</span>`;

      const drift = d.clock_drift_sec === null || d.clock_drift_sec === undefined
        ? '<span class="text-slate-500">—</span>'
        : Math.abs(d.clock_drift_sec) > 60
        ? `<span class="text-amber-400 font-semibold">${d.clock_drift_sec}s drift ⚠</span>`
        : `<span class="text-emerald-400">${d.clock_drift_sec}s</span>`;

      const latency = d.heartbeat_latency_ms ? `<span class="text-[11px] text-emerald-400">(${d.heartbeat_latency_ms} ms)</span>` : '';
      const errNote = d.last_error ? `<div class="text-[11px] text-rose-400 max-w-xs truncate" title="${d.last_error}">${d.last_error}</div>` : '';

      return `<tr class="hover:bg-slate-800/40">
        <td class="px-4 py-3">${badge}${errNote}</td>
        <td class="px-4 py-3">
          <div class="font-semibold text-white">${d.name}</div>
          <div class="text-xs text-slate-400">${d.branch_name || 'Default Branch'}</div>
        </td>
        <td class="px-4 py-3 text-xs">
          <div class="font-mono text-slate-200">${d.protocol}://${d.ip_address}:${d.port}</div>
          <div class="text-slate-400">SN: ${d.serial_number || 'Pending'} ${d.device_type ? '· ' + d.device_type : ''}</div>
        </td>
        <td class="px-4 py-3 text-xs">${fmtTime(d.last_heartbeat_at)} ${latency}</td>
        <td class="px-4 py-3 text-xs">${drift}</td>
        <td class="px-4 py-3 text-xs">
          ${fmtTime(d.last_punch_sync_at)}
          <div class="text-[11px] text-indigo-300">+${d.last_punch_sync_count} new last run</div>
        </td>
        <td class="px-4 py-3 text-right space-x-1 whitespace-nowrap">
          <button onclick="pingDevice(${d.id})" class="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-xs">Ping</button>
          <button onclick="syncDevice(${d.id})" class="px-2.5 py-1 rounded bg-emerald-700 hover:bg-emerald-600 text-xs font-medium">Sync</button>
          <button onclick="openOpsForDevice(${d.id})" class="px-2.5 py-1 rounded bg-indigo-700 hover:bg-indigo-600 text-xs font-medium">Ops</button>
          <button onclick="openDeviceModal(${d.id})" class="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-xs">Edit</button>
          <button onclick="removeDevice(${d.id})" class="px-2 py-1 rounded bg-rose-950 hover:bg-rose-900 text-rose-300 text-xs">Del</button>
        </td>
      </tr>`;
    }).join('');
  } catch (err) {
    notify(err.message, 'error');
  }
}

function populateDeviceSelectors() {
  const opsSel = document.getElementById('ops-device-select');
  const prevVal = opsSel.value;
  opsSel.innerHTML = cachedDevices.map((d) => `<option value="${d.id}">${d.name} (${d.ip_address}:${d.port})</option>`).join('');
  if (prevVal && cachedDevices.some((d) => String(d.id) === String(prevVal))) opsSel.value = prevVal;

  const filterSel = document.getElementById('filter-device');
  const prevFilter = filterSel.value;
  filterSel.innerHTML = `<option value="">All Devices</option>` + cachedDevices.map((d) => `<option value="${d.id}">${d.name}</option>`).join('');
  filterSel.value = prevFilter;

  const chkDiv = document.getElementById('enr-device-checkboxes');
  chkDiv.innerHTML = cachedDevices.map((d) => `
    <label class="flex items-center gap-2 cursor-pointer">
      <input type="checkbox" value="${d.id}" checked class="enr-dev-chk accent-indigo-500" />
      <span>${d.name} <span class="text-slate-500">(${d.ip_address})</span></span>
    </label>
  `).join('');
}

async function pingDevice(id) {
  try {
    const res = await apiFetch(`/api/devices/${id}/ping`, { method: 'POST' });
    if (res.online) notify(`Heartbeat OK (${res.latency_ms}ms, Time: ${res.device_time})`, 'success');
    else notify(`Device Offline: ${res.error}`, 'error');
    loadDashboard();
  } catch (err) {
    notify(err.message, 'error');
  }
}

async function syncDevice(id) {
  try {
    notify('Pulling attendance logs from device...', 'info');
    const res = await apiFetch(`/api/devices/${id}/sync`, { method: 'POST', body: JSON.stringify({}) });
    if (res.error) notify(`Sync error: ${res.error}`, 'error');
    else notify(`Synced ${res.device_name}: fetched ${res.fetched}, inserted ${res.inserted} new punches`, 'success');
    loadDashboard();
  } catch (err) {
    notify(err.message, 'error');
  }
}

async function syncAllDevices() {
  try {
    const res = await apiFetch('/api/devices/sync-all', { method: 'POST' });
    notify(`Queued concurrent sync across ${res.queued_devices} enabled devices`, 'success');
    setTimeout(loadDashboard, 3000);
  } catch (err) {
    notify(err.message, 'error');
  }
}

function openDeviceModal(id = null) {
  document.getElementById('dev-test-result').classList.add('hidden');
  if (!id) {
    document.getElementById('device-modal-title').textContent = 'Add Dahua Biometric Terminal';
    document.getElementById('dev-id').value = '';
    document.getElementById('dev-name').value = '';
    document.getElementById('dev-branch').value = '';
    document.getElementById('dev-proto').value = 'http';
    document.getElementById('dev-ip').value = '';
    document.getElementById('dev-port').value = '80';
    document.getElementById('dev-interval').value = '120';
    document.getElementById('dev-user').value = 'admin';
    document.getElementById('dev-pass').value = '';
    document.getElementById('dev-enabled').checked = true;
  } else {
    const d = cachedDevices.find((x) => x.id === id);
    if (!d) return;
    document.getElementById('device-modal-title').textContent = `Edit Terminal: ${d.name}`;
    document.getElementById('dev-id').value = d.id;
    document.getElementById('dev-name').value = d.name;
    document.getElementById('dev-branch').value = d.branch_name || '';
    document.getElementById('dev-proto').value = d.protocol;
    document.getElementById('dev-ip').value = d.ip_address;
    document.getElementById('dev-port').value = d.port;
    document.getElementById('dev-interval').value = d.poll_interval_sec;
    document.getElementById('dev-user').value = d.username;
    document.getElementById('dev-pass').value = '';
    document.getElementById('dev-enabled').checked = d.is_enabled;
  }
  const modal = document.getElementById('device-modal');
  modal.classList.remove('hidden');
  modal.classList.add('flex');
}

function closeDeviceModal() {
  const modal = document.getElementById('device-modal');
  modal.classList.add('hidden');
  modal.classList.remove('flex');
}

async function testDeviceModalConnection() {
  const box = document.getElementById('dev-test-result');
  box.className = 'text-xs rounded-lg p-3 border border-slate-700 bg-slate-950 text-slate-300';
  box.textContent = 'Testing HTTP Digest CGI handshake...';
  box.classList.remove('hidden');
  try {
    const res = await apiFetch('/api/devices/test-connection', {
      method: 'POST',
      body: JSON.stringify({
        protocol: document.getElementById('dev-proto').value,
        ip_address: document.getElementById('dev-ip').value.trim(),
        port: Number(document.getElementById('dev-port').value),
        username: document.getElementById('dev-user').value.trim(),
        password: document.getElementById('dev-pass').value,
      }),
    });
    box.className = 'text-xs rounded-lg p-3 border border-emerald-700 bg-emerald-950/60 text-emerald-200';
    box.textContent = `Connected (${res.latency_ms}ms) · SN: ${res.serial_number} · Model: ${res.device_type} · Clock: ${res.device_time}`;
  } catch (err) {
    box.className = 'text-xs rounded-lg p-3 border border-rose-700 bg-rose-950/60 text-rose-200';
    box.textContent = err.message;
  }
}

async function saveDeviceModal() {
  const id = document.getElementById('dev-id').value;
  const payload = {
    name: document.getElementById('dev-name').value.trim(),
    branch_name: document.getElementById('dev-branch').value.trim() || null,
    protocol: document.getElementById('dev-proto').value,
    ip_address: document.getElementById('dev-ip').value.trim(),
    port: Number(document.getElementById('dev-port').value),
    poll_interval_sec: Number(document.getElementById('dev-interval').value),
    username: document.getElementById('dev-user').value.trim(),
    is_enabled: document.getElementById('dev-enabled').checked,
  };
  const pw = document.getElementById('dev-pass').value;
  if (!id || pw) payload.password = pw;

  try {
    if (id) {
      await apiFetch(`/api/devices/${id}`, { method: 'PUT', body: JSON.stringify(payload) });
      notify('Device updated', 'success');
    } else {
      await apiFetch('/api/devices', { method: 'POST', body: JSON.stringify(payload) });
      notify('Device added to fleet', 'success');
    }
    closeDeviceModal();
    loadDashboard();
  } catch (err) {
    notify(err.message, 'error');
  }
}

async function removeDevice(id) {
  if (!confirm('Delete this device and its stored attendance punches?')) return;
  try {
    await apiFetch(`/api/devices/${id}`, { method: 'DELETE' });
    notify('Device deleted', 'success');
    loadDashboard();
  } catch (err) {
    notify(err.message, 'error');
  }
}

// --- TAB 2: ALL OPERATIONS UI ---
function getSelectedOpsDeviceId() {
  return document.getElementById('ops-device-select').value;
}

function openOpsForDevice(id) {
  switchTab('operations');
  document.getElementById('ops-device-select').value = String(id);
  fetchOpSystemInfo();
}

function loadSelectedDeviceOps() {
  fetchOpSystemInfo();
}

function showOpSubtab(sub) {
  document.querySelectorAll('.op-panel').forEach((p) => p.classList.add('hidden'));
  document.getElementById(`op-${sub}`).classList.remove('hidden');
}

async function fetchOpSystemInfo() {
  const id = getSelectedOpsDeviceId();
  if (!id) return;
  const out = document.getElementById('op-sysinfo-output');
  out.textContent = 'Querying magicBox.cgi...';
  try {
    const data = await apiFetch(`/api/operations/${id}/system-info`);
    out.textContent = JSON.stringify(data, null, 2);
  } catch (err) {
    out.textContent = `Error: ${err.message}`;
  }
}

async function readDeviceTime() {
  const id = getSelectedOpsDeviceId();
  try {
    const data = await apiFetch(`/api/operations/${id}/time`);
    document.getElementById('op-time-display').innerHTML =
      `<div><strong>Terminal Clock:</strong> ${data.device_time}</div><div><strong>Cloud Server Clock:</strong> ${data.server_local_time}</div>`;
  } catch (err) {
    notify(err.message, 'error');
  }
}

async function syncDeviceClockToServer() {
  const id = getSelectedOpsDeviceId();
  try {
    const res = await apiFetch(`/api/operations/${id}/time`, {
      method: 'POST',
      body: JSON.stringify({ sync_to_server: true }),
    });
    notify(`Clock synced to ${res.applied_time}`, 'success');
    readDeviceTime();
  } catch (err) {
    notify(err.message, 'error');
  }
}

async function setCustomDeviceTime() {
  const id = getSelectedOpsDeviceId();
  const custom_datetime = document.getElementById('custom-time-input').value.trim();
  try {
    const res = await apiFetch(`/api/operations/${id}/time`, {
      method: 'POST',
      body: JSON.stringify({ sync_to_server: false, custom_datetime }),
    });
    notify(`Applied time ${res.applied_time}`, 'success');
    readDeviceTime();
  } catch (err) {
    notify(err.message, 'error');
  }
}

async function loadDeviceConfig() {
  const id = getSelectedOpsDeviceId();
  const section = document.getElementById('cfg-section-select').value;
  try {
    const res = await apiFetch(`/api/operations/${id}/config/${section}`);
    document.getElementById('cfg-json-editor').value = JSON.stringify(res.config, null, 2);
  } catch (err) {
    notify(err.message, 'error');
  }
}

async function saveDeviceConfig() {
  const id = getSelectedOpsDeviceId();
  const section = document.getElementById('cfg-section-select').value;
  try {
    const params = JSON.parse(document.getElementById('cfg-json-editor').value);
    await apiFetch(`/api/operations/${id}/config/${section}`, {
      method: 'PUT',
      body: JSON.stringify({ params }),
    });
    notify(`Updated ${section} config on terminal`, 'success');
  } catch (err) {
    notify(err.message, 'error');
  }
}

async function loadTerminalUsers() {
  const id = getSelectedOpsDeviceId();
  try {
    const res = await apiFetch(`/api/operations/${id}/terminal-users`);
    const div = document.getElementById('term-users-list');
    if (!res.users.length) {
      div.innerHTML = '<div class="text-slate-400">No users returned.</div>';
      return;
    }
    div.innerHTML = res.users.map((u) => `
      <div class="flex items-center justify-between bg-slate-950 border border-slate-800 rounded-lg px-3 py-2">
        <div><span class="font-bold text-white">${u.Name || u.name}</span> · Group: <span class="text-indigo-300">${u.Group || ''}</span> · Memo: ${u.Memo || '—'}</div>
        <button onclick="deleteTerminalUser('${u.Name || u.name}')" class="text-rose-400 hover:underline">Delete</button>
      </div>
    `).join('');
  } catch (err) {
    notify(err.message, 'error');
  }
}

async function createTerminalUser() {
  const id = getSelectedOpsDeviceId();
  try {
    await apiFetch(`/api/operations/${id}/terminal-users`, {
      method: 'POST',
      body: JSON.stringify({
        username: document.getElementById('tu-username').value.trim(),
        password: document.getElementById('tu-password').value,
        group: document.getElementById('tu-group').value,
        memo: document.getElementById('tu-memo').value.trim(),
      }),
    });
    notify('Terminal user created', 'success');
    loadTerminalUsers();
  } catch (err) {
    notify(err.message, 'error');
  }
}

async function deleteTerminalUser(username) {
  const id = getSelectedOpsDeviceId();
  if (!confirm(`Delete local terminal user '${username}'?`)) return;
  try {
    await apiFetch(`/api/operations/${id}/terminal-users/${encodeURIComponent(username)}`, { method: 'DELETE' });
    notify(`Deleted ${username}`, 'success');
    loadTerminalUsers();
  } catch (err) {
    notify(err.message, 'error');
  }
}

async function loadEnrolledCards() {
  const id = getSelectedOpsDeviceId();
  try {
    const res = await apiFetch(`/api/operations/${id}/cards`);
    const box = document.getElementById('op-cards-list');
    if (!res.cards.length) {
      box.innerHTML = '<div class="text-slate-400">No enrolled cards found on terminal.</div>';
      return;
    }
    box.innerHTML = `<table class="w-full text-left"><thead class="text-slate-400 border-b border-slate-800"><tr><th class="p-2">RecNo</th><th class="p-2">UserID</th><th class="p-2">CardName</th><th class="p-2">CardNo</th><th class="p-2">Action</th></tr></thead><tbody>` +
      res.cards.map((c) => `<tr class="border-b border-slate-800/60"><td class="p-2">${c.RecNo || ''}</td><td class="p-2">${c.UserID || ''}</td><td class="p-2 font-medium text-white">${c.CardName || ''}</td><td class="p-2 font-mono">${c.CardNo || ''}</td><td class="p-2"><button onclick="removeCardRec(${c.RecNo})" class="text-rose-400 hover:underline">Remove</button></td></tr>`).join('') +
      `</tbody></table>`;
  } catch (err) {
    notify(err.message, 'error');
  }
}

async function removeCardRec(recNo) {
  const id = getSelectedOpsDeviceId();
  if (!confirm(`Remove enrolled card RecNo ${recNo} from terminal?`)) return;
  try {
    await apiFetch(`/api/operations/${id}/cards/${recNo}`, { method: 'DELETE' });
    notify('Card removed from device', 'success');
    loadEnrolledCards();
  } catch (err) {
    notify(err.message, 'error');
  }
}

async function fetchLiveHardwareLogs() {
  const id = getSelectedOpsDeviceId();
  const card = document.getElementById('live-card-filter').value.trim();
  const qs = card ? `?card_no=${encodeURIComponent(card)}` : '';
  const box = document.getElementById('live-logs-container');
  box.innerHTML = '<div class="text-slate-400">Reading recordFinder.cgi directly from device...</div>';
  try {
    const res = await apiFetch(`/api/operations/${id}/live-logs${qs}`);
    box.innerHTML = `<div class="mb-2 text-emerald-400">Found ${res.count} records on hardware buffer</div>` +
      `<table class="w-full text-left"><thead class="text-slate-400 border-b border-slate-800"><tr><th class="p-2">Time</th><th class="p-2">UserID</th><th class="p-2">CardNo</th><th class="p-2">Name</th><th class="p-2">State</th><th class="p-2">Method</th></tr></thead><tbody>` +
      res.records.map((r) => `<tr class="border-b border-slate-800/60"><td class="p-2">${r.punch_time}</td><td class="p-2">${r.user_id}</td><td class="p-2 font-mono">${r.card_no}</td><td class="p-2">${r.card_name}</td><td class="p-2">${r.attendance_state}</td><td class="p-2">${r.verify_method}</td></tr>`).join('') +
      `</tbody></table>`;
  } catch (err) {
    box.innerHTML = `<div class="text-rose-400">${err.message}</div>`;
  }
}

async function powerAction(action) {
  const id = getSelectedOpsDeviceId();
  if (!confirm(`Are you sure you want to ${action.toUpperCase()} this biometric terminal?`)) return;
  try {
    await apiFetch(`/api/operations/${id}/${action}`, { method: 'POST' });
    notify(`${action.toUpperCase()} command sent to terminal`, 'success');
  } catch (err) {
    notify(err.message, 'error');
  }
}

// --- TAB 3: MSSQL PUNCHES ---
async function loadPunches(page = 1) {
  const params = new URLSearchParams({ page, page_size: 50 });
  const dev = document.getElementById('filter-device').value;
  const card = document.getElementById('filter-card').value.trim();
  const uid = document.getElementById('filter-userid').value.trim();
  const st = document.getElementById('filter-start').value;
  const en = document.getElementById('filter-end').value;
  if (dev) params.set('device_id', dev);
  if (card) params.set('card_no', card);
  if (uid) params.set('user_id', uid);
  if (st) params.set('start_date', st);
  if (en) params.set('end_date', en);

  try {
    const data = await apiFetch(`/api/punches?${params.toString()}`);
    const tbody = document.getElementById('punches-tbody');
    if (!data.items.length) {
      tbody.innerHTML = `<tr><td colspan="7" class="px-4 py-8 text-center text-slate-400">No attendance punches match current filters.</td></tr>`;
    } else {
      tbody.innerHTML = data.items.map((p) => `
        <tr class="hover:bg-slate-800/40">
          <td class="px-4 py-2.5 font-mono text-white">${p.punch_time.replace('T', ' ')}</td>
          <td class="px-4 py-2.5"><div class="font-medium text-white">${p.card_name || '—'}</div><div class="text-slate-400">${p.user_id || ''}</div></td>
          <td class="px-4 py-2.5 font-mono">${p.card_no}</td>
          <td class="px-4 py-2.5"><span class="px-2 py-0.5 rounded bg-indigo-950 text-indigo-300 border border-indigo-800">${p.attendance_state}</span></td>
          <td class="px-4 py-2.5 text-slate-300">${p.verify_method || '—'}</td>
          <td class="px-4 py-2.5"><div>${p.device_name}</div><div class="text-slate-500">${p.branch_name || ''}</div></td>
          <td class="px-4 py-2.5 text-slate-400">${p.synced_at.replace('T', ' ')}</td>
        </tr>
      `).join('');
    }
    document.getElementById('punches-pagination').innerHTML = `
      <div>Showing page ${data.page} · Total ${data.total} punches in MSSQL</div>
      <div class="space-x-2">
        ${data.page > 1 ? `<button onclick="loadPunches(${data.page - 1})" class="px-3 py-1 rounded bg-slate-800">Prev</button>` : ''}
        ${data.page * data.page_size < data.total ? `<button onclick="loadPunches(${data.page + 1})" class="px-3 py-1 rounded bg-slate-800">Next</button>` : ''}
      </div>
    `;
  } catch (err) {
    notify(err.message, 'error');
  }
}

function exportPunchesCsv() {
  const params = new URLSearchParams();
  const dev = document.getElementById('filter-device').value;
  const card = document.getElementById('filter-card').value.trim();
  if (dev) params.set('device_id', dev);
  if (card) params.set('card_no', card);
  fetch(`/api/punches/export.csv?${params.toString()}`, {
    headers: { Authorization: `Bearer ${authToken}` },
  })
    .then((r) => r.blob())
    .then((blob) => {
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = 'dahua_attendance_punches.csv';
      a.click();
    });
}

// --- TAB 4: MULTI-DEVICE ENROLLMENT ---
async function enrollMultiDevice() {
  const device_ids = Array.from(document.querySelectorAll('.enr-dev-chk:checked')).map((c) => Number(c.value));
  if (!device_ids.length) return notify('Select at least one target device', 'error');
  try {
    const res = await apiFetch('/api/operations/enroll', {
      method: 'POST',
      body: JSON.stringify({
        device_ids,
        user_id: document.getElementById('enr-userid').value.trim(),
        card_name: document.getElementById('enr-name').value.trim(),
        card_no: document.getElementById('enr-card').value.trim(),
        password: document.getElementById('enr-pin').value,
      }),
    });
    const okCount = res.results.filter((r) => r.status === 'SUCCESS').length;
    notify(`Enrolled across ${okCount}/${res.results.length} devices`, okCount ? 'success' : 'error');
    loadEmployees();
  } catch (err) {
    notify(err.message, 'error');
  }
}

async function loadEmployees() {
  try {
    const rows = await apiFetch('/api/employees');
    document.getElementById('employees-tbody').innerHTML = rows.map((e) => `
      <tr>
        <td class="py-2 px-3 font-mono text-white">${e.user_id}</td>
        <td class="py-2 px-3">${e.card_name}</td>
        <td class="py-2 px-3 font-mono">${e.card_no}</td>
        <td class="py-2 px-3 text-indigo-300">[${e.synced_device_ids.join(', ')}]</td>
        <td class="py-2 px-3 text-slate-400">${e.updated_at.replace('T', ' ')}</td>
      </tr>
    `).join('') || '<tr><td colspan="5" class="py-4 text-center text-slate-500">No employees staged yet.</td></tr>';
  } catch (err) {
    notify(err.message, 'error');
  }
}

// --- TAB 5: AUDIT & ADMINS ---
async function loadAuditLogs() {
  try {
    const logs = await apiFetch('/api/audit-logs');
    document.getElementById('audit-tbody').innerHTML = logs.map((l) => {
      const color = l.status === 'SUCCESS' ? 'text-emerald-400' : l.status === 'ERROR' ? 'text-rose-400' : 'text-amber-400';
      return `<tr>
        <td class="py-2 px-3 whitespace-nowrap text-slate-400">${l.created_at.replace('T', ' ')}</td>
        <td class="py-2 px-3">${l.device_name || 'System'}</td>
        <td class="py-2 px-3 font-mono">${l.operation}</td>
        <td class="py-2 px-3 font-bold ${color}">${l.status}</td>
        <td class="py-2 px-3">${l.actor}</td>
        <td class="py-2 px-3 text-slate-300 max-w-md truncate" title="${l.details || ''}">${l.details || ''}</td>
      </tr>`;
    }).join('');
  } catch (err) {
    notify(err.message, 'error');
  }
}

async function loadAdmins() {
  try {
    const admins = await apiFetch('/api/auth/admins');
    document.getElementById('admins-list').innerHTML = admins.map((a) => `
      <div class="flex justify-between bg-slate-950 border border-slate-800 rounded px-3 py-2">
        <span class="font-semibold text-white">${a.username}</span>
        <span class="text-indigo-300">${a.role}</span>
      </div>
    `).join('');
  } catch (_) {}
}

async function createAdminAccount() {
  try {
    await apiFetch('/api/auth/admins', {
      method: 'POST',
      body: JSON.stringify({
        username: document.getElementById('adm-user').value.trim(),
        full_name: document.getElementById('adm-name').value.trim(),
        password: document.getElementById('adm-pass').value,
        role: document.getElementById('adm-role').value,
      }),
    });
    notify('Admin user created', 'success');
    loadAdmins();
  } catch (err) {
    notify(err.message, 'error');
  }
}

bootstrapAuth();
