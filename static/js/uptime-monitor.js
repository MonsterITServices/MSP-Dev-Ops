let UPTIME_DATA = { monitors: [], incidents: [], stats: { total: 0, up: 0, down: 0 } };
let UPTIME_STATUS_FILTER = 'all';

async function loadUptimeOverview() {
  try {
    const res = await apiFetch('/api/uptime/overview');
    if (!res.ok) return;
    UPTIME_DATA = await res.json();

    const st = UPTIME_DATA.stats || {};
    const navBadge = document.getElementById('nav-count-uptime');
    const summaryEl = document.getElementById('uptime-summary');

    if (st.down > 0) {
      if (navBadge) {
        navBadge.textContent = `${st.down} DOWN`;
        navBadge.className = 'px-1.5 py-0.5 rounded bg-rose-600 text-white font-bold text-[10px] animate-pulse';
      }
      if (summaryEl) {
        summaryEl.textContent = `(${st.down} DOWN / ${st.total} monitored)`;
        summaryEl.className = 'text-[11px] font-bold normal-case text-rose-400 animate-pulse';
      }
    } else {
      if (navBadge) {
        navBadge.textContent = st.total > 0 ? `${st.up}/${st.total}` : '0';
        navBadge.className = st.total > 0
          ? 'px-1.5 py-0.5 rounded bg-emerald-950 text-emerald-300 text-[10px]'
          : 'px-1.5 py-0.5 rounded bg-slate-800 text-slate-300 text-[10px]';
      }
      if (summaryEl) {
        summaryEl.textContent = st.total > 0 ? `(All ${st.total} websites UP)` : '(No websites added yet)';
        summaryEl.className = 'text-[11px] font-normal normal-case text-emerald-400';
      }
    }

    renderUptimeView();
  } catch (e) {}
}

function setUptimeStatusFilter(mode) {
  UPTIME_STATUS_FILTER = mode;
  ['all', 'down', 'up'].forEach(k => {
    const btn = document.getElementById(`upflt-${k}`);
    if (!btn) return;
    btn.className = k === mode
      ? 'px-2.5 py-1 rounded bg-emerald-600 text-white font-semibold'
      : 'px-2.5 py-1 rounded bg-slate-900 text-slate-300 border border-slate-800 hover:bg-slate-800';
  });
  renderUptimeView();
}

function buildUptimeSparkline(checks) {
  const pts = Array.isArray(checks) ? checks : [];
  if (!pts.length) {
    return `<div class="h-12 flex items-center justify-center text-[10px] text-slate-500 bg-slate-950/60 rounded border border-slate-800/80">Awaiting first check...</div>`;
  }

  const slots = 48;
  const padded = [];
  const padCount = Math.max(0, slots - pts.length);
  for (let i = 0; i < padCount; i++) padded.push(null);
  pts.slice(-slots).forEach(p => padded.push(p));

  const maxLat = Math.max(500, ...pts.map(p => (p.ok ? (p.latency_ms || 80) : 2000)));
  const w = 360;
  const h = 44;
  const barW = (w / slots) - 1.5;

  const bars = padded.map((p, idx) => {
    const x = idx * (w / slots) + 0.75;
    if (!p) {
      return `<rect x="${x.toFixed(1)}" y="${h - 3}" width="${barW.toFixed(1)}" height="3" rx="1" fill="#1e293b" />`;
    }
    const isOk = Boolean(p.ok);
    const fill = isOk ? ((p.latency_ms || 0) > 1500 ? '#f59e0b' : '#10b981') : '#f43f5e';
    const val = isOk ? Math.max(60, p.latency_ms || 80) : maxLat;
    const barH = Math.max(7, Math.min(h - 3, Math.round((val / maxLat) * (h - 4))));
    const y = h - barH;
    const dt = p.ts ? new Date(p.ts * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : '';
    const tip = `${dt} — ${isOk ? 'UP' : 'DOWN'} — ${p.note || `${p.latency_ms}ms`}`;
    return `<rect x="${x.toFixed(1)}" y="${y}" width="${barW.toFixed(1)}" height="${barH}" rx="1" fill="${fill}"><title>${escapeHtml(tip)}</title></rect>`;
  }).join('');

  return `
    <div class="bg-slate-950/75 border border-slate-800/80 rounded p-2">
      <svg viewBox="0 0 ${w} ${h}" class="w-full h-11 overflow-visible" preserveAspectRatio="none">
        ${bars}
      </svg>
      <div class="flex items-center justify-between text-[9px] text-slate-500 mt-1 font-mono">
        <span>24h history</span>
        <span>${pts.length} probe${pts.length === 1 ? '' : 's'}</span>
        <span>Now</span>
      </div>
    </div>
  `;
}

function renderUptimeView() {
  const grid = document.getElementById('uptime-grid');
  if (!grid) return;

  const q = (document.getElementById('uptime-filter')?.value || '').trim().toLowerCase();
  const list = (UPTIME_DATA.monitors || []).filter(m => {
    if (UPTIME_STATUS_FILTER === 'down' && m.current_status !== 'down') return false;
    if (UPTIME_STATUS_FILTER === 'up' && m.current_status !== 'up') return false;
    if (!q) return true;
    return `${m.name} ${m.url} ${m.origin_ip} ${m.last_error}`.toLowerCase().includes(q);
  });

  if (!list.length) {
    grid.innerHTML = `
      <div class="col-span-full card p-4 text-xs text-slate-400 flex flex-wrap items-center justify-between gap-2">
        <span>No website monitors match your filter. Add client websites or import your WordPress Fleet in one click.</span>
        <div class="flex gap-2">
          <button type="button" onclick="importWpSitesToUptime()" class="px-3 py-1.5 bg-slate-800 hover:bg-slate-700 text-sky-300 border border-slate-700 rounded font-semibold">⚡ Import WP Sites</button>
          <button type="button" onclick="openUptimeModal()" class="px-3 py-1.5 bg-emerald-600 hover:bg-emerald-500 text-white rounded font-semibold">+ Add Website</button>
        </div>
      </div>
    `;
    return;
  }

  grid.innerHTML = list.map(m => {
    const isDown = m.current_status === 'down';
    const isUp = m.current_status === 'up';
    const isHeartbeat = m.check_mode === 'heartbeat';
    const borderCls = isDown ? 'border-rose-600/80 bg-rose-950/10' : 'border-slate-800';
    const statusBadge = isDown
      ? `<span class="px-2 py-0.5 rounded bg-rose-600 text-white font-bold text-[10px] animate-pulse">● DOWN</span>`
      : (isUp
        ? `<span class="px-2 py-0.5 rounded bg-emerald-950 text-emerald-400 border border-emerald-700/60 font-semibold text-[10px]">● UP</span>`
        : `<span class="px-2 py-0.5 rounded bg-amber-950 text-amber-300 border border-amber-700/60 text-[10px]">● ${isHeartbeat ? 'Awaiting Beat' : 'Checking'}</span>`);

    const modeTag = isHeartbeat
      ? `<span class="px-1.5 py-0.5 rounded bg-cyan-950 text-cyan-300 border border-cyan-800/60 text-[10px] font-mono" title="Site pushes heartbeat via WP plugin">💓 WP Push • ${Number(m.interval_sec || 60)}s</span>`
      : (m.origin_ip
        ? `<span class="px-1.5 py-0.5 rounded bg-indigo-950 text-indigo-300 border border-indigo-800/60 text-[10px] font-mono" title="Direct origin check bypassing CDN">Origin ${escapeHtml(m.origin_ip)}</span>`
        : `<span class="px-1.5 py-0.5 rounded bg-slate-900 text-slate-400 border border-slate-800 text-[10px]">${escapeHtml((m.check_mode || 'http').toUpperCase())} • ${Number(m.interval_sec || 60)}s</span>`);

    const lastStr = m.last_check_ts ? new Date(m.last_check_ts * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }) : '-';
    const sslHtml = (m.ssl_days_left !== null && m.ssl_days_left !== undefined)
      ? `<span class="${m.ssl_days_left <= 14 ? 'text-amber-400 font-bold' : 'text-slate-400'}">SSL: ${Number(m.ssl_days_left)}d</span>`
      : '';

    const metricLabel = isHeartbeat
      ? `<span>Beat: <strong class="${isDown ? 'text-rose-400' : 'text-cyan-300'}">${escapeHtml(m.heartbeat_info || 'Waiting')}</strong></span>`
      : `<span>Ping: <strong class="${isDown ? 'text-rose-400' : 'text-slate-200'}">${Number(m.last_latency_ms || 0)}ms</strong></span>`;

    return `
      <div class="card p-3.5 flex flex-col justify-between gap-2.5 text-xs border ${borderCls}">
        <div class="space-y-2">
          <div class="flex items-start justify-between gap-2">
            <div class="min-w-0">
              <div class="font-bold text-white text-sm truncate">${escapeHtml(m.name)}</div>
              <a href="${safeHref(m.url)}" target="_blank" rel="noopener noreferrer" class="text-[11px] text-sky-400 hover:underline font-mono truncate block">${escapeHtml(m.url)}</a>
            </div>
            <div class="shrink-0">${statusBadge}</div>
          </div>

          <div class="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-400 font-mono">
            ${metricLabel}
            <span>24h: <strong class="${m.uptime_24h_pct >= 99.5 ? 'text-emerald-400' : 'text-amber-400'}">${escapeHtml(String(m.uptime_24h_pct))}%</strong></span>
            ${sslHtml}
            ${modeTag}
          </div>

          ${buildUptimeSparkline(m.history)}

          ${isDown && m.last_error ? `<div class="text-[11px] text-rose-300 bg-rose-950/60 border border-rose-800/70 rounded px-2 py-1 break-words">${escapeHtml(m.last_error)}</div>` : ''}
        </div>

        ${isDown && m.is_silenced ? `
          <div class="flex items-center justify-between gap-2 bg-amber-950/50 border border-amber-700/60 rounded px-2 py-1 text-[10px] text-amber-200">
            <span>🔇 Alert silenced ${Number(m.silenced_until) > 0 ? 'until ' + new Date(Number(m.silenced_until) * 1000).toLocaleTimeString([], {hour:'2-digit', minute:'2-digit'}) : 'until recovered'}</span>
            <button type="button" onclick="silenceUptimeSite(${Number(m.id)}, -1)" class="px-1.5 py-0.5 rounded bg-amber-600 hover:bg-amber-500 text-slate-950 font-bold">🔊 Unsilence</button>
          </div>
        ` : ''}

        <div class="pt-2 border-t border-slate-800 flex items-center justify-between gap-2 text-[11px]">
          <span class="text-slate-500 font-mono">${isHeartbeat ? 'Last beat' : 'Checked'}: ${escapeHtml(lastStr)}</span>
          <div class="flex items-center gap-1.5 shrink-0">
            ${isDown && !m.is_silenced ? `<button type="button" onclick="silenceUptimeSite(${Number(m.id)}, 0)" title="Silence down voice/sound alert until site recovers" class="px-2 py-0.5 rounded bg-amber-600 hover:bg-amber-500 text-slate-950 font-bold">🔇 Silence</button>` : ''}
            <button type="button" onclick="checkUptimeMonitorNow(${Number(m.id)})" title="Check right now" class="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700">↻</button>
            <button type="button" onclick="openUptimeModal(${Number(m.id)})" class="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-sky-300 border border-slate-700">Edit</button>
            <button type="button" onclick="deleteUptimeMonitor(${Number(m.id)})" class="px-2 py-0.5 rounded bg-rose-950/70 hover:bg-rose-700 text-rose-300">🗑</button>
          </div>
        </div>
      </div>
    `;
  }).join('');
}

window.toggleUptimeModeFields = function () {
  const mode = document.getElementById('up-mode')?.value || 'both';
  const hbBox = document.getElementById('up-heartbeat-box');
  if (hbBox) {
    hbBox.classList.toggle('hidden', mode !== 'heartbeat');
  }
};

window.copyHeartbeatSecret = function () {
  const el = document.getElementById('up-hb-secret');
  if (!el || !el.value) return;
  navigator.clipboard?.writeText(el.value).then(() => showToast('Heartbeat secret copied.'));
};

window.rotateHeartbeatSecret = async function () {
  const editId = document.getElementById('up-edit-id')?.value;
  if (!editId) return;
  if (!confirm('Generate a new unique Heartbeat Secret for this site? You will need to update it in WordPress.')) return;

  const res = await apiFetch(`/api/uptime/monitors/${editId}/rotate-secret`, { method: 'POST' });
  const data = await res.json().catch(() => ({}));
  if (res.ok && data.heartbeat_secret) {
    const el = document.getElementById('up-hb-secret');
    if (el) el.value = data.heartbeat_secret;
    const m = (UPTIME_DATA.monitors || []).find(x => Number(x.id) === Number(editId));
    if (m) m.heartbeat_secret = data.heartbeat_secret;
    showToast('New unique secret generated. Update WordPress plugin settings.');
  } else {
    showToast(data.detail || 'Failed to rotate secret.', true);
  }
};

function ensureUptimeModalDom() {
  if (document.getElementById('modal-uptime')) return;
  const modal = document.createElement('div');
  modal.id = 'modal-uptime';
  modal.className = 'fixed inset-0 modal-bg hidden items-center justify-center z-50 p-4';
  modal.innerHTML = `
    <div class="card max-w-xl w-full p-6 max-h-[92vh] overflow-y-auto shadow-2xl">
      <div class="flex items-center justify-between mb-4">
        <h3 id="up-modal-title" class="text-base font-bold text-white">🟢 Add Website Uptime Monitor</h3>
        <button type="button" onclick="closeModal('modal-uptime')" class="text-slate-400 hover:text-white">✕</button>
      </div>
      <form onsubmit="submitUptimeMonitor(event)" class="space-y-3 text-xs">
        <input type="hidden" id="up-edit-id" value="">

        <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <label class="block text-slate-400 mb-1">Website / Client Name *</label>
            <input id="up-name" required placeholder="e.g. Client Main Website" class="w-full bg-slate-900 border border-slate-700 rounded px-3 py-2 text-white">
          </div>
          <div>
            <label class="block text-slate-400 mb-1">Website URL *</label>
            <input id="up-url" required placeholder="https://www.clientdomain.co.uk" class="w-full bg-slate-900 border border-slate-700 rounded px-3 py-2 text-white font-mono">
          </div>
        </div>

        <div class="bg-slate-900/80 border border-indigo-800/50 rounded p-3 space-y-2.5">
          <div class="font-bold text-indigo-300 uppercase tracking-wider text-[10px]">Origin &amp; Continuous Probe Settings</div>
          <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label class="block text-slate-400 mb-1">Origin Server IP (Optional — Bypasses CDN)</label>
              <input id="up-origin-ip" placeholder="e.g. 212.227.x.x (blank = DNS + no-cache)" class="w-full bg-slate-950 border border-slate-700 rounded px-2.5 py-1.5 text-white font-mono">
            </div>
            <div>
              <label class="block text-slate-400 mb-1">Probe Method</label>
              <select id="up-mode" onchange="toggleUptimeModeFields()" class="w-full bg-slate-950 border border-slate-700 rounded px-2.5 py-1.5 text-white">
                <option value="both" selected>TCP Port Ping + HTTPS Origin Check</option>
                <option value="http">HTTPS Origin Check Only</option>
                <option value="tcp">TCP Port Ping Only</option>
                <option value="heartbeat">💓 Push Heartbeat (WP Plugin)</option>
              </select>
            </div>
          </div>

          <div id="up-heartbeat-box" class="hidden bg-cyan-950/30 border border-cyan-800/60 rounded p-2.5 space-y-2">
            <div class="text-[11px] text-cyan-300 font-semibold">WordPress Plugin Push Heartbeat Config (Unique Per Site)</div>
            <div class="text-[10px] text-slate-300">
              In WP Admin → <strong>Settings → Grafana Bridge</strong>, enable Push Heartbeat and paste these values:
            </div>
            <div>
              <label class="block text-slate-400 text-[10px] mb-0.5">Heartbeat Endpoint URL</label>
              <input id="up-hb-url" readonly class="w-full bg-slate-950 border border-slate-800 rounded px-2 py-1 text-emerald-400 font-mono text-[11px] select-all">
            </div>
            <div>
              <label class="block text-slate-400 text-[10px] mb-0.5">Site Heartbeat Secret</label>
              <div class="flex gap-1.5">
                <input id="up-hb-secret" readonly placeholder="Auto-generated when you save this monitor" class="flex-1 bg-slate-950 border border-slate-800 rounded px-2 py-1 text-amber-300 font-mono text-[11px] select-all">
                <button type="button" onclick="copyHeartbeatSecret()" class="px-2.5 py-1 bg-slate-800 hover:bg-slate-700 text-slate-200 rounded border border-slate-700 text-[11px]">Copy</button>
                <button type="button" id="btn-hb-rotate" onclick="rotateHeartbeatSecret()" title="Generate a new unique secret for this site" class="px-2.5 py-1 bg-amber-950/70 hover:bg-amber-800/80 text-amber-200 rounded border border-amber-700/60 text-[11px]">↻ Rotate</button>
              </div>
            </div>
          </div>

          <div class="grid grid-cols-3 gap-2.5">
            <div>
              <label class="block text-slate-400 mb-1">Check Interval</label>
              <select id="up-interval" class="w-full bg-slate-950 border border-slate-700 rounded px-2.5 py-1.5 text-white">
                <option value="30">Every 30 sec</option>
                <option value="60" selected>Every 60 sec</option>
                <option value="120">Every 2 min</option>
                <option value="300">Every 5 min</option>
              </select>
            </div>
            <div>
              <label class="block text-slate-400 mb-1">TCP Port</label>
              <input id="up-port" type="number" min="1" max="65535" value="443" class="w-full bg-slate-950 border border-slate-700 rounded px-2.5 py-1.5 text-white font-mono">
            </div>
            <div>
              <label class="block text-slate-400 mb-1">Alert After Fails</label>
              <input id="up-threshold" type="number" min="1" max="10" value="2" class="w-full bg-slate-950 border border-slate-700 rounded px-2.5 py-1.5 text-white">
            </div>
          </div>

          <div>
            <label class="block text-slate-400 mb-1">Expected Page Keyword (Optional — catches blank PHP/DB errors)</label>
            <input id="up-keyword" placeholder="e.g. Monster IT (must appear in HTML response)" class="w-full bg-slate-950 border border-slate-700 rounded px-2.5 py-1.5 text-white">
          </div>
        </div>

        <div class="bg-slate-900/80 border border-slate-800 rounded p-3 space-y-2">
          <div class="font-bold text-emerald-400 uppercase tracking-wider text-[10px]">Down &amp; Recovery Alert Channels</div>
          <div class="flex flex-wrap gap-4 text-slate-200">
            <label class="flex items-center gap-1.5 cursor-pointer"><input type="checkbox" id="up-alert-email" checked class="rounded"> Email Alert</label>
            <label class="flex items-center gap-1.5 cursor-pointer"><input type="checkbox" id="up-alert-webhook" checked class="rounded"> Discord / Teams Webhook</label>
            <label class="flex items-center gap-1.5 cursor-pointer"><input type="checkbox" id="up-verify-ssl" checked class="rounded"> Verify SSL</label>
            <label class="flex items-center gap-1.5 cursor-pointer"><input type="checkbox" id="up-enabled" checked class="rounded"> Active</label>
          </div>
          <div>
            <label class="block text-slate-400 mb-1">Optional WhatsApp Alert Number (e.g. 07700900123)</label>
            <input id="up-wa-to" placeholder="Leave blank unless you want WhatsApp down/recovery messages" class="w-full bg-slate-950 border border-slate-700 rounded px-2.5 py-1.5 text-white font-mono">
          </div>
        </div>

        <div class="flex justify-end gap-2 pt-2">
          <button type="button" onclick="closeModal('modal-uptime')" class="px-4 py-2 bg-slate-800 rounded text-slate-300">Cancel</button>
          <button type="submit" id="btn-up-save" class="px-4 py-2 bg-emerald-600 hover:bg-emerald-500 text-white font-semibold rounded">Save Monitor</button>
        </div>
      </form>
    </div>
  `;
  document.body.appendChild(modal);
}

window.openUptimeModal = function (monitorId = null) {
  ensureUptimeModalDom();
  document.getElementById('up-edit-id').value = monitorId ? String(monitorId) : '';
  document.getElementById('up-modal-title').textContent = monitorId ? '✎ Edit Website Uptime Monitor' : '🟢 Add Website Uptime Monitor';

  const hbUrlEl = document.getElementById('up-hb-url');
  const hbSecEl = document.getElementById('up-hb-secret');
  const rotateBtn = document.getElementById('btn-hb-rotate');
  if (hbUrlEl) hbUrlEl.value = `${window.location.origin}/api/heartbeat`;

  if (monitorId) {
    const m = (UPTIME_DATA.monitors || []).find(x => Number(x.id) === Number(monitorId));
    if (m) {
      document.getElementById('up-name').value = m.name || '';
      document.getElementById('up-url').value = m.url || '';
      document.getElementById('up-origin-ip').value = m.origin_ip || '';
      document.getElementById('up-mode').value = m.check_mode || 'both';
      document.getElementById('up-interval').value = String(m.interval_sec || 60);
      document.getElementById('up-port').value = Number(m.tcp_port || 443);
      document.getElementById('up-threshold').value = Number(m.fail_threshold || 2);
      document.getElementById('up-keyword').value = m.expected_keyword || '';
      document.getElementById('up-alert-email').checked = Boolean(m.alert_email);
      document.getElementById('up-alert-webhook').checked = Boolean(m.alert_webhook);
      document.getElementById('up-verify-ssl').checked = Boolean(m.verify_ssl);
      document.getElementById('up-enabled').checked = Boolean(m.enabled);
      document.getElementById('up-wa-to').value = m.alert_whatsapp_to || '';
      if (hbSecEl) hbSecEl.value = m.heartbeat_secret || '';
      if (rotateBtn) rotateBtn.classList.remove('hidden');
    }
  } else {
    document.getElementById('up-name').value = '';
    document.getElementById('up-url').value = '';
    document.getElementById('up-origin-ip').value = '';
    document.getElementById('up-mode').value = 'both';
    document.getElementById('up-interval').value = '60';
    document.getElementById('up-port').value = '443';
    document.getElementById('up-threshold').value = '2';
    document.getElementById('up-keyword').value = '';
    document.getElementById('up-alert-email').checked = true;
    document.getElementById('up-alert-webhook').checked = true;
    document.getElementById('up-verify-ssl').checked = true;
    document.getElementById('up-enabled').checked = true;
    document.getElementById('up-wa-to').value = '';
    if (hbSecEl) hbSecEl.value = '';
    if (rotateBtn) rotateBtn.classList.add('hidden');
  }

  toggleUptimeModeFields();
  openModal('modal-uptime');
};

window.submitUptimeMonitor = async function (e) {
  e.preventDefault();
  const editId = document.getElementById('up-edit-id').value;
  const btn = document.getElementById('btn-up-save');
  if (btn) { btn.disabled = true; btn.textContent = 'Saving...'; }

  const payload = {
    name: document.getElementById('up-name').value.trim(),
    url: document.getElementById('up-url').value.trim(),
    origin_ip: document.getElementById('up-origin-ip').value.trim(),
    check_mode: document.getElementById('up-mode').value,
    tcp_port: Number(document.getElementById('up-port').value || 443),
    interval_sec: Number(document.getElementById('up-interval').value || 60),
    timeout_sec: 12,
    fail_threshold: Number(document.getElementById('up-threshold').value || 2),
    expected_keyword: document.getElementById('up-keyword').value.trim(),
    verify_ssl: document.getElementById('up-verify-ssl').checked,
    enabled: document.getElementById('up-enabled').checked,
    alert_email: document.getElementById('up-alert-email').checked,
    alert_webhook: document.getElementById('up-alert-webhook').checked,
    alert_whatsapp_to: document.getElementById('up-wa-to').value.trim(),
  };

  try {
    const url = editId ? `/api/uptime/monitors/${editId}` : '/api/uptime/monitors';
    const res = await apiFetch(url, {
      method: editId ? 'PUT' : 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const data = await res.json().catch(() => ({}));
    if (res.ok) {
      closeModal('modal-uptime');
      showToast(editId ? 'Website monitor updated.' : 'Website monitor added. Open Edit to copy its unique Heartbeat Secret.');
      await loadUptimeOverview();
    } else {
      showToast(data.detail || 'Failed to save monitor.', true);
    }
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = 'Save Monitor'; }
  }
};

window.deleteUptimeMonitor = async function (monitorId) {
  if (!confirm('Remove this website from continuous uptime monitoring?')) return;
  const res = await apiFetch(`/api/uptime/monitors/${monitorId}`, { method: 'DELETE' });
  if (res.ok) {
    showToast('Website monitor removed.');
    await loadUptimeOverview();
  }
};

window.checkUptimeMonitorNow = async function (monitorId = null) {
  const btn = document.getElementById('btn-check-uptime-all');
  if (btn && monitorId === null) btn.textContent = 'Checking...';
  try {
    const url = monitorId !== null ? `/api/uptime/check-now?monitor_id=${monitorId}` : '/api/uptime/check-now';
    const res = await apiFetch(url, { method: 'POST' });
    if (res.ok) {
      await loadUptimeOverview();
      showToast(monitorId !== null ? 'Website probed.' : 'All monitored websites probed.');
    }
  } finally {
    if (btn && monitorId === null) btn.textContent = '↻ Check All Now';
  }
};

window.importWpSitesToUptime = async function () {
  const btns = document.querySelectorAll('button[onclick*="importWpSitesToUptime"]');
  btns.forEach(b => { b.disabled = true; b.textContent = 'Importing...'; });
  try {
    const cachedSites = (typeof SITES_CACHE !== 'undefined' && Array.isArray(SITES_CACHE))
      ? SITES_CACHE.map(s => ({
          name: s.name || s.site_name || s.title || '',
          url: s.url || s.site_url || s.base_url || ''
        })).filter(s => s.url)
      : [];

    const res = await apiFetch('/api/uptime/import-wp', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ sites: cachedSites })
    });
    const data = await res.json().catch(() => ({}));
    if (res.ok) {
      const added = Number(data.added || 0);
      if (added > 0) {
        showToast(`Imported ${added} WordPress website(s) into Uptime Monitor.`);
      } else if (Number(data.total_found || 0) > 0) {
        showToast(`All ${data.total_found} WordPress website(s) are already in Uptime Monitor.`);
      } else {
        showToast('No WordPress websites found to import.', true);
      }
      await loadUptimeOverview();
      setTimeout(loadUptimeOverview, 4000);
    } else {
      showToast(data.detail || `Import failed (HTTP ${res.status}).`, true);
    }
  } catch (err) {
    showToast(`Import error: ${err?.message || err}`, true);
  } finally {
    btns.forEach(b => { b.disabled = false; b.textContent = '⚡ Import WP Sites'; });
  }
};

setTimeout(() => {
  const mainApp = document.getElementById('main-app');
  if (mainApp && !mainApp.classList.contains('hidden')) loadUptimeOverview();
}, 1500);
setInterval(() => {
  const mainApp = document.getElementById('main-app');
  if (mainApp && !mainApp.classList.contains('hidden')) loadUptimeOverview();
}, 20000);
