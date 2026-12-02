const WHMCS_ADMIN_BASE = 'https://www.monster-it.co.uk/admin';

<<<<<<< HEAD
let WHMCS_TICKET_PREFILL = null;
let WHMCS_POLL_INITIALIZED = false;
let WHMCS_POLL_IN_FLIGHT = false;
const WHMCS_SEEN_TICKETS = new Map(); // ticketId -> { status, lastreply }
let WHMCS_SOUND_MUTED = localStorage.getItem('monster_whmcs_muted') === '1';
let WHMCS_AUDIO_CTX = null;
let WHMCS_CLIENT_SEARCH_TIMER = null;
let WHMCS_LAST_TICKETS = [];
const WHMCS_SELECTED_TICKETS = new Set();

function unlockWhmcsAudio() {
  try {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;
    if (!WHMCS_AUDIO_CTX) WHMCS_AUDIO_CTX = new AudioCtx();
    if (WHMCS_AUDIO_CTX.state === 'suspended') {
      WHMCS_AUDIO_CTX.resume().catch(() => {});
    }
  } catch (e) {}
}

document.addEventListener('click', unlockWhmcsAudio, { passive: true });
document.addEventListener('keydown', unlockWhmcsAudio, { passive: true });

function playWhmcsTicketChime(force = false) {
  if (WHMCS_SOUND_MUTED && !force) return;
  try {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;
    if (!WHMCS_AUDIO_CTX) WHMCS_AUDIO_CTX = new AudioCtx();

    const playNotes = () => {
      const now = WHMCS_AUDIO_CTX.currentTime + 0.02;
      // Distinct 3-note triad (C5 -> E5 -> G5) so staff can tell Tickets apart from WhatsApp
      [523.25, 659.25, 783.99].forEach((freq, idx) => {
        const osc = WHMCS_AUDIO_CTX.createOscillator();
        const gain = WHMCS_AUDIO_CTX.createGain();
        osc.type = 'triangle';
        osc.frequency.setValueAtTime(freq, now + idx * 0.11);
        gain.gain.setValueAtTime(0.001, now + idx * 0.11);
        gain.gain.exponentialRampToValueAtTime(0.22, now + idx * 0.11 + 0.02);
        gain.gain.exponentialRampToValueAtTime(0.0001, now + idx * 0.11 + 0.28);
        osc.connect(gain);
        gain.connect(WHMCS_AUDIO_CTX.destination);
        osc.start(now + idx * 0.11);
        osc.stop(now + idx * 0.11 + 0.3);
      });
    };

    if (WHMCS_AUDIO_CTX.state === 'suspended') {
      WHMCS_AUDIO_CTX.resume().then(playNotes).catch(() => {});
    } else {
      playNotes();
    }
  } catch (e) {}
}

function toggleWhmcsSound() {
  WHMCS_SOUND_MUTED = !WHMCS_SOUND_MUTED;
  localStorage.setItem('monster_whmcs_muted', WHMCS_SOUND_MUTED ? '1' : '0');
  updateWhmcsSoundButton();
  if (!WHMCS_SOUND_MUTED) playWhmcsTicketChime(true);
}

function updateWhmcsSoundButton() {
  const btn = document.getElementById('wt-sound-btn');
  if (!btn) return;
  btn.textContent = WHMCS_SOUND_MUTED ? '🔇 Alerts Muted' : '🔔 Ticket Sound On';
  btn.className = WHMCS_SOUND_MUTED
    ? 'px-2.5 py-1.5 rounded bg-slate-800 text-slate-400 border border-slate-700'
    : 'px-2.5 py-1.5 rounded bg-emerald-950 text-emerald-300 border border-emerald-700/60';
}

async function requestWhmcsDesktopNotify() {
  unlockWhmcsAudio();
  if (!('Notification' in window)) {
    return showToast('Desktop notifications are not supported in this browser.', true);
  }
  if (Notification.permission === 'denied') {
    return showToast('Browser notifications are blocked. Click the padlock icon in the address bar to allow them.', true);
  }
  const perm = Notification.permission === 'granted' ? 'granted' : await Notification.requestPermission();
  if (perm === 'granted') {
    playWhmcsTicketChime(true);
    new Notification('Monster IT Helpdesk', {
      body: 'Live WHMCS ticket & reply notifications are active.',
      tag: `whmcs-test-${Date.now()}`,
      renotify: true
    });
    showToast('Helpdesk desktop & sound alerts active (test sent).');
  } else {
    showToast('Browser blocked desktop notifications.', true);
  }
}

function fireWhmcsTicketNotification(ticket, isReply = false) {
  if (!('Notification' in window) || Notification.permission !== 'granted') return;
  try {
    const title = isReply
      ? `Ticket Reply #${ticket.tid}: ${ticket.subject || 'Support Ticket'}`
      : `New Ticket #${ticket.tid}: ${ticket.subject || 'Support Ticket'}`;
    const body = `${ticket.name || ticket.email || 'Client'} • Priority: ${ticket.priority || 'Medium'} • Status: ${ticket.status || 'Open'}`;
    const n = new Notification(title, {
      body,
      tag: `whmcs-t-${ticket.id}-${Date.now()}`,
      renotify: true
    });
    n.onclick = () => {
      window.focus();
      openWhmcsHub('tickets').then(() => openTicketDetail(Number(ticket.id)));
      n.close();
    };
  } catch (e) {}
}

async function pollWhmcsNewTickets(manual = false) {
  const mainApp = document.getElementById('main-app');
  if (!mainApp || mainApp.classList.contains('hidden')) return;
  if (WHMCS_POLL_IN_FLIGHT) return;
  WHMCS_POLL_IN_FLIGHT = true;

  try {
    const res = await apiFetch('/api/whmcs/tickets?status=All%20Active%20Tickets');
    if (!res.ok) return;
    const data = await res.json();
    const tickets = Array.isArray(data.tickets) ? data.tickets : [];

    const wTickets = document.getElementById('w-tickets');
    const navTickets = document.getElementById('nav-count-tickets');
    if (wTickets) wTickets.textContent = String(tickets.length);
    if (navTickets) navTickets.textContent = String(tickets.length);

    if (!WHMCS_POLL_INITIALIZED) {
      tickets.forEach(t => {
        WHMCS_SEEN_TICKETS.set(String(t.id), {
          status: String(t.status || ''),
          lastreply: String(t.lastreply || '')
        });
      });
      WHMCS_POLL_INITIALIZED = true;
      if (manual) showToast(`Helpdesk synced (${tickets.length} active ticket${tickets.length === 1 ? '' : 's'}).`);
      return;
    }

    const brandNew = [];
    const newReplies = [];

    tickets.forEach(t => {
      const key = String(t.id);
      const prev = WHMCS_SEEN_TICKETS.get(key);
      const curStatus = String(t.status || '');
      const curReply = String(t.lastreply || '');

      if (!prev) {
        brandNew.push(t);
      } else if (curReply && curReply !== prev.lastreply && curStatus === 'Customer-Reply') {
        newReplies.push(t);
      }
      WHMCS_SEEN_TICKETS.set(key, { status: curStatus, lastreply: curReply });
    });

    if (brandNew.length > 0 || newReplies.length > 0) {
      const top = brandNew[0] || newReplies[0];
      const isReply = brandNew.length === 0;
      playWhmcsTicketChime(false);
      fireWhmcsTicketNotification(top, isReply);
      showToast(
        isReply
          ? `🎫 Customer Reply on #${top.tid}: ${(top.subject || '').slice(0, 60)}`
          : `🎫 New Ticket #${top.tid} from ${top.name || top.email || 'Client'}: ${(top.subject || '').slice(0, 55)}`
      );

      if (navTickets) {
        navTickets.className = 'px-1.5 py-0.5 rounded bg-emerald-500 text-slate-950 font-bold text-[10px] animate-pulse';
        setTimeout(() => {
          navTickets.className = 'px-1.5 py-0.5 rounded bg-slate-800 text-slate-300 text-[10px]';
        }, 12000);
      }

      const modal = document.getElementById('modal-whmcs-hub');
      const listEl = document.getElementById('whmcs-tickets-list');
      if (modal && !modal.classList.contains('hidden') && listEl && WHMCS_SELECTED_TICKETS.size === 0) {
        await loadWhmcsTicketsList();
      }
    } else if (manual) {
      showToast(`No new tickets (${tickets.length} active).`);
    }
  } catch (e) {
  } finally {
    WHMCS_POLL_IN_FLIGHT = false;
  }
}

setTimeout(() => pollWhmcsNewTickets(false), 4000);
setInterval(() => pollWhmcsNewTickets(false), 60000);

function formatWhatsAppTranscriptForTicket(prefill, limitCount = 10) {
  if (!prefill) return '';
  const msgs = Array.isArray(prefill.messages) ? prefill.messages : [];
  const slice = limitCount > 0 ? msgs.slice(-limitCount) : msgs;
  const header = `Logged from Business WhatsApp\nContact: ${prefill.contactName || 'Unknown'} (${prefill.phone || prefill.chatId || ''})\n`;
  if (!slice.length) return `${header}\n[No messages in thread]`;

  const lines = slice.map(m => {
    const dt = m.ts
      ? new Date(m.ts * 1000).toLocaleString([], { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })
      : '';
    const who = m.direction === 'out'
      ? `Staff (${m.sender_name || 'Admin'})`
      : (m.sender_name || prefill.contactName || 'Client');
    const content = (m.body || '').trim() || (m.media_orig_name ? `[Attachment: ${m.media_orig_name}]` : '[Media]');
    return `[${dt}] ${who}: ${content}`;
  });
  return `${header}\n--- WhatsApp Chat Transcript ---\n${lines.join('\n')}`;
}

function setTicketTranscriptRange(limitCount) {
  const box = document.getElementById('wt-msg');
  if (!box || !WHMCS_TICKET_PREFILL) return;
  box.value = formatWhatsAppTranscriptForTicket(WHMCS_TICKET_PREFILL, limitCount);
}

function scheduleWhmcsCreateClientSearch() {
  clearTimeout(WHMCS_CLIENT_SEARCH_TIMER);
  WHMCS_CLIENT_SEARCH_TIMER = setTimeout(searchWhmcsClientsForCreate, 280);
}

async function searchWhmcsClientsForCreate(initialQuery = null) {
  const input = document.getElementById('wt-client-lookup');
  const box = document.getElementById('wt-client-lookup-results');
  if (!box) return;
  const q = (initialQuery !== null ? initialQuery : (input?.value || '')).trim();
  if (!q) {
    box.innerHTML = '';
    box.classList.add('hidden');
    return;
  }

  box.classList.remove('hidden');
  box.innerHTML = `<div class="p-2 text-[11px] text-slate-400">Searching WHMCS clients...</div>`;

  try {
    const res = await apiFetch(`/api/whmcs/clients?search=${encodeURIComponent(q)}`);
    if (!res.ok) {
      box.innerHTML = `<div class="p-2 text-[11px] text-rose-400">Client lookup failed.</div>`;
      return;
    }
    const data = await res.json();
    const clients = (data.clients || []).slice(0, 8);
    if (!clients.length) {
      box.innerHTML = `<div class="p-2 text-[11px] text-slate-500">No WHMCS client matched "${escapeHtml(q)}". You can still enter Guest Name & Email below.</div>`;
      return;
    }
    box.innerHTML = clients.map(c => {
      const fullName = `${c.firstname || ''} ${c.lastname || ''}`.trim();
      const label = c.companyname ? `${fullName} (${c.companyname})` : fullName;
      const encName = safeJsArg(fullName || c.companyname || '');
      const encEmail = safeJsArg(c.email || '');
      const encLabel = safeJsArg(label || c.email || `Client #${c.id}`);
      return `
        <button type="button" onclick="selectWhmcsClientForCreate(${Number(c.id)}, decodeURIComponent('${encName}'), decodeURIComponent('${encEmail}'), decodeURIComponent('${encLabel}'))" class="w-full text-left px-2.5 py-1.5 hover:bg-slate-800 flex items-center justify-between gap-2 border-b border-slate-800/70 last:border-0">
          <span class="text-xs text-white font-medium truncate">#${Number(c.id)} — ${escapeHtml(label || c.email)}</span>
          <span class="text-[11px] text-slate-400 truncate shrink-0">${escapeHtml(c.email || '')}</span>
        </button>
      `;
    }).join('');
  } catch (e) {
    box.innerHTML = `<div class="p-2 text-[11px] text-rose-400">Error searching clients.</div>`;
  }
}

function selectWhmcsClientForCreate(clientId, name, email, label) {
  const cidInput = document.getElementById('wt-clientid');
  const nameInput = document.getElementById('wt-name');
  const emailInput = document.getElementById('wt-email');
  const badge = document.getElementById('wt-linked-client-badge');
  const box = document.getElementById('wt-client-lookup-results');

  if (cidInput) cidInput.value = String(clientId);
  if (nameInput && name) nameInput.value = name;
  if (emailInput && email) emailInput.value = email;
  if (badge) {
    badge.textContent = `✓ Linked to Client #${clientId}: ${label}`;
    badge.classList.remove('hidden');
  }
  if (box) box.classList.add('hidden');
}

=======
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
function toggleLogExpand(id) {
  const el = document.getElementById(`log-text-${id}`);
  const btn = document.getElementById(`log-btn-${id}`);
  if (el.classList.contains('clamp-3')) {
    el.classList.remove('clamp-3');
    btn.textContent = 'Show less';
  } else {
    el.classList.add('clamp-3');
    btn.textContent = 'Show more';
  }
}

function renderWhmcsLogs() {
  const q = (document.getElementById('log-filter').value || '').toLowerCase();
  const tbody = document.getElementById('whmcs-logs-tbody');
  const filtered = WHMCS_LOGS.filter(row =>
    (row.server_name || '').toLowerCase().includes(q) ||
    (row.update_log || '').toLowerCase().includes(q) ||
    (row.added_by || '').toLowerCase().includes(q) ||
    (row.ip_address || '').toLowerCase().includes(q)
  );

  if (filtered.length === 0) {
    tbody.innerHTML = `<tr><td colspan="6" class="py-6 text-center text-slate-500 italic">No WHMCS ServerUpdateTracker logs found.</td></tr>`;
    return;
  }

  tbody.innerHTML = filtered.map(r => {
    const isLong = (r.update_log || '').split('\n').length > 3 || (r.update_log || '').length > 220;
    return `
    <tr class="hover:bg-slate-900/50">
      <td class="py-2.5 px-4 font-bold text-white align-top">${escapeHtml(r.server_name)}</td>
      <td class="py-2.5 px-4 text-slate-400 align-top">${escapeHtml(r.ip_address || 'Not Provided')}</td>
      <td class="py-2.5 px-4 text-slate-200 align-top max-w-xl">
        <div id="log-text-${Number(r.id)}" class="whitespace-pre-line ${isLong ? 'clamp-3' : ''}">${escapeHtml(r.update_log)}</div>
        ${isLong ? `<button id="log-btn-${Number(r.id)}" onclick="toggleLogExpand(${Number(r.id)})" class="text-[11px] text-blue-400 hover:underline mt-1">Show more</button>` : ''}
      </td>
      <td class="py-2.5 px-4 text-blue-400 align-top whitespace-nowrap">${escapeHtml(r.last_updated)}</td>
      <td class="py-2.5 px-4 text-slate-300 align-top">${escapeHtml(r.added_by)}</td>
      <td class="py-2.5 px-4 text-center align-top">
        <button onclick="deleteWhmcsLog(${Number(r.id)})" class="px-2 py-1 bg-rose-950/80 hover:bg-rose-700 text-rose-300 rounded text-[11px]">Delete</button>
      </td>
    </tr>
  `}).join('');
}

async function submitManualLog(e) {
  e.preventDefault();
  const res = await apiFetch('/api/whmcs-logs', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      server_name: document.getElementById('mlog-name').value,
      ip_address: document.getElementById('mlog-ip').value,
      update_log: document.getElementById('mlog-text').value
    })
  });
  if (res.ok) {
    closeModal('modal-manual-log');
    e.target.reset();
    showToast('Log entry added to WHMCS ServerUpdateTracker.');
    await loadDashboard();
  } else {
    const d = await res.json();
    showToast(d.detail || 'Failed to post log', true);
  }
}

async function deleteWhmcsLog(id) {
  if (!confirm('Delete this changelog entry from WHMCS?')) return;
  await apiFetch(`/api/whmcs-logs/${id}`, { method: 'DELETE' });
  showToast('Entry deleted.');
  await loadDashboard();
}

<<<<<<< HEAD
async function openWhmcsHub(tab = 'tickets', prefillClientId = '', prefillOptions = null) {
  const modal = document.getElementById('modal-whmcs-hub');
  if (modal) modal.style.zIndex = '60';
  openModal('modal-whmcs-hub');
  await switchWhmcsTab(tab, prefillClientId, prefillOptions);
}

async function switchWhmcsTab(tab, prefillClientId = '', prefillOptions = null) {
  if (tab === 'create') {
    WHMCS_TICKET_PREFILL = prefillOptions || null;
  } else {
    WHMCS_TICKET_PREFILL = null;
  }

=======
async function openWhmcsHub(tab = 'tickets', prefillClientId = '') {
  openModal('modal-whmcs-hub');
  await switchWhmcsTab(tab, prefillClientId);
}

async function switchWhmcsTab(tab, prefillClientId = '') {
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
  const body = document.getElementById('whmcs-hub-body');
  ['tickets', 'orders', 'clients', 'unpaid', 'overdue', 'setup'].forEach(t => {
    const el = document.getElementById(`wtab-${t}`);
    if (el) el.className = `px-2.5 py-1.5 rounded ${t === tab ? 'bg-blue-600 text-white font-semibold' : 'bg-slate-800 text-slate-300 hover:bg-slate-700'}`;
  });
  body.innerHTML = `<div class="text-slate-400 py-8 text-center">Loading WHMCS data...</div>`;

  if (tab === 'setup') {
    const res = await apiFetch('/api/whmcs/config');
    const cfg = await res.json();
    body.innerHTML = `
      <form onsubmit="saveWhmcsApiConfig(event)" class="max-w-lg mx-auto space-y-3 py-2">
        <div class="flex items-center justify-between">
          <h4 class="text-sm font-bold text-white">WHMCS API Credentials</h4>
          ${cfg.configured ? '<span class="px-2 py-0.5 rounded bg-emerald-950 text-emerald-400 border border-emerald-700 text-[11px]">✓ Configured</span>' : '<span class="px-2 py-0.5 rounded bg-amber-950 text-amber-300 border border-amber-700 text-[11px]">Not Configured</span>'}
        </div>
<<<<<<< HEAD
        <p class="text-slate-400 text-[11px]">In WHMCS Admin go to <strong>Configuration → System Settings → Manage API Credentials</strong>, create a role with Ticket/Order/Client/Invoice permissions (including <code>MergeTicket</code>, <code>DeleteTicket</code> & <code>AddTicketNote</code>), and paste the Identifier & Secret below.</p>
=======
        <p class="text-slate-400 text-[11px]">In WHMCS Admin go to <strong>Configuration → System Settings → Manage API Credentials</strong>, create a role with Ticket/Order/Client/Invoice permissions (including <code>DeleteTicket</code> & <code>AddTicketNote</code>), and paste the Identifier & Secret below.</p>
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
        <div>
          <label class="block text-slate-400 mb-1">WHMCS API Endpoint URL</label>
          <input id="wapi-url" required value="${escapeHtml(cfg.api_url)}" class="w-full bg-slate-900 border border-slate-700 rounded px-3 py-2 text-white">
        </div>
        <div>
          <label class="block text-slate-400 mb-1">API Identifier (leave blank to keep existing)</label>
          <input id="wapi-id" type="password" placeholder="Paste WHMCS API Identifier" class="w-full bg-slate-900 border border-slate-700 rounded px-3 py-2 text-white">
        </div>
        <div>
          <label class="block text-slate-400 mb-1">API Secret (leave blank to keep existing)</label>
          <input id="wapi-sec" type="password" placeholder="Paste WHMCS API Secret" class="w-full bg-slate-900 border border-slate-700 rounded px-3 py-2 text-white">
        </div>
        <div>
          <label class="block text-slate-400 mb-1">WHMCS Admin Username (for ticket replies)</label>
          <input id="wapi-admin" value="${escapeHtml(cfg.admin_user)}" placeholder="e.g. alextovey" class="w-full bg-slate-900 border border-slate-700 rounded px-3 py-2 text-white">
        </div>
        <button type="submit" class="px-4 py-2 bg-emerald-600 hover:bg-emerald-500 text-white font-semibold rounded">Save WHMCS API Settings</button>
      </form>
    `;
    return;
  }

  if (tab === 'create') {
    const res = await apiFetch('/api/whmcs/departments');
    const data = await res.json();
    if (!res.ok) {
      body.innerHTML = `<div class="p-4 bg-rose-950/50 border border-rose-800 rounded text-rose-300">${escapeHtml(data.detail || 'Error loading departments')} <button onclick="switchWhmcsTab('setup')" class="underline ml-2 text-white">Configure API</button></div>`;
      return;
    }
    const opts = (data.departments || []).map(d => `<option value="${Number(d.id)}">${escapeHtml(d.name)}</option>`).join('');
<<<<<<< HEAD
    const waPrefill = WHMCS_TICKET_PREFILL && WHMCS_TICKET_PREFILL.source === 'whatsapp' ? WHMCS_TICKET_PREFILL : null;
    const defaultSubject = waPrefill ? `WhatsApp Support: ${waPrefill.contactName || waPrefill.phone || waPrefill.chatId}` : '';
    const defaultName = waPrefill ? (waPrefill.contactName || '') : '';
    const defaultMsg = waPrefill ? formatWhatsAppTranscriptForTicket(waPrefill, 10) : '';

    body.innerHTML = `
      <form onsubmit="submitNewWhmcsTicket(event)" class="max-w-2xl mx-auto space-y-3 py-2">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <h4 class="text-sm font-bold text-white">${waPrefill ? '💬 Create WHMCS Ticket from WhatsApp Chat' : 'Create New WHMCS Support Ticket'}</h4>
          ${waPrefill ? `<span class="px-2 py-0.5 rounded bg-emerald-950 text-emerald-300 border border-emerald-700/60 text-[11px]">From: ${escapeHtml(waPrefill.contactName || waPrefill.phone)}</span>` : ''}
        </div>

        <div class="bg-slate-900/70 border border-slate-800 rounded p-2.5 space-y-2">
          <div class="flex items-center justify-between gap-2">
            <label class="text-slate-300 font-semibold text-[11px]">Link Existing WHMCS Client (Search by Name, Company or Email)</label>
            <span id="wt-linked-client-badge" class="hidden text-[11px] text-emerald-400 font-semibold"></span>
          </div>
          <div class="flex gap-1.5">
            <input id="wt-client-lookup" value="${escapeHtml(defaultName)}" oninput="scheduleWhmcsCreateClientSearch()" onkeydown="if(event.key==='Enter'){event.preventDefault(); searchWhmcsClientsForCreate();}" placeholder="Start typing client name, company, or email..." class="flex-1 bg-slate-950 border border-slate-700 rounded px-2.5 py-1.5 text-white">
            <button type="button" onclick="searchWhmcsClientsForCreate()" class="px-3 py-1.5 bg-slate-800 hover:bg-slate-700 text-slate-200 rounded border border-slate-700">Find</button>
          </div>
          <div id="wt-client-lookup-results" class="hidden max-h-40 overflow-y-auto bg-slate-950 border border-slate-800 rounded"></div>
        </div>

=======
    body.innerHTML = `
      <form onsubmit="submitNewWhmcsTicket(event)" class="max-w-xl mx-auto space-y-3 py-2">
        <h4 class="text-sm font-bold text-white">Create New WHMCS Support Ticket</h4>
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
        <div class="grid grid-cols-2 gap-3">
          <div>
            <label class="block text-slate-400 mb-1">Department *</label>
            <select id="wt-dept" required class="w-full bg-slate-900 border border-slate-700 rounded px-3 py-2 text-white">${opts}</select>
          </div>
          <div>
            <label class="block text-slate-400 mb-1">Priority</label>
            <select id="wt-prio" class="w-full bg-slate-900 border border-slate-700 rounded px-3 py-2 text-white">
              <option value="Low">Low</option>
              <option value="Medium" selected>Medium</option>
              <option value="High">High</option>
            </select>
          </div>
        </div>
<<<<<<< HEAD

=======
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
        <div class="grid grid-cols-3 gap-3">
          <div>
            <label class="block text-slate-400 mb-1">Client ID (optional)</label>
            <input id="wt-clientid" type="number" value="${escapeHtml(prefillClientId)}" placeholder="e.g. 12" class="w-full bg-slate-900 border border-slate-700 rounded px-3 py-2 text-white">
          </div>
          <div>
            <label class="block text-slate-400 mb-1">Or Guest Name</label>
<<<<<<< HEAD
            <input id="wt-name" value="${escapeHtml(defaultName)}" placeholder="Client Name" class="w-full bg-slate-900 border border-slate-700 rounded px-3 py-2 text-white">
=======
            <input id="wt-name" placeholder="Client Name" class="w-full bg-slate-900 border border-slate-700 rounded px-3 py-2 text-white">
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
          </div>
          <div>
            <label class="block text-slate-400 mb-1">Or Guest Email</label>
            <input id="wt-email" type="email" placeholder="client@domain.com" class="w-full bg-slate-900 border border-slate-700 rounded px-3 py-2 text-white">
          </div>
        </div>
<<<<<<< HEAD

        <div>
          <label class="block text-slate-400 mb-1">Subject *</label>
          <input id="wt-subject" required value="${escapeHtml(defaultSubject)}" placeholder="Brief summary of the issue" class="w-full bg-slate-900 border border-slate-700 rounded px-3 py-2 text-white">
        </div>

        <div>
          <div class="flex flex-wrap items-center justify-between gap-2 mb-1">
            <label class="text-slate-400">Message *</label>
            ${waPrefill ? `
              <div class="flex items-center gap-1 text-[11px]">
                <span class="text-slate-500">Include:</span>
                <button type="button" onclick="setTicketTranscriptRange(5)" class="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-200">Last 5</button>
                <button type="button" onclick="setTicketTranscriptRange(15)" class="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-200">Last 15</button>
                <button type="button" onclick="setTicketTranscriptRange(0)" class="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-200">All (${(waPrefill.messages || []).length})</button>
              </div>
            ` : ''}
          </div>
          <textarea id="wt-msg" rows="8" required placeholder="Ticket details..." class="w-full bg-slate-900 border border-slate-700 rounded px-3 py-2 text-white font-mono text-[11px]">${escapeHtml(defaultMsg)}</textarea>
        </div>

        ${waPrefill ? `
          <div class="bg-emerald-950/30 border border-emerald-800/50 rounded p-2.5 space-y-1.5 text-[11px] text-emerald-200">
            <label class="flex items-center gap-2 cursor-pointer">
              <input type="checkbox" id="wt-wa-save-note" checked class="rounded">
              <span>Save the new Ticket # into this WhatsApp contact's internal notes</span>
            </label>
            <label class="flex items-center gap-2 cursor-pointer">
              <input type="checkbox" id="wt-wa-notify-client" class="rounded">
              <span>Send WhatsApp confirmation to ${escapeHtml(waPrefill.contactName || waPrefill.phone)} with their Ticket #</span>
            </label>
          </div>
        ` : ''}

        <button type="submit" id="btn-create-wt" class="px-4 py-2 bg-emerald-600 hover:bg-emerald-500 text-white font-semibold rounded">Create Ticket</button>
      </form>
    `;

    if (waPrefill && defaultName && !defaultName.startsWith('+') && !/^\d+$/.test(defaultName)) {
      searchWhmcsClientsForCreate(defaultName);
    }
=======
        <div>
          <label class="block text-slate-400 mb-1">Subject *</label>
          <input id="wt-subject" required placeholder="Brief summary of the issue" class="w-full bg-slate-900 border border-slate-700 rounded px-3 py-2 text-white">
        </div>
        <div>
          <label class="block text-slate-400 mb-1">Message *</label>
          <textarea id="wt-msg" rows="5" required placeholder="Ticket details..." class="w-full bg-slate-900 border border-slate-700 rounded px-3 py-2 text-white"></textarea>
        </div>
        <button type="submit" id="btn-create-wt" class="px-4 py-2 bg-emerald-600 hover:bg-emerald-500 text-white font-semibold rounded">Create Ticket</button>
      </form>
    `;
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
    return;
  }

  if (tab === 'tickets') {
    body.innerHTML = `
      <div class="flex flex-wrap items-center gap-2 mb-3">
        <select id="wt-filter-status" onchange="loadWhmcsTicketsList()" class="bg-slate-900 border border-slate-700 rounded px-2.5 py-1.5 text-white">
          <option value="All Active Tickets" selected>All Active Tickets</option>
          <option value="Open">Open</option>
          <option value="Customer-Reply">Customer-Reply</option>
          <option value="Answered">Answered</option>
          <option value="In Progress">In Progress</option>
          <option value="On Hold">On Hold</option>
          <option value="Closed">Closed</option>
        </select>
<<<<<<< HEAD
        <input id="wt-filter-search" onkeydown="if(event.key==='Enter') loadWhmcsTicketsList()" placeholder="Search subject, ticket #..." class="flex-1 min-w-[160px] bg-slate-900 border border-slate-700 rounded px-3 py-1.5 text-white">
        <button onclick="loadWhmcsTicketsList()" class="px-3 py-1.5 bg-blue-600 hover:bg-blue-500 text-white rounded font-semibold">Filter</button>
        <button onclick="pollWhmcsNewTickets(true)" class="px-2.5 py-1.5 bg-slate-800 hover:bg-slate-700 text-sky-300 rounded border border-slate-700" title="Check for new tickets now">↻ Check Now</button>
        <button id="wt-sound-btn" onclick="toggleWhmcsSound()" class="px-2.5 py-1.5 rounded bg-emerald-950 text-emerald-300 border border-emerald-700/60">🔔 Ticket Sound On</button>
        <button onclick="requestWhmcsDesktopNotify()" class="px-2.5 py-1.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700">🖥 Alerts</button>
      </div>

      <div id="wt-merge-bar" class="hidden mb-3 p-2.5 rounded bg-indigo-950/60 border border-indigo-700/70 flex flex-wrap items-center gap-2">
        <span id="wt-merge-count" class="text-indigo-200 font-semibold"></span>
        <label class="flex items-center gap-1.5 text-slate-300">
          <span>Keep Master:</span>
          <select id="wt-merge-master" class="bg-slate-950 border border-slate-700 rounded px-2 py-1 text-white max-w-xs"></select>
        </label>
        <input id="wt-merge-subject" placeholder="Optional new subject..." class="flex-1 min-w-[150px] bg-slate-950 border border-slate-700 rounded px-2.5 py-1 text-white">
        <button id="btn-wt-merge-list" onclick="executeListTicketMerge()" class="px-3 py-1 bg-indigo-600 hover:bg-indigo-500 text-white font-semibold rounded">🔀 Merge Selected</button>
        <button onclick="clearTicketMergeSelection()" class="px-2 py-1 bg-slate-800 hover:bg-slate-700 text-slate-300 rounded">Clear</button>
      </div>

      <div id="whmcs-tickets-list"><div class="text-slate-400 py-6 text-center">Loading tickets...</div></div>
    `;
    updateWhmcsSoundButton();
=======
        <input id="wt-filter-search" onkeydown="if(event.key==='Enter') loadWhmcsTicketsList()" placeholder="Search subject, ticket #..." class="flex-1 min-w-[180px] bg-slate-900 border border-slate-700 rounded px-3 py-1.5 text-white">
        <button onclick="loadWhmcsTicketsList()" class="px-3 py-1.5 bg-blue-600 hover:bg-blue-500 text-white rounded font-semibold">Filter</button>
      </div>
      <div id="whmcs-tickets-list"><div class="text-slate-400 py-6 text-center">Loading tickets...</div></div>
    `;
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
    await loadWhmcsTicketsList();
    return;
  }

  if (tab === 'orders') {
    const res = await apiFetch('/api/whmcs/orders?status=Pending');
    const data = await res.json();
    if (!res.ok) {
      body.innerHTML = `<div class="p-4 bg-rose-950/50 border border-rose-800 rounded text-rose-300">${escapeHtml(data.detail)} <button onclick="switchWhmcsTab('setup')" class="underline ml-2 text-white">Configure API</button></div>`;
      return;
    }
    const rows = data.orders || [];
    body.innerHTML = rows.length === 0 ? `<div class="text-slate-400 text-center py-8">No pending orders.</div>` : `
      <table class="w-full text-left">
        <thead class="bg-slate-900 text-slate-400 uppercase border-b border-slate-800">
          <tr><th class="p-2.5">Order #</th><th class="p-2.5">Date</th><th class="p-2.5">Client</th><th class="p-2.5">Amount</th><th class="p-2.5">Payment</th><th class="p-2.5 text-right">Action</th></tr>
        </thead>
        <tbody class="divide-y divide-slate-800">
          ${rows.map(o => `
            <tr class="hover:bg-slate-900/60">
              <td class="p-2.5 font-mono text-blue-400">#${escapeHtml(o.ordernum || o.id)}</td>
              <td class="p-2.5 text-slate-400">${escapeHtml(o.date)}</td>
              <td class="p-2.5 text-white font-semibold">${escapeHtml(o.name)}</td>
              <td class="p-2.5 text-emerald-400">${escapeHtml(o.amount)}</td>
              <td class="p-2.5 text-slate-300">${escapeHtml(o.paymentstatus)}</td>
              <td class="p-2.5 text-right"><a href="${WHMCS_ADMIN_BASE}/orders.php?action=view&id=${Number(o.id)}" target="_blank" class="px-2.5 py-1 bg-blue-600 hover:bg-blue-500 text-white rounded">Manage in WHMCS ↗</a></td>
            </tr>
          `).join('')}
        </tbody>
      </table>
    `;
    return;
  }

  if (tab === 'unpaid' || tab === 'overdue') {
    const statusParam = tab === 'overdue' ? 'Overdue' : 'Unpaid';
    const res = await apiFetch(`/api/whmcs/invoices?status=${statusParam}`);
    const data = await res.json();
    if (!res.ok) {
      body.innerHTML = `<div class="p-4 bg-rose-950/50 border border-rose-800 rounded text-rose-300">${escapeHtml(data.detail)} <button onclick="switchWhmcsTab('setup')" class="underline ml-2 text-white">Configure API</button></div>`;
      return;
    }
    const rows = data.invoices || [];
    body.innerHTML = rows.length === 0 ? `<div class="text-slate-400 text-center py-8">No ${statusParam.toLowerCase()} invoices.</div>` : `
      <table class="w-full text-left">
        <thead class="bg-slate-900 text-slate-400 uppercase border-b border-slate-800">
          <tr><th class="p-2.5">Invoice #</th><th class="p-2.5">Client</th><th class="p-2.5">Due Date</th><th class="p-2.5">Total</th><th class="p-2.5">Status</th><th class="p-2.5 text-right">Action</th></tr>
        </thead>
        <tbody class="divide-y divide-slate-800">
          ${rows.map(inv => `
            <tr class="hover:bg-slate-900/60">
              <td class="p-2.5 font-mono text-amber-400">#${Number(inv.id)}</td>
              <td class="p-2.5 text-white font-semibold">${escapeHtml((inv.firstname || '') + ' ' + (inv.lastname || ''))} ${inv.companyname ? `(${escapeHtml(inv.companyname)})` : ''}</td>
              <td class="p-2.5 text-slate-400">${escapeHtml(inv.duedate)}</td>
              <td class="p-2.5 text-rose-400 font-bold">${escapeHtml(inv.currencycode || '')} ${escapeHtml(inv.total)}</td>
              <td class="p-2.5 text-slate-300">${escapeHtml(inv.status)}</td>
              <td class="p-2.5 text-right"><a href="${WHMCS_ADMIN_BASE}/invoices.php?action=edit&id=${Number(inv.id)}" target="_blank" class="px-2.5 py-1 bg-amber-600 hover:bg-amber-500 text-white rounded">View Invoice ↗</a></td>
            </tr>
          `).join('')}
        </tbody>
      </table>
    `;
    return;
  }

  if (tab === 'clients') {
    body.innerHTML = `
      <div class="flex gap-2 mb-3">
        <input id="whmcs-client-search" onkeydown="if(event.key==='Enter') loadWhmcsClientsList()" placeholder="Search clients by name, company, or email..." class="flex-1 bg-slate-900 border border-slate-700 rounded px-3 py-1.5 text-white">
        <button onclick="loadWhmcsClientsList()" class="px-3 py-1.5 bg-blue-600 hover:bg-blue-500 text-white rounded font-semibold">Search</button>
      </div>
      <div id="whmcs-clients-list"><div class="text-slate-400 py-4 text-center">Loading clients...</div></div>
    `;
    await loadWhmcsClientsList();
  }
}

<<<<<<< HEAD
function toggleTicketSelect(ticketId, checked) {
  const id = Number(ticketId);
  if (checked) WHMCS_SELECTED_TICKETS.add(id);
  else WHMCS_SELECTED_TICKETS.delete(id);
  updateTicketMergeBar();
}

function toggleSelectAllTickets(checked) {
  WHMCS_SELECTED_TICKETS.clear();
  document.querySelectorAll('.wt-select-cb').forEach(cb => {
    cb.checked = checked;
    if (checked) WHMCS_SELECTED_TICKETS.add(Number(cb.value));
  });
  updateTicketMergeBar();
}

function clearTicketMergeSelection() {
  WHMCS_SELECTED_TICKETS.clear();
  const allCb = document.getElementById('wt-select-all');
  if (allCb) allCb.checked = false;
  document.querySelectorAll('.wt-select-cb').forEach(cb => { cb.checked = false; });
  updateTicketMergeBar();
}

function updateTicketMergeBar() {
  const bar = document.getElementById('wt-merge-bar');
  const countEl = document.getElementById('wt-merge-count');
  const masterSel = document.getElementById('wt-merge-master');
  if (!bar || !countEl || !masterSel) return;

  const selectedIds = Array.from(WHMCS_SELECTED_TICKETS);
  if (selectedIds.length < 2) {
    bar.classList.add('hidden');
    return;
  }

  const prevMaster = Number(masterSel.value || 0);
  const selectedRows = WHMCS_LAST_TICKETS.filter(t => WHMCS_SELECTED_TICKETS.has(Number(t.id)));
  countEl.textContent = `${selectedIds.length} tickets selected`;
  masterSel.innerHTML = selectedRows.map(t => {
    const id = Number(t.id);
    const subj = (t.subject || '').slice(0, 40);
    return `<option value="${id}" ${id === prevMaster ? 'selected' : ''}>#${escapeHtml(t.tid)} — ${escapeHtml(subj)}</option>`;
  }).join('');
  bar.classList.remove('hidden');
}

async function executeListTicketMerge() {
  const masterId = Number(document.getElementById('wt-merge-master')?.value || 0);
  const mergeIds = Array.from(WHMCS_SELECTED_TICKETS).filter(id => id !== masterId);
  const newSubject = (document.getElementById('wt-merge-subject')?.value || '').trim();
  if (!masterId || mergeIds.length === 0) {
    return showToast('Select at least 2 tickets to merge.', true);
  }
  const masterRow = WHMCS_LAST_TICKETS.find(t => Number(t.id) === masterId);
  const masterLabel = masterRow ? `#${masterRow.tid}` : `#${masterId}`;
  if (!confirm(`Merge ${mergeIds.length} ticket(s) into master ticket ${masterLabel}? This cannot be undone.`)) return;

  const btn = document.getElementById('btn-wt-merge-list');
  if (btn) { btn.disabled = true; btn.textContent = 'Merging...'; }

  const res = await apiFetch('/api/whmcs/tickets/merge', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      ticketid: masterId,
      mergeticketids: mergeIds,
      newsubject: newSubject
    })
  });
  const data = await res.json().catch(() => ({}));
  if (res.ok) {
    mergeIds.forEach(id => WHMCS_SEEN_TICKETS.delete(String(id)));
    WHMCS_SELECTED_TICKETS.clear();
    showToast(`Merged ${mergeIds.length} ticket(s) into ${masterLabel}.`);
    await openTicketDetail(masterId);
    await pollWhmcsNewTickets(false);
  } else {
    if (btn) { btn.disabled = false; btn.textContent = '🔀 Merge Selected'; }
    showToast(data.detail || 'Merge failed (verify MergeTicket permission in WHMCS API Role)', true);
  }
}

=======
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
async function loadWhmcsTicketsList() {
  const status = document.getElementById('wt-filter-status')?.value || 'All Active Tickets';
  const search = (document.getElementById('wt-filter-search')?.value || '').trim();
  const box = document.getElementById('whmcs-tickets-list');
<<<<<<< HEAD
  WHMCS_SELECTED_TICKETS.clear();
  updateTicketMergeBar();

=======
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
  box.innerHTML = `<div class="text-slate-400 py-6 text-center">Loading tickets...</div>`;
  const res = await apiFetch(`/api/whmcs/tickets?status=${encodeURIComponent(status)}&search=${encodeURIComponent(search)}`);
  const data = await res.json();
  if (!res.ok) {
    box.innerHTML = `<div class="p-4 bg-rose-950/50 border border-rose-800 rounded text-rose-300">${escapeHtml(data.detail || 'Error loading tickets')} <button onclick="switchWhmcsTab('setup')" class="underline ml-2 text-white">Configure API</button></div>`;
    return;
  }
  const rows = data.tickets || [];
<<<<<<< HEAD
  WHMCS_LAST_TICKETS = rows;

=======
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
  if (rows.length === 0) {
    box.innerHTML = `<div class="text-slate-400 text-center py-8">No tickets found for "${escapeHtml(status)}".</div>`;
    return;
  }
  box.innerHTML = `
    <table class="w-full text-left border-collapse">
      <thead class="bg-slate-900 text-slate-400 uppercase border-b border-slate-800">
        <tr>
<<<<<<< HEAD
          <th class="p-2.5 w-8 text-center"><input id="wt-select-all" type="checkbox" onchange="toggleSelectAllTickets(this.checked)" title="Select all for merge" class="rounded"></th>
=======
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
          <th class="p-2.5">Ticket</th>
          <th class="p-2.5">Subject</th>
          <th class="p-2.5">Client</th>
          <th class="p-2.5">Priority</th>
          <th class="p-2.5">Status</th>
          <th class="p-2.5">Last Reply</th>
          <th class="p-2.5 text-right">Actions</th>
        </tr>
      </thead>
      <tbody class="divide-y divide-slate-800">
        ${rows.map(t => `
          <tr class="hover:bg-slate-900/60">
<<<<<<< HEAD
            <td class="p-2.5 text-center"><input type="checkbox" value="${Number(t.id)}" onchange="toggleTicketSelect(${Number(t.id)}, this.checked)" class="wt-select-cb rounded"></td>
=======
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
            <td class="p-2.5 font-mono text-blue-400 whitespace-nowrap">#${escapeHtml(t.tid)}</td>
            <td class="p-2.5 font-semibold text-white">${escapeHtml(t.subject)}</td>
            <td class="p-2.5 text-slate-300">${escapeHtml(t.name || t.email)}</td>
            <td class="p-2.5 text-slate-300">${escapeHtml(t.priority)}</td>
            <td class="p-2.5"><span class="px-2 py-0.5 rounded bg-slate-800 text-emerald-400 whitespace-nowrap">${escapeHtml(t.status)}</span></td>
            <td class="p-2.5 text-slate-400 whitespace-nowrap">${escapeHtml(t.lastreply)}</td>
            <td class="p-2.5 text-right space-x-1 whitespace-nowrap">
              <button onclick="openTicketDetail(${Number(t.id)})" class="px-2.5 py-1 bg-blue-600 hover:bg-blue-500 text-white rounded font-semibold">Open</button>
<<<<<<< HEAD
              <button onclick="deleteWhmcsTicket(${Number(t.id)}, decodeURIComponent('${safeJsArg(t.tid)}'))" class="px-2 py-1 bg-rose-950/90 hover:bg-rose-700 text-rose-300 rounded border border-rose-800/60">Delete</button>
=======
              <button onclick="deleteWhmcsTicket(${Number(t.id)}, '${escapeHtml(t.tid)}')" class="px-2 py-1 bg-rose-950/90 hover:bg-rose-700 text-rose-300 rounded border border-rose-800/60">Delete</button>
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
              <a href="${WHMCS_ADMIN_BASE}/supporttickets.php?action=view&id=${Number(t.id)}" target="_blank" class="px-2 py-1 bg-slate-800 hover:bg-slate-700 text-slate-300 rounded">↗</a>
            </td>
          </tr>
        `).join('')}
      </tbody>
    </table>
  `;
}

async function loadWhmcsClientsList() {
  const q = (document.getElementById('whmcs-client-search')?.value || '').trim();
  const box = document.getElementById('whmcs-clients-list');
  const res = await apiFetch(`/api/whmcs/clients?search=${encodeURIComponent(q)}`);
  const data = await res.json();
  if (!res.ok) {
    box.innerHTML = `<div class="p-4 bg-rose-950/50 border border-rose-800 rounded text-rose-300">${escapeHtml(data.detail)} <button onclick="switchWhmcsTab('setup')" class="underline ml-2 text-white">Configure API</button></div>`;
    return;
  }
  const rows = data.clients || [];
  box.innerHTML = rows.length === 0 ? `<div class="text-slate-400 text-center py-6">No clients found.</div>` : `
    <table class="w-full text-left">
      <thead class="bg-slate-900 text-slate-400 uppercase border-b border-slate-800">
        <tr><th class="p-2.5">ID</th><th class="p-2.5">Name / Company</th><th class="p-2.5">Email</th><th class="p-2.5">Status</th><th class="p-2.5 text-right">Actions</th></tr>
      </thead>
      <tbody class="divide-y divide-slate-800">
        ${rows.map(c => `
          <tr class="hover:bg-slate-900/60">
            <td class="p-2.5 font-mono text-slate-400">#${Number(c.id)}</td>
            <td class="p-2.5 text-white font-semibold">${escapeHtml((c.firstname || '') + ' ' + (c.lastname || ''))} ${c.companyname ? `<span class="text-slate-400 font-normal">(${escapeHtml(c.companyname)})</span>` : ''}</td>
            <td class="p-2.5 text-slate-300">${escapeHtml(c.email)}</td>
            <td class="p-2.5"><span class="px-2 py-0.5 rounded bg-slate-800 text-emerald-400">${escapeHtml(c.status)}</span></td>
            <td class="p-2.5 text-right space-x-1.5 whitespace-nowrap">
              <button onclick="switchWhmcsTab('create', '${Number(c.id)}')" class="px-2 py-1 bg-emerald-700 hover:bg-emerald-600 text-white rounded">+ Ticket</button>
              <a href="${WHMCS_ADMIN_BASE}/clientssummary.php?userid=${Number(c.id)}" target="_blank" class="px-2 py-1 bg-slate-800 hover:bg-slate-700 text-slate-300 rounded">Profile ↗</a>
            </td>
          </tr>
        `).join('')}
      </tbody>
    </table>
  `;
}

<<<<<<< HEAD
async function toggleDetailMergePanel(currentTicketId) {
  const panel = document.getElementById('wt-detail-merge-panel');
  const listBox = document.getElementById('wt-detail-merge-candidates');
  if (!panel || !listBox) return;

  const opening = panel.classList.contains('hidden');
  panel.classList.toggle('hidden', !opening);
  if (!opening) return;

  listBox.innerHTML = `<div class="text-slate-400 text-[11px] py-2">Loading other active tickets...</div>`;
  try {
    const res = await apiFetch('/api/whmcs/tickets?status=All%20Active%20Tickets');
    const data = res.ok ? await res.json() : { tickets: WHMCS_LAST_TICKETS };
    const others = (data.tickets || []).filter(t => Number(t.id) !== Number(currentTicketId));
    if (!others.length) {
      listBox.innerHTML = `<div class="text-slate-500 text-[11px] py-1">No other active tickets found. You can still enter a numeric Ticket ID below.</div>`;
      return;
    }
    listBox.innerHTML = others.map(t => `
      <label class="flex items-center gap-2 py-1 px-2 rounded hover:bg-slate-800/70 cursor-pointer text-[11px]">
        <input type="checkbox" value="${Number(t.id)}" class="wt-detail-merge-cb rounded">
        <span class="font-mono text-blue-400 shrink-0">#${escapeHtml(t.tid)}</span>
        <span class="text-white truncate">${escapeHtml(t.subject)}</span>
        <span class="text-slate-400 ml-auto shrink-0">${escapeHtml(t.name || t.email || '')}</span>
      </label>
    `).join('');
  } catch (e) {
    listBox.innerHTML = `<div class="text-rose-400 text-[11px] py-1">Could not load active tickets.</div>`;
  }
}

async function submitDetailTicketMerge(e, masterTicketId, masterTid) {
  e.preventDefault();
  const checkedIds = Array.from(document.querySelectorAll('.wt-detail-merge-cb:checked')).map(el => Number(el.value));
  const rawManual = (document.getElementById('wt-detail-merge-manual')?.value || '').trim();
  const manualIds = rawManual
    ? rawManual.split(/[,\s]+/).map(s => Number(s.trim())).filter(n => Number.isInteger(n) && n > 0)
    : [];
  const mergeIds = Array.from(new Set([...checkedIds, ...manualIds])).filter(id => id !== Number(masterTicketId));

  if (mergeIds.length === 0) {
    return showToast('Select at least one ticket or enter a numeric Ticket ID to merge.', true);
  }
  if (!confirm(`Merge ${mergeIds.length} ticket(s) into #${masterTid || masterTicketId}? This cannot be undone.`)) return;

  const btn = document.getElementById('btn-detail-merge-submit');
  if (btn) { btn.disabled = true; btn.textContent = 'Merging...'; }

  const newSubject = (document.getElementById('wt-detail-merge-subject')?.value || '').trim();
  const res = await apiFetch('/api/whmcs/tickets/merge', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      ticketid: Number(masterTicketId),
      mergeticketids: mergeIds,
      newsubject: newSubject
    })
  });
  const data = await res.json().catch(() => ({}));
  if (res.ok) {
    mergeIds.forEach(id => WHMCS_SEEN_TICKETS.delete(String(id)));
    showToast(`Merged ${mergeIds.length} ticket(s) into #${masterTid || masterTicketId}.`);
    await openTicketDetail(masterTicketId);
    await pollWhmcsNewTickets(false);
  } else {
    if (btn) { btn.disabled = false; btn.textContent = 'Confirm Merge'; }
    showToast(data.detail || 'Merge failed (verify MergeTicket permission in WHMCS API Role)', true);
  }
}

=======
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
async function openTicketDetail(ticketId) {
  const body = document.getElementById('whmcs-hub-body');
  body.innerHTML = `<div class="text-slate-400 py-8 text-center">Loading ticket #${ticketId}...</div>`;
  const [resTicket, resDepts] = await Promise.all([
    apiFetch(`/api/whmcs/tickets/${ticketId}`),
    apiFetch('/api/whmcs/departments')
  ]);
  const t = await resTicket.json();
  if (!resTicket.ok) {
    body.innerHTML = `<div class="p-4 bg-rose-950/50 border border-rose-800 rounded text-rose-300">${escapeHtml(t.detail || 'Error loading ticket')}</div>`;
    return;
  }
  const deptsData = resDepts.ok ? await resDepts.json() : { departments: [] };
  const deptOpts = (deptsData.departments || []).map(d =>
    `<option value="${Number(d.id)}" ${String(d.id) === String(t.deptid) ? 'selected' : ''}>${escapeHtml(d.name)}</option>`
  ).join('');

  const statuses = ['Open', 'Answered', 'Customer-Reply', 'In Progress', 'On Hold', 'Closed'];
  const statusOpts = statuses.map(s => `<option value="${s}" ${s === t.status ? 'selected' : ''}>${s}</option>`).join('');
  const prios = ['Low', 'Medium', 'High'];
  const prioOpts = prios.map(p => `<option value="${p}" ${p === t.priority ? 'selected' : ''}>${p}</option>`).join('');

  const notesHtml = (t.notes || []).map(n => `
    <div class="p-2.5 rounded bg-amber-950/30 border border-amber-800/50">
      <div class="flex items-center justify-between text-[11px] mb-1">
        <strong class="text-amber-300">📌 ${escapeHtml(n.admin || 'Staff')} (Private Note)</strong>
        <span class="text-slate-500">${escapeHtml(n.date)}</span>
      </div>
      <div class="text-amber-100/90 whitespace-pre-wrap">${escapeHtml(n.message)}</div>
    </div>
  `).join('');

  const repliesHtml = (t.replies || []).map(r => {
    const isStaff = Boolean(r.admin);
    return `
      <div class="p-3 rounded border ${isStaff ? 'bg-blue-950/30 border-blue-800/50 ml-4' : 'bg-slate-900 border-slate-800 mr-4'}">
        <div class="flex items-center justify-between text-[11px] mb-1.5">
          <strong class="${isStaff ? 'text-blue-300' : 'text-emerald-400'}">${escapeHtml(isStaff ? r.admin + ' (Staff)' : (r.name || r.email || 'Client'))}</strong>
          <span class="text-slate-500">${escapeHtml(r.date)}</span>
        </div>
        <div class="text-slate-200 whitespace-pre-wrap">${escapeHtml(r.message)}</div>
      </div>
    `;
  }).join('');

  body.innerHTML = `
    <div class="space-y-4">
      <div class="flex flex-wrap items-start justify-between gap-2 pb-3 border-b border-slate-800">
        <div>
          <button onclick="switchWhmcsTab('tickets')" class="text-blue-400 hover:underline mb-1 block">← Back to Tickets</button>
          <h4 class="text-base font-bold text-white">#${escapeHtml(t.tid)} — ${escapeHtml(t.subject)}</h4>
<<<<<<< HEAD
          <div class="text-[11px] text-slate-400 mt-0.5">${escapeHtml(t.name)} (${escapeHtml(t.email)}) • Opened: ${escapeHtml(t.date)} • ID: ${Number(t.id)}</div>
        </div>
        <div class="flex flex-wrap items-center gap-1.5">
          <button onclick="toggleDetailMergePanel(${Number(t.id)})" class="px-2.5 py-1 bg-indigo-950 hover:bg-indigo-700 text-indigo-200 rounded border border-indigo-700 font-semibold">🔀 Merge</button>
          <button onclick="quickCloseTicket(${Number(t.id)})" class="px-2.5 py-1 bg-slate-800 hover:bg-slate-700 text-slate-200 rounded border border-slate-700">Close</button>
          <button onclick="deleteWhmcsTicket(${Number(t.id)}, decodeURIComponent('${safeJsArg(t.tid)}'))" class="px-2.5 py-1 bg-rose-950 hover:bg-rose-700 text-rose-300 rounded border border-rose-800 font-semibold">🗑 Delete Ticket</button>
=======
          <div class="text-[11px] text-slate-400 mt-0.5">${escapeHtml(t.name)} (${escapeHtml(t.email)}) • Opened: ${escapeHtml(t.date)}</div>
        </div>
        <div class="flex flex-wrap items-center gap-1.5">
          <button onclick="quickCloseTicket(${Number(t.id)})" class="px-2.5 py-1 bg-slate-800 hover:bg-slate-700 text-slate-200 rounded border border-slate-700">Close</button>
          <button onclick="deleteWhmcsTicket(${Number(t.id)}, '${escapeHtml(t.tid)}')" class="px-2.5 py-1 bg-rose-950 hover:bg-rose-700 text-rose-300 rounded border border-rose-800 font-semibold">🗑 Delete Ticket</button>
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
          <a href="${WHMCS_ADMIN_BASE}/supporttickets.php?action=view&id=${Number(t.id)}" target="_blank" class="px-2.5 py-1 bg-slate-800 hover:bg-slate-700 text-slate-200 rounded">WHMCS ↗</a>
        </div>
      </div>

<<<<<<< HEAD
      <form id="wt-detail-merge-panel" onsubmit="submitDetailTicketMerge(event, ${Number(t.id)}, decodeURIComponent('${safeJsArg(t.tid)}'))" class="hidden bg-indigo-950/40 border border-indigo-700/70 rounded p-3 space-y-2.5">
        <div class="flex items-center justify-between">
          <div class="font-bold text-indigo-200 text-xs">🔀 Merge Other Tickets into #${escapeHtml(t.tid)}</div>
          <button type="button" onclick="toggleDetailMergePanel(${Number(t.id)})" class="text-slate-400 hover:text-white text-xs">✕</button>
        </div>
        <div id="wt-detail-merge-candidates" class="max-h-36 overflow-y-auto bg-slate-950/70 border border-slate-800 rounded p-1.5"></div>
        <div class="grid grid-cols-1 sm:grid-cols-2 gap-2">
          <input id="wt-detail-merge-manual" placeholder="Or enter numeric Ticket IDs (e.g. 412, 415)" class="bg-slate-950 border border-slate-700 rounded px-2.5 py-1.5 text-white">
          <input id="wt-detail-merge-subject" placeholder="Optional new subject for merged ticket" class="bg-slate-950 border border-slate-700 rounded px-2.5 py-1.5 text-white">
        </div>
        <div class="flex justify-end gap-2">
          <button type="button" onclick="toggleDetailMergePanel(${Number(t.id)})" class="px-3 py-1 bg-slate-800 text-slate-300 rounded">Cancel</button>
          <button type="submit" id="btn-detail-merge-submit" class="px-3 py-1 bg-indigo-600 hover:bg-indigo-500 text-white font-semibold rounded">Confirm Merge</button>
        </div>
      </form>

=======
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
      <div class="bg-slate-900/80 border border-slate-800 rounded p-2.5 flex flex-wrap items-center gap-2">
        <label class="text-slate-400">Dept:
          <select id="wt-edit-dept" class="ml-1 bg-slate-950 border border-slate-700 rounded px-2 py-1 text-white">${deptOpts}</select>
        </label>
        <label class="text-slate-400">Priority:
          <select id="wt-edit-prio" class="ml-1 bg-slate-950 border border-slate-700 rounded px-2 py-1 text-white">${prioOpts}</select>
        </label>
        <label class="text-slate-400">Status:
          <select id="wt-edit-status" class="ml-1 bg-slate-950 border border-slate-700 rounded px-2 py-1 text-white">${statusOpts}</select>
        </label>
        <button onclick="saveTicketProperties(${Number(t.id)})" class="ml-auto px-3 py-1 bg-indigo-600 hover:bg-indigo-500 text-white font-semibold rounded">Update Properties</button>
      </div>

      ${notesHtml ? `<div class="space-y-2">${notesHtml}</div>` : ''}
      <div class="space-y-3 max-h-64 overflow-y-auto pr-1">${repliesHtml}</div>

      <div class="grid grid-cols-1 lg:grid-cols-3 gap-4 pt-3 border-t border-slate-800">
        <form onsubmit="submitTicketReply(event, ${Number(t.id)})" class="lg:col-span-2 space-y-2">
          <label class="block text-slate-300 font-semibold">Post Public Staff Reply</label>
          <textarea id="wt-reply-msg" rows="4" required placeholder="Type your reply to the client..." class="w-full bg-slate-900 border border-slate-700 rounded px-3 py-2 text-white"></textarea>
          <div class="flex flex-wrap items-center justify-between gap-2">
            <div class="flex items-center gap-2">
              <span class="text-slate-400">Set Status:</span>
              <select id="wt-reply-status" class="bg-slate-900 border border-slate-700 rounded px-2.5 py-1.5 text-white">
                <option value="Answered" selected>Answered</option>
                <option value="In Progress">In Progress</option>
                <option value="On Hold">On Hold</option>
                <option value="Closed">Closed</option>
              </select>
            </div>
            <button type="submit" id="btn-send-reply" class="px-4 py-2 bg-blue-600 hover:bg-blue-500 text-white font-semibold rounded">Send Reply</button>
          </div>
        </form>

        <form onsubmit="submitTicketNote(event, ${Number(t.id)})" class="space-y-2">
          <label class="block text-amber-300 font-semibold">Add Private Staff Note</label>
          <textarea id="wt-note-msg" rows="4" required placeholder="Internal note (not visible to client)..." class="w-full bg-slate-900 border border-amber-800/60 rounded px-3 py-2 text-white"></textarea>
          <button type="submit" id="btn-send-note" class="w-full px-3 py-2 bg-amber-700 hover:bg-amber-600 text-white font-semibold rounded">📌 Save Private Note</button>
        </form>
      </div>
    </div>
  `;
}

async function saveTicketProperties(ticketId) {
  const res = await apiFetch(`/api/whmcs/tickets/${ticketId}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      deptid: Number(document.getElementById('wt-edit-dept').value),
      priority: document.getElementById('wt-edit-prio').value,
      status: document.getElementById('wt-edit-status').value
    })
  });
  if (res.ok) {
    showToast('Ticket properties updated.');
    await openTicketDetail(ticketId);
    await pollNow();
  } else {
    const d = await res.json();
    showToast(d.detail || 'Update failed', true);
  }
}

async function submitTicketNote(e, ticketId) {
  e.preventDefault();
  const btn = document.getElementById('btn-send-note');
  btn.disabled = true;
  btn.textContent = 'Saving...';
  const res = await apiFetch(`/api/whmcs/tickets/${ticketId}/note`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ message: document.getElementById('wt-note-msg').value })
  });
  if (res.ok) {
    showToast('Private staff note added.');
    await openTicketDetail(ticketId);
  } else {
    btn.disabled = false;
    btn.textContent = '📌 Save Private Note';
    const d = await res.json();
    showToast(d.detail || 'Failed to add note', true);
  }
}

async function deleteWhmcsTicket(ticketId, tidLabel) {
  if (!confirm(`PERMANENTLY DELETE Ticket #${tidLabel || ticketId} from WHMCS? This cannot be undone.`)) return;
  const res = await apiFetch(`/api/whmcs/tickets/${ticketId}`, { method: 'DELETE' });
  if (res.ok) {
    showToast(`Ticket #${tidLabel || ticketId} deleted from WHMCS.`);
    await switchWhmcsTab('tickets');
    await pollNow();
  } else {
    const d = await res.json();
    showToast(d.detail || 'Failed to delete ticket (check DeleteTicket API permission)', true);
  }
}

async function submitTicketReply(e, ticketId) {
  e.preventDefault();
  const btn = document.getElementById('btn-send-reply');
  btn.disabled = true;
  btn.textContent = 'Sending...';
  const res = await apiFetch(`/api/whmcs/tickets/${ticketId}/reply`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      message: document.getElementById('wt-reply-msg').value,
      status: document.getElementById('wt-reply-status').value
    })
  });
  const data = await res.json();
  if (res.ok) {
    showToast('Reply sent to WHMCS ticket.');
    await openTicketDetail(ticketId);
  } else {
    btn.disabled = false;
    btn.textContent = 'Send Reply';
    showToast(data.detail || 'Reply failed', true);
  }
}

async function quickCloseTicket(ticketId) {
  if (!confirm('Close this support ticket in WHMCS?')) return;
  const res = await apiFetch(`/api/whmcs/tickets/${ticketId}/status`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ status: 'Closed' })
  });
  if (res.ok) {
    showToast('Ticket closed.');
    await switchWhmcsTab('tickets');
    await pollNow();
  } else {
    const d = await res.json();
    showToast(d.detail || 'Failed to close ticket', true);
  }
}

async function submitNewWhmcsTicket(e) {
  e.preventDefault();
  const btn = document.getElementById('btn-create-wt');
  btn.disabled = true;
  btn.textContent = 'Creating...';
<<<<<<< HEAD

  const waContext = WHMCS_TICKET_PREFILL && WHMCS_TICKET_PREFILL.source === 'whatsapp' ? WHMCS_TICKET_PREFILL : null;
  const saveWaNote = Boolean(document.getElementById('wt-wa-save-note')?.checked);
  const notifyWaClient = Boolean(document.getElementById('wt-wa-notify-client')?.checked);

=======
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
  const cidRaw = document.getElementById('wt-clientid').value;
  const res = await apiFetch('/api/whmcs/tickets/create', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      deptid: Number(document.getElementById('wt-dept').value),
      priority: document.getElementById('wt-prio').value,
      clientid: cidRaw ? Number(cidRaw) : null,
      name: document.getElementById('wt-name').value,
      email: document.getElementById('wt-email').value,
      subject: document.getElementById('wt-subject').value,
      message: document.getElementById('wt-msg').value
    })
  });
  const data = await res.json();
  if (res.ok) {
<<<<<<< HEAD
    const ticketRef = data.tid || data.id;
    if (data.id) {
      WHMCS_SEEN_TICKETS.set(String(data.id), { status: 'Open', lastreply: '' });
    }

    if (waContext && waContext.chatId) {
      if (saveWaNote) {
        const stamp = new Date().toLocaleDateString('en-GB');
        const noteEntry = `Ticket #${ticketRef} (${stamp})`;
        const combinedNotes = waContext.existingNotes
          ? `${waContext.existingNotes} | ${noteEntry}`
          : noteEntry;
        await apiFetch(`/api/whatsapp/chats/${encodeURIComponent(waContext.chatId)}/meta`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ notes: combinedNotes })
        }).catch(() => {});
      }

      if (notifyWaClient) {
        const clientFirst = (waContext.contactName || '').split(' ')[0] || 'there';
        const confirmMsg = `Hi ${clientFirst}, we've logged your request as Support Ticket #${ticketRef}. Our team will follow up with you shortly.`;
        await apiFetch('/api/whatsapp/send', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ chat_id: waContext.chatId, text: confirmMsg })
        }).catch(() => {});
      }

      if (typeof selectWhatsAppChat === 'function' && String((typeof WA_ACTIVE_CHAT_ID !== 'undefined' ? WA_ACTIVE_CHAT_ID : window.WA_ACTIVE_CHAT_ID) || '') === String(waContext.chatId)) {
        selectWhatsAppChat(waContext.chatId, true);
      }
    }

    WHMCS_TICKET_PREFILL = null;
    showToast(`Ticket #${ticketRef} created${waContext && notifyWaClient ? ' & client notified on WhatsApp' : ''}!`);
    await openTicketDetail(data.id);
    await pollWhmcsNewTickets(false);
=======
    showToast(`Ticket #${data.tid || data.id} created!`);
    await openTicketDetail(data.id);
    await pollNow();
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
  } else {
    btn.disabled = false;
    btn.textContent = 'Create Ticket';
    showToast(data.detail || 'Failed to create ticket', true);
  }
}

async function saveWhmcsApiConfig(e) {
  e.preventDefault();
  const res = await apiFetch('/api/whmcs/config', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      api_url: document.getElementById('wapi-url').value,
      identifier: document.getElementById('wapi-id').value,
      secret: document.getElementById('wapi-sec').value,
      admin_user: document.getElementById('wapi-admin').value
    })
  });
  if (res.ok) {
    showToast('WHMCS API credentials saved.');
    await switchWhmcsTab('tickets');
  } else {
    const d = await res.json();
    showToast(d.detail || 'Save failed', true);
  }
}
