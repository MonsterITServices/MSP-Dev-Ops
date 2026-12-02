<<<<<<< HEAD
let UNIFI_DATA = { configured: false, unifi_configured: false, omada_configured: false, hosts: [], sites: [], devices: [], stats: {} };
let UNIFI_METRICS = { by_host: {}, by_site: {} };
let UNIFI_TAB = 'hosts';
let UNIFI_DEVICE_HOST = 'ALL';
let UNIFI_VENDOR_FILTER = 'all'; // 'all' | 'unifi' | 'omada'
=======
let UNIFI_DATA = { configured: false, hosts: [], sites: [], devices: [], stats: {} };
let UNIFI_METRICS = { by_host: {}, by_site: {} };
let UNIFI_TAB = 'hosts';
let UNIFI_DEVICE_HOST = 'ALL';
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a

async function loadUnifiOverview() {
  try {
    const [resOv, resMet] = await Promise.all([
      apiFetch('/api/unifi/overview'),
      apiFetch('/api/unifi/metrics')
    ]);
    if (!resOv.ok) return;
    UNIFI_DATA = await resOv.json();
    if (resMet.ok) {
      const mData = await resMet.json();
      UNIFI_METRICS = {
        by_host: mData.by_host || {},
        by_site: mData.by_site || {}
      };
    }
    const st = UNIFI_DATA.stats || {};
<<<<<<< HEAD
    const navCount = document.getElementById('nav-count-unifi');
    const summaryEl = document.getElementById('unifi-summary');
    if (navCount) {
      navCount.textContent = UNIFI_DATA.configured ? `${st.online_hosts || 0}/${st.total_hosts || 0}` : 'Setup';
    }
    if (summaryEl) {
      summaryEl.textContent = UNIFI_DATA.configured
        ? `(${st.online_hosts}/${st.total_hosts} controllers • ${st.online_devices}/${st.total_devices} devices${st.updates_available ? ` • ${st.updates_available} FW updates` : ''})`
        : '(API keys not configured)';
    }
=======
    document.getElementById('nav-count-unifi').textContent = UNIFI_DATA.configured ? `${st.online_hosts || 0}/${st.total_hosts || 0}` : 'Setup';
    document.getElementById('unifi-summary').textContent = UNIFI_DATA.configured
      ? `(${st.online_hosts}/${st.total_hosts} consoles • ${st.online_devices}/${st.total_devices} devices${st.updates_available ? ` • ${st.updates_available} FW updates` : ''})`
      : '(API key not configured)';
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
    renderUnifiView();
  } catch (e) {}
}

function setUnifiTab(tab) {
  UNIFI_TAB = tab;
  ['hosts', 'sites', 'devices'].forEach(t => {
    const el = document.getElementById(`utab-${t}`);
    if (el) el.className = t === tab
      ? 'px-2.5 py-1 rounded bg-sky-600 text-white font-semibold'
      : 'px-2.5 py-1 rounded bg-slate-900 text-slate-300 border border-slate-800 hover:bg-slate-800';
  });
  renderUnifiView();
}

<<<<<<< HEAD
function setUnifiVendorFilter(vendor) {
  UNIFI_VENDOR_FILTER = vendor;
  UNIFI_DEVICE_HOST = 'ALL';
  renderUnifiView();
}

=======
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
function setUnifiDeviceHost(hostId) {
  UNIFI_DEVICE_HOST = hostId;
  renderUnifiView();
}

function viewUnifiConsoleDevices(hostId) {
  UNIFI_DEVICE_HOST = hostId;
  setUnifiTab('devices');
}

async function submitUnifiKey(e) {
  e.preventDefault();
  const key = document.getElementById('cfg-unifi-key').value.trim();
  const res = await apiFetch('/api/unifi/config', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ api_key: key })
  });
  if (res.ok) {
    document.getElementById('cfg-unifi-key').value = '';
    closeModal('modal-unifi-key');
    showToast('UniFi API Key saved.');
    await loadUnifiOverview();
  } else {
    const d = await res.json();
    showToast(d.detail || 'Failed to save UniFi API key', true);
  }
}

<<<<<<< HEAD
// --- TP-LINK OMADA CONTROLLER MANAGER MODAL ---
function toggleOmadaModeFields() {
  const mode = document.getElementById('omada-mode')?.value || 'cloud_account';
  const idRow = document.getElementById('omada-id-wrap');
  const idInput = document.getElementById('omada-id');
  const hint = document.getElementById('omada-mode-hint');
  if (idRow) idRow.classList.toggle('hidden', mode === 'cloud_account');
  if (idInput) idInput.required = (mode !== 'cloud_account');
  if (hint) {
    hint.innerHTML = mode === 'cloud_account'
      ? `In <strong>Omada Cloud Portal (omada.tplinkcloud.com)</strong> → click your profile / <strong>Open API</strong> (Account-Level) → <strong>Add Credential</strong> → choose <strong>API Key</strong> mode, select all organizations, and paste the <code>AK-...</code> key below.`
      : `For a single Cloud-Based Controller or a directly reachable On-Premise URL (e.g. DDNS/Tunnel, <em>not</em> a private 192.168.x.x IP), paste its Interface Access Address, Omada ID, and Client ID/Secret or API Key below.`;
  }
}

function ensureOmadaModalDom() {
  if (document.getElementById('modal-omada-config')) return;
  const el = document.createElement('div');
  el.id = 'modal-omada-config';
  el.className = 'fixed inset-0 modal-bg hidden items-center justify-center z-50 p-4';
  el.innerHTML = `
    <div class="card max-w-2xl w-full p-6 max-h-[92vh] overflow-y-auto">
      <div class="flex items-center justify-between mb-3">
        <h3 class="text-lg font-bold text-white">🌐 TP-Link Omada Cloud & Site Controllers</h3>
        <button onclick="closeModal('modal-omada-config')" class="text-slate-400 hover:text-white">✕</button>
      </div>

      <div class="mb-5">
        <div class="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-2">Connected Omada Controllers</div>
        <div id="omada-controllers-list" class="space-y-2 text-xs"></div>
      </div>

      <form onsubmit="submitOmadaController(event)" class="bg-slate-900/80 border border-slate-800 rounded p-4 space-y-3 text-xs">
        <div class="font-bold text-teal-400 uppercase tracking-wider text-[11px]">+ Add Omada Cloud Account or Controller</div>

        <div>
          <label class="block text-slate-400 mb-1">Connection Mode *</label>
          <select id="omada-mode" onchange="toggleOmadaModeFields()" class="w-full bg-slate-950 border border-slate-700 rounded px-2.5 py-1.5 text-white">
            <option value="cloud_account" selected>Omada Cloud Account — Auto-Sync All Cloud & Linked On-Prem Controllers (Recommended)</option>
            <option value="organization">Single Controller — Cloud-Based or Reachable On-Premise URL</option>
          </select>
        </div>

        <p id="omada-mode-hint" class="text-[11px] text-slate-400 leading-relaxed bg-slate-950/60 border border-slate-800 rounded p-2.5"></p>

        <div class="grid grid-cols-1 md:grid-cols-2 gap-3">
          <div>
            <label class="block text-slate-400 mb-1">Label *</label>
            <input id="omada-label" required placeholder="e.g. Monster IT Omada Cloud" class="w-full bg-slate-950 border border-slate-700 rounded px-2.5 py-1.5 text-white">
          </div>
          <div>
            <label class="block text-slate-400 mb-1">Open API Base URL *</label>
            <input id="omada-base-url" required value="https://euw1-omada-northbound.tplinkcloud.com" class="w-full bg-slate-950 border border-slate-700 rounded px-2.5 py-1.5 text-white font-mono">
          </div>
        </div>

        <div class="grid grid-cols-1 md:grid-cols-2 gap-3">
          <div id="omada-id-wrap" class="hidden">
            <label class="block text-slate-400 mb-1">Omada ID (<code>omadacId</code>) *</label>
            <input id="omada-id" placeholder="Paste 32-char Omada ID" class="w-full bg-slate-950 border border-slate-700 rounded px-2.5 py-1.5 text-white font-mono">
          </div>
          <div>
            <label class="block text-slate-400 mb-1">Portal Launch URL</label>
            <input id="omada-portal-url" value="https://omada.tplinkcloud.com" class="w-full bg-slate-950 border border-slate-700 rounded px-2.5 py-1.5 text-white">
          </div>
        </div>

        <div>
          <label class="block text-teal-300 font-semibold mb-1">Static API Key (<code>AK-...</code>) — Recommended</label>
          <input id="omada-api-key" type="password" placeholder="Paste AK-... API Key (leave blank if using Client ID & Secret below)" class="w-full bg-slate-950 border border-teal-800/70 rounded px-2.5 py-1.5 text-white font-mono">
        </div>

        <div class="grid grid-cols-1 md:grid-cols-2 gap-3">
          <div>
            <label class="block text-slate-400 mb-1">OR Client ID (OAuth Client Mode)</label>
            <input id="omada-client-id" placeholder="Paste Client ID" class="w-full bg-slate-950 border border-slate-700 rounded px-2.5 py-1.5 text-white font-mono">
          </div>
          <div>
            <label class="block text-slate-400 mb-1">OR Client Secret (OAuth Client Mode)</label>
            <input id="omada-client-secret" type="password" placeholder="Paste Client Secret" class="w-full bg-slate-950 border border-slate-700 rounded px-2.5 py-1.5 text-white font-mono">
          </div>
        </div>

        <label class="flex items-center gap-2 text-slate-300 cursor-pointer">
          <input type="checkbox" id="omada-verify-ssl" checked> Verify SSL Certificate (uncheck only for self-signed on-prem HTTPS)
        </label>

        <div class="flex justify-end gap-2 pt-2">
          <button type="button" onclick="closeModal('modal-omada-config')" class="px-4 py-2 bg-slate-800 rounded text-slate-300">Close</button>
          <button type="submit" id="btn-save-omada" class="px-4 py-2 bg-teal-600 hover:bg-teal-500 text-white font-semibold rounded">Add Controller</button>
        </div>
      </form>
    </div>
  `;
  document.body.appendChild(el);
  toggleOmadaModeFields();
}

async function openOmadaConfigModal() {
  ensureOmadaModalDom();
  toggleOmadaModeFields();
  openModal('modal-omada-config');
  await loadOmadaControllersList();
}

async function loadOmadaControllersList() {
  const listEl = document.getElementById('omada-controllers-list');
  if (!listEl) return;
  listEl.innerHTML = `<div class="text-slate-500">Loading controllers...</div>`;
  try {
    const res = await apiFetch('/api/omada/controllers');
    if (!res.ok) return;
    const data = await res.json();
    const rows = data.controllers || [];
    if (!rows.length) {
      listEl.innerHTML = `<div class="p-3 rounded bg-slate-900/60 border border-slate-800 text-slate-500">No TP-Link Omada controllers added yet. Use the form below to connect your Omada Cloud account.</div>`;
      return;
    }
    listEl.innerHTML = rows.map(c => `
      <div class="p-2.5 rounded bg-slate-900 border border-slate-800 flex flex-wrap items-center justify-between gap-2">
        <div class="min-w-0">
          <div class="font-bold text-white truncate">${escapeHtml(c.label)}</div>
          <div class="text-[11px] text-slate-400 font-mono truncate">${c.controller_mode === 'cloud_account' ? 'Cloud Account (All Orgs)' : `ID: ${escapeHtml(c.omadac_id)}`} • ${escapeHtml(c.base_url)}</div>
        </div>
        <div class="flex items-center gap-2 shrink-0">
          <span class="px-1.5 py-0.5 rounded bg-teal-950 text-teal-300 border border-teal-800/60 text-[10px] uppercase">${c.auth_mode === 'api_key' ? 'API Key' : 'OAuth2'}</span>
          <button onclick="deleteOmadaController(${Number(c.id)}, decodeURIComponent('${safeJsArg(c.label)}'))" class="px-2 py-1 bg-rose-950/80 hover:bg-rose-700 text-rose-300 rounded">Remove</button>
        </div>
      </div>
    `).join('');
  } catch (e) {
    listEl.innerHTML = `<div class="text-rose-400">Failed to load Omada controllers.</div>`;
  }
}

async function submitOmadaController(e) {
  e.preventDefault();
  const btn = document.getElementById('btn-save-omada');
  btn.disabled = true;
  btn.textContent = 'Saving...';
  try {
    const res = await apiFetch('/api/omada/controllers', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        label: document.getElementById('omada-label').value.trim(),
        controller_mode: document.getElementById('omada-mode').value,
        base_url: document.getElementById('omada-base-url').value.trim(),
        omadac_id: document.getElementById('omada-id').value.trim(),
        client_id: document.getElementById('omada-client-id').value.trim(),
        client_secret: document.getElementById('omada-client-secret').value.trim(),
        api_key: document.getElementById('omada-api-key').value.trim(),
        portal_url: document.getElementById('omada-portal-url').value.trim(),
        verify_ssl: document.getElementById('omada-verify-ssl').checked
      })
    });
    const d = await res.json();
    if (res.ok) {
      document.getElementById('omada-label').value = '';
      document.getElementById('omada-id').value = '';
      document.getElementById('omada-client-id').value = '';
      document.getElementById('omada-client-secret').value = '';
      document.getElementById('omada-api-key').value = '';
      showToast('TP-Link Omada added — syncing organizations & devices...');
      await loadOmadaControllersList();
      await loadUnifiOverview();
    } else {
      showToast(d.detail || 'Failed to add Omada controller', true);
    }
  } finally {
    btn.disabled = false;
    btn.textContent = 'Add Controller';
  }
}

async function deleteOmadaController(ctrlId, label) {
  if (!confirm(`Remove TP-Link Omada entry "${label}"?`)) return;
  const res = await apiFetch(`/api/omada/controllers/${ctrlId}`, { method: 'DELETE' });
  if (res.ok) {
    showToast(`Removed ${label}.`);
    await loadOmadaControllersList();
    await loadUnifiOverview();
  }
}

function vendorBadgeHtml(vendor) {
  if (vendor === 'omada') {
    return `<span class="px-1.5 py-0.5 rounded bg-teal-950/90 text-teal-300 border border-teal-700/60 text-[9px] font-bold uppercase shrink-0">Omada</span>`;
  }
  return `<span class="px-1.5 py-0.5 rounded bg-sky-950/90 text-sky-300 border border-sky-700/60 text-[9px] font-bold uppercase shrink-0">UniFi</span>`;
}

=======
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
function buildUnifiSparkline(points) {
  if (!points || points.length < 2) {
    return `<div class="bg-slate-950/70 border border-slate-800/80 rounded p-2 text-[10px] text-slate-500 text-center">No 4h WAN telemetry reported</div>`;
  }

  const w = 240;
  const h = 44;
  const pad = 3;

  const hasRealTraffic = points.some(p => (p.dl_mbps || 0) > 0 || (p.ul_mbps || 0) > 0);
  const vals = points.map(p => (hasRealTraffic ? (p.dl_mbps || 0) : (p.lat || 0)));
  const maxVal = Math.max(...vals, 1);

  const stepX = (w - pad * 2) / Math.max(points.length - 1, 1);
  const coords = points.map((p, i) => {
    const v = hasRealTraffic ? (p.dl_mbps || 0) : (p.lat || 0);
    const x = pad + i * stepX;
    const y = h - pad - ((v / maxVal) * (h - pad * 2));
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  });

  const lineColor = hasRealTraffic ? '#10b981' : '#38bdf8';
  const fillColor = hasRealTraffic ? 'rgba(16,185,129,0.18)' : 'rgba(56,189,248,0.18)';
  const areaCoords = `${pad},${h - pad} ${coords.join(' ')} ${(pad + (points.length - 1) * stepX).toFixed(1)},${h - pad}`;

  const issueBars = points.map((p, i) => {
    if (!p.down && !(p.loss > 0)) return '';
    const x = (pad + i * stepX).toFixed(1);
    const barColor = p.down ? 'rgba(244,63,94,0.75)' : 'rgba(245,158,11,0.55)';
    return `<rect x="${x}" y="0" width="3" height="${h}" fill="${barColor}" />`;
  }).join('');

  const last = points[points.length - 1];
  const dropsCount = points.filter(p => p.down).length;
  const lossCount = points.filter(p => (p.loss || 0) > 0).length;
  const latVals = points.map(p => p.max_lat ?? p.lat).filter(v => v !== null && v !== undefined);
  const peakLat = latVals.length ? Math.max(...latVals) : null;
  const curLat = last.lat !== null && last.lat !== undefined ? `${last.lat}ms` : '-';

  let issueBadge = '';
  if (dropsCount > 0) issueBadge = ` • <strong class="text-rose-400">${dropsCount} drop${dropsCount > 1 ? 's' : ''}</strong>`;
  else if (lossCount > 0) issueBadge = ` • <strong class="text-amber-400">${lossCount} loss</strong>`;

  const topRight = hasRealTraffic
    ? `<span class="text-emerald-400 font-mono">↓${last.dl_mbps ?? 0} / ↑${last.ul_mbps ?? 0} Mbps</span>`
    : `<span class="text-sky-400 font-mono">${curLat}${peakLat !== null ? ` (pk ${peakLat}ms)` : ''}</span>`;

  return `
    <div class="bg-slate-950/80 border border-slate-800 rounded p-2">
      <div class="flex items-center justify-between text-[10px] mb-1">
        <span class="text-slate-400">${hasRealTraffic ? '4h WAN Traffic' : '4h WAN Latency'}${issueBadge}</span>
        ${topRight}
      </div>
      <svg viewBox="0 0 ${w} ${h}" class="w-full h-11 overflow-visible">
        ${issueBars}
        <polygon points="${areaCoords}" fill="${fillColor}" />
        <polyline points="${coords.join(' ')}" fill="none" stroke="${lineColor}" stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round" />
      </svg>
    </div>
  `;
}

<<<<<<< HEAD
function buildOmadaHostSummary(h) {
  const total = Number(h.device_count || 0);
  const online = Number(h.online_devices || 0);
  const offline = Math.max(0, total - online);
  return `
    <div class="grid grid-cols-3 gap-1.5 text-center bg-slate-950/70 border border-slate-800/80 rounded p-2">
      <div><div class="text-[9px] text-slate-400">Sites</div><div class="font-bold text-white">${Number(h.site_count || 0)}</div></div>
      <div><div class="text-[9px] text-slate-400">Online</div><div class="font-bold text-emerald-400">${online}/${total}</div></div>
      <div><div class="text-[9px] text-slate-400">Offline</div><div class="font-bold ${offline > 0 ? 'text-rose-400' : 'text-slate-400'}">${offline}</div></div>
    </div>
  `;
}

=======
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
function renderUnifiDeviceCard(d) {
  return `
    <div class="card p-3 flex flex-col justify-between gap-1.5 text-xs">
      <div class="flex items-center justify-between gap-2">
        <div class="flex items-center gap-1.5 truncate">
          <span class="w-2 h-2 rounded-full shrink-0 ${d.online ? 'bg-emerald-500' : 'bg-rose-500'}"></span>
          <span class="font-bold text-white truncate" title="${escapeHtml(d.name)}">${escapeHtml(d.name)}</span>
        </div>
<<<<<<< HEAD
        <div class="flex items-center gap-1 shrink-0">
          ${vendorBadgeHtml(d.vendor)}
          <span class="px-1.5 py-0.5 rounded bg-slate-900 text-slate-300 border border-slate-800 text-[10px]">${escapeHtml(d.model)}</span>
        </div>
      </div>
      <div class="text-[11px] text-slate-400 font-mono truncate">${escapeHtml(d.ip)} • ${escapeHtml(d.mac)}</div>
      <div class="flex items-center justify-between pt-1.5 border-t border-slate-800 text-[11px]">
        <span class="text-slate-400 truncate">${escapeHtml(d.site_name ? `${d.site_name} • ${d.product_line || 'network'}` : (d.product_line || 'network'))}</span>
=======
        <span class="px-1.5 py-0.5 rounded bg-slate-900 text-slate-300 border border-slate-800 text-[10px] shrink-0">${escapeHtml(d.model)}</span>
      </div>
      <div class="text-[11px] text-slate-400 font-mono">${escapeHtml(d.ip)} • ${escapeHtml(d.mac)}</div>
      <div class="flex items-center justify-between pt-1.5 border-t border-slate-800 text-[11px]">
        <span class="text-slate-400 truncate">${escapeHtml(d.product_line || 'network')}</span>
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
        ${d.has_update
          ? `<span class="px-1.5 py-0.5 rounded bg-amber-950 text-amber-300 border border-amber-700 text-[10px] font-semibold">FW Update</span>`
          : `<span class="text-slate-500 font-mono">${escapeHtml(d.version)}</span>`}
      </div>
    </div>
  `;
}

<<<<<<< HEAD
function renderVendorFilterBar() {
  if (!UNIFI_DATA.unifi_configured || !UNIFI_DATA.omada_configured) return '';
  return `
    <div class="col-span-full flex flex-wrap items-center gap-1.5 text-[11px] pb-1">
      <span class="text-slate-500 mr-1">Vendor:</span>
      <button onclick="setUnifiVendorFilter('all')" class="px-2 py-0.5 rounded ${UNIFI_VENDOR_FILTER === 'all' ? 'bg-slate-700 text-white font-semibold' : 'bg-slate-900 text-slate-400 border border-slate-800 hover:bg-slate-800'}">All</button>
      <button onclick="setUnifiVendorFilter('unifi')" class="px-2 py-0.5 rounded ${UNIFI_VENDOR_FILTER === 'unifi' ? 'bg-sky-600 text-white font-semibold' : 'bg-slate-900 text-sky-300 border border-slate-800 hover:bg-slate-800'}">Ubiquiti UniFi</button>
      <button onclick="setUnifiVendorFilter('omada')" class="px-2 py-0.5 rounded ${UNIFI_VENDOR_FILTER === 'omada' ? 'bg-teal-600 text-white font-semibold' : 'bg-slate-900 text-teal-300 border border-slate-800 hover:bg-slate-800'}">TP-Link Omada</button>
    </div>
  `;
}

function renderUnifiView() {
  const grid = document.getElementById('unifi-grid');
  if (!UNIFI_DATA.configured) {
    grid.innerHTML = `
      <div class="col-span-full card p-4 text-xs text-slate-400 flex flex-wrap items-center justify-between gap-2">
        <span>Connect your Ubiquiti UniFi Site Manager API key and/or TP-Link Omada controllers to view client broadband, sites, and site devices here.</span>
        <div class="flex gap-2">
          <button onclick="openModal('modal-unifi-key')" class="px-3 py-1.5 bg-sky-600 hover:bg-sky-500 text-white font-semibold rounded">Configure UniFi API</button>
          <button onclick="openOmadaConfigModal()" class="px-3 py-1.5 bg-teal-600 hover:bg-teal-500 text-white font-semibold rounded">Configure TP-Link Omada</button>
        </div>
      </div>`;
=======
function renderUnifiView() {
  const grid = document.getElementById('unifi-grid');
  if (!UNIFI_DATA.configured) {
    grid.innerHTML = `<div class="col-span-full card p-4 text-xs text-slate-400 flex items-center justify-between"><span>Connect your Ubiquiti UniFi Site Manager API key to view all consoles, sites, WAN health, and devices.</span><button onclick="openModal('modal-unifi-key')" class="px-3 py-1.5 bg-sky-600 hover:bg-sky-500 text-white font-semibold rounded">Configure UniFi API</button></div>`;
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
    return;
  }

  const q = (document.getElementById('unifi-filter').value || '').toLowerCase();
<<<<<<< HEAD
  const matchVendor = (v) => UNIFI_VENDOR_FILTER === 'all' || (v || 'unifi') === UNIFI_VENDOR_FILTER;
  const vendorBar = renderVendorFilterBar();
  const allDevices = (UNIFI_DATA.devices || []).filter(d => matchVendor(d.vendor));

  if (UNIFI_TAB === 'hosts') {
    const rows = (UNIFI_DATA.hosts || []).filter(h =>
      matchVendor(h.vendor) && (
        (h.name || '').toLowerCase().includes(q) ||
        (h.model || '').toLowerCase().includes(q) ||
        (h.ip || '').toLowerCase().includes(q) ||
        (h.vendor || '').toLowerCase().includes(q)
      )
    );
    grid.innerHTML = vendorBar + (rows.length === 0 ? `<div class="col-span-full text-xs text-slate-500 italic py-4">No controllers found.</div>` : rows.map(h => {
      const devCount = (UNIFI_DATA.devices || []).filter(d => d.host_id === h.id).length;
      const isOmada = h.vendor === 'omada';
=======
  const allDevices = UNIFI_DATA.devices || [];

  if (UNIFI_TAB === 'hosts') {
    const rows = (UNIFI_DATA.hosts || []).filter(h =>
      (h.name || '').toLowerCase().includes(q) || (h.model || '').toLowerCase().includes(q) || (h.ip || '').toLowerCase().includes(q)
    );
    grid.innerHTML = rows.length === 0 ? `<div class="col-span-full text-xs text-slate-500 italic py-4">No UniFi consoles found.</div>` : rows.map(h => {
      const devCount = allDevices.filter(d => d.host_id === h.id).length;
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
      return `
      <div class="card p-3 flex flex-col justify-between gap-2 text-xs">
        <div class="space-y-2">
          <div>
            <div class="flex items-center justify-between gap-2 mb-1">
              <div class="flex items-center gap-1.5 truncate">
                <span class="w-2 h-2 rounded-full shrink-0 ${h.online ? 'bg-emerald-500' : 'bg-rose-500'}"></span>
                <span class="font-bold text-white truncate">${escapeHtml(h.name)}</span>
              </div>
<<<<<<< HEAD
              <div class="flex items-center gap-1 shrink-0">
                ${vendorBadgeHtml(h.vendor)}
                <span class="px-1.5 py-0.5 rounded bg-slate-900 text-slate-300 border border-slate-800 text-[10px]">${escapeHtml(h.model)}</span>
              </div>
            </div>
            <div class="text-[11px] text-slate-400 font-mono">IP: ${escapeHtml(h.ip)}</div>
            <div class="text-[11px] text-slate-400 mt-0.5">${isOmada ? 'Scope' : 'UniFi OS'}: <strong class="text-slate-200">${escapeHtml(h.firmware)}</strong></div>
          </div>
          ${isOmada ? buildOmadaHostSummary(h) : buildUnifiSparkline(UNIFI_METRICS.by_host[h.id])}
        </div>
        <div class="pt-2 border-t border-slate-800 flex items-center justify-between gap-1.5">
          <span class="text-[10px] uppercase tracking-wider truncate ${h.online ? 'text-emerald-400' : 'text-rose-400'}" title="${escapeHtml(h.state)}">${escapeHtml(h.state)}</span>
          <div class="flex items-center gap-1.5 shrink-0">
            <button onclick="viewUnifiConsoleDevices(decodeURIComponent('${safeJsArg(h.id)}'))" class="px-2 py-1 bg-slate-800 hover:bg-slate-700 text-slate-200 rounded border border-slate-700 font-semibold">Devices (${devCount})</button>
            <a href="${safeHref(h.console_url)}" target="_blank" rel="noopener noreferrer" class="px-2 py-1 ${isOmada ? 'bg-teal-600/20 text-teal-300 border-teal-600/40 hover:bg-teal-600' : 'bg-sky-600/20 text-sky-300 border-sky-600/40 hover:bg-sky-600'} border hover:text-white rounded font-semibold">Console ↗</a>
          </div>
        </div>
      </div>
    `}).join(''));
=======
              <span class="px-1.5 py-0.5 rounded bg-slate-900 text-sky-300 border border-slate-800 text-[10px]">${escapeHtml(h.model)}</span>
            </div>
            <div class="text-[11px] text-slate-400 font-mono">IP: ${escapeHtml(h.ip)}</div>
            <div class="text-[11px] text-slate-400 mt-0.5">UniFi OS: <strong class="text-slate-200">${escapeHtml(h.firmware)}</strong></div>
          </div>
          ${buildUnifiSparkline(UNIFI_METRICS.by_host[h.id])}
        </div>
        <div class="pt-2 border-t border-slate-800 flex items-center justify-between gap-1.5">
          <span class="text-[10px] uppercase tracking-wider ${h.online ? 'text-emerald-400' : 'text-rose-400'}">${escapeHtml(h.state)}</span>
          <div class="flex items-center gap-1.5">
            <button onclick="viewUnifiConsoleDevices('${escapeHtml(h.id)}')" class="px-2 py-1 bg-slate-800 hover:bg-slate-700 text-slate-200 rounded border border-slate-700 font-semibold">Devices (${devCount})</button>
            <a href="${escapeHtml(h.console_url)}" target="_blank" class="px-2 py-1 bg-sky-600/20 text-sky-300 border border-sky-600/40 hover:bg-sky-600 hover:text-white rounded font-semibold">Console ↗</a>
          </div>
        </div>
      </div>
    `}).join('');
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
    return;
  }

  if (UNIFI_TAB === 'sites') {
    const rows = (UNIFI_DATA.sites || []).filter(s =>
<<<<<<< HEAD
      matchVendor(s.vendor) && (
        (s.name || '').toLowerCase().includes(q) ||
        (s.host_name || '').toLowerCase().includes(q) ||
        (s.isp || '').toLowerCase().includes(q) ||
        (s.vendor || '').toLowerCase().includes(q)
      )
    );
    grid.innerHTML = vendorBar + (rows.length === 0 ? `<div class="col-span-full text-xs text-slate-500 italic py-4">No client sites found.</div>` : rows.map(s => {
      const isOmada = s.vendor === 'omada';
=======
      (s.name || '').toLowerCase().includes(q) || (s.host_name || '').toLowerCase().includes(q) || (s.isp || '').toLowerCase().includes(q)
    );
    grid.innerHTML = rows.length === 0 ? `<div class="col-span-full text-xs text-slate-500 italic py-4">No UniFi sites found.</div>` : rows.map(s => {
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
      const pts = UNIFI_METRICS.by_site[s.id] || UNIFI_METRICS.by_host[s.host_id];
      return `
      <div class="card p-3 flex flex-col justify-between gap-2 text-xs">
        <div class="space-y-2">
          <div>
            <div class="flex items-center justify-between gap-2 mb-1">
              <span class="font-bold text-white truncate">${escapeHtml(s.name)}</span>
<<<<<<< HEAD
              <div class="flex items-center gap-1 shrink-0">
                ${vendorBadgeHtml(s.vendor)}
                <span class="px-1.5 py-0.5 rounded bg-slate-900 text-slate-400 border border-slate-800 text-[10px] truncate max-w-[110px]">${escapeHtml(s.host_name)}</span>
              </div>
            </div>
            <div class="text-[11px] text-slate-400 mb-2">ISP / WAN: <strong class="text-slate-200">${escapeHtml(s.isp)}</strong></div>
=======
              <span class="px-1.5 py-0.5 rounded bg-slate-900 text-slate-400 border border-slate-800 text-[10px] truncate">${escapeHtml(s.host_name)}</span>
            </div>
            <div class="text-[11px] text-slate-400 mb-2">ISP: <strong class="text-slate-200">${escapeHtml(s.isp)}</strong></div>
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
            <div class="grid grid-cols-3 gap-1.5 text-center">
              <div class="bg-slate-900 p-1.5 rounded"><div class="text-[10px] text-slate-400">Devices</div><div class="font-bold text-white">${s.total_devices}</div></div>
              <div class="bg-slate-900 p-1.5 rounded"><div class="text-[10px] text-slate-400">Offline</div><div class="font-bold ${s.offline_devices > 0 ? 'text-rose-400' : 'text-emerald-400'}">${s.offline_devices}</div></div>
              <div class="bg-slate-900 p-1.5 rounded"><div class="text-[10px] text-slate-400">Clients</div><div class="font-bold text-sky-400">${(s.wifi_clients || 0) + (s.wired_clients || 0)}</div></div>
            </div>
          </div>
<<<<<<< HEAD
          ${isOmada ? '' : buildUnifiSparkline(pts)}
        </div>
        <div class="pt-2 border-t border-slate-800 flex items-center justify-between">
          <span class="text-[11px] ${s.critical_alerts > 0 ? 'text-rose-400 font-semibold' : 'text-slate-400'}">Alerts: ${s.critical_alerts}</span>
          <a href="${safeHref(s.console_url)}" target="_blank" rel="noopener noreferrer" class="px-2 py-1 ${isOmada ? 'bg-teal-600/20 text-teal-300 border-teal-600/40 hover:bg-teal-600' : 'bg-sky-600/20 text-sky-300 border-sky-600/40 hover:bg-sky-600'} border hover:text-white rounded font-semibold">Manage ↗</a>
        </div>
      </div>
    `}).join(''));
    return;
  }

  // DEVICES TAB: Filter pills + grouped per controller/client
=======
          ${buildUnifiSparkline(pts)}
        </div>
        <div class="pt-2 border-t border-slate-800 flex items-center justify-between">
          <span class="text-[11px] ${s.critical_alerts > 0 ? 'text-rose-400 font-semibold' : 'text-slate-400'}">Alerts: ${s.critical_alerts}</span>
          <a href="${escapeHtml(s.console_url)}" target="_blank" class="px-2 py-1 bg-sky-600/20 text-sky-300 border border-sky-600/40 hover:bg-sky-600 hover:text-white rounded font-semibold">Manage ↗</a>
        </div>
      </div>
    `}).join('');
    return;
  }

  // DEVICES TAB: Filter pills + grouped per console/customer
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
  const hostMap = {};
  (UNIFI_DATA.hosts || []).forEach(h => { hostMap[h.id] = h; });

  const consoleIds = [];
  allDevices.forEach(d => {
    if (!consoleIds.includes(d.host_id)) consoleIds.push(d.host_id);
  });

  if (UNIFI_DEVICE_HOST !== 'ALL' && !consoleIds.includes(UNIFI_DEVICE_HOST)) {
    UNIFI_DEVICE_HOST = 'ALL';
  }

  const pillsHtml = `
    <div class="col-span-full flex flex-wrap items-center gap-1.5 pb-1">
      <button onclick="setUnifiDeviceHost('ALL')" class="px-2.5 py-1 rounded text-xs font-medium ${UNIFI_DEVICE_HOST === 'ALL' ? 'bg-indigo-600 text-white' : 'bg-slate-900 text-slate-300 border border-slate-800 hover:bg-slate-800'}">
<<<<<<< HEAD
        All Controllers (${allDevices.length})
      </button>
      ${consoleIds.map(hid => {
        const hInfo = hostMap[hid] || {};
        const hName = hInfo.name || (allDevices.find(d => d.host_id === hid)?.host_name) || hid;
        const count = allDevices.filter(d => d.host_id === hid).length;
        const active = UNIFI_DEVICE_HOST === hid;
        return `<button onclick="setUnifiDeviceHost(decodeURIComponent('${safeJsArg(hid)}'))" class="px-2.5 py-1 rounded text-xs font-medium ${active ? 'bg-indigo-600 text-white' : 'bg-slate-900 text-slate-300 border border-slate-800 hover:bg-slate-800'}">${escapeHtml(hName)} (${count})</button>`;
=======
        All Consoles (${allDevices.length})
      </button>
      ${consoleIds.map(hid => {
        const hName = (hostMap[hid] && hostMap[hid].name) || (allDevices.find(d => d.host_id === hid)?.host_name) || hid;
        const count = allDevices.filter(d => d.host_id === hid).length;
        const active = UNIFI_DEVICE_HOST === hid;
        return `<button onclick="setUnifiDeviceHost('${escapeHtml(hid)}')" class="px-2.5 py-1 rounded text-xs font-medium ${active ? 'bg-indigo-600 text-white' : 'bg-slate-900 text-slate-300 border border-slate-800 hover:bg-slate-800'}">${escapeHtml(hName)} (${count})</button>`;
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
      }).join('')}
    </div>
  `;

  const filtered = allDevices.filter(d => {
    if (UNIFI_DEVICE_HOST !== 'ALL' && d.host_id !== UNIFI_DEVICE_HOST) return false;
<<<<<<< HEAD
    if (q && !(
      (d.name || '').toLowerCase().includes(q) ||
      (d.model || '').toLowerCase().includes(q) ||
      (d.ip || '').toLowerCase().includes(q) ||
      (d.host_name || '').toLowerCase().includes(q) ||
      (d.site_name || '').toLowerCase().includes(q) ||
      (d.vendor || '').toLowerCase().includes(q)
    )) return false;
=======
    if (q && !((d.name || '').toLowerCase().includes(q) || (d.model || '').toLowerCase().includes(q) || (d.ip || '').toLowerCase().includes(q) || (d.host_name || '').toLowerCase().includes(q))) return false;
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
    return true;
  });

  if (filtered.length === 0) {
<<<<<<< HEAD
    grid.innerHTML = vendorBar + pillsHtml + `<div class="col-span-full text-xs text-slate-500 italic py-4">No site devices match the filter.</div>`;
    return;
  }

=======
    grid.innerHTML = pillsHtml + `<div class="col-span-full text-xs text-slate-500 italic py-4">No UniFi devices match the filter.</div>`;
    return;
  }

  // Group filtered devices by console/customer
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
  const groups = {};
  filtered.forEach(d => {
    if (!groups[d.host_id]) groups[d.host_id] = [];
    groups[d.host_id].push(d);
  });

  const sectionsHtml = Object.keys(groups).map(hid => {
    const devs = groups[hid];
    const hInfo = hostMap[hid] || {};
    const hName = hInfo.name || devs[0].host_name || hid;
<<<<<<< HEAD
    const vendor = hInfo.vendor || devs[0].vendor || 'unifi';
    const onlineCnt = devs.filter(x => x.online).length;
    const consoleUrl = hInfo.console_url || (vendor === 'omada' ? 'https://omada.tplinkcloud.com' : `https://unifi.ui.com/consoles/${hid}`);
=======
    const onlineCnt = devs.filter(x => x.online).length;
    const consoleUrl = hInfo.console_url || `https://unifi.ui.com/consoles/${hid}`;
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a

    return `
      <div class="col-span-full flex items-center justify-between bg-slate-900/80 border border-slate-800 rounded px-3 py-1.5 mt-1">
        <div class="flex items-center gap-2 text-xs">
<<<<<<< HEAD
          ${vendorBadgeHtml(vendor)}
          <span class="font-bold text-white">📡 ${escapeHtml(hName)}</span>
          <span class="text-[11px] text-slate-400">(${onlineCnt}/${devs.length} online)</span>
        </div>
        <a href="${safeHref(consoleUrl)}" target="_blank" rel="noopener noreferrer" class="text-[11px] text-sky-400 hover:underline">Open Console ↗</a>
=======
          <span class="font-bold text-white">📡 ${escapeHtml(hName)}</span>
          <span class="text-[11px] text-slate-400">(${onlineCnt}/${devs.length} online)</span>
        </div>
        <a href="${escapeHtml(consoleUrl)}" target="_blank" class="text-[11px] text-sky-400 hover:underline">Open Console ↗</a>
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
      </div>
      ${devs.map(renderUnifiDeviceCard).join('')}
    `;
  }).join('');

<<<<<<< HEAD
  grid.innerHTML = vendorBar + pillsHtml + sectionsHtml;
=======
  grid.innerHTML = pillsHtml + sectionsHtml;
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
}
