let BACKUP_JOBS_CACHE = [];

function formatBackupBytes(bytes) {
  const b = Number(bytes || 0);
  if (b < 1024) return `${b} B`;
  if (b < 1048576) return `${(b / 1024).toFixed(1)} KB`;
  if (b < 1073741824) return `${(b / 1048576).toFixed(2)} MB`;
  return `${(b / 1073741824).toFixed(2)} GB`;
}

function formatBackupSchedule(j) {
  const days = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
  if (j.schedule_type === 'manual') return 'Manual only';
  if (j.schedule_type === 'daily') return `Daily at ${j.schedule_time || '03:00'} UK`;
  if (j.schedule_type === 'weekly') return `Weekly (${days[Number(j.schedule_day) || 0]} ${j.schedule_time || '03:00'} UK)`;
  if (j.schedule_type === 'interval') return `Every ${Number(j.interval_hours || 24)}h`;
  return j.schedule_type || 'Manual';
}

function ensureBackupsModalDom() {
  if (document.getElementById('modal-backups')) return;
  const modal = document.createElement('div');
  modal.id = 'modal-backups';
  modal.className = 'fixed inset-0 modal-bg hidden items-center justify-center z-50 p-3 md:p-6';
  modal.innerHTML = `
    <div class="card max-w-5xl w-full h-[90vh] flex flex-col overflow-hidden shadow-2xl">
      <div class="p-4 border-b border-slate-800 flex flex-wrap items-center justify-between gap-2 bg-[#11151d]">
        <div>
          <h3 class="text-base font-bold text-white flex items-center gap-2">💾 Backup Manager & Routines</h3>
          <div id="bkp-overview-meta" class="text-[11px] text-slate-400 mt-0.5">Loading backup status...</div>
        </div>
        <div class="flex flex-wrap items-center gap-2 text-xs">
          <button type="button" onclick="openBackupJobForm()" class="px-3 py-1.5 bg-cyan-600 hover:bg-cyan-500 text-white font-semibold rounded">+ New Backup Routine</button>
          <button type="button" onclick="loadBackupsOverview()" class="px-2.5 py-1.5 bg-slate-800 hover:bg-slate-700 text-slate-200 rounded border border-slate-700">↻ Refresh</button>
          <button type="button" onclick="closeModal('modal-backups')" class="px-2 py-1 text-slate-400 hover:text-white text-sm">✕</button>
        </div>
      </div>

      <div class="flex-1 overflow-y-auto p-4 space-y-5 text-xs">
        <form id="bkp-job-form" onsubmit="submitBackupJob(event)" class="hidden bg-slate-900/90 border border-cyan-800/60 rounded-lg p-4 space-y-3">
          <div class="flex items-center justify-between">
            <h4 id="bkp-form-title" class="text-sm font-bold text-cyan-300">New Backup Routine</h4>
            <button type="button" onclick="closeBackupJobForm()" class="text-slate-400 hover:text-white">✕</button>
          </div>
          <input type="hidden" id="bkp-edit-id" value="">

          <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div class="sm:col-span-2">
              <label class="block text-slate-400 mb-1">Routine Name *</label>
              <input id="bkp-name" required placeholder="e.g. Daily Full Server Disaster Recovery" class="w-full bg-slate-950 border border-slate-700 rounded px-3 py-1.5 text-white">
            </div>
            <div>
              <label class="block text-slate-400 mb-1">Keep Last (Archives)</label>
              <input id="bkp-retention" type="number" min="1" max="90" value="7" class="w-full bg-slate-950 border border-slate-700 rounded px-3 py-1.5 text-white">
            </div>
          </div>

          <div class="grid grid-cols-1 sm:grid-cols-4 gap-3 items-end">
            <div>
              <label class="block text-slate-400 mb-1">Routine Schedule</label>
              <select id="bkp-sched-type" onchange="toggleBackupScheduleFields()" class="w-full bg-slate-950 border border-slate-700 rounded px-2.5 py-1.5 text-white">
                <option value="daily">Daily</option>
                <option value="weekly">Weekly</option>
                <option value="interval">Every X Hours</option>
                <option value="manual">Manual Only</option>
              </select>
            </div>
            <div id="bkp-time-wrap">
              <label class="block text-slate-400 mb-1">Run Time (UK)</label>
              <input id="bkp-sched-time" type="time" value="03:00" class="w-full bg-slate-950 border border-slate-700 rounded px-2.5 py-1.5 text-white">
            </div>
            <div id="bkp-day-wrap" class="hidden">
              <label class="block text-slate-400 mb-1">Day of Week</label>
              <select id="bkp-sched-day" class="w-full bg-slate-950 border border-slate-700 rounded px-2.5 py-1.5 text-white">
                <option value="0">Monday</option>
                <option value="1">Tuesday</option>
                <option value="2">Wednesday</option>
                <option value="3">Thursday</option>
                <option value="4">Friday</option>
                <option value="5">Saturday</option>
                <option value="6" selected>Sunday</option>
              </select>
            </div>
            <div id="bkp-interval-wrap" class="hidden">
              <label class="block text-slate-400 mb-1">Interval (Hours)</label>
              <input id="bkp-interval-hours" type="number" min="1" max="168" value="12" class="w-full bg-slate-950 border border-slate-700 rounded px-2.5 py-1.5 text-white">
            </div>
            <label class="flex items-center gap-2 text-slate-200 cursor-pointer pb-1.5">
              <input type="checkbox" id="bkp-enabled" checked class="rounded">
              <span>Routine Active</span>
            </label>
          </div>

          <div class="bg-slate-950/70 border border-slate-800 rounded p-3 space-y-2.5">
            <label class="flex items-start gap-2 cursor-pointer p-2 rounded bg-cyan-950/40 border border-cyan-800/60">
              <input type="checkbox" id="bkp-inc-full" checked class="mt-0.5 rounded">
              <div>
                <div class="font-bold text-cyan-300">Full Server Disaster Recovery Bundle (Recommended for install.sh)</div>
                <div class="text-[11px] text-slate-300">Backs up EVERYTHING: Monster Ops code, Ops DB, RustDesk DB &amp; keys, WAHA WhatsApp sessions, Media, Nginx configs, SSL certs, systemd units &amp; /var/www/rustdesk-help.</div>
              </div>
            </label>
            <div class="flex flex-wrap gap-3 text-slate-300 pt-1">
              <label class="flex items-center gap-1.5 cursor-pointer"><input type="checkbox" id="bkp-inc-ops" checked class="rounded"> Ops DB</label>
              <label class="flex items-center gap-1.5 cursor-pointer"><input type="checkbox" id="bkp-inc-rd" checked class="rounded"> RustDesk DB</label>
              <label class="flex items-center gap-1.5 cursor-pointer"><input type="checkbox" id="bkp-inc-assets" checked class="rounded"> Assets</label>
              <label class="flex items-center gap-1.5 cursor-pointer"><input type="checkbox" id="bkp-inc-lc" checked class="rounded"> Live Chat Media</label>
              <label class="flex items-center gap-1.5 cursor-pointer"><input type="checkbox" id="bkp-inc-wa" checked class="rounded"> WhatsApp Media</label>
            </div>
          </div>

          <div class="flex justify-end gap-2">
            <button type="button" onclick="closeBackupJobForm()" class="px-3 py-1.5 bg-slate-800 hover:bg-slate-700 text-slate-300 rounded">Cancel</button>
            <button type="submit" id="btn-bkp-save" class="px-4 py-1.5 bg-emerald-600 hover:bg-emerald-500 text-white font-semibold rounded">Save Routine</button>
          </div>
        </form>

        <div>
          <h4 class="text-xs font-bold uppercase tracking-wider text-slate-400 mb-2">Configured Backup Routines</h4>
          <div id="bkp-jobs-grid" class="grid grid-cols-1 md:grid-cols-2 gap-3"></div>
        </div>

        <div>
          <h4 class="text-xs font-bold uppercase tracking-wider text-slate-400 mb-2">Backup Archives & History</h4>
          <div class="card overflow-x-auto">
            <table class="w-full text-left border-collapse">
              <thead class="bg-slate-900 text-slate-400 uppercase border-b border-slate-800 text-[11px]">
                <tr>
                  <th class="p-2.5">Date / Time</th>
                  <th class="p-2.5">Routine</th>
                  <th class="p-2.5">Contents</th>
                  <th class="p-2.5">Size</th>
                  <th class="p-2.5">Status</th>
                  <th class="p-2.5 text-right">Actions</th>
                </tr>
              </thead>
              <tbody id="bkp-runs-tbody" class="divide-y divide-slate-800/70"></tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  `;
  document.body.appendChild(modal);
}

async function openBackupsModal() {
  if (typeof CURRENT_ROLE !== 'undefined' && CURRENT_ROLE === 'staff') {
    return showToast('Backup Manager requires Full or Mid admin permissions.', true);
  }
  ensureBackupsModalDom();
  closeBackupJobForm();
  openModal('modal-backups');
  await loadBackupsOverview();
}

function toggleBackupScheduleFields() {
  const stype = document.getElementById('bkp-sched-type')?.value || 'daily';
  document.getElementById('bkp-time-wrap')?.classList.toggle('hidden', stype === 'manual' || stype === 'interval');
  document.getElementById('bkp-day-wrap')?.classList.toggle('hidden', stype !== 'weekly');
  document.getElementById('bkp-interval-wrap')?.classList.toggle('hidden', stype !== 'interval');
}

function openBackupJobForm(jobId = null) {
  const form = document.getElementById('bkp-job-form');
  if (!form) return;
  form.reset();
  document.getElementById('bkp-edit-id').value = jobId ? String(jobId) : '';
  document.getElementById('bkp-form-title').textContent = jobId ? 'Edit Backup Routine' : 'New Backup Routine';

  if (jobId) {
    const j = BACKUP_JOBS_CACHE.find(x => Number(x.id) === Number(jobId));
    if (j) {
      document.getElementById('bkp-name').value = j.name || '';
      document.getElementById('bkp-retention').value = Number(j.retention_count || 7);
      document.getElementById('bkp-sched-type').value = j.schedule_type || 'daily';
      document.getElementById('bkp-sched-time').value = j.schedule_time || '03:00';
      document.getElementById('bkp-sched-day').value = String(j.schedule_day ?? 6);
      document.getElementById('bkp-interval-hours').value = Number(j.interval_hours || 24);
      document.getElementById('bkp-enabled').checked = Boolean(j.enabled);
      document.getElementById('bkp-inc-full').checked = Boolean(j.include_full_server);
      document.getElementById('bkp-inc-ops').checked = Boolean(j.include_ops_db);
      document.getElementById('bkp-inc-rd').checked = Boolean(j.include_rustdesk_db);
      document.getElementById('bkp-inc-assets').checked = Boolean(j.include_assets);
      document.getElementById('bkp-inc-lc').checked = Boolean(j.include_lc_media);
      document.getElementById('bkp-inc-wa').checked = Boolean(j.include_wa_media);
    }
  }
  toggleBackupScheduleFields();
  form.classList.remove('hidden');
}

function closeBackupJobForm() {
  document.getElementById('bkp-job-form')?.classList.add('hidden');
}

async function loadBackupsOverview() {
  const metaEl = document.getElementById('bkp-overview-meta');
  const jobsEl = document.getElementById('bkp-jobs-grid');
  const runsEl = document.getElementById('bkp-runs-tbody');
  if (!jobsEl || !runsEl) return;

  try {
    const res = await apiFetch('/api/backups/overview');
    if (!res.ok) {
      const d = await res.json().catch(() => ({}));
      showToast(d.detail || 'Failed to load backups.', true);
      return;
    }
    const data = await res.json();
    BACKUP_JOBS_CACHE = data.jobs || [];

    if (metaEl) {
      metaEl.textContent = `${data.archive_count || 0} archive(s) on disk (${formatBackupBytes(data.total_size_bytes)}) • Stored in /opt/monster-ops/data/backups • Server time: ${data.server_time_uk || ''}`;
    }

    if (!BACKUP_JOBS_CACHE.length) {
      jobsEl.innerHTML = `<div class="col-span-full text-slate-500 text-center py-4">No backup routines configured yet. Click <strong>+ New Backup Routine</strong> above.</div>`;
    } else {
      jobsEl.innerHTML = BACKUP_JOBS_CACHE.map(j => {
        const targets = [];
        if (j.include_full_server) {
          targets.push('Full Server (Code, DBs, Keys, WAHA, Nginx, SSL, Media, Downloads)');
        } else {
          if (j.include_ops_db) targets.push('Ops DB');
          if (j.include_rustdesk_db) targets.push('RustDesk DB');
          if (j.include_assets) targets.push('Assets');
          if (j.include_lc_media) targets.push('LC Media');
          if (j.include_wa_media) targets.push('WA Media');
        }

        const lastStr = j.last_run_ts
          ? new Date(j.last_run_ts * 1000).toLocaleString([], { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })
          : 'Never';
        const statusBadge = j.last_status === 'success'
          ? '<span class="px-1.5 py-0.5 rounded bg-emerald-950 text-emerald-400 border border-emerald-700/60 text-[10px]">Last: OK</span>'
          : (j.last_status === 'failed'
            ? `<span class="px-1.5 py-0.5 rounded bg-rose-950 text-rose-300 border border-rose-700/60 text-[10px]" title="${escapeHtml(j.last_error || '')}">Last: Failed</span>`
            : '<span class="px-1.5 py-0.5 rounded bg-slate-800 text-slate-400 text-[10px]">Not run yet</span>');

        return `
          <div class="bg-slate-900/80 border border-slate-800 rounded-lg p-3.5 space-y-2.5">
            <div class="flex items-start justify-between gap-2">
              <div class="min-w-0">
                <div class="font-bold text-white text-sm truncate">${escapeHtml(j.name)}</div>
                <div class="text-[11px] text-cyan-300 mt-0.5">${escapeHtml(formatBackupSchedule(j))} • Keep last ${Number(j.retention_count || 7)}</div>
              </div>
              <div class="flex items-center gap-1 shrink-0">
                <span class="px-1.5 py-0.5 rounded text-[10px] ${j.enabled ? 'bg-emerald-950 text-emerald-300' : 'bg-slate-800 text-slate-400'}">${j.enabled ? 'Active' : 'Paused'}</span>
                ${statusBadge}
              </div>
            </div>
            <div class="text-[11px] text-slate-400">
              Includes: <span class="text-slate-200">${escapeHtml(targets.join(', '))}</span>
            </div>
            <div class="flex items-center justify-between gap-2 pt-2 border-t border-slate-800/80">
              <span class="text-[10px] text-slate-500">Last run: ${escapeHtml(lastStr)}</span>
              <div class="flex items-center gap-1.5">
                <button type="button" id="btn-bkp-run-${Number(j.id)}" onclick="runBackupNow(${Number(j.id)})" class="px-2.5 py-1 bg-emerald-600 hover:bg-emerald-500 text-white font-semibold rounded">▶ Backup Now</button>
                <button type="button" onclick="openBackupJobForm(${Number(j.id)})" class="px-2 py-1 bg-slate-800 hover:bg-slate-700 text-slate-200 rounded border border-slate-700">Edit</button>
                <button type="button" onclick="deleteBackupJob(${Number(j.id)})" class="px-2 py-1 bg-rose-950/80 hover:bg-rose-700 text-rose-300 rounded">🗑</button>
              </div>
            </div>
          </div>
        `;
      }).join('');
    }

    const runs = data.runs || [];
    if (!runs.length) {
      runsEl.innerHTML = `<tr><td colspan="6" class="p-6 text-center text-slate-500 italic">No backups have been run yet. Click <strong>▶ Backup Now</strong> on any routine above.</td></tr>`;
    } else {
      runsEl.innerHTML = runs.map(r => {
        const dt = r.created_at
          ? new Date(r.created_at * 1000).toLocaleString([], { day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })
          : '-';
        const ok = r.status === 'success';
        const fname = r.filename || '';
        return `
          <tr class="hover:bg-slate-900/50">
            <td class="p-2.5 text-slate-300 whitespace-nowrap">${escapeHtml(dt)}</td>
            <td class="p-2.5">
              <div class="font-semibold text-white">${escapeHtml(r.job_name)}</div>
              <div class="text-[10px] text-slate-500">${escapeHtml(r.trigger_type)} • ${escapeHtml(r.triggered_by)}</div>
            </td>
            <td class="p-2.5 text-slate-300">
              <div>${escapeHtml(r.items_summary || (r.error_text || '-'))}</div>
              ${fname ? `<div class="text-[10px] text-slate-500 font-mono">${escapeHtml(fname)}</div>` : ''}
            </td>
            <td class="p-2.5 text-slate-300 whitespace-nowrap">${r.size_bytes ? escapeHtml(formatBackupBytes(r.size_bytes)) : '-'}</td>
            <td class="p-2.5 whitespace-nowrap">
              <span class="px-2 py-0.5 rounded text-[10px] font-semibold ${ok ? 'bg-emerald-950 text-emerald-400 border border-emerald-700/60' : 'bg-rose-950 text-rose-300 border border-rose-700/60'}">
                ${ok ? `OK (${r.duration_ms || 0}ms)` : 'Failed'}
              </span>
            </td>
            <td class="p-2.5 text-right whitespace-nowrap space-x-1">
              ${r.file_exists ? `<a href="/api/backups/files/${encodeURIComponent(fname)}" class="inline-block px-2 py-1 bg-blue-600 hover:bg-blue-500 text-white rounded font-semibold">⬇ Download</a>` : '<span class="text-[10px] text-slate-500 mr-1">Pruned</span>'}
              <button type="button" onclick="deleteBackupRun(${Number(r.id)})" class="px-2 py-1 bg-rose-950/80 hover:bg-rose-700 text-rose-300 rounded">🗑</button>
            </td>
          </tr>
        `;
      }).join('');
    }
  } catch (err) {
    showToast('Error loading Backup Manager.', true);
  }
}

async function submitBackupJob(e) {
  e.preventDefault();
  const editId = document.getElementById('bkp-edit-id').value;
  const btn = document.getElementById('btn-bkp-save');
  if (btn) { btn.disabled = true; btn.textContent = 'Saving...'; }

  const payload = {
    name: document.getElementById('bkp-name').value.trim(),
    enabled: document.getElementById('bkp-enabled').checked,
    schedule_type: document.getElementById('bkp-sched-type').value,
    schedule_time: document.getElementById('bkp-sched-time').value || '03:00',
    schedule_day: Number(document.getElementById('bkp-sched-day').value || 6),
    interval_hours: Number(document.getElementById('bkp-interval-hours').value || 24),
    include_full_server: document.getElementById('bkp-inc-full').checked,
    include_ops_db: document.getElementById('bkp-inc-ops').checked,
    include_rustdesk_db: document.getElementById('bkp-inc-rd').checked,
    include_assets: document.getElementById('bkp-inc-assets').checked,
    include_lc_media: document.getElementById('bkp-inc-lc').checked,
    include_wa_media: document.getElementById('bkp-inc-wa').checked,
    retention_count: Number(document.getElementById('bkp-retention').value || 7)
  };

  try {
    const url = editId ? `/api/backups/jobs/${editId}` : '/api/backups/jobs';
    const method = editId ? 'PUT' : 'POST';
    const res = await apiFetch(url, {
      method,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    if (res.ok) {
      closeBackupJobForm();
      showToast(editId ? 'Backup routine updated.' : 'Backup routine created.');
      await loadBackupsOverview();
    } else {
      const d = await res.json().catch(() => ({}));
      showToast(d.detail || 'Failed to save backup routine.', true);
    }
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = 'Save Routine'; }
  }
}

async function runBackupNow(jobId) {
  const btn = document.getElementById(`btn-bkp-run-${jobId}`);
  if (btn) { btn.disabled = true; btn.textContent = 'Running...'; }
  showToast('Running full server backup archive...');
  try {
    const res = await apiFetch(`/api/backups/jobs/${jobId}/run`, { method: 'POST' });
    const data = await res.json().catch(() => ({}));
    if (res.ok) {
      showToast(`Backup complete: ${data.filename} (${formatBackupBytes(data.size_bytes)})`);
      await loadBackupsOverview();
    } else {
      showToast(data.detail || 'Backup failed.', true);
      if (btn) { btn.disabled = false; btn.textContent = '▶ Backup Now'; }
    }
  } catch (err) {
    showToast('Backup request failed.', true);
    if (btn) { btn.disabled = false; btn.textContent = '▶ Backup Now'; }
  }
}

async function deleteBackupJob(jobId) {
  if (!confirm('Delete this backup routine? Existing archive files will remain in history until deleted.')) return;
  const res = await apiFetch(`/api/backups/jobs/${jobId}`, { method: 'DELETE' });
  if (res.ok) {
    showToast('Backup routine deleted.');
    await loadBackupsOverview();
  } else {
    const d = await res.json().catch(() => ({}));
    showToast(d.detail || 'Delete failed.', true);
  }
}

async function deleteBackupRun(runId) {
  if (!confirm('Delete this backup archive from disk and history?')) return;
  const res = await apiFetch(`/api/backups/runs/${runId}`, { method: 'DELETE' });
  if (res.ok) {
    showToast('Backup archive deleted.');
    await loadBackupsOverview();
  } else {
    const d = await res.json().catch(() => ({}));
    showToast(d.detail || 'Delete failed.', true);
  }
}
