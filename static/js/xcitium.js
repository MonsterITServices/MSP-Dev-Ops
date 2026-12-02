let XCITIUM_DATA = { configured: false, portal_url: 'https://one.comodo.com', summary: {}, devices: [], groups: [], procedures: [], error: null };
let XCITIUM_GROUP_BY = 'customer'; // 'customer' | 'group' | 'owner' | 'role' | 'flat'
let XCITIUM_TYPE_FILTER = 'all';
let XCITIUM_SELECTED_IDS = new Set();
let XCITIUM_EXPANDED_GROUPS = new Set(); // Empty by default = all groups minimized
let XCITIUM_ACTIVE_DEVICE = null;
let XCITIUM_DEVICE_DETAILS = null;
let XCITIUM_INSPECTOR_TAB = 'overview';

function isXcitiumDeviceOnline(d) {
  if (d.is_online === true || d.online === true || d.online === 1) return true;
  if (d.online_status === true || d.online_status === 1) return true;
  const st = String(d.online ?? d.online_status ?? '').toLowerCase();
  return st === 'online' || st === 'connected' || st === 'active';
}

async function loadXcitiumOverview() {
  try {
    const res = await apiFetch('/api/xcitium/overview');
    if (!res.ok) return;
    XCITIUM_DATA = await res.json();
    const badge = document.getElementById('nav-count-xcitium');
    const summaryEl = document.getElementById('xcitium-summary');

    if (!XCITIUM_DATA.configured) {
      if (badge) badge.textContent = 'Setup';
      if (summaryEl) summaryEl.textContent = '(API token not configured)';
    } else if (XCITIUM_DATA.error) {
      if (badge) badge.textContent = 'Err';
      if (summaryEl) summaryEl.textContent = '(API error)';
    } else {
      const s = XCITIUM_DATA.summary || {};
      const total = s.total ?? s.totalDevices ?? (XCITIUM_DATA.devices || []).length;
      const srvCnt = s.server ?? '';
      if (badge) badge.textContent = String(total ?? 'OK');
      if (summaryEl) summaryEl.textContent = `(${total ?? 0} endpoints${srvCnt !== '' ? ` • ${srvCnt} servers` : ''})`;
    }
    renderXcitiumView();
  } catch (e) {}
}

function setXcitiumGroupBy(mode) {
  XCITIUM_GROUP_BY = mode;
  XCITIUM_EXPANDED_GROUPS.clear();
  renderXcitiumView();
}

function setXcitiumTypeFilter(key) {
  XCITIUM_TYPE_FILTER = (XCITIUM_TYPE_FILTER === key) ? 'all' : key;
  renderXcitiumView();
}

function toggleXcitiumGroupCollapse(encodedGroupKey) {
  const groupKey = decodeURIComponent(encodedGroupKey);
  if (XCITIUM_EXPANDED_GROUPS.has(groupKey)) XCITIUM_EXPANDED_GROUPS.delete(groupKey);
  else XCITIUM_EXPANDED_GROUPS.add(groupKey);
  renderXcitiumView();
}

function setAllXcitiumGroups(collapse) {
  XCITIUM_EXPANDED_GROUPS.clear();
  if (!collapse) {
    (XCITIUM_DATA.devices || []).forEach(d => {
      XCITIUM_EXPANDED_GROUPS.add(getXcitiumGroupLabel(d));
    });
  }
  renderXcitiumView();
}

function toggleXcitiumDeviceSelection(id, e) {
  if (e) e.stopPropagation();
  const numId = Number(id);
  if (XCITIUM_SELECTED_IDS.has(numId)) XCITIUM_SELECTED_IDS.delete(numId);
  else XCITIUM_SELECTED_IDS.add(numId);
  renderXcitiumView();
}

function getXcitiumGroupLabel(d) {
  if (XCITIUM_GROUP_BY === 'group') {
    if (d.resolvedGroups && d.resolvedGroups.length) return d.resolvedGroups[0];
    return d.companyName || d.company?.name || 'Default Group';
  }
  if (XCITIUM_GROUP_BY === 'owner') {
    return d.ownerName || d.owner?.username || d.owner?.email || 'Unassigned Owner';
  }
  if (XCITIUM_GROUP_BY === 'role') {
    const osText = String(d.os_name || d.os_version || d.os || '').toLowerCase();
    const modelText = String(d.hardware?.system_model || d.model || '').toLowerCase();
    const nameText = String(d.name || '').toLowerCase();
    if (osText.includes('server') || nameText.includes('srv') || nameText.includes('server')) return 'Servers';
    if (modelText.includes('laptop') || modelText.includes('book') || nameText.includes('laptop')) return 'Laptops';
    return 'Workstations & Endpoints';
  }
  return d.company?.name || d.companyName || 'Default Customer';
}

function matchesXcitiumTypeFilter(d) {
  if (XCITIUM_TYPE_FILTER === 'all') return true;
  const osStr = String(d.os_name || d.os_version || d.os || '').toLowerCase();
  const nameStr = String(d.name || '').toLowerCase();
  if (XCITIUM_TYPE_FILTER === 'server') return osStr.includes('server') || nameStr.includes('srv');
  if (XCITIUM_TYPE_FILTER === 'workstation') return !osStr.includes('server');
  if (XCITIUM_TYPE_FILTER === 'win') return osStr.includes('win') || osStr.includes('10.') || osStr.includes('11.');
  if (XCITIUM_TYPE_FILTER === 'osx') return osStr.includes('mac') || osStr.includes('osx') || osStr.includes('darwin');
  if (XCITIUM_TYPE_FILTER === 'linux') return osStr.includes('linux') || osStr.includes('ubuntu') || osStr.includes('debian');
  return true;
}

async function openXcitiumConfigModal() {
  const res = await apiFetch('/api/xcitium/config');
  if (res.ok) {
    const cfg = await res.json();
    document.getElementById('cfg-xcitium-host').value = cfg.api_host || 'cmdm';
    document.getElementById('cfg-xcitium-portal').value = cfg.portal_url || 'https://one.comodo.com';
    document.getElementById('badge-xcitium-saved').classList.toggle('hidden', !cfg.configured);
  }
  openModal('modal-xcitium-key');
}

async function submitXcitiumConfig(e) {
  e.preventDefault();
  const res = await apiFetch('/api/xcitium/config', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      api_token: document.getElementById('cfg-xcitium-token').value.trim(),
      api_host: document.getElementById('cfg-xcitium-host').value,
      portal_url: document.getElementById('cfg-xcitium-portal').value.trim()
    })
  });
  if (res.ok) {
    document.getElementById('cfg-xcitium-token').value = '';
    closeModal('modal-xcitium-key');
    showToast('Xcitium API Token saved.');
    await loadXcitiumOverview();
  } else {
    const d = await res.json();
    showToast(d.detail || 'Failed to save Xcitium config', true);
  }
}

async function xcitiumDeviceAction(endpoint, deviceIds, labelText, extraBody = {}) {
  const ids = Array.isArray(deviceIds) ? deviceIds.map(Number) : [Number(deviceIds)];
  if (!ids.length) return showToast('Select at least one device first.', true);
  if (!confirm(`Execute "${labelText}" on ${ids.length} device(s)?`)) return;

  const res = await apiFetch(endpoint, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ device_ids: ids, ...extraBody })
  });
  const d = await res.json();
  if (res.ok) showToast(d.message || `${labelText} queued.`);
  else showToast(d.detail || `${labelText} failed`, true);
}

async function openXcitiumProcedureModal(preselectedIds = []) {
  const ids = preselectedIds.length ? preselectedIds : Array.from(XCITIUM_SELECTED_IDS);
  if (!ids.length) return showToast('Select at least one device first.', true);

  const procs = XCITIUM_DATA.procedures || [];
  const sel = document.getElementById('xproc-select');
  if (procs.length > 0) {
    sel.innerHTML = procs.map(p => `<option value="${escapeHtml(p.id)}" data-type="${escapeHtml(p.procedure_type || 1)}">${escapeHtml(p.name || `Procedure #${p.id}`)} (#${escapeHtml(p.id)})</option>`).join('');
  } else {
    sel.innerHTML = `<option value="531" data-type="1">Default Procedure (#531)</option>`;
  }
  document.getElementById('xproc-target-info').textContent = `Target Device IDs: ${ids.join(', ')}`;
  document.getElementById('xproc-device-ids').value = ids.join(',');
  openModal('modal-xcitium-proc');
}

async function submitXcitiumProcedure(e) {
  e.preventDefault();
  const sel = document.getElementById('xproc-select');
  const opt = sel.options[sel.selectedIndex];
  const procId = Number(sel.value);
  const procType = Number(opt?.dataset?.type || document.getElementById('xproc-type').value || 1);
  const ids = document.getElementById('xproc-device-ids').value.split(',').map(x => Number(x.trim())).filter(Boolean);

  const res = await apiFetch('/api/xcitium/procedures/run', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ procedure_id: procId, device_ids: ids, procedure_type: procType })
  });
  const d = await res.json();
  if (res.ok) {
    closeModal('modal-xcitium-proc');
    showToast(d.message || 'Procedure started.');
  } else {
    showToast(d.detail || 'Procedure run failed', true);
  }
}

async function openXcitiumFleetLogsModal() {
  document.getElementById('xinsp-title').textContent = '📡 Xcitium Fleet Alerts, Monitors & Syslog Rules';
  document.getElementById('xinsp-tabs').innerHTML = '';
  document.getElementById('xinsp-body').innerHTML = `<div class="text-slate-400 py-6 text-center">Loading Xcitium alert rules & monitors...</div>`;
  openModal('modal-xcitium-inspector');

  const res = await apiFetch('/api/xcitium/fleet-logs');
  if (!res.ok) {
    document.getElementById('xinsp-body').innerHTML = `<div class="text-rose-400">Failed to load fleet alerts/monitors.</div>`;
    return;
  }
  const data = await res.json();
  const alerts = data.alerts || [];
  const monitors = data.monitors || [];

  document.getElementById('xinsp-body').innerHTML = `
    <div class="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
      <div>
        <div class="font-bold text-amber-400 uppercase tracking-wider text-[11px] mb-2">Configured Alert Policies (${alerts.length})</div>
        <div class="border border-slate-800 rounded divide-y divide-slate-800/70 bg-slate-950/60 max-h-96 overflow-y-auto">
          ${alerts.length ? alerts.map(a => `
            <div class="p-2.5 flex items-center justify-between gap-2">
              <div>
                <div class="font-semibold text-white">${escapeHtml(a.name || `Alert #${a.id}`)}</div>
                <div class="text-[10px] text-slate-400">Created by: ${escapeHtml(a.created_by_username || '-')}</div>
              </div>
              <span class="text-[10px] font-mono text-slate-500">#${escapeHtml(a.id)}</span>
            </div>
          `).join('') : `<div class="p-3 text-slate-500 italic">No alert policies returned.</div>`}
        </div>
      </div>
      <div>
        <div class="font-bold text-sky-400 uppercase tracking-wider text-[11px] mb-2">Active Monitoring Sets (${monitors.length})</div>
        <div class="border border-slate-800 rounded divide-y divide-slate-800/70 bg-slate-950/60 max-h-96 overflow-y-auto">
          ${monitors.length ? monitors.map(m => `
            <div class="p-2.5 flex items-center justify-between gap-2">
              <div>
                <div class="font-semibold text-white">${escapeHtml(m.name || `Monitor #${m.id}`)}</div>
                <div class="text-[10px] text-slate-400">Profiles: ${escapeHtml(m.profile_count ?? 0)} • By: ${escapeHtml(m.created_by || '-')}</div>
              </div>
              <span class="text-[10px] font-mono text-slate-500">#${escapeHtml(m.id)}</span>
            </div>
          `).join('') : `<div class="p-3 text-slate-500 italic">No monitoring sets returned.</div>`}
        </div>
      </div>
    </div>
  `;
}

async function openXcitiumDeviceInspector(deviceId) {
  const dev = (XCITIUM_DATA.devices || []).find(x => Number(x.id) === Number(deviceId)) || { id: deviceId, name: `Device #${deviceId}` };
  XCITIUM_ACTIVE_DEVICE = dev;
  XCITIUM_DEVICE_DETAILS = null;
  XCITIUM_INSPECTOR_TAB = 'overview';

  document.getElementById('xinsp-title').textContent = `🛡 ${dev.name} (#${dev.id}) — ${dev.company?.name || dev.companyName || ''}`;
  renderXcitiumInspectorTabs();
  document.getElementById('xinsp-body').innerHTML = `<div class="text-slate-400 py-8 text-center">Loading telemetry, patches, 3rd-party apps & syslog/event logs...</div>`;
  openModal('modal-xcitium-inspector');

  const res = await apiFetch(`/api/xcitium/devices/${Number(deviceId)}/full`);
  if (!res.ok) {
    document.getElementById('xinsp-body').innerHTML = `<div class="text-rose-400">Failed to load device details.</div>`;
    return;
  }
  XCITIUM_DEVICE_DETAILS = await res.json();
  renderXcitiumInspectorBody();
}

function switchXcitiumInspectorTab(tab) {
  XCITIUM_INSPECTOR_TAB = tab;
  renderXcitiumInspectorTabs();
  renderXcitiumInspectorBody();
}

function renderXcitiumInspectorTabs() {
  const tabs = [
    ['overview', 'Overview & Actions'],
    ['patches', 'OS Patches'],
    ['apps', '3rd-Party Software'],
    ['logs', 'Alerts, Syslog & Event Logs'],
    ['profiles', 'Profiles & Procedures']
  ];
  document.getElementById('xinsp-tabs').innerHTML = tabs.map(([k, label]) => `
    <button onclick="switchXcitiumInspectorTab('${k}')" class="px-2.5 py-1.5 rounded text-xs font-semibold ${XCITIUM_INSPECTOR_TAB === k ? 'bg-amber-600 text-white' : 'bg-slate-800 text-slate-300 hover:bg-slate-700'}">
      ${label}
    </button>
  `).join('');
}

async function installDeviceOsPatches(deviceId) {
  const checked = Array.from(document.querySelectorAll('.xpatch-cb:checked')).map(el => el.value);
  if (!checked.length) return showToast('Select at least one patch.', true);
  const res = await apiFetch(`/api/xcitium/devices/${deviceId}/install-patches`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ patch_ids: checked, force: true })
  });
  const d = await res.json();
  if (res.ok) showToast(d.message);
  else showToast(d.detail || 'Patch install failed', true);
}

async function installDevice3rdPartyApps(deviceId) {
  const checked = Array.from(document.querySelectorAll('.xapp-cb:checked')).map(el => el.value);
  if (!checked.length) return showToast('Select at least one application.', true);
  const res = await apiFetch(`/api/xcitium/devices/${deviceId}/install-3rd-party`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ software_ids: checked })
  });
  const d = await res.json();
  if (res.ok) showToast(d.message);
  else showToast(d.detail || 'App update failed', true);
}

function renderXcitiumInspectorBody() {
  const d = XCITIUM_ACTIVE_DEVICE || {};
  const info = XCITIUM_DEVICE_DETAILS;
  const body = document.getElementById('xinsp-body');
  if (!info) return;

  const id = Number(d.id);

  if (XCITIUM_INSPECTOR_TAB === 'overview') {
    const hw = d.hardware || {};
    const net = d.net || {};
    const disks = d.disks || [];
    body.innerHTML = `
      <div class="space-y-4 text-xs">
        <div class="flex flex-wrap gap-2 bg-slate-900/90 border border-slate-800 rounded p-3">
          <button onclick="xcitiumDeviceAction('/api/xcitium/scan', [${id}], 'Security Scan', {action: 2})" class="px-3 py-1.5 bg-amber-600 hover:bg-amber-500 text-white font-semibold rounded">🛡 Full Security Scan</button>
          <button onclick="xcitiumDeviceAction('/api/xcitium/update-av', [${id}], 'Update AV Database')" class="px-3 py-1.5 bg-sky-600 hover:bg-sky-500 text-white font-semibold rounded">🔄 Update AV DB</button>
          <button onclick="xcitiumDeviceAction('/api/xcitium/malware-action', [${id}], 'Quarantine/Clean Malware', {action: 5})" class="px-3 py-1.5 bg-rose-700 hover:bg-rose-600 text-white font-semibold rounded">☣ Clean Malware</button>
          <button onclick="openXcitiumProcedureModal([${id}])" class="px-3 py-1.5 bg-indigo-600 hover:bg-indigo-500 text-white font-semibold rounded">▶ Run Script/Patch Procedure</button>
          <button onclick="xcitiumDeviceAction('/api/xcitium/reboot', [${id}], 'Reboot Endpoint (5m warning)', {reboot_type: 2, timeout: 300})" class="px-3 py-1.5 bg-slate-800 hover:bg-rose-900 text-rose-300 border border-rose-800/50 font-semibold rounded">⏻ Reboot Device</button>
        </div>

        <div class="grid grid-cols-1 md:grid-cols-2 gap-3">
          <div class="bg-slate-950/70 border border-slate-800 rounded p-3 space-y-1.5">
            <div class="font-bold text-slate-300 uppercase text-[10px]">Hardware & Identity</div>
            <div><span class="text-slate-400">Customer:</span> <strong class="text-amber-300">${escapeHtml(d.company?.name || d.companyName || '-')}</strong></div>
            <div><span class="text-slate-400">Owner:</span> <span class="text-white">${escapeHtml(d.ownerName || d.owner?.username || '-')}</span></div>
            <div><span class="text-slate-400">Logged-In User:</span> <span class="text-emerald-300">${escapeHtml(d.logged_in_user || '-')}</span></div>
            <div><span class="text-slate-400">Model:</span> <span class="text-white">${escapeHtml(hw.system_manufacturer || '')} ${escapeHtml(hw.system_model || d.model || '-')}</span></div>
            <div><span class="text-slate-400">Serial:</span> <span class="font-mono text-slate-200">${escapeHtml(hw.serial_number || '-')}</span></div>
            <div><span class="text-slate-400">CPU:</span> <span class="text-slate-200">${escapeHtml(hw.processor || '-')} (${d.cpu?.total ?? '-'}%)</span></div>
            <div><span class="text-slate-400">RAM:</span> <span class="text-slate-200">${d.ram?.usage_mb ?? '-'} / ${d.ram?.total ?? '-'} MB (${d.ram?.usage_percent ?? '-'}%)</span></div>
          </div>

          <div class="bg-slate-950/70 border border-slate-800 rounded p-3 space-y-1.5">
            <div class="font-bold text-slate-300 uppercase text-[10px]">Network, Security & Storage</div>
            <div><span class="text-slate-400">Internal IPs:</span> <span class="font-mono text-emerald-400">${escapeHtml((net.internal_ip_addresses || []).join(', ') || '-')}</span></div>
            <div><span class="text-slate-400">External IPs:</span> <span class="font-mono text-sky-400">${escapeHtml((net.external_ip_addresses || []).join(', ') || '-')}</span></div>
            <div><span class="text-slate-400">OS:</span> <span class="text-white">${escapeHtml(d.os_name || d.os_version || '-')}</span></div>
            <div><span class="text-slate-400">Agent / CCS:</span> <span class="font-mono text-slate-300">${escapeHtml(d.agent_version || '-')} / ${escapeHtml(d.ccs_version || '-')}</span></div>
            <div class="pt-1 border-t border-slate-800/80">
              <div class="text-slate-400 mb-1">Drives:</div>
              ${disks.length ? disks.map(dk => {
                const freeGb = (Number(dk.free || 0) / 1024).toFixed(1);
                const totGb = (Number(dk.size || 0) / 1024).toFixed(1);
                return `<div class="font-mono text-[11px] text-slate-200">${escapeHtml(dk.name || 'Drive')} ${freeGb} GB free / ${totGb} GB</div>`;
              }).join('') : '<span class="text-slate-500">No disk telemetry</span>'}
            </div>
          </div>
        </div>
      </div>
    `;
    return;
  }

  if (XCITIUM_INSPECTOR_TAB === 'patches') {
    const patches = info.os_patches || [];
    body.innerHTML = `
      <div class="space-y-3 text-xs">
        <div class="flex items-center justify-between">
          <span class="text-slate-300">Missing OS Patches (${patches.length})</span>
          ${patches.length ? `<button onclick="installDeviceOsPatches(${id})" class="px-3 py-1.5 bg-emerald-600 hover:bg-emerald-500 text-white font-semibold rounded">⬇ Install Selected Patches</button>` : ''}
        </div>
        ${patches.length ? `
          <div class="border border-slate-800 rounded divide-y divide-slate-800/70 bg-slate-950/60 max-h-96 overflow-y-auto">
            ${patches.map(p => `
              <label class="p-2.5 flex items-center justify-between gap-2 cursor-pointer hover:bg-slate-900/60">
                <div class="flex items-center gap-2 truncate">
                  <input type="checkbox" class="xpatch-cb rounded" value="${escapeHtml(p.id)}" checked>
                  <span class="text-white truncate">${escapeHtml(p.title || p.kb || 'OS Patch')}</span>
                </div>
                <span class="text-[10px] font-mono text-amber-300 shrink-0">${escapeHtml(p.kb || '')} • ${escapeHtml(p.severity || '')}</span>
              </label>
            `).join('')}
          </div>` : `<div class="text-slate-500 italic py-4">No pending OS patches reported for this device.</div>`}
      </div>
    `;
    return;
  }

  if (XCITIUM_INSPECTOR_TAB === 'apps') {
    const apps = info.third_party || [];
    body.innerHTML = `
      <div class="space-y-3 text-xs">
        <div class="flex items-center justify-between">
          <span class="text-slate-300">3rd-Party Software Inventory (${apps.length})</span>
          ${apps.length ? `<button onclick="installDevice3rdPartyApps(${id})" class="px-3 py-1.5 bg-emerald-600 hover:bg-emerald-500 text-white font-semibold rounded">⬆ Upgrade Selected Apps</button>` : ''}
        </div>
        ${apps.length ? `
          <div class="border border-slate-800 rounded divide-y divide-slate-800/70 bg-slate-950/60 max-h-96 overflow-y-auto">
            ${apps.map(a => `
              <label class="p-2.5 flex items-center justify-between gap-2 cursor-pointer hover:bg-slate-900/60">
                <div class="flex items-center gap-2 truncate">
                  <input type="checkbox" class="xapp-cb rounded" value="${escapeHtml(a.softwareId || a.id)}" ${a.upgradable ? 'checked' : ''}>
                  <span class="text-white truncate">${escapeHtml(a.name || 'Software')}</span>
                  <span class="text-slate-500 text-[10px]">${escapeHtml(a.vendor || '')}</span>
                </div>
                <span class="text-[10px] font-mono ${a.upgradable ? 'text-amber-300' : 'text-slate-500'} shrink-0">Latest: ${escapeHtml(a.latestVersion || '-')}</span>
              </label>
            `).join('')}
          </div>` : `<div class="text-slate-500 italic py-4">No 3rd-party software inventory returned for this device.</div>`}
      </div>
    `;
    return;
  }

  if (XCITIUM_INSPECTOR_TAB === 'logs') {
    const sections = [
      ['🚨 Alert & Syslog Triggers', info.alert_logs, l => `Alert #${l.alertId || '-'} • Origin: ${l.origin || '-'} • Hits: ${l.hitCounters ?? 0}`, l => l.status || 'Active'],
      ['📊 Monitor & Event Triggers', info.monitor_logs, l => `${l.monitoring || 'Monitor'} • Hits: ${l.hitCounters ?? 0}`, l => l.status || '-'],
      ['▶ Script Procedure Logs', info.script_logs, l => `${l.procedure || 'Procedure'} (${l.launchType || '-'})`, l => l.status || '-'],
      ['🩹 OS Patch Execution Logs', info.patch_logs, l => `${l.procedure || 'Patch Run'} (${l.successPatchCount ?? 0}/${l.totalPatchCount ?? 0} ok)`, l => l.status || '-'],
      ['📦 App Installation Logs', info.app_logs, l => `${l.procedure || 'App Install'} by ${l.user || '-'}`, l => l.status || '-'],
      ['🌐 Network Discovery Logs', info.discovery_logs, l => `${l.discovery || 'Discovery'} (${l.discoveryType || '-'})`, l => l.discoveryStatus || '-']
    ];
    body.innerHTML = `
      <div class="space-y-3 text-xs max-h-[65vh] overflow-y-auto pr-1">
        ${sections.map(([title, list, leftFn, rightFn]) => `
          <div>
            <div class="font-bold text-slate-300 text-[11px] mb-1">${title} (${(list || []).length})</div>
            ${(list && list.length) ? `
              <div class="border border-slate-800 rounded divide-y divide-slate-800/70 bg-slate-950/60">
                ${list.map(item => `
                  <div class="p-2 flex items-center justify-between gap-2">
                    <span class="text-slate-200 truncate">${escapeHtml(leftFn(item))}</span>
                    <span class="text-[10px] font-mono text-amber-300 shrink-0">${escapeHtml(String(rightFn(item)))}</span>
                  </div>
                `).join('')}
              </div>` : `<div class="text-[11px] text-slate-500 italic">None recorded</div>`}
          </div>
        `).join('')}
      </div>
    `;
    return;
  }

  const profs = info.profiles || [];
  body.innerHTML = `
    <div class="space-y-4 text-xs">
      <div class="flex items-center justify-between bg-slate-900/80 border border-slate-800 rounded p-3">
        <span>Execute a Script or Patch Procedure directly on <strong>${escapeHtml(d.name)}</strong>:</span>
        <button onclick="openXcitiumProcedureModal([${id}])" class="px-3 py-1.5 bg-indigo-600 hover:bg-indigo-500 text-white font-semibold rounded">▶ Choose & Run Procedure</button>
      </div>
      <div>
        <div class="font-bold text-slate-300 uppercase text-[10px] mb-1.5">Associated Configuration Profiles (${profs.length})</div>
        ${profs.length ? `
          <div class="border border-slate-800 rounded divide-y divide-slate-800/70 bg-slate-950/60">
            ${profs.map(p => `<div class="p-2.5 flex items-center justify-between"><span class="text-white">${escapeHtml(p.name || `Profile #${p.id}`)}</span><span class="font-mono text-[10px] text-slate-500">#${escapeHtml(p.id)}</span></div>`).join('')}
          </div>` : `<div class="text-slate-500 italic">No associated profiles returned.</div>`}
      </div>
    </div>
  `;
}

function renderXcitiumDeviceCard(d) {
  const id = Number(d.id);
  const isOnline = isXcitiumDeviceOnline(d);
  const cpuPct = d.cpu?.total != null ? `${d.cpu.total}%` : '-';
  const ramPct = d.ram?.usage_percent != null ? `${Number(d.ram.usage_percent).toFixed(0)}%` : '-';
  const internalIp = d.net?.internal_ip_addresses?.[0] || '-';
  const subtitle = d.os_name || d.hardware?.system_model || d.os_version || '-';
  const patchesCount = Number(d.patches_available_count || 0);
  const checked = XCITIUM_SELECTED_IDS.has(id) ? 'checked' : '';

  return `
    <div onclick="openXcitiumDeviceInspector(${id})" class="card p-3 flex flex-col justify-between gap-2 text-xs cursor-pointer hover:border-amber-500/60 hover:bg-slate-800/40 transition">
      <div>
        <div class="flex items-center justify-between gap-2 mb-1">
          <div class="flex items-center gap-1.5 truncate">
            <input type="checkbox" ${checked} onclick="toggleXcitiumDeviceSelection(${id}, event)" class="rounded shrink-0">
            <span class="w-2 h-2 rounded-full shrink-0 ${isOnline ? 'bg-emerald-500' : 'bg-slate-600'}"></span>
            <span class="font-bold text-white truncate" title="${escapeHtml(d.name || '')}">${escapeHtml(d.name || `Device #${id}`)}</span>
          </div>
          ${patchesCount > 0 ? `<span class="px-1.5 py-0.5 rounded bg-amber-950 text-amber-300 border border-amber-700/60 text-[10px] shrink-0">${patchesCount} patches</span>` : `<span class="text-[10px] font-mono text-slate-500 shrink-0">#${id}</span>`}
        </div>
        <div class="text-[11px] text-slate-400 truncate" title="${escapeHtml(subtitle)}">${escapeHtml(subtitle)}</div>
        <div class="text-[11px] text-slate-400 font-mono mt-0.5">IP: ${escapeHtml(internalIp)} • CPU ${escapeHtml(cpuPct)} • RAM ${escapeHtml(ramPct)}</div>
      </div>
      <div class="pt-2 border-t border-slate-800 flex items-center justify-between gap-1">
        <span class="text-[10px] text-slate-500 truncate">${escapeHtml(d.logged_in_user || d.friendly_name || '')}</span>
        <div class="flex items-center gap-1" onclick="event.stopPropagation()">
          <button onclick="xcitiumDeviceAction('/api/xcitium/scan', [${id}], 'Security Scan', {action: 2})" class="px-2 py-0.5 bg-amber-600/20 text-amber-300 border border-amber-600/40 hover:bg-amber-600 hover:text-white rounded font-semibold text-[10px]">🛡 Scan</button>
          <button onclick="openXcitiumDeviceInspector(${id})" class="px-2 py-0.5 bg-slate-800 hover:bg-slate-700 text-slate-200 rounded text-[10px]">More ↗</button>
        </div>
      </div>
    </div>
  `;
}

function renderXcitiumView() {
  const box = document.getElementById('xcitium-container');
  if (!box) return;

  if (!XCITIUM_DATA.configured) {
    box.innerHTML = `
      <div class="card p-4 text-xs text-slate-400 flex flex-wrap items-center justify-between gap-2">
        <span>Connect your Xcitium / ITarian EU API Token to view endpoint security stats, customer groupings, patches, and logs.</span>
        <button onclick="openXcitiumConfigModal()" class="px-3 py-1.5 bg-amber-600 hover:bg-amber-500 text-white font-semibold rounded">Configure Xcitium API</button>
      </div>`;
    return;
  }

  if (XCITIUM_DATA.error) {
    box.innerHTML = `
      <div class="card p-4 text-xs text-rose-300 border border-rose-800/60 bg-rose-950/30 flex flex-wrap items-center justify-between gap-2">
        <span>${escapeHtml(XCITIUM_DATA.error)}</span>
        <button onclick="openXcitiumConfigModal()" class="px-3 py-1.5 bg-slate-800 hover:bg-slate-700 text-white rounded">Update Token</button>
      </div>`;
    return;
  }

  const labelMap = {
    total: ['Total Endpoints', 'all'],
    win: ['Windows', 'win'],
    osx: ['macOS', 'osx'],
    linux: ['Linux', 'linux'],
    android: ['Android', 'all'],
    ios: ['iOS', 'all'],
    workstation: ['Workstations', 'workstation'],
    server: ['Servers', 'server'],
    unknown: ['Unknown', 'all']
  };

  const summaryEntries = Object.entries(XCITIUM_DATA.summary || {}).filter(([_, v]) => typeof v !== 'object' && v !== null);
  const statsHtml = summaryEntries.length > 0 ? `
    <div class="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-5 lg:grid-cols-9 gap-2.5 mb-3">
      ${summaryEntries.map(([k, v]) => {
        const meta = labelMap[k] || [k.replace(/([A-Z])/g, ' $1').replace(/_/g, ' '), 'all'];
        const active = XCITIUM_TYPE_FILTER === meta[1] && meta[1] !== 'all';
        return `
        <div onclick="setXcitiumTypeFilter('${meta[1]}')" class="card p-3 border-l-4 ${active ? 'border-emerald-400 ring-1 ring-emerald-500/50' : 'border-amber-500'} cursor-pointer hover:bg-slate-800/60 transition">
          <div class="text-[10px] uppercase tracking-wider text-slate-400 truncate">${escapeHtml(meta[0])}</div>
          <div class="text-xl font-bold text-white mt-1">${escapeHtml(String(v))}</div>
        </div>
      `}).join('')}
    </div>` : '';

  const selCount = XCITIUM_SELECTED_IDS.size;
  const toolbarHtml = `
    <div class="flex flex-wrap items-center justify-between gap-2 mb-3 text-xs bg-slate-900/70 border border-slate-800 rounded px-3 py-2">
      <div class="flex flex-wrap items-center gap-1.5">
        <span class="text-slate-400 mr-1">Group by:</span>
        <button onclick="setXcitiumGroupBy('customer')" class="px-2 py-1 rounded ${XCITIUM_GROUP_BY === 'customer' ? 'bg-amber-600 text-white font-semibold' : 'bg-slate-800 text-slate-300 hover:bg-slate-700'}">Customer</button>
        <button onclick="setXcitiumGroupBy('group')" class="px-2 py-1 rounded ${XCITIUM_GROUP_BY === 'group' ? 'bg-amber-600 text-white font-semibold' : 'bg-slate-800 text-slate-300 hover:bg-slate-700'}">Device Group</button>
        <button onclick="setXcitiumGroupBy('owner')" class="px-2 py-1 rounded ${XCITIUM_GROUP_BY === 'owner' ? 'bg-amber-600 text-white font-semibold' : 'bg-slate-800 text-slate-300 hover:bg-slate-700'}">Owner</button>
        <button onclick="setXcitiumGroupBy('role')" class="px-2 py-1 rounded ${XCITIUM_GROUP_BY === 'role' ? 'bg-amber-600 text-white font-semibold' : 'bg-slate-800 text-slate-300 hover:bg-slate-700'}">Servers vs Workstations</button>
        <button onclick="setXcitiumGroupBy('flat')" class="px-2 py-1 rounded ${XCITIUM_GROUP_BY === 'flat' ? 'bg-amber-600 text-white font-semibold' : 'bg-slate-800 text-slate-300 hover:bg-slate-700'}">Flat</button>
        ${XCITIUM_TYPE_FILTER !== 'all' ? `<button onclick="setXcitiumTypeFilter('all')" class="px-2 py-1 rounded bg-emerald-950 text-emerald-300 border border-emerald-700">Filter: ${escapeHtml(XCITIUM_TYPE_FILTER)} ✕</button>` : ''}
      </div>
      <div class="flex flex-wrap items-center gap-1.5">
        ${XCITIUM_GROUP_BY !== 'flat' ? `
          <button onclick="setAllXcitiumGroups(false)" class="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 border border-slate-700 text-[11px]">Expand Groups</button>
          <button onclick="setAllXcitiumGroups(true)" class="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 border border-slate-700 text-[11px]">Minimize Groups</button>
        ` : ''}
        <button onclick="openXcitiumFleetLogsModal()" class="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-sky-300 border border-slate-700 font-semibold">📡 Alerts & Monitors</button>
        ${selCount > 0 ? `
          <button onclick="xcitiumDeviceAction('/api/xcitium/scan', Array.from(XCITIUM_SELECTED_IDS), 'Security Scan', {action: 2})" class="px-2.5 py-1 rounded bg-amber-600 hover:bg-amber-500 text-white font-semibold">🛡 Scan (${selCount})</button>
          <button onclick="xcitiumDeviceAction('/api/xcitium/update-av', Array.from(XCITIUM_SELECTED_IDS), 'AV DB Update')" class="px-2.5 py-1 rounded bg-sky-600 hover:bg-sky-500 text-white font-semibold">🔄 AV DB (${selCount})</button>
          <button onclick="openXcitiumProcedureModal()" class="px-2.5 py-1 rounded bg-indigo-600 hover:bg-indigo-500 text-white font-semibold">▶ Procedure (${selCount})</button>
        ` : ''}
      </div>
    </div>
  `;

  const allDevs = XCITIUM_DATA.devices || [];
  const q = (document.getElementById('xcitium-filter')?.value || '').trim().toLowerCase();
  const devs = allDevs.filter(d => {
    if (!matchesXcitiumTypeFilter(d)) return false;
    const model = d.hardware?.system_model || d.model || '';
    const ip = [...(d.net?.internal_ip_addresses || []), ...(d.net?.external_ip_addresses || [])].join(' ');
    const grp = getXcitiumGroupLabel(d);
    const str = `${d.name || ''} ${d.os_name || ''} ${d.os_version || ''} ${model} ${ip} ${grp} ${d.ownerName || ''} ${d.logged_in_user || ''}`.toLowerCase();
    return !q || str.includes(q);
  });

  let devsHtml = '';
  if (devs.length > 0) {
    if (XCITIUM_GROUP_BY === 'flat') {
      devsHtml = `<div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-3">${devs.map(renderXcitiumDeviceCard).join('')}</div>`;
    } else {
      const groups = {};
      devs.forEach(d => {
        const g = getXcitiumGroupLabel(d);
        if (!groups[g]) groups[g] = [];
        groups[g].push(d);
      });

      devsHtml = Object.keys(groups).sort((a, b) => a.localeCompare(b)).map(gName => {
        const gDevs = groups[gName];
        const gIds = gDevs.map(x => Number(x.id)).filter(Boolean);
        const onlineCnt = gDevs.filter(isXcitiumDeviceOnline).length;
        const isExpanded = q.length > 0 || XCITIUM_EXPANDED_GROUPS.has(gName);
        return `
          <div class="mb-2">
            <div onclick="toggleXcitiumGroupCollapse('${safeJsArg(gName)}')" class="flex flex-wrap items-center justify-between gap-2 bg-slate-900/90 border border-slate-800 rounded px-3 py-2 cursor-pointer hover:bg-slate-800/80">
              <div class="text-xs font-bold text-white flex items-center gap-2">
                <span class="text-slate-500 text-[10px]">${isExpanded ? '▼' : '▶'}</span>
                <span>📁 ${escapeHtml(gName)}</span>
                <span class="text-slate-400 font-normal">(${onlineCnt}/${gDevs.length} online)</span>
              </div>
              <div class="flex items-center gap-1.5" onclick="event.stopPropagation()">
                <button onclick="xcitiumDeviceAction('/api/xcitium/scan', [${gIds.join(',')}], 'Group Security Scan', {action: 2})" class="px-2 py-0.5 text-[11px] bg-amber-600/20 text-amber-300 border border-amber-600/40 hover:bg-amber-600 hover:text-white rounded font-semibold">🛡 Scan Group</button>
              </div>
            </div>
            ${isExpanded ? `
              <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-3 mt-2.5 mb-2">
                ${gDevs.map(renderXcitiumDeviceCard).join('')}
              </div>
            ` : ''}
          </div>
        `;
      }).join('');
    }
  } else if (!allDevs.length) {
    devsHtml = `<div class="card p-4 text-xs text-slate-400">Summary stats loaded, but <code>/devices/search</code> returned 0 device rows.</div>`;
  } else {
    devsHtml = `<div class="card p-4 text-xs text-slate-400">No Xcitium devices match the active search or type filter.</div>`;
  }

  box.innerHTML = statsHtml + toolbarHtml + devsHtml;
}
