(function () {
  let UNIFI_REPORTS_CACHE = [];
  let DISCOVERED_CLIENTS = [];
  let SELECTED_DEVICES = new Map();
  let COLLECTOR_SCRIPTS = { powershell: '', bash: '', tab: 'powershell' };

  function normalizeMacJs(raw) {
    const hex = String(raw || '').toLowerCase().replace(/[^0-9a-f]/g, '');
    if (hex.length !== 12) return '';
    return hex.match(/.{2}/g).join(':');
  }

  function liftToastAboveModals() {
    const toast = document.getElementById('toast');
    if (toast) toast.style.zIndex = '9999';
  }

  function setDiscoverStatus(message, kind = 'info') {
    const el = document.getElementById('ur-discover-status');
    if (!el) return;
    if (!message) {
      el.classList.add('hidden');
      el.textContent = '';
      return;
    }
    el.classList.remove('hidden');
    if (kind === 'error') {
      el.className = 'text-xs rounded px-3 py-2 bg-rose-950/70 border border-rose-700 text-rose-200';
    } else if (kind === 'ok') {
      el.className = 'text-xs rounded px-3 py-2 bg-emerald-950/50 border border-emerald-700/70 text-emerald-200';
    } else {
      el.className = 'text-xs rounded px-3 py-2 bg-slate-900 border border-slate-700 text-sky-300';
    }
    el.textContent = message;
  }

  function injectUnifiReportsButton() {
    liftToastAboveModals();
    if (document.getElementById('btn-unifi-reports')) return;
    const keyBtn = document.querySelector('#sec-unifi button[onclick*="modal-unifi-key"]');
    if (!keyBtn || !keyBtn.parentElement) return;
    const btn = document.createElement('button');
    btn.id = 'btn-unifi-reports';
    btn.type = 'button';
    btn.onclick = () => window.openUnifiReportsModal();
    btn.className = 'px-2.5 py-1 text-xs font-semibold bg-indigo-900/70 hover:bg-indigo-700 text-indigo-200 rounded border border-indigo-700/60';
    btn.textContent = '📊 Weekly Reports';
    keyBtn.parentElement.insertBefore(btn, keyBtn);
  }

  function ensureUnifiReportsModalDom() {
    liftToastAboveModals();
    if (document.getElementById('modal-unifi-reports')) return;
    const modal = document.createElement('div');
    modal.id = 'modal-unifi-reports';
    modal.className = 'fixed inset-0 modal-bg hidden items-center justify-center z-50 p-3 md:p-6';
    modal.innerHTML = `
      <div class="card max-w-5xl w-full h-[92vh] flex flex-col overflow-hidden shadow-2xl">
        <div class="p-4 border-b border-slate-800 flex flex-wrap items-center justify-between gap-2 bg-[#11151d]">
          <div>
            <h3 class="text-base font-bold text-white">📊 UniFi Weekly Application &amp; Activity Reports</h3>
            <div id="ur-meta" class="text-[11px] text-slate-400 mt-0.5">Per-device application active times, Download/Upload, and hourly timelines emailed weekly.</div>
          </div>
          <div class="flex items-center gap-2 text-xs">
            <button type="button" onclick="openUnifiReportForm()" class="px-3 py-1.5 bg-indigo-600 hover:bg-indigo-500 text-white font-semibold rounded">+ New Weekly Report</button>
            <button type="button" onclick="loadUnifiReports()" class="px-2.5 py-1.5 bg-slate-800 hover:bg-slate-700 text-slate-200 rounded border border-slate-700">↻ Refresh</button>
            <button type="button" onclick="closeModal('modal-unifi-reports')" class="px-2 py-1 text-slate-400 hover:text-white text-sm">✕</button>
          </div>
        </div>

        <div class="flex-1 overflow-y-auto p-4 space-y-5 text-xs">
          <!-- CREATE / EDIT REPORT FORM -->
          <form id="ur-form" onsubmit="submitUnifiReportForm(event)" class="hidden bg-slate-900/90 border border-indigo-800/60 rounded-lg p-4 space-y-3.5">
            <div class="flex items-center justify-between">
              <h4 id="ur-form-title" class="text-sm font-bold text-indigo-300">New Weekly Activity Report</h4>
              <button type="button" onclick="closeUnifiReportForm()" class="text-slate-400 hover:text-white">✕</button>
            </div>
            <input type="hidden" id="ur-edit-id" value="">

            <div class="grid grid-cols-1 md:grid-cols-2 gap-3">
              <div>
                <label class="block text-slate-400 mb-1">Report Name *</label>
                <input id="ur-name" required placeholder="e.g. Asterix — Staff Phones & App Times" class="w-full bg-slate-950 border border-slate-700 rounded px-3 py-1.5 text-white">
              </div>
              <div>
                <label class="block text-slate-400 mb-1">Recipient Email(s) * (comma-separated)</label>
                <input id="ur-recipients" required placeholder="manager@clientdomain.co.uk" class="w-full bg-slate-950 border border-slate-700 rounded px-3 py-1.5 text-white">
              </div>
            </div>

            <div class="grid grid-cols-1 md:grid-cols-3 gap-3">
              <div class="md:col-span-2">
                <label class="block text-slate-400 mb-1">Data Collection Mode *</label>
                <select id="ur-conn-mode" onchange="toggleUnifiConnFields()" class="w-full bg-slate-950 border border-slate-700 rounded px-2.5 py-1.5 text-white">
                  <option value="push_agent" selected>On-Site Push Collector (Recommended — runs on local server e.g. Hyper-V, zero open ports)</option>
                  <option value="direct">Direct Gateway Login (Portal connects to Gateway URL over VPN / IP allowlist)</option>
                  <option value="cloud">UniFi Cloud Connector (api.ui.com — limited on some UniFi OS 6.0 gateways)</option>
                </select>
              </div>
              <div>
                <label class="block text-slate-400 mb-1">Site Reference</label>
                <input id="ur-site-ref" value="default" class="w-full bg-slate-950 border border-slate-700 rounded px-2.5 py-1.5 text-white font-mono">
              </div>
            </div>

            <!-- PUSH AGENT / DIRECT LOCAL FIELDS -->
            <div id="ur-local-box" class="bg-slate-950/70 border border-slate-800 rounded p-3 space-y-2.5">
              <div id="ur-local-hint" class="text-[11px] text-sky-300"></div>
              <div class="grid grid-cols-1 md:grid-cols-3 gap-2.5">
                <div>
                  <label class="block text-slate-400 mb-1">Gateway Label / Name</label>
                  <input id="ur-host-name-text" placeholder="e.g. Asterix-Firewall" class="w-full bg-slate-900 border border-slate-700 rounded px-2.5 py-1.5 text-white">
                </div>
                <div>
                  <label class="block text-slate-400 mb-1">Local Gateway URL</label>
                  <input id="ur-local-url" placeholder="https://192.168.1.1" class="w-full bg-slate-900 border border-slate-700 rounded px-2.5 py-1.5 text-white font-mono">
                </div>
                <div>
                  <label class="block text-slate-400 mb-1">Local View-Only Username</label>
                  <input id="ur-local-user" placeholder="e.g. unifi-readonly" class="w-full bg-slate-900 border border-slate-700 rounded px-2.5 py-1.5 text-white">
                </div>
              </div>
              <div id="ur-direct-pass-row" class="hidden grid grid-cols-1 md:grid-cols-2 gap-2.5 items-center">
                <div>
                  <label class="flex items-center justify-between text-slate-400 mb-1">
                    <span>Local View-Only Password</span>
                    <span id="ur-has-pass-badge" class="hidden text-emerald-400 text-[10px]">✓ Saved</span>
                  </label>
                  <input id="ur-local-pass" type="password" placeholder="Leave blank to keep saved password" class="w-full bg-slate-900 border border-slate-700 rounded px-2.5 py-1.5 text-white">
                </div>
                <label class="flex items-center gap-2 text-slate-300 mt-4 cursor-pointer">
                  <input type="checkbox" id="ur-verify-ssl" class="rounded"> Verify SSL Certificate (leave unchecked for self-signed gateway IP)
                </label>
              </div>
            </div>

            <!-- CLOUD CONNECTOR FIELDS -->
            <div id="ur-cloud-box" class="hidden bg-slate-950/70 border border-slate-800 rounded p-3 space-y-2.5">
              <div>
                <label class="block text-slate-400 mb-1">UniFi Cloud Console *</label>
                <select id="ur-host-id" class="w-full bg-slate-900 border border-slate-700 rounded px-2.5 py-1.5 text-white"></select>
              </div>
              <div id="ur-override-key-wrap" class="space-y-1">
                <div class="flex items-center justify-between">
                  <label class="text-slate-300">Optional Override UniFi API Key</label>
                  <span id="ur-has-key-badge" class="hidden text-emerald-400 text-[10px]">✓ Saved</span>
                </div>
                <div class="flex flex-wrap gap-2 items-center">
                  <input id="ur-custom-key" type="password" placeholder="Leave blank to use global UniFi API key" class="flex-1 min-w-[200px] bg-slate-900 border border-slate-700 rounded px-2.5 py-1.5 text-white font-mono">
                  <label id="ur-clear-key-lbl" class="hidden flex items-center gap-1.5 text-rose-300 cursor-pointer">
                    <input type="checkbox" id="ur-clear-key" class="rounded"> Clear
                  </label>
                </div>
              </div>
            </div>

            <div class="grid grid-cols-2 sm:grid-cols-4 gap-3 items-end">
              <div>
                <label class="block text-slate-400 mb-1">Send Day</label>
                <select id="ur-day" class="w-full bg-slate-950 border border-slate-700 rounded px-2.5 py-1.5 text-white">
                  <option value="0" selected>Monday</option>
                  <option value="1">Tuesday</option>
                  <option value="2">Wednesday</option>
                  <option value="3">Thursday</option>
                  <option value="4">Friday</option>
                  <option value="5">Saturday</option>
                  <option value="6">Sunday</option>
                </select>
              </div>
              <div>
                <label class="block text-slate-400 mb-1">Send Time (UK)</label>
                <input id="ur-time" type="time" value="08:00" class="w-full bg-slate-950 border border-slate-700 rounded px-2.5 py-1.5 text-white">
              </div>
              <div>
                <label class="block text-slate-400 mb-1">Lookback (Days)</label>
                <input id="ur-lookback" type="number" min="1" max="31" value="7" class="w-full bg-slate-950 border border-slate-700 rounded px-2.5 py-1.5 text-white">
              </div>
              <div class="space-y-1 pb-1">
                <label class="flex items-center gap-2 text-slate-200 cursor-pointer"><input type="checkbox" id="ur-dpi" checked class="rounded"> App Times &amp; DPI</label>
                <label class="flex items-center gap-2 text-slate-200 cursor-pointer"><input type="checkbox" id="ur-enabled" checked class="rounded"> Schedule Active</label>
              </div>
            </div>

            <!-- DEVICE / PHONE PICKER -->
            <div class="bg-slate-950/70 border border-slate-800 rounded p-3 space-y-2.5">
              <div class="flex flex-wrap items-center justify-between gap-2">
                <span class="font-bold text-sky-300 uppercase tracking-wider text-[11px]">Tracked Staff Devices &amp; Phones (<span id="ur-selected-count">0</span> selected)</span>
                <button type="button" id="btn-ur-discover" onclick="discoverUnifiReportClients()" class="px-2.5 py-1 bg-sky-600 hover:bg-sky-500 text-white font-semibold rounded">🔍 Load Devices</button>
              </div>

              <div id="ur-discover-status" class="hidden"></div>

              <div id="ur-discover-box" class="hidden space-y-1.5">
                <input id="ur-client-filter" oninput="renderDiscoveredClients()" placeholder="Filter devices by name (e.g. iPhone, Justyna), IP, MAC..." class="w-full bg-slate-900 border border-slate-700 rounded px-2.5 py-1.5 text-white">
                <div id="ur-discover-list" class="max-h-56 overflow-y-auto divide-y divide-slate-800/70 bg-slate-900/60 border border-slate-800 rounded"></div>
              </div>

              <div class="pt-2 border-t border-slate-800/80 space-y-1.5">
                <div class="text-[10px] font-semibold uppercase tracking-wider text-slate-400">Selected Devices for This Report</div>
                <div id="ur-selected-list" class="space-y-1.5"></div>
              </div>

              <div class="flex flex-wrap gap-2 pt-2 border-t border-slate-800/80">
                <input id="ur-manual-mac" placeholder="Manual MAC (e.g. aa:bb:cc:dd:ee:ff)" class="w-48 bg-slate-900 border border-slate-700 rounded px-2 py-1 text-white font-mono">
                <input id="ur-manual-label" placeholder="Staff / Phone Label (e.g. Justyna iPhone)" class="flex-1 min-w-[160px] bg-slate-900 border border-slate-700 rounded px-2 py-1 text-white">
                <button type="button" onclick="addManualTrackedDevice()" class="px-2.5 py-1 bg-slate-800 hover:bg-slate-700 text-slate-200 rounded border border-slate-700">+ Add MAC</button>
              </div>
            </div>

            <div class="flex justify-end gap-2">
              <button type="button" onclick="closeUnifiReportForm()" class="px-3 py-1.5 bg-slate-800 hover:bg-slate-700 text-slate-300 rounded">Cancel</button>
              <button type="submit" id="btn-ur-save" class="px-4 py-1.5 bg-emerald-600 hover:bg-emerald-500 text-white font-semibold rounded">Save Weekly Report</button>
            </div>
          </form>

          <!-- ON-SITE COLLECTOR SCRIPT BOX -->
          <div id="ur-collector-box" class="hidden bg-slate-900 border border-emerald-700/70 rounded-lg p-4 space-y-2.5">
            <div class="flex flex-wrap items-center justify-between gap-2">
              <div id="ur-collector-title" class="font-bold text-emerald-300 text-sm">📋 On-Site UniFi Traffic Collector Script</div>
              <div class="flex items-center gap-1.5">
                <button type="button" id="ur-tab-ps" onclick="switchCollectorTab('powershell')" class="px-2.5 py-1 rounded bg-emerald-600 text-white font-semibold">Windows (PowerShell)</button>
                <button type="button" id="ur-tab-bash" onclick="switchCollectorTab('bash')" class="px-2.5 py-1 rounded bg-slate-800 text-slate-300">Linux (Python/Cron)</button>
                <button type="button" onclick="copyCollectorScript()" class="px-2.5 py-1 rounded bg-sky-600 hover:bg-sky-500 text-white font-semibold">📋 Copy</button>
                <button type="button" onclick="document.getElementById('ur-collector-box').classList.add('hidden')" class="px-2 py-1 text-slate-400 hover:text-white">✕</button>
              </div>
            </div>
            <div class="text-[11px] text-slate-300">
              1. Create a local <strong>View Only</strong> admin user on the client's UniFi gateway (e.g. <code>unifi-readonly</code>).<br>
              2. Replace <code>CHANGE_ME_PASSWORD</code> (and verify <code>$GatewayUrl</code>) then paste into an elevated PowerShell window on an on-site Windows server (like <code>Asterix-Hyperv</code>). It pushes in 6-hour batches with live progress and schedules an hourly sync task.
            </div>
            <pre id="ur-collector-code" class="bg-slate-950 border border-slate-800 rounded p-3 text-[11px] text-emerald-300 font-mono overflow-x-auto whitespace-pre max-h-80"></pre>
          </div>

          <!-- LIVE EMAIL PREVIEW PANE -->
          <div id="ur-preview-box" class="hidden bg-slate-900 border border-slate-700 rounded-lg overflow-hidden">
            <div class="px-3 py-2 bg-slate-950 border-b border-slate-800 flex items-center justify-between gap-2">
              <div id="ur-preview-subject" class="font-bold text-white truncate">Email Preview</div>
              <button type="button" onclick="document.getElementById('ur-preview-box').classList.add('hidden')" class="text-slate-400 hover:text-white">✕ Close Preview</button>
            </div>
            <iframe id="ur-preview-iframe" sandbox="" class="w-full h-[480px] bg-white border-0"></iframe>
          </div>

          <!-- CONFIGURED REPORTS LIST -->
          <div>
            <h4 class="text-xs font-bold uppercase tracking-wider text-slate-400 mb-2">Configured Weekly Activity Reports</h4>
            <div id="ur-list" class="space-y-2.5"></div>
          </div>
        </div>
      </div>
    `;
    document.body.appendChild(modal);
  }

  window.toggleUnifiConnFields = function () {
    const mode = document.getElementById('ur-conn-mode')?.value || 'push_agent';
    const localBox = document.getElementById('ur-local-box');
    const cloudBox = document.getElementById('ur-cloud-box');
    const passRow = document.getElementById('ur-direct-pass-row');
    const hint = document.getElementById('ur-local-hint');

    localBox?.classList.toggle('hidden', mode === 'cloud');
    cloudBox?.classList.toggle('hidden', mode !== 'cloud');
    passRow?.classList.toggle('hidden', mode !== 'direct');

    if (hint) {
      hint.textContent = mode === 'push_agent'
        ? 'Step 1: Save this report first (no devices needed yet). Step 2: Click "📋 1-Click Collector" on the saved card and run it once on an on-site machine (e.g. Hyper-V). Step 3: Edit this report and click "🔍 Load Devices" to tick the phones/staff you want emailed.'
        : 'Portal connects directly to the gateway URL over VPN/Tailscale/IP allowlist using a local View-Only UniFi account.';
    }
  };

  function populateUnifiHostDropdown(selectedHostId = '') {
    const sel = document.getElementById('ur-host-id');
    if (!sel) return;
    const hosts = (typeof UNIFI_DATA !== 'undefined' && Array.isArray(UNIFI_DATA.hosts))
      ? UNIFI_DATA.hosts.filter(h => (h.vendor || 'unifi') === 'unifi' && h.id !== 'unifi_error')
      : [];
    if (!hosts.length) {
      sel.innerHTML = `<option value="">No UniFi consoles loaded</option>`;
      return;
    }
    const sorted = hosts.slice().sort((a, b) => Number(Boolean(b.owner)) - Number(Boolean(a.owner)));
    sel.innerHTML = sorted.map(h => {
      const tag = h.owner ? '✓ Owner' : '⚠ Admin';
      const isSel = selectedHostId && String(h.id) === String(selectedHostId) ? 'selected' : '';
      return `<option value="${escapeHtml(h.id)}" data-name="${escapeHtml(h.name)}" ${isSel}>${escapeHtml(h.name)} — ${tag}</option>`;
    }).join('');
  }

  function renderSelectedDevices() {
    const box = document.getElementById('ur-selected-list');
    const cnt = document.getElementById('ur-selected-count');
    if (cnt) cnt.textContent = String(SELECTED_DEVICES.size);
    if (!box) return;
    if (SELECTED_DEVICES.size === 0) {
      box.innerHTML = `<div class="text-[11px] text-slate-500 italic">No devices selected yet.</div>`;
      return;
    }
    box.innerHTML = Array.from(SELECTED_DEVICES.entries()).map(([mac, label]) => `
      <div class="flex flex-wrap items-center gap-2 bg-slate-900 border border-slate-800 rounded px-2.5 py-1.5">
        <span class="font-mono text-[11px] text-sky-300 shrink-0">${escapeHtml(mac)}</span>
        <input value="${escapeHtml(label)}" oninput="updateSelectedDeviceLabel('${escapeHtml(mac)}', this.value)" placeholder="Staff name / phone label..." class="flex-1 min-w-[140px] bg-slate-950 border border-slate-700 rounded px-2 py-0.5 text-white text-xs">
        <button type="button" onclick="removeSelectedDevice('${escapeHtml(mac)}')" class="text-rose-400 hover:text-rose-300 px-1">✕</button>
      </div>
    `).join('');
  }

  window.updateSelectedDeviceLabel = (mac, val) => { if (SELECTED_DEVICES.has(mac)) SELECTED_DEVICES.set(mac, String(val || '').trim()); };
  window.removeSelectedDevice = (mac) => { SELECTED_DEVICES.delete(mac); renderSelectedDevices(); renderDiscoveredClients(); };

  window.addManualTrackedDevice = function () {
    const macInp = document.getElementById('ur-manual-mac');
    const lblInp = document.getElementById('ur-manual-label');
    const mac = normalizeMacJs(macInp?.value || '');
    if (!mac) return setDiscoverStatus('Enter a valid 12-hex-character MAC address (e.g. aa:bb:cc:dd:ee:ff).', 'error');
    SELECTED_DEVICES.set(mac, (lblInp?.value || '').trim() || mac);
    if (macInp) macInp.value = '';
    if (lblInp) lblInp.value = '';
    renderSelectedDevices();
    renderDiscoveredClients();
  };

  window.toggleDiscoveredDevice = function (mac, defaultName, checked) {
    if (checked) {
      if (!SELECTED_DEVICES.has(mac)) SELECTED_DEVICES.set(mac, defaultName || mac);
    } else {
      SELECTED_DEVICES.delete(mac);
    }
    renderSelectedDevices();
  };

  window.renderDiscoveredClients = function () {
    const listEl = document.getElementById('ur-discover-list');
    if (!listEl) return;
    const q = (document.getElementById('ur-client-filter')?.value || '').trim().toLowerCase();
    const matches = DISCOVERED_CLIENTS.filter(c => {
      if (!q) return true;
      return `${c.name} ${c.hostname} ${c.mac} ${c.ip} ${c.oui} ${c.essid}`.toLowerCase().includes(q);
    }).slice(0, 150);

    if (!matches.length) {
      listEl.innerHTML = `<div class="p-3 text-center text-slate-400">No devices match your filter.</div>`;
      return;
    }

    listEl.innerHTML = matches.map(c => {
      const checked = SELECTED_DEVICES.has(c.mac);
      const encName = safeJsArg(c.name || c.hostname || c.mac);
      return `
        <label class="flex items-center justify-between gap-2 px-2.5 py-2 hover:bg-slate-800/70 cursor-pointer">
          <div class="flex items-center gap-2 min-w-0">
            <input type="checkbox" ${checked ? 'checked' : ''} onchange="toggleDiscoveredDevice('${escapeHtml(c.mac)}', decodeURIComponent('${encName}'), this.checked)" class="rounded">
            <span class="w-2 h-2 rounded-full shrink-0 ${c.online ? 'bg-emerald-500' : 'bg-slate-600'}"></span>
            <span class="text-white font-medium truncate">${escapeHtml(c.name || c.mac)}</span>
            ${c.oui ? `<span class="text-[10px] text-slate-400 truncate">(${escapeHtml(c.oui)})</span>` : ''}
          </div>
          <span class="text-[10px] font-mono text-slate-400 shrink-0">${escapeHtml(c.mac)}${c.ip ? ' • ' + escapeHtml(c.ip) : ''}</span>
        </label>
      `;
    }).join('');
  };

  window.discoverUnifiReportClients = async function () {
    const mode = document.getElementById('ur-conn-mode')?.value || 'push_agent';
    const editId = document.getElementById('ur-edit-id')?.value || '';
    const btn = document.getElementById('btn-ur-discover');

    if (btn) { btn.disabled = true; btn.textContent = 'Loading...'; }
    setDiscoverStatus('Loading client devices...', 'info');
    try {
      const res = await apiFetch('/api/unifi/reports/discover-clients', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          connection_mode: mode,
          host_id: document.getElementById('ur-host-id')?.value || '',
          site_ref: document.getElementById('ur-site-ref')?.value.trim() || 'default',
          report_id: editId ? Number(editId) : null,
          custom_api_key: document.getElementById('ur-custom-key')?.value.trim() || '',
          local_url: document.getElementById('ur-local-url')?.value.trim() || '',
          local_user: document.getElementById('ur-local-user')?.value.trim() || '',
          local_pass: document.getElementById('ur-local-pass')?.value.trim() || '',
          verify_ssl: Boolean(document.getElementById('ur-verify-ssl')?.checked)
        })
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        setDiscoverStatus(data.detail || `Failed to load clients (HTTP ${res.status}).`, 'error');
        return;
      }
      DISCOVERED_CLIENTS = Array.isArray(data.clients) ? data.clients : [];
      if (DISCOVERED_CLIENTS.length === 0) {
        setDiscoverStatus('Connected, but 0 client devices were returned.', 'error');
        document.getElementById('ur-discover-box')?.classList.add('hidden');
      } else {
        setDiscoverStatus(`Loaded ${DISCOVERED_CLIENTS.length} device(s). Tick the staff phones/devices to track:`, 'ok');
        const box = document.getElementById('ur-discover-box');
        if (box) {
          box.classList.remove('hidden');
          renderDiscoveredClients();
          box.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
        }
      }
    } catch (err) {
      setDiscoverStatus(`Network error: ${err?.message || err}`, 'error');
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = '🔍 Load Devices'; }
    }
  };

  window.openUnifiReportsModal = async function () {
    if (typeof CURRENT_ROLE !== 'undefined' && CURRENT_ROLE === 'staff') {
      return showToast('Full or Mid admin permissions required for Weekly Reports.', true);
    }
    ensureUnifiReportsModalDom();
    closeUnifiReportForm();
    document.getElementById('ur-preview-box')?.classList.add('hidden');
    document.getElementById('ur-collector-box')?.classList.add('hidden');
    openModal('modal-unifi-reports');
    await loadUnifiReports();
  };

  window.openUnifiReportForm = function (reportId = null) {
    const form = document.getElementById('ur-form');
    if (!form) return;
    form.reset();
    SELECTED_DEVICES = new Map();
    DISCOVERED_CLIENTS = [];
    setDiscoverStatus('');
    document.getElementById('ur-discover-box')?.classList.add('hidden');
    document.getElementById('ur-preview-box')?.classList.add('hidden');
    document.getElementById('ur-collector-box')?.classList.add('hidden');
    document.getElementById('ur-edit-id').value = reportId ? String(reportId) : '';
    document.getElementById('ur-form-title').textContent = reportId ? 'Edit Weekly Activity Report' : 'New Weekly Activity Report';

    document.getElementById('ur-has-key-badge')?.classList.add('hidden');
    document.getElementById('ur-clear-key-lbl')?.classList.add('hidden');
    document.getElementById('ur-has-pass-badge')?.classList.add('hidden');

    if (reportId) {
      const r = UNIFI_REPORTS_CACHE.find(x => Number(x.id) === Number(reportId));
      if (r) {
        populateUnifiHostDropdown(r.host_id);
        document.getElementById('ur-name').value = r.name || '';
        document.getElementById('ur-conn-mode').value = r.connection_mode || 'push_agent';
        document.getElementById('ur-recipients').value = r.recipients || '';
        document.getElementById('ur-site-ref').value = r.site_ref || 'default';
        document.getElementById('ur-host-name-text').value = r.host_name || '';
        document.getElementById('ur-local-url').value = r.local_url || '';
        document.getElementById('ur-local-user').value = r.local_user || '';
        document.getElementById('ur-verify-ssl').checked = Boolean(r.verify_ssl);
        document.getElementById('ur-day').value = String(r.schedule_day ?? 0);
        document.getElementById('ur-time').value = r.schedule_time || '08:00';
        document.getElementById('ur-lookback').value = Number(r.lookback_days || 7);
        document.getElementById('ur-dpi').checked = Boolean(r.include_dpi);
        document.getElementById('ur-enabled').checked = Boolean(r.enabled);
        if (r.has_custom_key) {
          document.getElementById('ur-has-key-badge')?.classList.remove('hidden');
          document.getElementById('ur-clear-key-lbl')?.classList.remove('hidden');
        }
        if (r.has_local_pass) {
          document.getElementById('ur-has-pass-badge')?.classList.remove('hidden');
        }
        (r.devices || []).forEach(d => { if (d.mac) SELECTED_DEVICES.set(d.mac, d.label || d.mac); });
      }
    } else {
      populateUnifiHostDropdown();
      document.getElementById('ur-conn-mode').value = 'push_agent';
    }

    toggleUnifiConnFields();
    renderSelectedDevices();
    form.classList.remove('hidden');
  };

  window.closeUnifiReportForm = () => document.getElementById('ur-form')?.classList.add('hidden');

  window.showCollectorScript = async function (reportId) {
    const res = await apiFetch(`/api/unifi/reports/${reportId}/collector-script`);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) return showToast(data.detail || 'Could not generate collector script.', true);
    COLLECTOR_SCRIPTS = { powershell: data.powershell || '', bash: data.bash || '', tab: 'powershell' };
    document.getElementById('ur-collector-title').textContent = `📋 On-Site Collector Script for Report #${reportId} (${data.backfill_hours || 168}h backfill)`;
    switchCollectorTab('powershell');
    const box = document.getElementById('ur-collector-box');
    box?.classList.remove('hidden');
    box?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  };

  window.switchCollectorTab = function (tab) {
    COLLECTOR_SCRIPTS.tab = tab;
    const psBtn = document.getElementById('ur-tab-ps');
    const bBtn = document.getElementById('ur-tab-bash');
    const code = document.getElementById('ur-collector-code');
    if (psBtn) psBtn.className = tab === 'powershell' ? 'px-2.5 py-1 rounded bg-emerald-600 text-white font-semibold' : 'px-2.5 py-1 rounded bg-slate-800 text-slate-300';
    if (bBtn) bBtn.className = tab === 'bash' ? 'px-2.5 py-1 rounded bg-emerald-600 text-white font-semibold' : 'px-2.5 py-1 rounded bg-slate-800 text-slate-300';
    if (code) code.textContent = tab === 'bash' ? COLLECTOR_SCRIPTS.bash : COLLECTOR_SCRIPTS.powershell;
  };

  window.copyCollectorScript = function () {
    const txt = document.getElementById('ur-collector-code')?.textContent || '';
    navigator.clipboard.writeText(txt);
    showToast('Collector script copied to clipboard!');
  };

  window.backfillUnifiReportNow = async function (reportId) {
    const btn = document.getElementById(`btn-ur-bf-${reportId}`);
    if (btn) { btn.disabled = true; btn.textContent = 'Pulling...'; }
    showToast('Backfilling hourly history from UniFi gateway...');
    try {
      const res = await apiFetch(`/api/unifi/reports/${reportId}/backfill`, { method: 'POST' });
      const data = await res.json().catch(() => ({}));
      if (res.ok) {
        showToast(`Backfill complete: ${data.hours_fetched || 0}h fetched, ${data.rows_saved || 0} app rows stored.`);
        await loadUnifiReports();
      } else {
        showToast(data.detail || 'Backfill failed.', true);
      }
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = '📥 Backfill'; }
    }
  };

  window.loadUnifiReports = async function () {
    const listEl = document.getElementById('ur-list');
    const metaEl = document.getElementById('ur-meta');
    if (!listEl) return;
    try {
      const res = await apiFetch('/api/unifi/reports');
      if (!res.ok) return;
      const data = await res.json();
      UNIFI_REPORTS_CACHE = data.reports || [];
      if (metaEl) {
        metaEl.textContent = `${UNIFI_REPORTS_CACHE.length} report(s) • ${data.dpi_catalog_count || 0} UniFi app names cached • Server: ${data.server_time_uk || ''}`;
      }
      if (!UNIFI_REPORTS_CACHE.length) {
        listEl.innerHTML = `<div class="p-6 text-center text-slate-500 card">No weekly UniFi reports configured yet. Click <strong>+ New Weekly Report</strong> above.</div>`;
        return;
      }

      listEl.innerHTML = UNIFI_REPORTS_CACHE.map(r => {
        const modeLbl = r.connection_mode === 'push_agent' ? 'On-Site Collector' : (r.connection_mode === 'direct' ? 'Direct Gateway' : 'Cloud Connector');
        const lastSent = r.last_sent_ts ? new Date(r.last_sent_ts * 1000).toLocaleString([], { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' }) : 'Never';
        const lastPush = r.last_push_ts ? new Date(r.last_push_ts * 1000).toLocaleString([], { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' }) : 'Waiting for first push';
        const expectedHrs = Number(r.lookback_days || 7) * 24;
        const hrsStored = Number(r.hours_stored || 0);
        const covColor = hrsStored >= Math.floor(expectedHrs * 0.5) ? 'text-emerald-400' : 'text-amber-300';
        const devPills = (r.devices || []).length
          ? r.devices.map(d => `<span class="px-1.5 py-0.5 rounded bg-slate-950 border border-slate-800 text-slate-300 text-[10px]">${escapeHtml(d.label || d.mac)}</span>`).join(' ')
          : `<span class="text-[11px] text-amber-300">No devices selected yet — run collector then click Edit → Load Devices</span>`;

        return `
          <div class="card p-3.5 space-y-2">
            <div class="flex flex-wrap items-start justify-between gap-2">
              <div class="min-w-0">
                <div class="flex items-center gap-2 flex-wrap">
                  <span class="font-bold text-white text-sm">${escapeHtml(r.name)}</span>
                  <span class="px-1.5 py-0.5 rounded bg-indigo-950 text-indigo-300 border border-indigo-800/60 text-[10px]">${escapeHtml(modeLbl)}</span>
                </div>
                <div class="text-[11px] text-slate-400 mt-0.5">
                  Gateway: <strong class="text-sky-300">${escapeHtml(r.host_name || r.local_url || r.host_id)}</strong> •
                  Schedule: <strong class="text-slate-200">Every ${escapeHtml(r.schedule_day_name)} ${escapeHtml(r.schedule_time)} UK</strong> (${Number(r.lookback_days || 7)}d)
                </div>
                <div class="text-[11px] text-slate-400">
                  To: <span class="text-emerald-300 font-mono">${escapeHtml(r.recipients)}</span> •
                  Coverage: <strong class="${covColor}">${escapeHtml(r.coverage_label || '0h stored')}</strong> (${Number(r.traffic_rows || 0)} rows / ${Number(r.discovered_clients || 0)} clients)
                </div>
              </div>
              <span class="px-1.5 py-0.5 rounded text-[10px] ${r.enabled ? 'bg-emerald-950 text-emerald-300' : 'bg-slate-800 text-slate-400'}">${r.enabled ? 'Active' : 'Paused'}</span>
            </div>
            <div class="flex flex-wrap gap-1">${devPills}</div>
            ${r.last_error ? `<div class="text-[11px] text-rose-400">Last error: ${escapeHtml(r.last_error)}</div>` : ''}
            <div class="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-800">
              <span class="text-[10px] text-slate-500">Last sent: ${escapeHtml(lastSent)}${r.connection_mode === 'push_agent' ? ` • Last push: ${escapeHtml(lastPush)}` : ''}</span>
              <div class="flex flex-wrap items-center gap-1.5">
                ${r.connection_mode === 'push_agent'
                  ? `<button type="button" onclick="showCollectorScript(${Number(r.id)})" class="px-2.5 py-1 bg-amber-900/70 hover:bg-amber-700 text-amber-200 rounded border border-amber-700/60 font-semibold">📋 1-Click Collector</button>`
                  : `<button type="button" id="btn-ur-bf-${Number(r.id)}" onclick="backfillUnifiReportNow(${Number(r.id)})" class="px-2.5 py-1 bg-amber-900/70 hover:bg-amber-700 text-amber-200 rounded border border-amber-700/60 font-semibold">📥 Backfill</button>`}
                <button type="button" id="btn-ur-prev-${Number(r.id)}" onclick="previewUnifiReport(${Number(r.id)})" class="px-2.5 py-1 bg-slate-800 hover:bg-slate-700 text-sky-300 rounded border border-slate-700 font-semibold">👁 Preview</button>
                <button type="button" id="btn-ur-send-${Number(r.id)}" onclick="sendUnifiReportNow(${Number(r.id)})" class="px-2.5 py-1 bg-emerald-600 hover:bg-emerald-500 text-white rounded font-semibold">✉ Send Now</button>
                <button type="button" onclick="openUnifiReportForm(${Number(r.id)})" class="px-2 py-1 bg-slate-800 hover:bg-slate-700 text-slate-200 rounded border border-slate-700">Edit</button>
                <button type="button" onclick="deleteUnifiReport(${Number(r.id)})" class="px-2 py-1 bg-rose-950/80 hover:bg-rose-700 text-rose-300 rounded">🗑</button>
              </div>
            </div>
          </div>
        `;
      }).join('');
    } catch (e) {
      showToast('Failed to load UniFi weekly reports.', true);
    }
  };

  window.submitUnifiReportForm = async function (e) {
    e.preventDefault();
    const mode = document.getElementById('ur-conn-mode').value;
    if (mode !== 'push_agent' && SELECTED_DEVICES.size === 0) {
      setDiscoverStatus('Select or add at least one device/phone before saving.', 'error');
      return;
    }
    const editId = document.getElementById('ur-edit-id').value;
    const hostSel = document.getElementById('ur-host-id');
    const hostName = mode === 'cloud'
      ? (hostSel.selectedOptions[0]?.dataset?.name || hostSel.value)
      : (document.getElementById('ur-host-name-text').value.trim() || document.getElementById('ur-local-url').value.trim());

    const btn = document.getElementById('btn-ur-save');
    if (btn) { btn.disabled = true; btn.textContent = 'Saving...'; }

    const payload = {
      name: document.getElementById('ur-name').value.trim(),
      connection_mode: mode,
      host_id: mode === 'cloud' ? hostSel.value : '',
      host_name: hostName,
      site_ref: document.getElementById('ur-site-ref').value.trim() || 'default',
      local_url: document.getElementById('ur-local-url').value.trim(),
      local_user: document.getElementById('ur-local-user').value.trim(),
      local_pass: document.getElementById('ur-local-pass')?.value.trim() || '',
      verify_ssl: Boolean(document.getElementById('ur-verify-ssl')?.checked),
      custom_api_key: document.getElementById('ur-custom-key')?.value.trim() || '',
      clear_custom_key: Boolean(document.getElementById('ur-clear-key')?.checked),
      recipients: document.getElementById('ur-recipients').value.trim(),
      devices: Array.from(SELECTED_DEVICES.entries()).map(([mac, label]) => ({ mac, label })),
      enabled: document.getElementById('ur-enabled').checked,
      schedule_day: Number(document.getElementById('ur-day').value || 0),
      schedule_time: document.getElementById('ur-time').value || '08:00',
      lookback_days: Number(document.getElementById('ur-lookback').value || 7),
      include_dpi: document.getElementById('ur-dpi').checked
    };

    try {
      const url = editId ? `/api/unifi/reports/${editId}` : '/api/unifi/reports';
      const res = await apiFetch(url, {
        method: editId ? 'PUT' : 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      const data = await res.json().catch(() => ({}));
      if (res.ok) {
        closeUnifiReportForm();
        showToast(editId ? 'Weekly report updated.' : 'Weekly report created.');
        await loadUnifiReports();
        if (!editId && mode === 'push_agent' && data.id) {
          showCollectorScript(data.id);
        }
      } else {
        setDiscoverStatus(data.detail || 'Failed to save report.', 'error');
      }
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = 'Save Weekly Report'; }
    }
  };

  window.previewUnifiReport = async function (reportId) {
    const btn = document.getElementById(`btn-ur-prev-${reportId}`);
    if (btn) { btn.disabled = true; btn.textContent = 'Building...'; }
    try {
      const res = await apiFetch(`/api/unifi/reports/${reportId}/preview`, { method: 'POST' });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) return showToast(data.detail || 'Preview failed.', true);
      document.getElementById('ur-preview-subject').textContent = `Preview: ${data.subject || ''}`;
      document.getElementById('ur-preview-iframe').srcdoc = data.html || '';
      const box = document.getElementById('ur-preview-box');
      box?.classList.remove('hidden');
      box?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
      await loadUnifiReports();
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = '👁 Preview'; }
    }
  };

  window.sendUnifiReportNow = async function (reportId) {
    if (!confirm('Generate and email this activity report now?')) return;
    const btn = document.getElementById(`btn-ur-send-${reportId}`);
    if (btn) { btn.disabled = true; btn.textContent = 'Sending...'; }
    try {
      const res = await apiFetch(`/api/unifi/reports/${reportId}/send`, { method: 'POST' });
      const data = await res.json().catch(() => ({}));
      if (res.ok) {
        showToast(`Activity report emailed to ${data.recipients || 'recipient(s)'}!`);
        await loadUnifiReports();
      } else {
        showToast(data.detail || 'Failed to send report.', true);
      }
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = '✉ Send Now'; }
    }
  };

  window.deleteUnifiReport = async function (reportId) {
    if (!confirm('Delete this weekly activity report and its collected hourly history?')) return;
    const res = await apiFetch(`/api/unifi/reports/${reportId}`, { method: 'DELETE' });
    if (res.ok) {
      showToast('Weekly report deleted.');
      await loadUnifiReports();
    } else {
      showToast('Failed to delete report.', true);
    }
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', injectUnifiReportsButton);
  } else {
    injectUnifiReportsButton();
  }
})();
