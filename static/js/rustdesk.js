let RD_DATA = { groups: [], devices: [], web_client_url: '' };
let RD_ACTIVE_GROUP = 'ALL';

async function loadRustDeskDevices() {
  try {
    const res = await apiFetch('/api/rustdesk/devices');
    if (!res.ok) return;
    RD_DATA = await res.json();
    document.getElementById('nav-count-rustdesk').textContent = `${RD_DATA.online_count}/${RD_DATA.total}`;
    document.getElementById('rd-online-summary').textContent = `(${RD_DATA.online_count} online / ${RD_DATA.total} total)`;
    renderRustDeskDevices();
  } catch (e) {}
}

function setRdGroup(grp) {
  RD_ACTIVE_GROUP = grp;
  renderRustDeskDevices();
}

function renderRustDeskDevices() {
  const tabs = document.getElementById('rd-group-tabs');
  const grid = document.getElementById('rd-devices-grid');
  const allGroups = ['ALL', ...(RD_DATA.groups || [])];

  tabs.innerHTML = allGroups.map(g => {
    const active = RD_ACTIVE_GROUP === g;
<<<<<<< HEAD
    return `<button onclick="setRdGroup(decodeURIComponent('${safeJsArg(g)}'))" class="px-2.5 py-1 rounded text-xs font-medium ${active ? 'bg-rose-600 text-white' : 'bg-slate-900 text-slate-300 border border-slate-800 hover:bg-slate-800'}">${g === 'ALL' ? 'All Groups' : escapeHtml(g)}</button>`;
=======
    return `<button onclick="setRdGroup('${escapeHtml(g)}')" class="px-2.5 py-1 rounded text-xs font-medium ${active ? 'bg-rose-600 text-white' : 'bg-slate-900 text-slate-300 border border-slate-800 hover:bg-slate-800'}">${g === 'ALL' ? 'All Groups' : escapeHtml(g)}</button>`;
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
  }).join('');

  const q = (document.getElementById('rd-filter').value || '').toLowerCase();
  const onlineOnly = document.getElementById('rd-online-only').checked;

  const filtered = (RD_DATA.devices || []).filter(d => {
    if (RD_ACTIVE_GROUP !== 'ALL' && d.group !== RD_ACTIVE_GROUP) return false;
    if (onlineOnly && !d.online) return false;
    if (q && !(d.name.toLowerCase().includes(q) || d.id.toLowerCase().includes(q) || (d.username || '').toLowerCase().includes(q) || d.group.toLowerCase().includes(q))) return false;
    return true;
  });

  if (filtered.length === 0) {
    grid.innerHTML = `<div class="col-span-full text-xs text-slate-500 italic py-4">No RustDesk devices match the current filter.</div>`;
    return;
  }

  const webBase = RD_DATA.web_client_url || '';
  grid.innerHTML = filtered.map(d => {
    const encId = encodeURIComponent(d.id);
    return `
    <div class="card p-3 flex flex-col justify-between gap-2 text-xs">
      <div>
        <div class="flex items-center justify-between gap-2 mb-1">
          <div class="flex items-center gap-1.5 truncate">
            <span class="w-2 h-2 rounded-full shrink-0 ${d.online ? 'bg-emerald-500' : 'bg-slate-600'}"></span>
            <span class="font-bold text-white truncate" title="${escapeHtml(d.name)}">${escapeHtml(d.name)}</span>
          </div>
          <span class="px-1.5 py-0.5 rounded bg-slate-900 text-slate-400 border border-slate-800 text-[10px] shrink-0">${escapeHtml(d.group)}</span>
        </div>
        <div class="text-[11px] text-slate-400 font-mono">${escapeHtml(d.id)}${d.username ? ` • ${escapeHtml(d.username)}` : ''}</div>
        ${d.os ? `<div class="text-[10px] text-slate-500 truncate mt-0.5">${escapeHtml(d.os)}</div>` : ''}
      </div>
      <div class="flex flex-wrap gap-1 pt-2 border-t border-slate-800">
        <a href="rustdesk://connection/new/${encId}" title="Remote Desktop" class="px-2 py-1 bg-rose-600/20 text-rose-300 border border-rose-600/40 hover:bg-rose-600 hover:text-white rounded font-semibold">🖥 Connect</a>
        <a href="rustdesk://file-transfer/new/${encId}" title="Transfer Files" class="px-2 py-1 bg-blue-600/20 text-blue-300 border border-blue-600/40 hover:bg-blue-600 hover:text-white rounded">📁 Files</a>
        <a href="rustdesk://view-camera/new/${encId}" title="View Camera" class="px-2 py-1 bg-amber-600/20 text-amber-300 border border-amber-600/40 hover:bg-amber-600 hover:text-white rounded">📷 Cam</a>
        <a href="rustdesk://terminal/new/${encId}" title="Open Terminal" class="px-2 py-1 bg-indigo-600/20 text-indigo-300 border border-indigo-600/40 hover:bg-indigo-600 hover:text-white rounded">&gt;_</a>
<<<<<<< HEAD
        ${webBase ? `<a href="${safeHref(webBase)}/#/${encId}" target="_blank" rel="noopener noreferrer" title="Open in RustDesk Web Client" class="px-2 py-1 bg-emerald-600/20 text-emerald-300 border border-emerald-600/40 hover:bg-emerald-600 hover:text-white rounded">🌐 Web</a>` : ''}
=======
        ${webBase ? `<a href="${escapeHtml(webBase)}/#/${encId}" target="_blank" title="Open in RustDesk Web Client" class="px-2 py-1 bg-emerald-600/20 text-emerald-300 border border-emerald-600/40 hover:bg-emerald-600 hover:text-white rounded">🌐 Web</a>` : ''}
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
      </div>
    </div>
  `}).join('');
}
