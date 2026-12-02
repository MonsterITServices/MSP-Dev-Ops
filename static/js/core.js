let CSRF_TOKEN = '';
<<<<<<< HEAD
let CURRENT_USER = '';
let CURRENT_ROLE = 'staff';
=======
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
let AGENT_TOKEN = '';
let HAS_MESH_KEY = false;
let WHMCS_LOGS = [];
let SERVERS_CACHE = [];
let SITES_CACHE = [];
let PACKAGES_20I = [];

<<<<<<< HEAD
const SECTION_KEYS = ['whmcs', 'servers', 'rustdesk', 'unifi', 'xcitium', 'sites', '20i', 'logs', 'svcstatus'];
const COLLAPSED_STORAGE_KEY = 'monster_ops_collapsed_v2';

function applyRoleUi(role) {
  const clean = (role === 'full' || role === 'mid') ? role : 'staff';
  CURRENT_ROLE = clean;
  document.body.classList.remove('role-full', 'role-mid', 'role-staff');
  document.body.classList.add(`role-${clean}`);
}

function formatRoleBadge(role) {
  if (role === 'full') return '<span class="ml-1 px-1.5 py-0.5 rounded bg-emerald-950 text-emerald-300 border border-emerald-700/60 text-[9px] uppercase">Full</span>';
  if (role === 'mid') return '<span class="ml-1 px-1.5 py-0.5 rounded bg-amber-950 text-amber-300 border border-amber-700/60 text-[9px] uppercase">Mid</span>';
  return '<span class="ml-1 px-1.5 py-0.5 rounded bg-sky-950 text-sky-300 border border-sky-700/60 text-[9px] uppercase">Staff</span>';
}

function getCollapsedState() {
  const defaults = {};
  SECTION_KEYS.forEach(k => { defaults[k] = true; });
  try {
    const raw = localStorage.getItem(COLLAPSED_STORAGE_KEY);
    if (raw === null) return defaults;
    const parsed = JSON.parse(raw);
    return { ...defaults, ...parsed };
  } catch (e) {
    return defaults;
=======
const SECTION_KEYS = ['whmcs', 'servers', 'rustdesk', 'unifi', 'sites', '20i', 'logs'];

function getCollapsedState() {
  try {
    return JSON.parse(localStorage.getItem('monster_ops_collapsed') || '{}');
  } catch (e) {
    return {};
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
  }
}

function applySectionState(key, isCollapsed) {
  const body = document.getElementById(`body-${key}`);
  const chev = document.getElementById(`chev-${key}`);
  if (!body || !chev) return;
  body.classList.toggle('hidden', isCollapsed);
  chev.textContent = isCollapsed ? '▶' : '▼';
}

function toggleSection(key) {
  const state = getCollapsedState();
  const next = !Boolean(state[key]);
  state[key] = next;
<<<<<<< HEAD
  localStorage.setItem(COLLAPSED_STORAGE_KEY, JSON.stringify(state));
=======
  localStorage.setItem('monster_ops_collapsed', JSON.stringify(state));
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
  applySectionState(key, next);
}

function setAllSections(collapse) {
  const state = {};
  SECTION_KEYS.forEach(k => {
    state[k] = collapse;
    applySectionState(k, collapse);
  });
<<<<<<< HEAD
  localStorage.setItem(COLLAPSED_STORAGE_KEY, JSON.stringify(state));
  if (typeof setAllXcitiumGroups === 'function') {
    setAllXcitiumGroups(collapse);
  }
=======
  localStorage.setItem('monster_ops_collapsed', JSON.stringify(state));
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
}

function restoreCollapsedSections() {
  const state = getCollapsedState();
  SECTION_KEYS.forEach(k => applySectionState(k, Boolean(state[k])));
}

function jumpToSection(key) {
  const state = getCollapsedState();
  if (state[key]) {
    state[key] = false;
<<<<<<< HEAD
    localStorage.setItem(COLLAPSED_STORAGE_KEY, JSON.stringify(state));
=======
    localStorage.setItem('monster_ops_collapsed', JSON.stringify(state));
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
    applySectionState(key, false);
  }
  closeMobileSidebar();
}

function toggleMobileSidebar() {
  const sb = document.getElementById('sidebar');
  const bd = document.getElementById('sidebar-backdrop');
  const isClosed = sb.classList.contains('-translate-x-full');
  sb.classList.toggle('-translate-x-full', !isClosed);
  bd.classList.toggle('hidden', !isClosed);
}

function closeMobileSidebar() {
  const sb = document.getElementById('sidebar');
  const bd = document.getElementById('sidebar-backdrop');
  if (window.innerWidth < 1024) {
    sb.classList.add('-translate-x-full');
    bd.classList.add('hidden');
  }
}

function escapeHtml(str) {
  if (str === null || str === undefined) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#039;');
}

<<<<<<< HEAD
function safeJsArg(str) {
  return encodeURIComponent(str === null || str === undefined ? '' : String(str))
    .replace(/'/g, '%27')
    .replace(/"/g, '%22');
}

function isSafeHttpUrl(url) {
  const raw = String(url || '').trim().toLowerCase();
  return raw.startsWith('https://') || raw.startsWith('http://');
}

function safeHref(url, allowRustdesk = false) {
  const raw = String(url || '').trim();
  if (!raw) return '#';
  const lower = raw.toLowerCase();
  if (lower.startsWith('https://') || lower.startsWith('http://')) return escapeHtml(raw);
  if (allowRustdesk && lower.startsWith('rustdesk://')) return escapeHtml(raw);
  return '#';
}

=======
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
function showToast(msg, isError = false) {
  const t = document.getElementById('toast');
  t.textContent = msg;
  t.className = `fixed bottom-5 right-5 px-4 py-3 rounded shadow-lg text-sm font-medium z-50 ${isError ? 'bg-rose-600 text-white' : 'bg-emerald-600 text-white'}`;
  t.classList.remove('hidden');
  setTimeout(() => t.classList.add('hidden'), 5000);
}

async function apiFetch(url, options = {}) {
  options.headers = options.headers || {};
  if (CSRF_TOKEN) options.headers['X-CSRF-Token'] = CSRF_TOKEN;
  const res = await fetch(url, options);
  if (res.status === 401) {
    document.getElementById('main-app').classList.add('hidden');
    document.getElementById('login-screen').classList.remove('hidden');
    throw new Error('Unauthorized');
  }
  return res;
}

function openModal(id) {
  document.getElementById(id).classList.remove('hidden');
  document.getElementById(id).classList.add('flex');
}

function closeModal(id) {
  document.getElementById(id).classList.add('hidden');
  document.getElementById(id).classList.remove('flex');
}

async function submitLogin(e) {
  e.preventDefault();
  const errBox = document.getElementById('login-error');
  errBox.classList.add('hidden');
  const res = await fetch('/api/auth/login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      username: document.getElementById('login-user').value,
      password: document.getElementById('login-pass').value,
      totp_code: document.getElementById('login-totp').value
    })
  });
  const data = await res.json();
  if (!res.ok) {
    errBox.textContent = data.detail || 'Login failed';
    errBox.classList.remove('hidden');
    return;
  }
  if (data.status === '2fa_required') {
    document.getElementById('login-2fa-box').classList.remove('hidden');
    document.getElementById('login-totp').focus();
    return;
  }
  CSRF_TOKEN = data.csrf_token;
<<<<<<< HEAD
  applyRoleUi(data.role || 'staff');
=======
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
  document.getElementById('login-screen').classList.add('hidden');
  document.getElementById('main-app').classList.remove('hidden');
  await loadDashboard();
}

async function logout() {
  await apiFetch('/api/auth/logout', { method: 'POST' });
  location.reload();
}

async function loadDashboard() {
<<<<<<< HEAD
  restoreCollapsedSections();
=======
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
  let res;
  try {
    res = await apiFetch('/api/dashboard');
  } catch (e) {
    return;
  }
  const data = await res.json();
  CSRF_TOKEN = data.csrf_token;
<<<<<<< HEAD
  CURRENT_USER = data.current_user || '';
  applyRoleUi(data.current_role || 'staff');

  document.getElementById('login-screen').classList.add('hidden');
  document.getElementById('main-app').classList.remove('hidden');
  document.getElementById('current-user').innerHTML = `${escapeHtml(CURRENT_USER)}${formatRoleBadge(CURRENT_ROLE)}`;
=======

  document.getElementById('login-screen').classList.add('hidden');
  document.getElementById('main-app').classList.remove('hidden');
  document.getElementById('current-user').textContent = data.current_user;
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
  document.getElementById('last-poll').textContent = data.last_poll || 'Just now';

  const w = data.whmcs || {};
  document.getElementById('w-tickets').textContent = w.open_tickets ?? '-';
  document.getElementById('w-orders').textContent = w.pending_orders ?? '-';
  document.getElementById('w-clients').textContent = w.active_clients ?? '-';
  document.getElementById('w-unpaid').textContent = w.unpaid_invoices ?? '-';
  document.getElementById('w-overdue').textContent = w.overdue_invoices ?? '-';
  document.getElementById('nav-count-tickets').textContent = w.open_tickets ?? '-';

  const cfg = data.settings || {};
  AGENT_TOKEN = cfg.agent_push_token || '';
  HAS_MESH_KEY = Boolean(cfg.has_mesh_key);

<<<<<<< HEAD
  if (CURRENT_ROLE === 'full') {
    document.getElementById('badge-gemini-saved').classList.toggle('hidden', !cfg.has_gemini_key);
    document.getElementById('badge-20i-saved').classList.toggle('hidden', !cfg.has_20i_key);
    document.getElementById('badge-mesh-saved').classList.toggle('hidden', !cfg.has_mesh_key);

    document.getElementById('cfg-gemini-model').value = cfg.gemini_model || 'gemini-2.5-flash';
    document.getElementById('cfg-alert-webhook').value = cfg.alert_webhook_url || '';
    document.getElementById('cfg-mesh-user').value = cfg.meshcentral_user || 'user//admin';
    document.getElementById('cfg-rustdesk-web').value = cfg.rustdesk_web_url || '';
    document.getElementById('cfg-whmcs-status-url').value = cfg.whmcs_status_url || '';
    document.getElementById('cfg-whmcs-status-token').value = cfg.whmcs_status_token || '';
    document.getElementById('cfg-whmcs-tracker-url').value = cfg.whmcs_tracker_url || '';
    document.getElementById('cfg-whmcs-tracker-key').value = cfg.whmcs_tracker_key || '';
    document.getElementById('cfg-agent-token').value = AGENT_TOKEN;
  }
=======
  document.getElementById('badge-gemini-saved').classList.toggle('hidden', !cfg.has_gemini_key);
  document.getElementById('badge-20i-saved').classList.toggle('hidden', !cfg.has_20i_key);
  document.getElementById('badge-mesh-saved').classList.toggle('hidden', !cfg.has_mesh_key);

  document.getElementById('cfg-gemini-model').value = cfg.gemini_model || 'gemini-2.5-flash';
  document.getElementById('cfg-alert-webhook').value = cfg.alert_webhook_url || '';
  document.getElementById('cfg-mesh-user').value = cfg.meshcentral_user || 'user//admin';
  document.getElementById('cfg-rustdesk-web').value = cfg.rustdesk_web_url || '';
  document.getElementById('cfg-whmcs-status-url').value = cfg.whmcs_status_url || '';
  document.getElementById('cfg-whmcs-status-token').value = cfg.whmcs_status_token || '';
  document.getElementById('cfg-whmcs-tracker-url').value = cfg.whmcs_tracker_url || '';
  document.getElementById('cfg-whmcs-tracker-key').value = cfg.whmcs_tracker_key || '';
  document.getElementById('cfg-agent-token').value = AGENT_TOKEN;
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a

  WHMCS_LOGS = data.whmcs_logs || [];
  document.getElementById('nav-count-logs').textContent = WHMCS_LOGS.length;
  renderWhmcsLogs();

  SITES_CACHE = data.sites || [];
  PACKAGES_20I = data.packages_20i || [];
  render20iPackages();

  SERVERS_CACHE = data.servers || [];
  renderServers();
  renderSites();

<<<<<<< HEAD
  await Promise.allSettled([
    loadRustDeskDevices(),
    loadUnifiOverview(),
    loadXcitiumOverview(),
    loadServiceStatus(),
    pollWhatsAppSync(true)
  ]);
=======
  await loadRustDeskDevices();
  await loadUnifiOverview();
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
  restoreCollapsedSections();
}

async function pollNow() {
  const btn = document.getElementById('btn-refresh');
  btn.textContent = 'Refreshing...';
  await apiFetch('/api/poll-now', { method: 'POST' });
  await loadDashboard();
  btn.textContent = '↻ Refresh All';
  showToast('All sites, server metrics, RustDesk devices, UniFi consoles, 20i packages, and WHMCS logs refreshed.');
}

async function openUsersModal() {
<<<<<<< HEAD
  if (CURRENT_ROLE !== 'full') return showToast('Full access required to manage users.', true);
=======
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
  document.getElementById('totp-setup-box').classList.add('hidden');
  await loadUsersList();
  openModal('modal-users');
}

async function loadUsersList() {
  const res = await apiFetch('/api/users');
<<<<<<< HEAD
  if (!res.ok) return showToast('Failed to load users.', true);
  const users = await res.json();
  document.getElementById('users-tbody').innerHTML = users.map(u => {
    const isSelf = u.username === CURRENT_USER;
    const role = u.role || 'staff';
    return `
      <tr>
        <td class="p-2.5 font-bold text-white">${escapeHtml(u.username)}</td>
        <td class="p-2.5">
          <select onchange="updateUserRole(${Number(u.id)}, this.value)" ${isSelf ? 'disabled title="Cannot change your own role"' : ''} class="bg-slate-950 border border-slate-700 rounded px-2 py-1 text-[11px] text-white ${isSelf ? 'opacity-60 cursor-not-allowed' : ''}">
            <option value="full" ${role === 'full' ? 'selected' : ''}>Full (Everything)</option>
            <option value="mid" ${role === 'mid' ? 'selected' : ''}>Mid (No API Keys)</option>
            <option value="staff" ${role === 'staff' ? 'selected' : ''}>Staff (No Delete / Keys)</option>
          </select>
        </td>
        <td class="p-2.5">
          <span class="px-2 py-0.5 rounded text-[11px] ${u.totp_enabled ? 'bg-emerald-950 text-emerald-400 border border-emerald-700' : 'bg-slate-800 text-slate-400'}">
            ${u.totp_enabled ? '2FA Active' : 'Password Only'}
          </span>
        </td>
        <td class="p-2.5 text-slate-400">${escapeHtml(u.created_at)}</td>
        <td class="p-2.5 text-right space-x-1.5 whitespace-nowrap">
          <button onclick="toggle2FA(${Number(u.id)})" class="px-2 py-1 bg-slate-800 hover:bg-slate-700 text-slate-200 rounded">
            ${u.totp_enabled ? 'Disable 2FA' : 'Enable 2FA'}
          </button>
          <button onclick="deleteUser(${Number(u.id)})" class="px-2 py-1 bg-rose-950 hover:bg-rose-800 text-rose-300 rounded">Delete</button>
        </td>
      </tr>
    `;
  }).join('');
}

async function updateUserRole(uid, newRole) {
  const res = await apiFetch(`/api/users/${uid}/role`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ role: newRole })
  });
  if (res.ok) {
    showToast(`Permission level updated to ${newRole.toUpperCase()}.`);
    await loadUsersList();
  } else {
    const d = await res.json().catch(() => ({}));
    showToast(d.detail || 'Failed to update permission level', true);
    await loadUsersList();
  }
=======
  const users = await res.json();
  document.getElementById('users-tbody').innerHTML = users.map(u => `
    <tr>
      <td class="p-2.5 font-bold text-white">${escapeHtml(u.username)}</td>
      <td class="p-2.5">
        <span class="px-2 py-0.5 rounded text-[11px] ${u.totp_enabled ? 'bg-emerald-950 text-emerald-400 border border-emerald-700' : 'bg-slate-800 text-slate-400'}">
          ${u.totp_enabled ? '2FA Active' : 'Password Only'}
        </span>
      </td>
      <td class="p-2.5 text-slate-400">${escapeHtml(u.created_at)}</td>
      <td class="p-2.5 text-right space-x-2">
        <button onclick="toggle2FA(${Number(u.id)})" class="px-2 py-1 bg-slate-800 hover:bg-slate-700 text-slate-200 rounded">
          ${u.totp_enabled ? 'Disable 2FA' : 'Enable 2FA'}
        </button>
        <button onclick="deleteUser(${Number(u.id)})" class="px-2 py-1 bg-rose-950 hover:bg-rose-800 text-rose-300 rounded">Delete</button>
      </td>
    </tr>
  `).join('');
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
}

function showTotpQr(secret, uri) {
  const box = document.getElementById('totp-setup-box');
<<<<<<< HEAD
  const img = document.getElementById('totp-qr-img');
  document.getElementById('totp-secret-text').textContent = secret;
  if (typeof qrcode === 'function') {
    const qr = qrcode(0, 'M');
    qr.addData(uri);
    qr.make();
    img.src = qr.createDataURL(5, 2);
    img.classList.remove('hidden');
  } else {
    img.src = '';
    img.classList.add('hidden');
  }
=======
  document.getElementById('totp-secret-text').textContent = secret;
  document.getElementById('totp-qr-img').src = `https://api.qrserver.com/v1/create-qr-code/?size=180x180&data=${encodeURIComponent(uri)}`;
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
  box.classList.remove('hidden');
}

async function submitNewUser(e) {
  e.preventDefault();
  const res = await apiFetch('/api/users', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      username: document.getElementById('new-user-name').value,
      password: document.getElementById('new-user-pass').value,
<<<<<<< HEAD
      role: document.getElementById('new-user-role')?.value || 'staff',
=======
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
      enable_2fa: document.getElementById('new-user-2fa').checked
    })
  });
  const data = await res.json();
  if (!res.ok) return showToast(data.detail || 'Error creating user', true);
  e.target.reset();
  showToast('User created successfully.');
  if (data.totp_secret) showTotpQr(data.totp_secret, data.totp_uri);
  await loadUsersList();
}

async function toggle2FA(uid) {
  const res = await apiFetch(`/api/users/${uid}/toggle-2fa`, { method: 'POST' });
  const data = await res.json();
  if (data.status === 'enabled') {
    showTotpQr(data.totp_secret, data.totp_uri);
    showToast('2FA enabled — scan the QR code now.');
  } else {
    document.getElementById('totp-setup-box').classList.add('hidden');
    showToast('2FA disabled for user.');
  }
  await loadUsersList();
}

async function deleteUser(uid) {
  if (!confirm('Delete this user account?')) return;
  const res = await apiFetch(`/api/users/${uid}`, { method: 'DELETE' });
  if (!res.ok) {
    const d = await res.json();
    return showToast(d.detail || 'Cannot delete user', true);
  }
  showToast('User deleted.');
  await loadUsersList();
}

async function submitOwnPassword(e) {
  e.preventDefault();
  const res = await apiFetch('/api/users/change-password', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ new_password: document.getElementById('own-new-pass').value })
  });
  if (res.ok) {
    e.target.reset();
    showToast('Your password has been updated.');
  } else {
    const d = await res.json();
    showToast(d.detail || 'Failed to update password', true);
  }
}

<<<<<<< HEAD
function openChangePasswordModal() {
  const form = document.getElementById('form-change-password');
  const errBox = document.getElementById('cp-error');
  if (form) form.reset();
  if (errBox) {
    errBox.textContent = '';
    errBox.classList.add('hidden');
  }
  openModal('modal-change-password');
  setTimeout(() => document.getElementById('cp-new-pass')?.focus(), 40);
}

async function submitStandalonePassword(e) {
  e.preventDefault();
  const errBox = document.getElementById('cp-error');
  const btn = document.getElementById('btn-cp-save');
  const p1 = document.getElementById('cp-new-pass').value;
  const p2 = document.getElementById('cp-confirm-pass').value;

  errBox.classList.add('hidden');
  if (p1.length < 10) {
    errBox.textContent = 'Password must be at least 10 characters.';
    errBox.classList.remove('hidden');
    return;
  }
  if (p1 !== p2) {
    errBox.textContent = 'Passwords do not match.';
    errBox.classList.remove('hidden');
    return;
  }

  if (btn) { btn.disabled = true; btn.textContent = 'Updating...'; }
  try {
    const res = await apiFetch('/api/users/change-password', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ new_password: p1 })
    });
    if (res.ok) {
      e.target.reset();
      closeModal('modal-change-password');
      showToast('Your password has been updated.');
    } else {
      const d = await res.json().catch(() => ({}));
      errBox.textContent = d.detail || 'Failed to update password.';
      errBox.classList.remove('hidden');
    }
  } catch (err) {
    errBox.textContent = 'Network error updating password.';
    errBox.classList.remove('hidden');
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = 'Update Password'; }
  }
}

async function submitSettings(e) {
  e.preventDefault();
  const res = await apiFetch('/api/settings', {
=======
async function submitSettings(e) {
  e.preventDefault();
  await apiFetch('/api/settings', {
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      gemini_api_key: document.getElementById('cfg-gemini-key').value,
      gemini_model: document.getElementById('cfg-gemini-model').value,
      api_20i_key: document.getElementById('cfg-20i-key').value,
      alert_webhook_url: document.getElementById('cfg-alert-webhook').value,
      meshcentral_login_key: document.getElementById('cfg-mesh-key').value,
      meshcentral_user: document.getElementById('cfg-mesh-user').value,
      rustdesk_web_url: document.getElementById('cfg-rustdesk-web').value,
      whmcs_status_url: document.getElementById('cfg-whmcs-status-url').value,
      whmcs_status_token: document.getElementById('cfg-whmcs-status-token').value,
      whmcs_tracker_url: document.getElementById('cfg-whmcs-tracker-url').value,
      whmcs_tracker_key: document.getElementById('cfg-whmcs-tracker-key').value
    })
  });
<<<<<<< HEAD
  if (!res.ok) {
    const d = await res.json().catch(() => ({}));
    return showToast(d.detail || 'Failed to save settings', true);
  }
=======
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
  document.getElementById('cfg-gemini-key').value = '';
  document.getElementById('cfg-20i-key').value = '';
  document.getElementById('cfg-mesh-key').value = '';
  closeModal('modal-settings');
  showToast('Settings saved.');
  await loadDashboard();
}
<<<<<<< HEAD

restoreCollapsedSections();
=======
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
