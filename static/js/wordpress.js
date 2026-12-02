function formatUptime(sec) {
  if (!sec || sec <= 0) return 'N/A';
  const d = Math.floor(sec / 86400);
  const h = Math.floor((sec % 86400) / 3600);
  return `${d}d ${h}h`;
}

function renderSslBadge(days) {
  if (days === null || days === undefined) return '';
  if (days <= 14) return `<span class="px-1.5 py-0.5 rounded bg-rose-950 text-rose-300 border border-rose-700 font-semibold">SSL: ${days}d</span>`;
  if (days <= 30) return `<span class="px-1.5 py-0.5 rounded bg-amber-950 text-amber-300 border border-amber-700">SSL: ${days}d</span>`;
  return `<span class="text-slate-400">SSL: <strong class="text-emerald-400">${days}d</strong></span>`;
}

function renderSites() {
  document.getElementById('nav-count-sites').textContent = SITES_CACHE.length;
  const siteGrid = document.getElementById('sites-grid');
  siteGrid.innerHTML = SITES_CACHE.map(site => {
    const pluginsHtml = (site.pending_plugins || []).map(p => `
      <label class="flex items-center gap-2 text-xs text-slate-300 py-0.5">
        <input type="checkbox" class="wp-plug-cb-${Number(site.id)} rounded" value="${escapeHtml(p.slug)}" checked>
        <span class="truncate">${escapeHtml(p.slug)}</span>
        <span class="text-emerald-400 ml-auto">→ ${escapeHtml(p.new_version)}</span>
      </label>
    `).join('');

    const themesHtml = (site.pending_themes || []).map(t => {
      const slug = typeof t === 'string' ? t : (t.slug || t.stylesheet || t.theme || t.name || '');
      const label = (typeof t === 'object' && t) ? (t.name || slug) : slug;
      const newVer = (typeof t === 'object' && t) ? (t.new_version || t.version || '') : '';
      if (!slug) return '';
      return `
        <label class="flex items-center gap-2 text-xs text-slate-300 py-0.5">
          <input type="checkbox" class="wp-theme-cb-${Number(site.id)} rounded" value="${escapeHtml(slug)}" checked>
          <span class="truncate">${escapeHtml(label)}</span>
          ${newVer ? `<span class="text-amber-400 ml-auto">→ ${escapeHtml(newVer)}</span>` : ''}
        </label>
      `;
    }).join('');

    return `
      <div class="card p-4 flex flex-col justify-between">
        <div>
          <div class="flex items-center justify-between mb-2">
            <div class="flex items-center gap-2">
              <span class="w-2.5 h-2.5 rounded-full ${site.online ? 'bg-emerald-500' : 'bg-rose-500'}"></span>
              <a href="${safeHref(site.url)}" target="_blank" rel="noopener noreferrer" class="font-bold text-white hover:underline">${escapeHtml(site.name)}</a>
              <span class="text-[11px] px-1.5 py-0.5 rounded bg-slate-800 text-slate-400">${escapeHtml(site.hosting_provider)}</span>
            </div>
            <button onclick="deleteSite(${Number(site.id)})" class="text-xs text-slate-500 hover:text-rose-400">✕ Remove</button>
          </div>

          <div class="flex flex-wrap items-center gap-2.5 text-xs text-slate-400 mb-3">
            <span>HTTP: <strong class="text-slate-200">${site.http_code || '-'}</strong></span>
            <span>Ping: <strong class="text-slate-200">${site.response_ms}ms</strong></span>
            ${renderSslBadge(site.ssl_days)}
            <span>Woo: <strong class="${site.woocommerce_active ? 'text-emerald-400' : 'text-slate-400'}">${site.woocommerce_active ? 'ACTIVE' : 'No'}</strong></span>
          </div>

          <div class="grid grid-cols-4 gap-2 text-center mb-3">
            <div class="p-2 rounded ${site.plugin_updates > 0 ? 'bg-rose-950/60 border border-rose-700/50' : 'bg-emerald-950/40 border border-emerald-800/40'}">
              <div class="text-[10px] text-slate-400">Plugins</div>
              <div class="text-base font-bold text-white">${site.plugin_updates}</div>
            </div>
            <div class="p-2 rounded ${site.theme_updates > 0 ? 'bg-amber-950/60 border border-amber-700/50' : 'bg-emerald-950/40 border border-emerald-800/40'}">
              <div class="text-[10px] text-slate-400">Themes</div>
              <div class="text-base font-bold text-white">${site.theme_updates}</div>
            </div>
            <div class="p-2 rounded ${site.core_updates > 0 ? 'bg-rose-950/60 border border-rose-700/50' : 'bg-emerald-950/40 border border-emerald-800/40'}">
              <div class="text-[10px] text-slate-400">Core</div>
              <div class="text-base font-bold text-white">${site.core_updates}</div>
            </div>
            <div class="p-2 rounded ${site.wordfence_issues > 0 ? 'bg-rose-950/60 border border-rose-700/50' : 'bg-slate-900'}">
              <div class="text-[10px] text-slate-400">WF Issues</div>
              <div class="text-base font-bold ${site.wordfence_issues > 0 ? 'text-rose-400' : 'text-emerald-400'}">${site.wordfence_issues >= 0 ? site.wordfence_issues : 0}</div>
            </div>
          </div>

          ${pluginsHtml ? `
            <div class="bg-slate-900/90 border border-slate-800 rounded p-2.5 mb-2.5 max-h-36 overflow-y-auto">
              <div class="text-[11px] font-semibold text-slate-400 mb-1">Pending Plugin Updates:</div>
              ${pluginsHtml}
            </div>
          ` : '<div class="text-xs text-emerald-400/90 mb-2">✓ All plugins up to date</div>'}

          ${themesHtml ? `
            <div class="bg-slate-900/90 border border-amber-900/50 rounded p-2.5 mb-3 max-h-32 overflow-y-auto">
              <div class="text-[11px] font-semibold text-amber-300 mb-1">Pending Theme Updates:</div>
              ${themesHtml}
            </div>
          ` : (site.theme_updates > 0 ? `<div class="text-xs text-amber-300 mb-3">⚠ ${site.theme_updates} theme update(s) available</div>` : '')}
        </div>

        <div class="flex flex-wrap items-center gap-2 pt-2 border-t border-slate-800">
          ${site.plugin_updates > 0 ? `
            <button onclick="runWpUpdate(${Number(site.id)}, 'plugin')" id="btn-up-${Number(site.id)}" class="px-3 py-1.5 text-xs font-semibold bg-blue-600 hover:bg-blue-500 text-white rounded">
              Update Selected & Log
            </button>
          ` : ''}
          ${site.theme_updates > 0 ? `
            <button onclick="runWpUpdate(${Number(site.id)}, 'theme')" id="btn-up-theme-${Number(site.id)}" class="px-3 py-1.5 text-xs font-semibold bg-purple-600 hover:bg-purple-500 text-white rounded">
              Update Themes & Log
            </button>
          ` : ''}
          ${site.core_updates > 0 ? `
            <button onclick="runWpUpdate(${Number(site.id)}, 'core')" id="btn-up-core-${Number(site.id)}" class="px-2.5 py-1.5 text-xs font-semibold bg-amber-600 hover:bg-amber-500 text-white rounded">
              Update Core
            </button>
          ` : ''}
          <a href="${safeHref(site.url)}/wp-admin" target="_blank" rel="noopener noreferrer" class="ml-auto text-xs text-slate-400 hover:text-white">WP Admin ↗</a>
        </div>
      </div>
    `;
  }).join('');
}

async function batchUpdateAllPlugins() {
  if (!confirm('Update ALL pending plugins across EVERY WordPress site and log all changelogs to WHMCS?')) return;
  const btn = document.getElementById('btn-batch-wp');
  btn.disabled = true;
  btn.textContent = 'Batch Updating All Sites...';
  const res = await apiFetch('/api/wp-update-all', { method: 'POST' });
  const data = await res.json();
  btn.disabled = false;
  btn.textContent = '⚡ Update All Pending Plugins Across Sites';
  if (res.ok) {
    showToast(data.updated_sites.length ? `Updated: ${data.updated_sites.join(', ')}` : 'No sites had pending plugin updates.');
    await loadDashboard();
  } else {
    showToast('Batch update encountered an error.', true);
  }
}

async function runWpUpdate(siteId, type) {
  let slugs = [];
  if (type === 'plugin') {
    document.querySelectorAll(`.wp-plug-cb-${siteId}:checked`).forEach(cb => slugs.push(cb.value));
    if (slugs.length === 0) return showToast('Select at least one plugin.', true);
  } else if (type === 'theme') {
    const themeBoxes = document.querySelectorAll(`.wp-theme-cb-${siteId}`);
    if (themeBoxes.length > 0) {
      themeBoxes.forEach(cb => { if (cb.checked) slugs.push(cb.value); });
      if (slugs.length === 0) return showToast('Select at least one theme.', true);
    }
  }

  const targetLabel = type === 'core' ? 'Core' : (slugs.length ? `${slugs.length} ${type}(s)` : `all pending ${type}s`);
  if (!confirm(`Run ${type} update (${targetLabel}) and log changelog to WHMCS?`)) return;

  const btnId = type === 'plugin' ? `btn-up-${siteId}` : `btn-up-${type}-${siteId}`;
  const btn = document.getElementById(btnId);
  if (btn) { btn.disabled = true; btn.textContent = 'Updating & Logging...'; }

  const res = await apiFetch('/api/wp-update', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ site_id: siteId, update_type: type, slugs })
  });
  const out = await res.json();
  if (res.ok) {
    showToast(`${out.message} (Logged ${out.whmcs_logged.length} item(s) to WHMCS)`);
  } else {
    showToast(out.detail || 'Update failed', true);
  }
  await loadDashboard();
}

async function submitSite(e) {
  e.preventDefault();
  await apiFetch('/api/sites', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      name: document.getElementById('site-name').value,
      url: document.getElementById('site-url').value,
      bridge_token: document.getElementById('site-bridge-token').value,
      status_token: document.getElementById('site-status-token').value,
      hosting_provider: document.getElementById('site-provider').value,
      whmcs_client_url: document.getElementById('site-whmcs').value
    })
  });
  closeModal('modal-site');
  e.target.reset();
  showToast('Website added.');
  await loadDashboard();
}

async function deleteSite(id) {
  if (!confirm('Remove this website from monitoring?')) return;
  await apiFetch(`/api/sites/${id}`, { method: 'DELETE' });
  await loadDashboard();
}

async function launch20iSSO(pkgId) {
  showToast('Opening 20i service overview...');
  const res = await apiFetch(`/api/20i/sso/${encodeURIComponent(pkgId)}`);
  const data = await res.json();
  if (res.ok && data.url) {
    window.open(data.url, '_blank');
  } else {
    showToast(data.detail || '20i lookup failed', true);
  }
}

async function import20iToWp(domainName, pkgId) {
  const res = await apiFetch('/api/20i/import-wp', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name: domainName, package_id: String(pkgId) })
  });
  const data = await res.json();
  if (res.ok) {
    showToast(data.message || `Imported ${domainName}`);
    await pollNow();
  } else {
    showToast(data.detail || 'Failed to import site', true);
  }
}

function render20iPackages() {
  const sec = document.getElementById('section-20i');
  const nav = document.getElementById('nav-20i');
  const grid = document.getElementById('grid-20i');
  if (!PACKAGES_20I || PACKAGES_20I.length === 0) {
    sec.classList.add('hidden');
    nav.classList.add('hidden');
    return;
  }
  sec.classList.remove('hidden');
  nav.classList.remove('hidden');
  document.getElementById('nav-count-20i').textContent = PACKAGES_20I.length;
  const q = (document.getElementById('filter-20i').value || '').toLowerCase();
  const filtered = PACKAGES_20I.filter(p => (p.name || '').toLowerCase().includes(q) || (p.type || '').toLowerCase().includes(q));
  grid.innerHTML = filtered.map(p => {
    const domainLower = (p.name || '').toLowerCase();
    const isDomainOnly = (p.type || '').toLowerCase().includes('domain only');
    const alreadyMonitored = SITES_CACHE.some(s =>
      (s.url || '').toLowerCase().includes(domainLower) || (s.name || '').toLowerCase() === domainLower
    );
    const importBtn = isDomainOnly
      ? ''
      : (alreadyMonitored
          ? `<span class="px-2 py-1.5 bg-slate-900 text-emerald-400 border border-emerald-800/50 rounded text-[11px] font-semibold whitespace-nowrap">✓ WP</span>`
          : `<button onclick="import20iToWp(decodeURIComponent('${safeJsArg(p.name)}'), decodeURIComponent('${safeJsArg(p.id)}'))" title="Import into WordPress Fleet" class="px-2 py-1.5 bg-blue-600/20 text-blue-300 border border-blue-600/40 hover:bg-blue-600 hover:text-white rounded font-semibold whitespace-nowrap">+ WP</button>`);

    return `
    <div class="card p-3 flex items-center justify-between gap-2 text-xs">
      <div class="truncate">
        <div class="font-bold text-white truncate">${escapeHtml(p.name)}</div>
        <div class="text-[11px] text-slate-400 truncate">${escapeHtml(p.type)}</div>
      </div>
      <div class="flex items-center gap-1.5 shrink-0">
        ${importBtn}
        <button onclick="launch20iSSO(decodeURIComponent('${safeJsArg(p.id)}'))" class="px-2.5 py-1.5 bg-emerald-600/20 text-emerald-300 border border-emerald-600/40 hover:bg-emerald-600 hover:text-white rounded font-semibold whitespace-nowrap">
          StackCP ↗
        </button>
      </div>
    </div>
  `}).join('');
}
