(function () {
  function injectWhatsAppAutoReplyButton() {
    if (document.getElementById('wa-autoreply-btn')) return;
    const setupBtn = document.querySelector('#whatsapp-drawer button[onclick*="openWhatsAppConfigModal"]');
    if (!setupBtn || !setupBtn.parentElement) return;

    const btn = document.createElement('button');
    btn.id = 'wa-autoreply-btn';
    btn.type = 'button';
    btn.onclick = openWhatsAppAutoReplyModal;
    btn.className = 'px-2 py-1 text-xs rounded bg-slate-800 hover:bg-slate-700 text-amber-300 border border-slate-700 font-semibold';
    btn.textContent = '⏱ Hours & Auto-Reply';
    setupBtn.parentElement.insertBefore(btn, setupBtn);
  }

  function ensureWhatsAppAutoReplyModalDom() {
    if (document.getElementById('modal-wa-autoreply')) return;
    const days = [
      { v: 0, l: 'Mon' }, { v: 1, l: 'Tue' }, { v: 2, l: 'Wed' },
      { v: 3, l: 'Thu' }, { v: 4, l: 'Fri' }, { v: 5, l: 'Sat' }, { v: 6, l: 'Sun' }
    ];
    const dayCheckboxes = days.map(d => `
      <label class="flex items-center gap-1.5 px-2.5 py-1.5 rounded bg-slate-900 border border-slate-700 text-slate-200 cursor-pointer text-xs">
        <input type="checkbox" value="${d.v}" class="wa-ar-day rounded">
        <span>${d.l}</span>
      </label>
    `).join('');

    const modal = document.createElement('div');
    modal.id = 'modal-wa-autoreply';
    modal.className = 'fixed inset-0 modal-bg hidden items-center justify-center z-[60] p-4';
    modal.innerHTML = `
      <div class="card max-w-xl w-full p-5 max-h-[92vh] overflow-y-auto shadow-2xl">
        <div class="flex items-center justify-between gap-2 pb-3 mb-4 border-b border-slate-800">
          <div>
            <h3 class="text-base font-bold text-white">⏱ Business WhatsApp Hours & Auto-Reply</h3>
            <div id="wa-ar-status-pill" class="text-[11px] text-slate-400 mt-0.5">Loading schedule...</div>
          </div>
          <button type="button" onclick="closeModal('modal-wa-autoreply')" class="text-slate-400 hover:text-white text-sm">✕</button>
        </div>

        <form onsubmit="saveWhatsAppAutoReplySettings(event)" class="space-y-4 text-xs">
          <div class="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
            <label class="flex items-center justify-between gap-2 p-3 rounded bg-slate-900/80 border border-slate-800 cursor-pointer">
              <div>
                <div class="font-semibold text-white">Enable WhatsApp Auto-Reply</div>
                <div class="text-[11px] text-slate-400">Master switch for automatic replies</div>
              </div>
              <input type="checkbox" id="wa-ar-enabled" class="w-4 h-4 rounded">
            </label>

            <label class="flex items-center justify-between gap-2 p-3 rounded bg-amber-950/30 border border-amber-800/50 cursor-pointer">
              <div>
                <div class="font-semibold text-amber-300">Holiday / Away Override</div>
                <div class="text-[11px] text-amber-200/70">Force Out-of-Hours message now</div>
              </div>
              <input type="checkbox" id="wa-ar-force-ooh" class="w-4 h-4 rounded">
            </label>
          </div>

          <div class="bg-slate-900/70 border border-slate-800 rounded p-3 space-y-3">
            <div class="font-bold text-emerald-400 uppercase tracking-wider text-[11px]">Working Hours (UK Time)</div>
            <div class="flex flex-wrap gap-1.5">${dayCheckboxes}</div>
            <div class="grid grid-cols-2 sm:grid-cols-3 gap-2.5">
              <div>
                <label class="block text-slate-400 mb-1">Open Time</label>
                <input id="wa-ar-start" type="time" required class="w-full bg-slate-950 border border-slate-700 rounded px-2.5 py-1.5 text-white">
              </div>
              <div>
                <label class="block text-slate-400 mb-1">Close Time</label>
                <input id="wa-ar-end" type="time" required class="w-full bg-slate-950 border border-slate-700 rounded px-2.5 py-1.5 text-white">
              </div>
              <div class="col-span-2 sm:col-span-1">
                <label class="block text-slate-400 mb-1">Cooldown (mins)</label>
                <input id="wa-ar-cooldown" type="number" min="1" max="1440" value="120" class="w-full bg-slate-950 border border-slate-700 rounded px-2.5 py-1.5 text-white">
              </div>
            </div>
          </div>

          <div class="bg-slate-900/70 border border-slate-800 rounded p-3 space-y-2">
            <label class="flex items-center justify-between cursor-pointer">
              <span class="font-bold text-emerald-400 uppercase tracking-wider text-[11px]">In-Hours Auto-Reply</span>
              <input type="checkbox" id="wa-ar-in-enabled" class="rounded">
            </label>
            <textarea id="wa-ar-in-msg" rows="3" placeholder="Message sent automatically during working hours..." class="w-full bg-slate-950 border border-slate-700 rounded px-2.5 py-2 text-white"></textarea>
          </div>

          <div class="bg-slate-900/70 border border-slate-800 rounded p-3 space-y-2">
            <label class="flex items-center justify-between cursor-pointer">
              <span class="font-bold text-amber-400 uppercase tracking-wider text-[11px]">Out-of-Hours Auto-Reply</span>
              <input type="checkbox" id="wa-ar-ooh-enabled" class="rounded">
            </label>
            <textarea id="wa-ar-ooh-msg" rows="3" placeholder="Message sent automatically outside working hours..." class="w-full bg-slate-950 border border-slate-700 rounded px-2.5 py-2 text-white"></textarea>
          </div>

          <div class="bg-slate-900/70 border border-slate-800 rounded p-3 space-y-2.5">
            <div class="font-bold text-sky-400 uppercase tracking-wider text-[11px]">Safeguards & Exclusions</div>
            <label class="flex items-center gap-2 text-slate-200 cursor-pointer">
              <input type="checkbox" id="wa-ar-ignore-groups" checked class="rounded">
              <span>Never auto-reply in WhatsApp Group Chats (<code>@g.us</code>)</span>
            </label>
            <div>
              <label class="block text-slate-400 mb-1">Ignored Numbers (comma-separated — e.g. staff mobiles)</label>
              <input id="wa-ar-ignored" placeholder="e.g. 07700900123, 447700900456" class="w-full bg-slate-950 border border-slate-700 rounded px-2.5 py-1.5 text-white">
            </div>
          </div>

          <div class="bg-slate-950/70 border border-slate-800 rounded p-3 space-y-1.5">
            <div class="font-bold text-slate-400 uppercase tracking-wider text-[10px]">Recent Auto-Reply Activity</div>
            <div id="wa-ar-logs" class="text-[11px] text-slate-500 max-h-28 overflow-y-auto space-y-1">No auto-replies sent yet.</div>
          </div>

          <div class="flex justify-end gap-2 pt-2 border-t border-slate-800">
            <button type="button" onclick="closeModal('modal-wa-autoreply')" class="px-4 py-2 bg-slate-800 hover:bg-slate-700 rounded text-slate-300">Cancel</button>
            <button type="submit" id="btn-wa-ar-save" class="px-4 py-2 bg-emerald-600 hover:bg-emerald-500 text-white font-semibold rounded">Save Settings</button>
          </div>
        </form>
      </div>
    `;
    document.body.appendChild(modal);
  }

  window.openWhatsAppAutoReplyModal = async function () {
    ensureWhatsAppAutoReplyModalDom();
    openModal('modal-wa-autoreply');
    const pill = document.getElementById('wa-ar-status-pill');
    if (pill) pill.textContent = 'Loading current settings...';

    try {
      const res = await apiFetch('/api/whatsapp/autoreply/settings');
      if (!res.ok) return showToast('Could not load WhatsApp auto-reply settings.', true);
      const d = await res.json();

      document.getElementById('wa-ar-enabled').checked = Boolean(d.enabled);
      document.getElementById('wa-ar-force-ooh').checked = Boolean(d.force_ooh);
      document.getElementById('wa-ar-start').value = d.start_time || '09:00';
      document.getElementById('wa-ar-end').value = d.end_time || '17:30';
      document.getElementById('wa-ar-cooldown').value = Number(d.cooldown_minutes || 120);
      document.getElementById('wa-ar-in-enabled').checked = Boolean(d.in_hours_enabled);
      document.getElementById('wa-ar-in-msg').value = d.in_hours_message || '';
      document.getElementById('wa-ar-ooh-enabled').checked = Boolean(d.ooh_enabled);
      document.getElementById('wa-ar-ooh-msg').value = d.ooh_message || '';
      document.getElementById('wa-ar-ignore-groups').checked = Boolean(d.ignore_groups);
      document.getElementById('wa-ar-ignored').value = d.ignored_numbers || '';

      const activeDays = new Set((d.work_days || []).map(Number));
      document.querySelectorAll('.wa-ar-day').forEach(cb => {
        cb.checked = activeDays.has(Number(cb.value));
      });

      if (pill) {
        if (d.force_ooh) {
          pill.innerHTML = `<span class="text-rose-400 font-semibold">● Holiday / Away Override Active</span> (${escapeHtml(d.current_local_time)} UK)`;
        } else if (d.currently_in_hours) {
          pill.innerHTML = `<span class="text-emerald-400 font-semibold">● Currently Inside Working Hours</span> (${escapeHtml(d.current_local_time)} UK)`;
        } else {
          pill.innerHTML = `<span class="text-amber-400 font-semibold">● Currently Out of Hours</span> (${escapeHtml(d.current_local_time)} UK)`;
        }
      }

      const logsEl = document.getElementById('wa-ar-logs');
      const logs = Array.isArray(d.recent_logs) ? d.recent_logs : [];
      if (logsEl) {
        logsEl.innerHTML = logs.length
          ? logs.map(l => {
              const dt = l.ts ? new Date(l.ts * 1000).toLocaleString([], { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' }) : '';
              const ok = l.status === 'sent';
              return `
                <div class="flex items-center justify-between gap-2 border-b border-slate-800/60 pb-1 last:border-0">
                  <span class="truncate text-slate-200">${escapeHtml(l.display_name || l.chat_id)} <span class="text-slate-500">(${escapeHtml(l.mode)})</span></span>
                  <span class="shrink-0 ${ok ? 'text-emerald-400' : 'text-rose-400'}">${ok ? '✓ Sent' : '✕ ' + escapeHtml(l.detail || 'Error')} • ${escapeHtml(dt)}</span>
                </div>
              `;
            }).join('')
          : 'No auto-replies sent yet.';
      }
    } catch (e) {
      showToast('Error loading WhatsApp auto-reply settings.', true);
    }
  };

  window.saveWhatsAppAutoReplySettings = async function (e) {
    e.preventDefault();
    const btn = document.getElementById('btn-wa-ar-save');
    if (btn) { btn.disabled = true; btn.textContent = 'Saving...'; }

    const workDays = Array.from(document.querySelectorAll('.wa-ar-day:checked')).map(cb => Number(cb.value));
    const payload = {
      enabled: document.getElementById('wa-ar-enabled').checked,
      force_ooh: document.getElementById('wa-ar-force-ooh').checked,
      timezone: 'Europe/London',
      work_days: workDays,
      start_time: document.getElementById('wa-ar-start').value || '09:00',
      end_time: document.getElementById('wa-ar-end').value || '17:30',
      cooldown_minutes: Number(document.getElementById('wa-ar-cooldown').value || 120),
      in_hours_enabled: document.getElementById('wa-ar-in-enabled').checked,
      in_hours_message: document.getElementById('wa-ar-in-msg').value.trim(),
      ooh_enabled: document.getElementById('wa-ar-ooh-enabled').checked,
      ooh_message: document.getElementById('wa-ar-ooh-msg').value.trim(),
      ignore_groups: document.getElementById('wa-ar-ignore-groups').checked,
      ignored_numbers: document.getElementById('wa-ar-ignored').value.trim()
    };

    try {
      const res = await apiFetch('/api/whatsapp/autoreply/settings', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      if (res.ok) {
        closeModal('modal-wa-autoreply');
        showToast('Business WhatsApp working hours & auto-reply saved.');
      } else {
        const d = await res.json().catch(() => ({}));
        showToast(d.detail || 'Failed to save WhatsApp auto-reply settings.', true);
      }
    } catch (err) {
      showToast('Failed to save WhatsApp auto-reply settings.', true);
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = 'Save Settings'; }
    }
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', injectWhatsAppAutoReplyButton);
  } else {
    injectWhatsAppAutoReplyButton();
  }
})();
