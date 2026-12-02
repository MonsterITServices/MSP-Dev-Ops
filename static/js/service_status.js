let SERVICE_STATUS_LIST = [];

async function loadServiceStatus() {
  try {
    const res = await apiFetch('/api/service-status');
    if (!res.ok) return;
    const data = await res.json();
    SERVICE_STATUS_LIST = data.services || [];

    const badge = document.getElementById('nav-count-svcstatus');
    const summaryEl = document.getElementById('svcstatus-summary');

    const outages = SERVICE_STATUS_LIST.filter(s => s.status === 'outage').length;
    const degraded = SERVICE_STATUS_LIST.filter(s => s.status === 'degraded').length;
    const total = SERVICE_STATUS_LIST.length;

    if (outages > 0) {
      if (badge) {
        badge.textContent = `${outages} Down`;
        badge.className = 'px-1.5 py-0.5 rounded bg-rose-900 text-rose-200 text-[10px] font-bold';
      }
      if (summaryEl) {
        summaryEl.textContent = `(${outages} outage${outages > 1 ? 's' : ''}, ${degraded} degraded / ${total} monitored)`;
        summaryEl.className = 'text-[11px] font-normal normal-case text-rose-400';
      }
    } else if (degraded > 0) {
      if (badge) {
        badge.textContent = `${degraded} Warn`;
        badge.className = 'px-1.5 py-0.5 rounded bg-amber-900 text-amber-200 text-[10px] font-bold';
      }
      if (summaryEl) {
        summaryEl.textContent = `(${degraded} degraded / ${total} monitored)`;
        summaryEl.className = 'text-[11px] font-normal normal-case text-amber-400';
      }
    } else {
      if (badge) {
        badge.textContent = `${total}/${total}`;
        badge.className = 'px-1.5 py-0.5 rounded bg-emerald-950 text-emerald-300 text-[10px]';
      }
      if (summaryEl) {
        summaryEl.textContent = `(All ${total} operational)`;
        summaryEl.className = 'text-[11px] font-normal normal-case text-emerald-400';
      }
    }

    renderServiceStatusView();
  } catch (e) {}
}

async function pollServiceStatusNow(slug = '') {
  const btn = document.getElementById('btn-poll-svcstatus');
  if (btn && !slug) btn.textContent = 'Probing...';
  try {
    const url = slug ? `/api/service-status/poll?slug=${encodeURIComponent(slug)}` : '/api/service-status/poll';
    const res = await apiFetch(url, { method: 'POST' });
    if (res.ok) {
      await loadServiceStatus();
      showToast(slug ? `Probed ${slug} status.` : 'All 10 ISP & Cloud providers probed.');
    } else {
      showToast('Probe failed.', true);
    }
  } finally {
    if (btn && !slug) btn.textContent = '↻ Probe All Now';
  }
}

function buildStatusSparklineSvg(history) {
  const pts = Array.isArray(history) ? history : [];
  if (!pts.length) {
    return `<div class="h-14 flex items-center justify-center text-[10px] text-slate-500 bg-slate-950/60 rounded border border-slate-800/80">Collecting baseline samples...</div>`;
  }

  // Pad up to 36 slots on the left so bars align cleanly from right (Now)
  const slots = 36;
  const padded = [];
  const padCount = Math.max(0, slots - pts.length);
  for (let i = 0; i < padCount; i++) padded.push(null);
  pts.slice(-slots).forEach(p => padded.push(p));

  const maxLat = Math.max(600, ...pts.map(p => (p.status === 'outage' ? 2500 : (p.latency_ms || 100))));
  const w = 360;
  const h = 54;
  const barW = (w / slots) - 2;

  const bars = padded.map((p, idx) => {
    const x = idx * (w / slots) + 1;
    if (!p) {
      return `<rect x="${x.toFixed(1)}" y="${h - 4}" width="${barW.toFixed(1)}" height="4" rx="1" fill="#1e293b" />`;
    }
    let fill = '#10b981'; // emerald operational
    let val = Math.max(80, p.latency_ms || 100);
    if (p.status === 'outage') {
      fill = '#f43f5e'; // rose outage spike
      val = maxLat;
    } else if (p.status === 'degraded') {
      fill = '#f59e0b'; // amber warning spike
      val = Math.max(val, maxLat * 0.68);
    }
    const barH = Math.max(8, Math.min(h - 4, Math.round((val / maxLat) * (h - 6))));
    const y = h - barH;
    const dtStr = p.ts ? new Date(p.ts * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : '';
    const tip = `${dtStr} — ${p.status.toUpperCase()} — ${p.note || `${p.latency_ms}ms`}`;
    return `<rect x="${x.toFixed(1)}" y="${y}" width="${barW.toFixed(1)}" height="${barH}" rx="1.5" fill="${fill}"><title>${escapeHtml(tip)}</title></rect>`;
  }).join('');

  return `
    <div class="bg-slate-950/75 border border-slate-800/80 rounded p-2">
      <svg viewBox="0 0 ${w} ${h}" class="w-full h-14 overflow-visible" preserveAspectRatio="none">
        <line x1="0" y1="${Math.round(h * 0.35)}" x2="${w}" y2="${Math.round(h * 0.35)}" stroke="#334155" stroke-dasharray="3,3" stroke-width="1" />
        ${bars}
      </svg>
      <div class="flex items-center justify-between text-[9px] text-slate-500 mt-1 font-mono">
        <span>24h timeline</span>
        <span>${pts.length} sample${pts.length === 1 ? '' : 's'}</span>
        <span>Now</span>
      </div>
    </div>
  `;
}

function renderServiceStatusView() {
  const grid = document.getElementById('svcstatus-grid');
  if (!grid) return;

  const q = (document.getElementById('svcstatus-filter')?.value || '').trim().toLowerCase();
  const filtered = SERVICE_STATUS_LIST.filter(s => {
    if (!q) return true;
    return `${s.name} ${s.category} ${s.status} ${s.note}`.toLowerCase().includes(q);
  });

  if (!filtered.length) {
    grid.innerHTML = `<div class="card p-4 text-xs text-slate-400 col-span-full">No providers match your filter.</div>`;
    return;
  }

  grid.innerHTML = filtered.map(s => {
    let badgeHtml = `<span class="px-2 py-0.5 rounded text-[10px] font-semibold bg-emerald-950 text-emerald-400 border border-emerald-700/60">● Operational</span>`;
    let borderClass = 'border-slate-800';
    if (s.status === 'outage') {
      badgeHtml = `<span class="px-2 py-0.5 rounded text-[10px] font-bold bg-rose-950 text-rose-300 border border-rose-700 animate-pulse">▲ Outage / Issue</span>`;
      borderClass = 'border-rose-700/80';
    } else if (s.status === 'degraded') {
      badgeHtml = `<span class="px-2 py-0.5 rounded text-[10px] font-semibold bg-amber-950 text-amber-300 border border-amber-700/70">▲ Degraded / Spike</span>`;
      borderClass = 'border-amber-700/70';
    }

    const lastTime = s.last_ts ? new Date(s.last_ts * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : '-';

    return `
      <div class="card p-3.5 flex flex-col justify-between gap-2.5 text-xs border ${borderClass}">
        <div>
          <div class="flex items-center justify-between gap-2 mb-1">
            <div class="flex items-center gap-2 truncate">
              <span class="font-bold text-white text-sm truncate">${escapeHtml(s.name)}</span>
              <span class="px-1.5 py-0.5 rounded bg-slate-900 text-slate-400 border border-slate-800 text-[10px] shrink-0">${escapeHtml(s.category)}</span>
            </div>
            ${badgeHtml}
          </div>

          <div class="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-400 font-mono mb-2">
            <span>Now: <strong class="text-slate-200">${escapeHtml(String(s.latency_ms))}ms</strong></span>
            <span>Avg: <span class="text-slate-300">${escapeHtml(String(s.avg_ms))}ms</span></span>
            <span>24h: <strong class="${s.uptime_pct >= 99 ? 'text-emerald-400' : 'text-amber-400'}">${escapeHtml(String(s.uptime_pct))}%</strong></span>
            <span class="text-slate-500">${escapeHtml(lastTime)}</span>
          </div>

          ${buildStatusSparklineSvg(s.history)}
        </div>

        <div class="pt-2 border-t border-slate-800 flex items-center justify-between gap-2 text-[11px]">
          <span class="text-slate-400 truncate" title="${escapeHtml(s.note || '')}">${escapeHtml(s.note || '')}</span>
          <div class="flex items-center gap-1.5 shrink-0">
            <button onclick="pollServiceStatusNow(decodeURIComponent('${safeJsArg(s.slug)}'))" title="Probe now" class="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-300">↻</button>
            <a href="${safeHref(s.official_url)}" target="_blank" rel="noopener noreferrer" class="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-sky-300">Official ↗</a>
            <a href="${safeHref(s.downdetector_url)}" target="_blank" rel="noopener noreferrer" class="px-2 py-0.5 rounded bg-rose-950/60 hover:bg-rose-900 text-rose-300 border border-rose-800/50">DownDetector ↗</a>
          </div>
        </div>
      </div>
    `;
  }).join('');
}
