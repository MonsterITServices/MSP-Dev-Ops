let CSRF_TOKEN = '';
let CURRENT_USER = '';
let CURRENT_DISPLAY_NAME = '';
let CURRENT_ROLE = 'staff';
let AGENT_TOKEN = '';
let HAS_MESH_KEY = false;
let WHMCS_LOGS = [];
let SERVERS_CACHE = [];
let SITES_CACHE = [];
let PACKAGES_20I = [];
let USERS_CACHE = [];

const SECTION_KEYS = ['whmcs', 'servers', 'rustdesk', 'unifi', 'xcitium', 'uptime', 'sites', '20i', 'logs', 'svcstatus'];
const COLLAPSED_STORAGE_KEY = 'monster_ops_collapsed_v2';
const WH_DAY_KEYS = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'];
const WH_DAY_LABELS = { mon: 'Mon', tue: 'Tue', wed: 'Wed', thu: 'Thu', fri: 'Fri', sat: 'Sat', sun: 'Sun' };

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

function renderCurrentUserBadge() {
  const el = document.getElementById('current-user');
  if (!el) return;
  el.innerHTML = `${escapeHtml(CURRENT_DISPLAY_NAME || CURRENT_USER)}${formatRoleBadge(CURRENT_ROLE)}`;
  el.title = `Login username: ${CURRENT_USER}`;
}

function formatWorkHoursCell(wh, status) {
  if (!wh || !wh.enabled) {
    return '<div class="text-slate-400">24/7 (Always On)</div>';
  }
  const days = wh.days || {};
  const enabledDays = WH_DAY_KEYS.filter(k => days[k] && days[k].enabled);
  let summary = 'No active days';
  if (enabledDays.length > 0) {
    const first = days[enabledDays[0]];
    const sameHours = enabledDays.every(k => days[k].start === first.start && days[k].end === first.end);
    const isMonFri = enabledDays.length === 5 && enabledDays.join(',') === 'mon,tue,wed,thu,fri';
    const isEveryDay = enabledDays.length === 7;
    if (isMonFri && sameHours) {
      summary = `Mon–Fri ${first.start}–${first.end}`;
    } else if (isEveryDay && sameHours) {
      summary = `Daily ${first.start}–${first.end}`;
    } else if (sameHours) {
      summary = `${enabledDays.map(k => WH_DAY_LABELS[k]).join(', ')} ${first.start}–${first.end}`;
    } else {
      summary = `${enabledDays.map(k => WH_DAY_LABELS[k]).join(', ')} (Custom)`;
    }
  }
  const muted = Boolean(status && status.muted);
  const stateBadge = muted
    ? '<span class="inline-block mt-0.5 px-1.5 py-0.5 rounded bg-amber-950 text-amber-300 border border-amber-700/60 text-[9px]">🌙 Muted Now</span>'
    : '<span class="inline-block mt-0.5 px-1.5 py-0.5 rounded bg-emerald-950 text-emerald-300 border border-emerald-700/60 text-[9px]">🟢 On Shift</span>';
  return `<div class="text-slate-200 text-[11px] leading-tight">${escapeHtml(summary)}</div><div>${stateBadge}</div>`;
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
  localStorage.setItem(COLLAPSED_STORAGE_KEY, JSON.stringify(state));
  applySectionState(key, next);
}

function setAllSections(collapse) {
  const state = {};
  SECTION_KEYS.forEach(k => {
    state[k] = collapse;
    applySectionState(k, collapse);
  });
  localStorage.setItem(COLLAPSED_STORAGE_KEY, JSON.stringify(state));
  if (typeof setAllXcitiumGroups === 'function') {
    setAllXcitiumGroups(collapse);
  }
}

function restoreCollapsedSections() {
  const state = getCollapsedState();
  SECTION_KEYS.forEach(k => applySectionState(k, Boolean(state[k])));
}

function jumpToSection(key) {
  const state = getCollapsedState();
  if (state[key]) {
    state[key] = false;
    localStorage.setItem(COLLAPSED_STORAGE_KEY, JSON.stringify(state));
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
  applyRoleUi(data.role || 'staff');
  if (typeof window.applyWorkHoursStatus === 'function' && data.work_hours_status) {
    window.applyWorkHoursStatus(data.work_hours_status);
  }
  document.getElementById('login-screen').classList.add('hidden');
  document.getElementById('main-app').classList.remove('hidden');
  await loadDashboard();
}

async function logout() {
  await apiFetch('/api/auth/logout', { method: 'POST' });
  location.reload();
}

async function loadDashboard() {
  restoreCollapsedSections();
  let res;
  try {
    res = await apiFetch('/api/dashboard');
  } catch (e) {
    return;
  }
  const data = await res.json();
  CSRF_TOKEN = data.csrf_token;
  CURRENT_USER = data.current_user || '';
  CURRENT_DISPLAY_NAME = data.current_display_name || CURRENT_USER;
  applyRoleUi(data.current_role || 'staff');
  if (typeof window.applyWorkHoursStatus === 'function' && data.work_hours_status) {
    window.applyWorkHoursStatus(data.work_hours_status);
  }

  document.getElementById('login-screen').classList.add('hidden');
  document.getElementById('main-app').classList.remove('hidden');
  renderCurrentUserBadge();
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

  WHMCS_LOGS = data.whmcs_logs || [];
  document.getElementById('nav-count-logs').textContent = WHMCS_LOGS.length;
  renderWhmcsLogs();

  SITES_CACHE = data.sites || [];
  PACKAGES_20I = data.packages_20i || [];
  render20iPackages();

  SERVERS_CACHE = data.servers || [];
  renderServers();
  renderSites();

  await Promise.allSettled([
    loadRustDeskDevices(),
    loadUnifiOverview(),
    loadXcitiumOverview(),
    loadServiceStatus(),
    loadUptimeOverview(),
    pollWhatsAppSync(true)
  ]);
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
  if (CURRENT_ROLE !== 'full') return showToast('Full access required to manage users.', true);
  document.getElementById('totp-setup-box').classList.add('hidden');
  document.getElementById('admin-reset-pass-box')?.classList.add('hidden');
  document.getElementById('admin-work-hours-box')?.classList.add('hidden');
  await loadUsersList();
  openModal('modal-users');
}

async function loadUsersList() {
  const res = await apiFetch('/api/users');
  if (!res.ok) return showToast('Failed to load users.', true);
  const users = await res.json();
  USERS_CACHE = users;
  document.getElementById('users-tbody').innerHTML = users.map(u => {
    const isSelf = u.username === CURRENT_USER;
    const role = u.role || 'staff';
    const dispVal = u.display_name || '';
    const shownLabel = dispVal || u.username;
    return `
      <tr>
        <td class="p-2.5">
          <div class="flex items-center gap-1.5">
            <input id="user-disp-${Number(u.id)}" value="${escapeHtml(dispVal)}" placeholder="${escapeHtml(u.username)}" maxlength="80" onkeydown="if(event.key==='Enter'){event.preventDefault();updateUserDisplayName(${Number(u.id)}, decodeURIComponent('${safeJsArg(u.username)}'));}" class="w-32 sm:w-40 bg-slate-950 border border-slate-700 rounded px-2 py-1 text-[11px] text-white">
            <button type="button" onclick="updateUserDisplayName(${Number(u.id)}, decodeURIComponent('${safeJsArg(u.username)}'))" class="px-2 py-1 bg-blue-700 hover:bg-blue-600 text-white rounded text-[10px] font-semibold">Save</button>
          </div>
          <div class="text-[10px] text-slate-500 mt-0.5 font-mono">Login: ${escapeHtml(u.username)}</div>
        </td>
        <td class="p-2.5">
          <select onchange="updateUserRole(${Number(u.id)}, this.value)" ${isSelf ? 'disabled title="Cannot change your own role"' : ''} class="bg-slate-950 border border-slate-700 rounded px-2 py-1 text-[11px] text-white ${isSelf ? 'opacity-60 cursor-not-allowed' : ''}">
            <option value="full" ${role === 'full' ? 'selected' : ''}>Full</option>
            <option value="mid" ${role === 'mid' ? 'selected' : ''}>Mid</option>
            <option value="staff" ${role === 'staff' ? 'selected' : ''}>Staff</option>
          </select>
        </td>
        <td class="p-2.5">
          <span class="px-2 py-0.5 rounded text-[11px] ${u.totp_enabled ? 'bg-emerald-950 text-emerald-400 border border-emerald-700' : 'bg-slate-800 text-slate-400'}">
            ${u.totp_enabled ? '2FA Active' : 'Password Only'}
          </span>
        </td>
        <td class="p-2.5">
          ${formatWorkHoursCell(u.work_hours, u.work_hours_status)}
        </td>
        <td class="p-2.5 text-right space-x-1 whitespace-nowrap">
          <button type="button" onclick="openAdminWorkHours(${Number(u.id)})" class="px-2 py-1 bg-sky-900/70 hover:bg-sky-700 text-sky-200 rounded">🕒 Hours</button>
          <button type="button" onclick="openAdminResetPassword(${Number(u.id)}, decodeURIComponent('${safeJsArg(u.username)}'), decodeURIComponent('${safeJsArg(shownLabel)}'))" class="px-2 py-1 bg-amber-900/70 hover:bg-amber-700 text-amber-200 rounded">🔑 Password</button>
          <button type="button" onclick="toggle2FA(${Number(u.id)})" class="px-2 py-1 bg-slate-800 hover:bg-slate-700 text-slate-200 rounded">
            ${u.totp_enabled ? 'Disable 2FA' : 'Enable 2FA'}
          </button>
          <button type="button" onclick="deleteUser(${Number(u.id)})" class="px-2 py-1 bg-rose-950 hover:bg-rose-800 text-rose-300 rounded">Delete</button>
        </td>
      </tr>
    `;
  }).join('');
}

function openAdminWorkHours(uid) {
  const user = USERS_CACHE.find(u => Number(u.id) === Number(uid));
  const box = document.getElementById('admin-work-hours-box');
  if (!user || !box) return;

  closeAdminResetPassword();
  const wh = user.work_hours || { enabled: false, timezone: 'Europe/London', days: {} };
  const days = wh.days || {};

  document.getElementById('wh-user-id').value = String(user.id);
  document.getElementById('wh-user-username').value = user.username || '';
  document.getElementById('wh-user-label').textContent = user.display_name
    ? `${user.display_name} (${user.username})`
    : user.username;
  document.getElementById('wh-enabled').checked = Boolean(wh.enabled);

  const tzSel = document.getElementById('wh-timezone');
  const tzVal = wh.timezone || 'Europe/London';
  if (!Array.from(tzSel.options).some(o => o.value === tzVal)) {
    const opt = document.createElement('option');
    opt.value = tzVal;
    opt.textContent = tzVal;
    tzSel.appendChild(opt);
  }
  tzSel.value = tzVal;

  WH_DAY_KEYS.forEach(k => {
    const d = days[k] || { enabled: k !== 'sat' && k !== 'sun', start: '09:00', end: '17:30' };
    const enEl = document.getElementById(`wh-day-${k}-en`);
    const stEl = document.getElementById(`wh-day-${k}-start`);
    const edEl = document.getElementById(`wh-day-${k}-end`);
    if (enEl) enEl.checked = Boolean(d.enabled);
    if (stEl) stEl.value = d.start || '09:00';
    if (edEl) edEl.value = d.end || '17:30';
  });

  toggleWorkHoursDaysVisual();
  box.classList.remove('hidden');
  box.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
}

function closeAdminWorkHours() {
  document.getElementById('admin-work-hours-box')?.classList.add('hidden');
}

function toggleWorkHoursDaysVisual() {
  const enabled = Boolean(document.getElementById('wh-enabled')?.checked);
  const grid = document.getElementById('wh-days-grid');
  if (grid) {
    grid.classList.toggle('opacity-50', !enabled);
  }
}

function applyWorkHoursPreset(preset) {
  const enMaster = document.getElementById('wh-enabled');
  if (preset === 'always') {
    if (enMaster) enMaster.checked = false;
    toggleWorkHoursDaysVisual();
    return;
  }
  if (enMaster) enMaster.checked = true;
  WH_DAY_KEYS.forEach(k => {
    const isWeekend = k === 'sat' || k === 'sun';
    const enEl = document.getElementById(`wh-day-${k}-en`);
    const stEl = document.getElementById(`wh-day-${k}-start`);
    const edEl = document.getElementById(`wh-day-${k}-end`);
    if (preset === 'weekday95') {
      if (enEl) enEl.checked = !isWeekend;
      if (stEl) stEl.value = '09:00';
      if (edEl) edEl.value = '17:30';
    } else if (preset === 'weekday85') {
      if (enEl) enEl.checked = !isWeekend;
      if (stEl) stEl.value = '08:30';
      if (edEl) edEl.value = '17:00';
    } else if (preset === 'everyday') {
      if (enEl) enEl.checked = true;
      if (stEl) stEl.value = '09:00';
      if (edEl) edEl.value = '17:30';
    }
  });
  toggleWorkHoursDaysVisual();
}

async function submitAdminWorkHours(e) {
  e.preventDefault();
  const uid = Number(document.getElementById('wh-user-id').value);
  const uname = document.getElementById('wh-user-username').value;
  const label = document.getElementById('wh-user-label').textContent;

  const days = {};
  WH_DAY_KEYS.forEach(k => {
    days[k] = {
      enabled: Boolean(document.getElementById(`wh-day-${k}-en`)?.checked),
      start: document.getElementById(`wh-day-${k}-start`)?.value || '09:00',
      end: document.getElementById(`wh-day-${k}-end`)?.value || '17:30'
    };
  });

  const payload = {
    enabled: Boolean(document.getElementById('wh-enabled')?.checked),
    timezone: document.getElementById('wh-timezone')?.value || 'Europe/London',
    days
  };

  const res = await apiFetch(`/api/users/${uid}/working-hours`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload)
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    return showToast(data.detail || 'Failed to save working hours.', true);
  }

  if (uname === CURRENT_USER && typeof window.applyWorkHoursStatus === 'function' && data.work_hours_status) {
    window.applyWorkHoursStatus(data.work_hours_status);
  }
  closeAdminWorkHours();
  showToast(`Working hours saved for ${label}.`);
  await loadUsersList();
}

async function updateUserDisplayName(uid, username) {
  const inp = document.getElementById(`user-disp-${uid}`);
  if (!inp) return;
  const newDisplay = inp.value.trim();
  const res = await apiFetch(`/api/users/${uid}/display-name`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ display_name: newDisplay })
  });
  if (res.ok) {
    if (username === CURRENT_USER) {
      CURRENT_DISPLAY_NAME = newDisplay || CURRENT_USER;
      renderCurrentUserBadge();
    }
    showToast(`Display name updated for ${username}.`);
    await loadUsersList();
  } else {
    const d = await res.json().catch(() => ({}));
    showToast(d.detail || 'Failed to update display name.', true);
  }
}

function openAdminResetPassword(uid, username, displayName) {
  closeAdminWorkHours();
  const box = document.getElementById('admin-reset-pass-box');
  if (!box) return;
  document.getElementById('reset-user-id').value = String(uid);
  document.getElementById('reset-user-label').textContent = displayName && displayName !== username
    ? `${displayName} (${username})`
    : username;
  document.getElementById('admin-reset-p1').value = '';
  document.getElementById('admin-reset-p2').value = '';
  const errEl = document.getElementById('admin-reset-err');
  if (errEl) {
    errEl.textContent = '';
    errEl.classList.add('hidden');
  }
  box.classList.remove('hidden');
  box.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  setTimeout(() => document.getElementById('admin-reset-p1')?.focus(), 40);
}

function closeAdminResetPassword() {
  document.getElementById('admin-reset-pass-box')?.classList.add('hidden');
}

async function submitAdminResetPassword(e) {
  e.preventDefault();
  const uid = Number(document.getElementById('reset-user-id').value);
  const label = document.getElementById('reset-user-label').textContent;
  const p1 = document.getElementById('admin-reset-p1').value;
  const p2 = document.getElementById('admin-reset-p2').value;
  const errEl = document.getElementById('admin-reset-err');

  errEl.classList.add('hidden');
  if (p1.length < 10) {
    errEl.textContent = 'Password must be at least 10 characters.';
    errEl.classList.remove('hidden');
    return;
  }
  if (p1 !== p2) {
    errEl.textContent = 'Passwords do not match.';
    errEl.classList.remove('hidden');
    return;
  }

  const res = await apiFetch(`/api/users/${uid}/password`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ new_password: p1 })
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    errEl.textContent = data.detail || 'Failed to reset password.';
    errEl.classList.remove('hidden');
    return;
  }
  closeAdminResetPassword();
  showToast(data.sessions_revoked
    ? `Password updated for ${label} and existing sessions signed out.`
    : `Password updated for ${label}.`);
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
}

function showTotpQr(secret, uri) {
  const box = document.getElementById('totp-setup-box');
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
  box.classList.remove('hidden');
}

async function submitNewUser(e) {
  e.preventDefault();
  const res = await apiFetch('/api/users', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      username: document.getElementById('new-user-name').value,
      display_name: document.getElementById('new-user-display')?.value || '',
      password: document.getElementById('new-user-pass').value,
      role: document.getElementById('new-user-role')?.value || 'staff',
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
  if (!res.ok) {
    const d = await res.json().catch(() => ({}));
    return showToast(d.detail || 'Failed to save settings', true);
  }
  document.getElementById('cfg-gemini-key').value = '';
  document.getElementById('cfg-20i-key').value = '';
  document.getElementById('cfg-mesh-key').value = '';
  closeModal('modal-settings');
  showToast('Settings saved.');
  await loadDashboard();
}

restoreCollapsedSections();

const SIDEBAR_TOOLS_STORAGE_KEY = 'monster_ops_sidebar_tools_open_v1';

function applySidebarToolsState(isOpen) {
  const list = document.getElementById('sidebar-tools-list');
  const chev = document.getElementById('chev-sidebar-tools');
  if (!list || !chev) return;
  list.classList.toggle('hidden', !isOpen);
  chev.textContent = isOpen ? '▼' : '▶';
}

function toggleSidebarTools() {
  const list = document.getElementById('sidebar-tools-list');
  if (!list) return;
  const nextOpen = list.classList.contains('hidden');
  localStorage.setItem(SIDEBAR_TOOLS_STORAGE_KEY, nextOpen ? '1' : '0');
  applySidebarToolsState(nextOpen);
}

function restoreSidebarToolsState() {
  const isOpen = localStorage.getItem(SIDEBAR_TOOLS_STORAGE_KEY) === '1';
  applySidebarToolsState(isOpen);
}

function toggleSettingsMenu(e) {
  if (e) e.stopPropagation();
  const menu = document.getElementById('hdr-settings-menu');
  const btn = document.getElementById('hdr-settings-toggle');
  if (!menu) return;
  const opening = menu.classList.contains('hidden');
  menu.classList.toggle('hidden', !opening);
  if (btn) btn.setAttribute('aria-expanded', opening ? 'true' : 'false');
}

function closeSettingsMenu() {
  const menu = document.getElementById('hdr-settings-menu');
  const btn = document.getElementById('hdr-settings-toggle');
  if (menu) menu.classList.add('hidden');
  if (btn) btn.setAttribute('aria-expanded', 'false');
}

document.addEventListener('click', (e) => {
  const wrap = document.getElementById('hdr-settings-wrap');
  if (wrap && !wrap.contains(e.target)) {
    closeSettingsMenu();
  }
});

document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') closeSettingsMenu();
});

restoreSidebarToolsState();
