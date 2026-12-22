let WA_STATE = { configured: false, mode: 'cloud', bridge_status: '', bridge_error: '', total_unread: 0, chats: [] };
let WA_ACTIVE_CHAT_ID = null;
let WA_ACTIVE_MESSAGES = [];
let WA_CONTACTS = [];
let WA_CONTACTS_LOADED = false;
let WA_CHAT_FILTER = 'all'; // 'all' | 'unread'
let WA_INITIALIZED = false;
const WA_SEEN_INBOUND_IDS = new Set();
let WA_SYNC_IN_FLIGHT = false;
let WA_CHAT_REQ_SEQ = 0;
let WA_SOUND_MUTED = localStorage.getItem('monster_wa_muted') === '1';
let WA_AUDIO_CTX = null;
let WA_REPLY_TO = null; // { id, raw_id, sender, body }
let WA_FORWARD_MSG_ID = null;

function unlockWhatsAppAudio() {
  try {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;
    if (!WA_AUDIO_CTX) WA_AUDIO_CTX = new AudioCtx();
    if (WA_AUDIO_CTX.state === 'suspended') {
      WA_AUDIO_CTX.resume().catch(() => {});
    }
  } catch (e) {}
}

document.addEventListener('click', unlockWhatsAppAudio, { passive: true });
document.addEventListener('keydown', unlockWhatsAppAudio, { passive: true });

function playWhatsAppChime(force = false) {
  if (window.MONSTER_SOUNDS_ACTIVE && typeof window.playMonsterSound === 'function') {
    if (force && !WA_SOUND_MUTED) window.playMonsterSound('whatsapp_msg', true);
    return;
  }
  if (WA_SOUND_MUTED && !force) return;
  try {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;
    if (!WA_AUDIO_CTX) WA_AUDIO_CTX = new AudioCtx();

    const playNotes = () => {
      const now = WA_AUDIO_CTX.currentTime + 0.02;
      [659.25, 880.0].forEach((freq, idx) => {
        const osc = WA_AUDIO_CTX.createOscillator();
        const gain = WA_AUDIO_CTX.createGain();
        osc.type = 'sine';
        osc.frequency.setValueAtTime(freq, now + idx * 0.13);
        gain.gain.setValueAtTime(0.001, now + idx * 0.13);
        gain.gain.exponentialRampToValueAtTime(0.22, now + idx * 0.13 + 0.02);
        gain.gain.exponentialRampToValueAtTime(0.0001, now + idx * 0.13 + 0.28);
        osc.connect(gain);
        gain.connect(WA_AUDIO_CTX.destination);
        osc.start(now + idx * 0.13);
        osc.stop(now + idx * 0.13 + 0.3);
      });
    };

    if (WA_AUDIO_CTX.state === 'suspended') {
      WA_AUDIO_CTX.resume().then(playNotes).catch(() => {});
    } else {
      playNotes();
    }
  } catch (e) {}
}

function toggleWhatsAppSound() {
  WA_SOUND_MUTED = !WA_SOUND_MUTED;
  localStorage.setItem('monster_wa_muted', WA_SOUND_MUTED ? '1' : '0');
  updateWhatsAppSoundButton();
  if (!WA_SOUND_MUTED) playWhatsAppChime(true);
}

function updateWhatsAppSoundButton() {
  const btn = document.getElementById('wa-sound-btn');
  if (!btn) return;
  btn.textContent = WA_SOUND_MUTED ? '🔇 Muted' : '🔔 Sound On';
  btn.className = WA_SOUND_MUTED
    ? 'px-2 py-1 text-xs rounded bg-slate-800 text-slate-400 border border-slate-700'
    : 'px-2 py-1 text-xs rounded bg-emerald-950 text-emerald-300 border border-emerald-700/60';
}

window.updateSidebarToolsUnreadBadge = function () {
  const waUnread = Number((typeof WA_STATE !== 'undefined' && WA_STATE.total_unread) || 0);
  const lcUnread = Number((typeof LC_STATE !== 'undefined' && LC_STATE.total_unread) || 0);
  const total = waUnread + lcUnread;
  const toolsBadge = document.getElementById('nav-count-tools');
  if (!toolsBadge) return;
  toolsBadge.textContent = String(total);
  toolsBadge.classList.toggle('hidden', total <= 0);
};

function updateWhatsAppBadges() {
  const unread = Number(WA_STATE.total_unread || 0);
  ['nav-count-whatsapp', 'hdr-count-whatsapp', 'fab-count-whatsapp'].forEach(id => {
    const el = document.getElementById(id);
    if (!el) return;
    el.textContent = unread > 0 ? String(unread) : (WA_STATE.configured ? '0' : 'Setup');
    if (unread > 0) {
      el.classList.remove('hidden');
      el.className = 'px-1.5 py-0.5 rounded-full bg-rose-500 text-white font-bold text-[10px] animate-pulse shadow';
      if (el.parentElement && el.parentElement.tagName === 'BUTTON') {
        el.parentElement.classList.add('ring-2', 'ring-rose-400');
      }
    } else {
      el.className = 'px-1.5 py-0.5 rounded bg-slate-800 text-slate-300 text-[10px]';
      if (el.parentElement && el.parentElement.tagName === 'BUTTON') {
        el.parentElement.classList.remove('ring-2', 'ring-rose-400');
      }
    }
  });

  if (typeof window.updateSidebarToolsUnreadBadge === 'function') {
    window.updateSidebarToolsUnreadBadge();
  }

  const lcUnread = Number((typeof LC_STATE !== 'undefined' && LC_STATE.total_unread) || 0);
  const totalUnread = unread + lcUnread;
  const brandTitle = (window.PORTAL_BRAND && window.PORTAL_BRAND.app_name) || 'Unified Operations Portal';
  document.title = totalUnread > 0 ? `(${totalUnread}) ${brandTitle}` : brandTitle;
}

async function requestWhatsAppDesktopNotify() {
  unlockWhatsAppAudio();
  if (!('Notification' in window)) {
    return showToast('Desktop notifications are not supported in this browser.', true);
  }
  if (Notification.permission === 'denied') {
    return showToast('Browser notifications are blocked for this site. Click the padlock icon in the address bar to allow them.', true);
  }
  const perm = Notification.permission === 'granted' ? 'granted' : await Notification.requestPermission();
  if (perm === 'granted') {
    playWhatsAppChime(true);
    new Notification(`${(window.PORTAL_BRAND && window.PORTAL_BRAND.short_name) || 'Ops'} Business WhatsApp`, {
      body: 'Live desktop & sound alerts are active.',
      tag: `wa-test-${Date.now()}`,
      renotify: true
    });
    showToast('Desktop & sound alerts active (test sent).');
  } else {
    showToast('Browser blocked desktop notifications.', true);
  }
}

function fireWhatsAppDesktopNotification(msg) {
  if (!('Notification' in window) || Notification.permission !== 'granted') return;
  try {
    const n = new Notification(`WhatsApp: ${msg.sender_name || msg.chat_id}`, {
      body: msg.body || `[${msg.msg_type || 'Message'}]`,
      tag: `wa-msg-${msg.id || Date.now()}`,
      renotify: true
    });
    n.onclick = () => {
      window.focus();
      openWhatsAppDrawer(msg.chat_id);
      n.close();
    };
  } catch (e) {}
}

async function readErrorText(res, fallback) {
  try {
    const txt = await res.text();
    try {
      const parsed = JSON.parse(txt);
      return parsed.detail || parsed.error || fallback;
    } catch (_) {
      if (res.status === 413) return 'File too large for server upload limit (HTTP 413).';
      return txt.slice(0, 180) || fallback;
    }
  } catch (_) {
    return fallback;
  }
}

// --- INJECT DELETE BUTTON, REPLY BAR & FORWARD MODAL ---
function ensureWhatsAppExtraControls() {
  // 1. Delete chat button next to Ticket button
  if (!document.getElementById('wa-delete-chat-btn')) {
    const ticketBtn = document.querySelector('#whatsapp-drawer button[onclick="createWhmcsTicketFromWhatsApp()"]');
    if (ticketBtn && ticketBtn.parentElement) {
      const delBtn = document.createElement('button');
      delBtn.id = 'wa-delete-chat-btn';
      delBtn.type = 'button';
      delBtn.title = 'Delete Chat';
      delBtn.className = 'px-2 py-1 rounded bg-rose-950/70 hover:bg-rose-700 text-rose-300 border border-rose-800/50';
      delBtn.textContent = '🗑';
      delBtn.onclick = deleteActiveWhatsAppChat;
      ticketBtn.parentElement.appendChild(delBtn);
    }
  }

  // 2. Quoted-reply preview bar above composer
  if (!document.getElementById('wa-reply-bar')) {
    const form = document.querySelector('#whatsapp-drawer form[onsubmit="sendWhatsAppMessage(event)"]');
    if (form && form.parentElement) {
      const bar = document.createElement('div');
      bar.id = 'wa-reply-bar';
      bar.className = 'hidden px-3 py-2 bg-slate-900 border-t border-slate-800 flex items-center justify-between gap-2 text-xs';
      bar.innerHTML = `
        <div class="min-w-0 border-l-2 border-emerald-500 pl-2">
          <div id="wa-reply-sender" class="text-[10px] font-semibold text-emerald-400 truncate"></div>
          <div id="wa-reply-body" class="text-[11px] text-slate-300 truncate"></div>
        </div>
        <button type="button" onclick="clearWhatsAppReplyTo()" class="px-2 py-0.5 text-slate-400 hover:text-white shrink-0">✕</button>
      `;
      form.parentElement.insertBefore(bar, form);
    }
  }

  // 3. Forward modal
  if (!document.getElementById('modal-wa-forward')) {
    const modal = document.createElement('div');
    modal.id = 'modal-wa-forward';
    modal.className = 'fixed inset-0 modal-bg hidden items-center justify-center z-50 p-4';
    modal.style.zIndex = '70';
    modal.innerHTML = `
      <div class="card max-w-md w-full p-5 max-h-[85vh] flex flex-col">
        <div class="flex items-center justify-between mb-3">
          <h3 class="text-base font-bold text-white">↪ Forward WhatsApp Message</h3>
          <button type="button" onclick="closeModal('modal-wa-forward')" class="text-slate-400 hover:text-white">✕</button>
        </div>
        <div id="wa-fwd-preview" class="text-[11px] text-slate-300 bg-slate-900 border border-slate-800 rounded p-2 mb-3 truncate"></div>
        <input id="wa-fwd-search" oninput="renderWhatsAppForwardTargets()" placeholder="Search chats or contacts..." class="w-full bg-slate-950 border border-slate-700 rounded px-3 py-1.5 text-xs text-white mb-2">
        <div id="wa-fwd-list" class="flex-1 overflow-y-auto divide-y divide-slate-800/70 bg-slate-950/70 border border-slate-800 rounded min-h-[180px] max-h-72"></div>
      </div>
    `;
    document.body.appendChild(modal);
  }
}

function setWhatsAppReplyTo(msgId) {
  const m = WA_ACTIVE_MESSAGES.find(x => Number(x.id) === Number(msgId));
  if (!m) return;
  ensureWhatsAppExtraControls();
  const snippet = (m.body && m.body !== '[Media attachment]' && m.body !== '[Media]')
    ? m.body
    : (m.media_orig_name ? `[${(m.msg_type || 'Media').toUpperCase()}] ${m.media_orig_name}` : `[${(m.msg_type || 'Media').toUpperCase()}]`);
  WA_REPLY_TO = {
    id: m.wa_msg_id || '',
    raw_id: m.raw_msg_id || m.wa_msg_id || '',
    sender: m.direction === 'out' ? `Staff: ${m.sender_name || 'Admin'}` : (m.sender_name || 'Contact'),
    body: snippet.slice(0, 220)
  };
  document.getElementById('wa-reply-sender').textContent = `Replying to ${WA_REPLY_TO.sender}`;
  document.getElementById('wa-reply-body').textContent = WA_REPLY_TO.body;
  document.getElementById('wa-reply-bar').classList.remove('hidden');
  document.getElementById('wa-msg-input')?.focus();
}

function clearWhatsAppReplyTo() {
  WA_REPLY_TO = null;
  document.getElementById('wa-reply-bar')?.classList.add('hidden');
}

async function openWhatsAppForwardModal(msgId) {
  const m = WA_ACTIVE_MESSAGES.find(x => Number(x.id) === Number(msgId));
  if (!m) return;
  ensureWhatsAppExtraControls();
  WA_FORWARD_MSG_ID = Number(msgId);
  const preview = (m.body && m.body !== '[Media attachment]') ? m.body : `📎 ${m.media_orig_name || m.msg_type || 'Media'}`;
  document.getElementById('wa-fwd-preview').textContent = preview;
  document.getElementById('wa-fwd-search').value = '';
  openModal('modal-wa-forward');
  if (!WA_CONTACTS_LOADED) {
    await loadWhatsAppContacts(false);
  }
  renderWhatsAppForwardTargets();
  setTimeout(() => document.getElementById('wa-fwd-search')?.focus(), 40);
}

function renderWhatsAppForwardTargets() {
  const listEl = document.getElementById('wa-fwd-list');
  if (!listEl) return;
  const q = (document.getElementById('wa-fwd-search')?.value || '').trim().toLowerCase();

  const seen = new Map();
  (WA_STATE.chats || []).forEach(c => {
    seen.set(String(c.chat_id), {
      chat_id: String(c.chat_id),
      name: c.display_name || c.phone_display || c.chat_id,
      phone: c.phone_display || c.chat_id
    });
  });
  (WA_CONTACTS || []).forEach(c => {
    const cid = String(c.chat_id);
    if (!seen.has(cid)) {
      seen.set(cid, {
        chat_id: cid,
        name: c.name || c.phone_display || cid,
        phone: c.phone_display || cid
      });
    }
  });

  const targets = Array.from(seen.values()).filter(t => {
    if (!q) return true;
    return `${t.name} ${t.phone} ${t.chat_id}`.toLowerCase().includes(q);
  }).slice(0, 60);

  if (!targets.length) {
    listEl.innerHTML = `<div class="p-4 text-xs text-slate-500 text-center">No matching chats or contacts.</div>`;
    return;
  }

  listEl.innerHTML = targets.map(t => {
    const encId = safeJsArg(t.chat_id);
    const encName = safeJsArg(t.name);
    return `
      <button type="button" onclick="confirmWhatsAppForward(decodeURIComponent('${encId}'), decodeURIComponent('${encName}'))" class="w-full text-left px-3 py-2 hover:bg-slate-800/80 transition flex items-center justify-between gap-2">
        <span class="text-xs text-white font-medium truncate">${escapeHtml(t.name)}</span>
        <span class="text-[10px] text-slate-400 font-mono shrink-0">${escapeHtml(t.phone)}</span>
      </button>
    `;
  }).join('');
}

async function confirmWhatsAppForward(targetChatId, targetName) {
  if (!WA_FORWARD_MSG_ID) return;
  closeModal('modal-wa-forward');
  showToast(`Forwarding to ${targetName}...`);
  const res = await apiFetch('/api/whatsapp/forward', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      message_id: WA_FORWARD_MSG_ID,
      target_chat_id: targetChatId,
      display_name: targetName
    })
  });
  if (res.ok) {
    showToast(`Message forwarded to ${targetName}.`);
    await pollWhatsAppSync(false);
    if (String(WA_ACTIVE_CHAT_ID) === String(targetChatId)) {
      await selectWhatsAppChat(targetChatId, true);
    }
  } else {
    showToast(await readErrorText(res, 'Failed to forward message'), true);
  }
  WA_FORWARD_MSG_ID = null;
}

async function deleteActiveWhatsAppChat() {
  if (!WA_ACTIVE_CHAT_ID) return showToast('Select a chat first.', true);
  const name = document.getElementById('wa-active-name')?.textContent || WA_ACTIVE_CHAT_ID;
  if (!confirm(`Delete chat "${name}" from the portal (and WhatsApp)?`)) return;

  const res = await apiFetch(`/api/whatsapp/chats/${encodeURIComponent(WA_ACTIVE_CHAT_ID)}`, { method: 'DELETE' });
  if (res.ok) {
    WA_ACTIVE_CHAT_ID = null;
    window.WA_ACTIVE_CHAT_ID = null;
    WA_ACTIVE_MESSAGES = [];
    clearWhatsAppReplyTo();
    document.getElementById('wa-active-name').textContent = 'Select a chat';
    document.getElementById('wa-active-phone').textContent = '-';
    document.getElementById('wa-thread-body').innerHTML = '';
    showToast(`Deleted chat "${name}".`);
    await pollWhatsAppSync(false);
  } else {
    showToast(await readErrorText(res, 'Failed to delete chat'), true);
  }
}

async function syncWhatsAppBridgeChats() {
  showToast('Syncing chats & phone contacts from WhatsApp...');
  try {
    const res = await apiFetch('/api/whatsapp/bridge/sync', { method: 'POST' });
    const data = await res.json();
    if (!res.ok) {
      return showToast(data.detail || 'Sync failed', true);
    }
    WA_CONTACTS_LOADED = false;
    await pollWhatsAppSync(false);
    if (data.error) {
      showToast(data.error, true);
    } else {
      showToast(`Synced ${data.synced || 0} chat(s) & contacts from WhatsApp.`);
    }
  } catch (e) {
    showToast('Failed to contact WhatsApp bridge.', true);
  }
}

async function pollWhatsAppSync(_isInitial = false) {
  const mainApp = document.getElementById('main-app');
  if (!mainApp || mainApp.classList.contains('hidden')) return;
  if (WA_SYNC_IN_FLIGHT) return;
  WA_SYNC_IN_FLIGHT = true;
  try {
    const res = await apiFetch('/api/whatsapp/sync');
    if (!res.ok) return;
    const data = await res.json();
    WA_STATE = data;

    // If active chat was deleted on the phone, clear the open thread cleanly
    if (WA_ACTIVE_CHAT_ID && Array.isArray(data.chats) && !data.chats.some(c => String(c.chat_id) === String(WA_ACTIVE_CHAT_ID))) {
      WA_ACTIVE_CHAT_ID = null;
      window.WA_ACTIVE_CHAT_ID = null;
      WA_ACTIVE_MESSAGES = [];
      clearWhatsAppReplyTo();
      const nameEl = document.getElementById('wa-active-name');
      const phoneEl = document.getElementById('wa-active-phone');
      const threadEl = document.getElementById('wa-thread-body');
      if (nameEl) nameEl.textContent = 'Select a chat';
      if (phoneEl) phoneEl.textContent = '-';
      if (threadEl) threadEl.innerHTML = '';
    }

    updateWhatsAppBadges();

    const recent = Array.isArray(data.recent_inbound)
      ? data.recent_inbound
      : (data.latest_inbound ? [data.latest_inbound] : []);

    let newMsgs = [];
    if (!WA_INITIALIZED) {
      recent.forEach(m => {
        if (m && m.id) WA_SEEN_INBOUND_IDS.add(Number(m.id));
      });
      WA_INITIALIZED = true;
    } else {
      newMsgs = recent.filter(m => m && m.id && !WA_SEEN_INBOUND_IDS.has(Number(m.id)));
      newMsgs.forEach(m => WA_SEEN_INBOUND_IDS.add(Number(m.id)));
    }

    const drawer = document.getElementById('whatsapp-drawer');
    if (drawer && !drawer.classList.contains('hidden')) {
      renderWhatsAppChatList();
    }

    if (newMsgs.length > 0) {
      const latestMsg = newMsgs[newMsgs.length - 1];
      playWhatsAppChime(false);
      fireWhatsAppDesktopNotification(latestMsg);
      showToast(`💬 WhatsApp from ${latestMsg.sender_name || latestMsg.chat_id}: ${(latestMsg.body || '[Media]').slice(0, 70)}`);

      const isWaOpen = drawer && !drawer.classList.contains('hidden');
      if (isWaOpen && WA_ACTIVE_CHAT_ID && newMsgs.some(m => String(m.chat_id) === String(WA_ACTIVE_CHAT_ID))) {
        await selectWhatsAppChat(WA_ACTIVE_CHAT_ID, true);
      }
    }
  } catch (e) {
  } finally {
    WA_SYNC_IN_FLIGHT = false;
  }
}

async function toggleWhatsAppDrawer(chatIdToOpen = null) {
  unlockWhatsAppAudio();
  ensureWhatsAppExtraControls();
  const drawer = document.getElementById('whatsapp-drawer');
  if (!drawer) return;
  const opening = drawer.classList.contains('hidden');
  drawer.classList.toggle('hidden', !opening);
  if (!opening) {
    WA_ACTIVE_CHAT_ID = null;
    window.WA_ACTIVE_CHAT_ID = null;
  }
  updateWhatsAppSoundButton();
  if (opening) {
    renderWhatsAppChatList();
    if (WA_STATE.mode === 'bridge' && (!WA_STATE.chats || !WA_STATE.chats.length)) {
      await syncWhatsAppBridgeChats();
    }
    if (chatIdToOpen) {
      selectWhatsAppChat(chatIdToOpen);
    } else if (WA_ACTIVE_CHAT_ID) {
      selectWhatsAppChat(WA_ACTIVE_CHAT_ID);
    } else if (WA_STATE.chats && WA_STATE.chats.length > 0) {
      selectWhatsAppChat(WA_STATE.chats[0].chat_id);
    }
  }
}

function openWhatsAppDrawer(chatId = null) {
  unlockWhatsAppAudio();
  ensureWhatsAppExtraControls();
  const drawer = document.getElementById('whatsapp-drawer');
  if (drawer) drawer.classList.remove('hidden');
  updateWhatsAppSoundButton();
  renderWhatsAppChatList();
  if (chatId) selectWhatsAppChat(chatId);
}

function setWhatsAppChatFilter(mode) {
  WA_CHAT_FILTER = mode;
  renderWhatsAppChatList();
}

function renderWhatsAppChatList() {
  const listEl = document.getElementById('wa-chat-list');
  const modeBadge = document.getElementById('wa-mode-badge');
  if (modeBadge) {
    if (!WA_STATE.configured) {
      modeBadge.textContent = 'Not Configured';
    } else if (WA_STATE.mode === 'bridge') {
      const st = WA_STATE.bridge_status || 'Connected';
      modeBadge.textContent = `QR Bridge (${st})`;
      modeBadge.className = st === 'WORKING'
        ? 'px-2 py-0.5 rounded bg-emerald-950 text-emerald-300 border border-emerald-700/60 text-[10px]'
        : 'px-2 py-0.5 rounded bg-amber-950 text-amber-300 border border-amber-700/60 text-[10px]';
    } else {
      modeBadge.textContent = 'Cloud API Connected';
    }
  }
  if (!listEl) return;

  const prevScrollTop = listEl.scrollTop;

  if (!WA_STATE.configured && (!WA_STATE.chats || !WA_STATE.chats.length)) {
    listEl.innerHTML = `
      <div class="p-4 text-xs text-slate-400 space-y-3">
        <p>Connect your Business WhatsApp API Token (or local QR Bridge) to start receiving and replying to client messages here.</p>
        <button onclick="openWhatsAppConfigModal()" class="w-full py-2 bg-emerald-600 hover:bg-emerald-500 text-white font-semibold rounded">⚙ Configure Business WhatsApp</button>
      </div>`;
    return;
  }

  let syncBarHtml = '';
  if (WA_STATE.mode === 'bridge') {
    syncBarHtml = `
      <div class="p-2 border-b border-slate-800/80 bg-slate-900/50 space-y-1.5">
        <button onclick="syncWhatsAppBridgeChats()" class="w-full py-1 px-2 rounded bg-slate-800 hover:bg-slate-700 text-sky-300 border border-slate-700 text-[11px] font-semibold">↻ Sync Chats & Contacts</button>
        ${WA_STATE.bridge_error ? `<div class="text-[10px] text-amber-300 leading-snug px-1">${escapeHtml(WA_STATE.bridge_error)}</div>` : ''}
      </div>
    `;
  }

  const q = (document.getElementById('wa-search')?.value || '').trim().toLowerCase();
  const chats = (WA_STATE.chats || []).filter(c => {
    if (WA_CHAT_FILTER === 'unread' && Number(c.unread_count || 0) === 0) return false;
    if (!q) return true;
    return `${c.display_name || ''} ${c.chat_id || ''} ${c.last_message || ''}`.toLowerCase().includes(q);
  });

  if (!chats.length) {
    listEl.innerHTML = syncBarHtml + `<div class="p-4 text-xs text-slate-500 text-center">No chats synced yet. Click <strong>↻ Sync Chats & Contacts</strong> above or <strong>+ New</strong> to pick a contact.</div>`;
    return;
  }

  listEl.innerHTML = syncBarHtml + chats.map(c => {
    const active = String(WA_ACTIVE_CHAT_ID) === String(c.chat_id);
    const unread = Number(c.unread_count || 0);
    const initials = (c.display_name || c.chat_id || '?').replace(/[^a-zA-Z0-9]/g, '').slice(0, 2).toUpperCase() || 'WA';
    const timeStr = c.last_ts ? new Date(c.last_ts * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : '';
    const encId = safeJsArg(c.chat_id);

    return `
      <div onclick="selectWhatsAppChat(decodeURIComponent('${encId}'))" class="p-3 flex items-center gap-2.5 cursor-pointer border-b border-slate-800/70 transition ${active ? 'bg-emerald-950/40 border-l-4 border-l-emerald-500' : 'hover:bg-slate-800/60'}">
        <div class="w-9 h-9 rounded-full bg-emerald-700/30 border border-emerald-600/40 text-emerald-300 font-bold text-xs flex items-center justify-center shrink-0">
          ${escapeHtml(initials)}
        </div>
        <div class="flex-1 min-w-0">
          <div class="flex items-center justify-between gap-1">
            <span class="font-semibold text-white text-xs truncate">${escapeHtml(c.display_name || c.phone_display || c.chat_id)}</span>
            <span class="text-[10px] text-slate-500 shrink-0">${escapeHtml(timeStr)}</span>
          </div>
          <div class="flex items-center justify-between gap-1 mt-0.5">
            <span class="text-[11px] text-slate-400 truncate">${escapeHtml(c.last_message || '')}</span>
            ${unread > 0 ? `<span class="px-1.5 py-0.2 rounded-full bg-emerald-500 text-slate-950 font-bold text-[10px] shrink-0">${unread}</span>` : ''}
          </div>
        </div>
      </div>
    `;
  }).join('');

  listEl.scrollTop = prevScrollTop;
}

async function selectWhatsAppChat(chatId, silent = false) {
  ensureWhatsAppExtraControls();
  const reqSeq = ++WA_CHAT_REQ_SEQ;
  if (String(WA_ACTIVE_CHAT_ID) !== String(chatId)) {
    clearWhatsAppReplyTo();
  }
  WA_ACTIVE_CHAT_ID = String(chatId);
  window.WA_ACTIVE_CHAT_ID = WA_ACTIVE_CHAT_ID;

  const localChat = (WA_STATE.chats || []).find(c => String(c.chat_id) === WA_ACTIVE_CHAT_ID);
  if (localChat && Number(localChat.unread_count || 0) > 0) {
    WA_STATE.total_unread = Math.max(0, Number(WA_STATE.total_unread || 0) - Number(localChat.unread_count || 0));
    localChat.unread_count = 0;
    updateWhatsAppBadges();
  }

  renderWhatsAppChatList();

  const threadEl = document.getElementById('wa-thread-body');
  if (!silent) {
    if (localChat) {
      document.getElementById('wa-active-name').textContent = localChat.display_name || localChat.phone_display || localChat.chat_id;
      document.getElementById('wa-active-phone').textContent = localChat.phone_display || `+${localChat.chat_id}`;
    }
    if (threadEl) {
      threadEl.innerHTML = `<div class="text-center text-xs text-slate-500 py-8">Loading messages & media...</div>`;
    }
  }

  let res;
  try {
    res = await apiFetch(`/api/whatsapp/chats/${encodeURIComponent(WA_ACTIVE_CHAT_ID)}/messages`);
  } catch (err) {
    if (reqSeq === WA_CHAT_REQ_SEQ && threadEl) {
      threadEl.innerHTML = `<div class="text-center text-xs text-rose-400 py-8">Network error loading messages. <button type="button" onclick="selectWhatsAppChat(WA_ACTIVE_CHAT_ID)" class="underline text-sky-400 ml-1">Retry</button></div>`;
    }
    return;
  }
  if (!res.ok) {
    if (reqSeq === WA_CHAT_REQ_SEQ && threadEl) {
      const errTxt = await readErrorText(res, `HTTP ${res.status}`);
      threadEl.innerHTML = `<div class="text-center text-xs text-rose-400 py-8">Failed to load messages (${escapeHtml(errTxt)}). <button type="button" onclick="selectWhatsAppChat(WA_ACTIVE_CHAT_ID)" class="underline text-sky-400 ml-1">Retry</button></div>`;
    }
    return;
  }
  const data = await res.json();

  if (reqSeq !== WA_CHAT_REQ_SEQ) return;

  const chat = data.chat || { chat_id: WA_ACTIVE_CHAT_ID };
  WA_ACTIVE_MESSAGES = data.messages || [];

  for (const m of WA_ACTIVE_MESSAGES) {
    if (m && m.direction === 'in' && m.id) {
      WA_SEEN_INBOUND_IDS.add(Number(m.id));
    }
  }

  document.getElementById('wa-active-name').textContent = chat.display_name || chat.phone_display || chat.chat_id;
  document.getElementById('wa-active-phone').textContent = chat.phone_display || `+${chat.chat_id}`;
  document.getElementById('wa-chat-notes-input').value = chat.notes || '';
  document.getElementById('wa-chat-name-input').value = chat.display_name || '';

  const winBadge = document.getElementById('wa-window-badge');
  if (winBadge) {
    const lastIn = Number(chat.last_inbound_ts || 0);
    const within24h = lastIn > 0 && ((Date.now() / 1000) - lastIn) < 86400;
    winBadge.classList.remove('hidden');
    if (WA_STATE.mode === 'bridge') {
      winBadge.textContent = 'Direct QR Session';
      winBadge.className = 'px-2 py-0.5 rounded bg-emerald-950 text-emerald-300 border border-emerald-700/60 text-[10px]';
    } else if (within24h) {
      winBadge.textContent = '24h Reply Window Open';
      winBadge.className = 'px-2 py-0.5 rounded bg-emerald-950 text-emerald-300 border border-emerald-700/60 text-[10px]';
    } else {
      winBadge.textContent = 'Outside 24h (Use Template)';
      winBadge.className = 'px-2 py-0.5 rounded bg-amber-950 text-amber-300 border border-amber-700/60 text-[10px]';
    }
  }

  renderWhatsAppMessages();
}

function renderWhatsAppMessages() {
  const threadEl = document.getElementById('wa-thread-body');
  if (!threadEl) return;

  if (!WA_ACTIVE_CHAT_ID) {
    threadEl.innerHTML = `<div class="h-full flex items-center justify-center text-xs text-slate-500">Select a conversation on the left or click <strong>+ New</strong> to pick a contact.</div>`;
    return;
  }

  if (!WA_ACTIVE_MESSAGES.length) {
    threadEl.innerHTML = `<div class="text-center text-xs text-slate-500 py-8">No messages yet. Send a message below.</div>`;
    return;
  }

  threadEl.innerHTML = WA_ACTIVE_MESSAGES.map(m => {
    const isOut = m.direction === 'out';
    const timeStr = m.ts ? new Date(m.ts * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : '';

    let ticks = '';
    if (isOut) {
      if (m.status === 'read') ticks = `<span class="text-sky-400 font-bold">✓✓</span>`;
      else if (m.status === 'delivered') ticks = `<span class="text-slate-300">✓✓</span>`;
      else if (m.status === 'failed') ticks = `<span class="text-rose-400" title="${escapeHtml(m.error_text || 'Failed')}">⚠️ Failed</span>`;
      else ticks = `<span class="text-slate-400">✓</span>`;
    }

    let quoteHtml = '';
    if (m.reply_to_body) {
      quoteHtml = `
        <div class="mb-1.5 px-2 py-1 rounded bg-slate-950/60 border-l-2 ${isOut ? 'border-emerald-400' : 'border-sky-400'} text-[11px]">
          <div class="font-semibold text-[10px] ${isOut ? 'text-emerald-300' : 'text-sky-300'} truncate">${escapeHtml(m.reply_to_sender || 'Quoted message')}</div>
          <div class="text-slate-300/90 truncate">${escapeHtml(m.reply_to_body)}</div>
        </div>
      `;
    }

    let mediaHtml = '';
    if (m.media_file) {
      const mUrl = `/api/whatsapp/media/${encodeURIComponent(m.media_file)}`;
      const mime = (m.media_mime || '').toLowerCase();
      if (mime.startsWith('image/') || /\.(jpg|jpeg|png|webp|gif)$/i.test(m.media_file)) {
        mediaHtml = `<a href="${mUrl}" target="_blank" rel="noopener noreferrer" class="block mb-1.5"><img src="${mUrl}" loading="lazy" alt="Image" class="max-h-60 max-w-full rounded border border-slate-700 object-contain bg-slate-950/60"></a>`;
      } else if (mime.startsWith('video/') || /\.mp4$/i.test(m.media_file)) {
        mediaHtml = `<video controls preload="metadata" class="max-h-60 max-w-full rounded border border-slate-700 mb-1.5"><source src="${mUrl}" type="${escapeHtml(mime || 'video/mp4')}"></video>`;
      } else if (mime.startsWith('audio/') || /\.(ogg|mp3|m4a)$/i.test(m.media_file)) {
        mediaHtml = `<audio controls preload="metadata" class="w-56 mb-1.5"><source src="${mUrl}" type="${escapeHtml(mime || 'audio/ogg')}"></audio>`;
      } else {
        mediaHtml = `<a href="${mUrl}" target="_blank" rel="noopener noreferrer" class="flex items-center gap-2 px-2.5 py-1.5 mb-1.5 rounded bg-slate-950/70 border border-slate-700 text-sky-300 hover:underline text-[11px]">📎 ${escapeHtml(m.media_orig_name || m.media_file)} ↗</a>`;
      }
    }

    const displayBody = (mediaHtml && (m.body === '[Media attachment]' || m.body === '[Media]')) ? '' : (m.body || '');

    return `
      <div class="flex ${isOut ? 'justify-end' : 'justify-start'} group">
        <div class="max-w-[80%] rounded-lg px-3 py-2 text-xs shadow ${isOut ? 'bg-emerald-900/50 border border-emerald-700/50 text-white' : 'bg-slate-800/90 border border-slate-700/70 text-slate-100'}">
          <div class="flex items-center justify-between gap-3 mb-0.5">
            <span class="text-[10px] font-semibold ${isOut ? 'text-emerald-300' : 'text-amber-300'}">
              ${isOut ? `Staff: ${escapeHtml(m.sender_name || 'Admin')}` : escapeHtml(m.sender_name || 'Customer')}
            </span>
            <div class="flex items-center gap-1 text-[10px] opacity-70 group-hover:opacity-100 transition">
              <button type="button" onclick="setWhatsAppReplyTo(${Number(m.id)})" title="Reply to message" class="px-1 rounded hover:bg-slate-700/80 text-slate-300 hover:text-white">↩</button>
              <button type="button" onclick="openWhatsAppForwardModal(${Number(m.id)})" title="Forward message" class="px-1 rounded hover:bg-slate-700/80 text-slate-300 hover:text-white">↪</button>
            </div>
          </div>
          ${quoteHtml}
          ${mediaHtml}
          ${displayBody ? `<div class="whitespace-pre-wrap break-words leading-relaxed">${escapeHtml(displayBody)}</div>` : ''}
          ${m.error_text ? `<div class="text-[10px] text-rose-400 mt-1">${escapeHtml(m.error_text)}</div>` : ''}
          <div class="flex items-center justify-end gap-1.5 text-[9px] text-slate-400 mt-1">
            <span>${escapeHtml(timeStr)}</span>
            ${ticks}
          </div>
        </div>
      </div>
    `;
  }).join('');

  threadEl.scrollTop = threadEl.scrollHeight;
}

// --- PHONEBOOK CONTACT PICKER INSIDE "+ NEW" ---
function ensureWhatsAppContactPickerDom() {
  const bar = document.getElementById('wa-new-chat-bar');
  if (!bar || document.getElementById('wa-contact-picker')) return;

  const picker = document.createElement('div');
  picker.id = 'wa-contact-picker';
  picker.className = 'space-y-1.5 pb-2 mb-2 border-b border-slate-800';
  picker.innerHTML = `
    <div class="flex items-center justify-between gap-1">
      <span class="text-[10px] font-semibold uppercase tracking-wider text-emerald-400">Phone Contacts</span>
      <button type="button" onclick="loadWhatsAppContacts(true)" class="text-[10px] text-sky-400 hover:underline">↻ Refresh</button>
    </div>
    <input id="wa-contact-search" type="text" oninput="renderWhatsAppContactPicker()" placeholder="Search saved contacts..." class="w-full bg-slate-950 border border-slate-700 rounded px-2 py-1 text-white text-xs">
    <div id="wa-contact-list" class="max-h-44 overflow-y-auto divide-y divide-slate-800/70 bg-slate-950/70 border border-slate-800 rounded"></div>
    <div class="text-[10px] text-slate-500 pt-1">Or enter an unsaved number below:</div>
  `;
  bar.insertBefore(picker, bar.firstChild);
}

async function loadWhatsAppContacts(forceRefresh = false) {
  ensureWhatsAppContactPickerDom();
  const listEl = document.getElementById('wa-contact-list');
  if (listEl && (forceRefresh || !WA_CONTACTS_LOADED)) {
    listEl.innerHTML = `<div class="p-2 text-[11px] text-slate-500 text-center">Loading phone contacts...</div>`;
  }
  try {
    const res = await apiFetch(`/api/whatsapp/contacts?refresh=${forceRefresh ? 1 : 0}`);
    if (!res.ok) return;
    const data = await res.json();
    WA_CONTACTS = data.contacts || [];
    WA_CONTACTS_LOADED = true;
    renderWhatsAppContactPicker(data.error || '');
    if (forceRefresh) {
      showToast(`Loaded ${WA_CONTACTS.length} phone contact(s).`);
    }
  } catch (e) {
    if (listEl) listEl.innerHTML = `<div class="p-2 text-[11px] text-rose-400 text-center">Failed to load contacts.</div>`;
  }
}

function renderWhatsAppContactPicker(errText = '') {
  const listEl = document.getElementById('wa-contact-list');
  if (!listEl) return;

  const q = (document.getElementById('wa-contact-search')?.value || '').trim().toLowerCase();
  const matches = WA_CONTACTS.filter(c => {
    if (!q) return true;
    return `${c.name || ''} ${c.phone_display || ''} ${c.chat_id || ''}`.toLowerCase().includes(q);
  }).slice(0, 60);

  if (!matches.length) {
    listEl.innerHTML = `<div class="p-2 text-[11px] text-slate-500 text-center">${errText ? escapeHtml(errText) : 'No matching contacts found.'}</div>`;
    return;
  }

  listEl.innerHTML = matches.map(c => {
    const encId = safeJsArg(c.chat_id);
    const encName = safeJsArg(c.name || c.phone_display || c.chat_id);
    return `
      <button type="button" onclick="openWhatsAppContactChat(decodeURIComponent('${encId}'), decodeURIComponent('${encName}'))" class="w-full text-left px-2 py-1.5 hover:bg-slate-800/80 transition flex items-center justify-between gap-2">
        <span class="text-xs text-white font-medium truncate">${escapeHtml(c.name || c.phone_display)}</span>
        <span class="text-[10px] text-slate-400 font-mono shrink-0">${escapeHtml(c.phone_display || '')}</span>
      </button>
    `;
  }).join('');
}

async function openWhatsAppContactChat(chatId, displayName) {
  await apiFetch(`/api/whatsapp/chats/${encodeURIComponent(chatId)}/meta`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ display_name: displayName })
  });
  const bar = document.getElementById('wa-new-chat-bar');
  if (bar) bar.classList.add('hidden');
  await pollWhatsAppSync(false);
  await selectWhatsAppChat(chatId);
}

function toggleWhatsAppNewChatBar() {
  const bar = document.getElementById('wa-new-chat-bar');
  if (!bar) return;
  const opening = bar.classList.contains('hidden');
  bar.classList.toggle('hidden', !opening);
  if (opening) {
    ensureWhatsAppContactPickerDom();
    loadWhatsAppContacts(!WA_CONTACTS_LOADED);
    setTimeout(() => document.getElementById('wa-contact-search')?.focus(), 50);
  }
}

async function startWhatsAppNewChat(e) {
  e.preventDefault();
  const phone = document.getElementById('wa-new-phone').value.trim();
  const name = document.getElementById('wa-new-name').value.trim();
  if (!phone) return;
  const digits = phone.replace(/\D+/g, '').replace(/^0(\d{10})$/, '44$1');
  await apiFetch(`/api/whatsapp/chats/${encodeURIComponent(digits)}/meta`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ display_name: name || `+${digits}` })
  });
  document.getElementById('wa-new-phone').value = '';
  document.getElementById('wa-new-name').value = '';
  document.getElementById('wa-new-chat-bar').classList.add('hidden');
  await pollWhatsAppSync(false);
  await selectWhatsAppChat(digits);
}

function toggleWhatsAppNotesPanel() {
  const panel = document.getElementById('wa-notes-panel');
  if (panel) panel.classList.toggle('hidden');
}

async function saveWhatsAppChatMeta() {
  if (!WA_ACTIVE_CHAT_ID) return;
  const display_name = document.getElementById('wa-chat-name-input').value.trim();
  const notes = document.getElementById('wa-chat-notes-input').value.trim();
  const res = await apiFetch(`/api/whatsapp/chats/${encodeURIComponent(WA_ACTIVE_CHAT_ID)}/meta`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ display_name, notes })
  });
  if (res.ok) {
    showToast('Contact details saved.');
    await pollWhatsAppSync(false);
    await selectWhatsAppChat(WA_ACTIVE_CHAT_ID, true);
  }
}

function createWhmcsTicketFromWhatsApp() {
  if (!WA_ACTIVE_CHAT_ID) return showToast('Select a WhatsApp chat first.', true);
  const contactName = (document.getElementById('wa-active-name')?.textContent || '').trim();
  const phone = (document.getElementById('wa-active-phone')?.textContent || '').trim();
  const existingNotes = (document.getElementById('wa-chat-notes-input')?.value || '').trim();

  if (typeof openWhmcsHub === 'function') {
    openWhmcsHub('create', '', {
      source: 'whatsapp',
      chatId: WA_ACTIVE_CHAT_ID,
      contactName,
      phone,
      existingNotes,
      messages: WA_ACTIVE_MESSAGES.slice()
    });
  } else {
    showToast('WHMCS Hub module is not loaded.', true);
  }
}

async function sendWhatsAppMessage(e) {
  e.preventDefault();
  if (!WA_ACTIVE_CHAT_ID) return showToast('Select or start a chat first.', true);
  const input = document.getElementById('wa-msg-input');
  const text = input.value.trim();
  if (!text) return;

  const replyCtx = WA_REPLY_TO ? { ...WA_REPLY_TO } : null;
  input.value = '';
  clearWhatsAppReplyTo();

  const res = await apiFetch('/api/whatsapp/send', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      chat_id: WA_ACTIVE_CHAT_ID,
      text,
      reply_to_id: replyCtx?.id || '',
      reply_to_raw_id: replyCtx?.raw_id || '',
      reply_to_sender: replyCtx?.sender || '',
      reply_to_body: replyCtx?.body || ''
    })
  });
  if (res.ok) {
    await selectWhatsAppChat(WA_ACTIVE_CHAT_ID, true);
    await pollWhatsAppSync(false);
  } else {
    showToast(await readErrorText(res, 'Failed to send WhatsApp message'), true);
    input.value = text;
  }
}

function handleWhatsAppKeydown(e) {
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault();
    sendWhatsAppMessage(e);
  }
}

function convertImageToJpegDataUrl(file) {
  return new Promise((resolve, reject) => {
    const img = new Image();
    const objUrl = URL.createObjectURL(file);
    img.onload = () => {
      try {
        const maxDim = 2048;
        let w = img.naturalWidth || img.width;
        let h = img.naturalHeight || img.height;
        if (w > maxDim || h > maxDim) {
          const scale = Math.min(maxDim / w, maxDim / h);
          w = Math.round(w * scale);
          h = Math.round(h * scale);
        }
        const canvas = document.createElement('canvas');
        canvas.width = w;
        canvas.height = h;
        const ctx = canvas.getContext('2d');
        ctx.fillStyle = '#ffffff';
        ctx.fillRect(0, 0, w, h);
        ctx.drawImage(img, 0, 0, w, h);
        URL.revokeObjectURL(objUrl);
        resolve(canvas.toDataURL('image/jpeg', 0.88));
      } catch (err) {
        URL.revokeObjectURL(objUrl);
        reject(err);
      }
    };
    img.onerror = (err) => {
      URL.revokeObjectURL(objUrl);
      reject(err);
    };
    img.src = objUrl;
  });
}

async function handleWhatsAppFileUpload(e) {
  const file = e.target.files?.[0];
  e.target.value = '';
  if (!file || !WA_ACTIVE_CHAT_ID) return;
  if (file.size > 15 * 1024 * 1024) return showToast('Max file size is 15 MB.', true);

  const caption = document.getElementById('wa-msg-input')?.value.trim() || '';
  const replyCtx = WA_REPLY_TO ? { ...WA_REPLY_TO } : null;
  let filename = file.name;
  let mime = file.type || 'application/octet-stream';
  let dataUrl = '';

  showToast(`Uploading ${filename}...`);
  try {
    // Convert PNG/WebP/BMP images to JPEG for maximum WAHA GOWS compatibility
    if (mime.startsWith('image/') && mime !== 'image/jpeg' && mime !== 'image/gif') {
      try {
        dataUrl = await convertImageToJpegDataUrl(file);
        mime = 'image/jpeg';
        filename = filename.replace(/\.[^.]+$/, '') + '.jpg';
      } catch (_) {
        dataUrl = '';
      }
    }

    if (!dataUrl) {
      dataUrl = await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(reader.result);
        reader.onerror = reject;
        reader.readAsDataURL(file);
      });
    }

    const res = await apiFetch('/api/whatsapp/send-media', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        chat_id: WA_ACTIVE_CHAT_ID,
        filename,
        mime_type: mime,
        data_base64: dataUrl,
        caption,
        reply_to_id: replyCtx?.id || '',
        reply_to_raw_id: replyCtx?.raw_id || '',
        reply_to_sender: replyCtx?.sender || '',
        reply_to_body: replyCtx?.body || ''
      })
    });

    if (res.ok) {
      if (document.getElementById('wa-msg-input')) document.getElementById('wa-msg-input').value = '';
      clearWhatsAppReplyTo();
      showToast('File sent via WhatsApp.');
      await selectWhatsAppChat(WA_ACTIVE_CHAT_ID, true);
      await pollWhatsAppSync(false);
    } else {
      showToast(await readErrorText(res, 'Failed to send attachment'), true);
    }
  } catch (err) {
    showToast(`Upload error: ${err?.message || 'Network or file read failed'}`, true);
  }
}

async function openWhatsAppTemplateModal() {
  if (!WA_ACTIVE_CHAT_ID) return showToast('Select a chat first.', true);
  openModal('modal-wa-template');
  const sel = document.getElementById('watpl-select');
  sel.innerHTML = `<option value="hello_world|en_US">Loading approved templates...</option>`;
  const res = await apiFetch('/api/whatsapp/templates');
  if (res.ok) {
    const data = await res.json();
    sel.innerHTML = (data.templates || []).map(t =>
      `<option value="${escapeHtml(t.name)}|${escapeHtml(t.language)}">${escapeHtml(t.name)} (${escapeHtml(t.language)})</option>`
    ).join('');
  }
}

async function submitWhatsAppTemplate(e) {
  e.preventDefault();
  if (!WA_ACTIVE_CHAT_ID) return;
  const rawVal = document.getElementById('watpl-select').value;
  const [tplName, langCode] = rawVal.split('|');
  const paramsRaw = document.getElementById('watpl-params').value.trim();
  const bodyParams = paramsRaw ? paramsRaw.split(',').map(x => x.trim()) : [];

  const res = await apiFetch('/api/whatsapp/send-template', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      chat_id: WA_ACTIVE_CHAT_ID,
      template_name: tplName,
      language_code: langCode || 'en_GB',
      body_params: bodyParams
    })
  });
  if (res.ok) {
    closeModal('modal-wa-template');
    showToast('Template message sent.');
    await selectWhatsAppChat(WA_ACTIVE_CHAT_ID, true);
    await pollWhatsAppSync(false);
  } else {
    showToast(await readErrorText(res, 'Failed to send template'), true);
  }
}

function toggleWhatsAppModeFields() {
  const mode = document.getElementById('wacfg-mode').value;
  document.getElementById('wacfg-cloud-box').classList.toggle('hidden', mode !== 'cloud');
  document.getElementById('wacfg-bridge-box').classList.toggle('hidden', mode !== 'bridge');
}

async function openWhatsAppConfigModal() {
  const res = await apiFetch('/api/whatsapp/config');
  if (res.ok) {
    const cfg = await res.json();
    document.getElementById('wacfg-mode').value = cfg.mode || 'cloud';
    document.getElementById('wacfg-phone-id').value = cfg.phone_number_id || '';
    document.getElementById('wacfg-waba-id').value = cfg.waba_id || '';
    document.getElementById('wacfg-verify-token').value = cfg.verify_token || '';
    document.getElementById('wacfg-webhook-url').textContent = cfg.webhook_url || '';
    document.getElementById('wacfg-bridge-url').value = cfg.bridge_url || 'http://waha:3000';
    document.getElementById('wacfg-bridge-session').value = cfg.bridge_session || 'default';
    document.getElementById('wacfg-bridge-hook').textContent = cfg.bridge_webhook_url || '';
    document.getElementById('badge-wa-token').classList.toggle('hidden', !cfg.has_access_token);
    document.getElementById('badge-wa-secret').classList.toggle('hidden', !cfg.has_app_secret);
    toggleWhatsAppModeFields();
  }
  openModal('modal-whatsapp-config');
}

async function submitWhatsAppConfig(e) {
  e.preventDefault();
  const res = await apiFetch('/api/whatsapp/config', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      mode: document.getElementById('wacfg-mode').value,
      phone_number_id: document.getElementById('wacfg-phone-id').value.trim(),
      waba_id: document.getElementById('wacfg-waba-id').value.trim(),
      access_token: document.getElementById('wacfg-access-token').value.trim(),
      app_secret: document.getElementById('wacfg-app-secret').value.trim(),
      verify_token: document.getElementById('wacfg-verify-token').value.trim(),
      bridge_url: document.getElementById('wacfg-bridge-url').value.trim(),
      bridge_session: document.getElementById('wacfg-bridge-session').value.trim(),
      bridge_api_key: document.getElementById('wacfg-bridge-key').value.trim()
    })
  });
  if (res.ok) {
    document.getElementById('wacfg-access-token').value = '';
    document.getElementById('wacfg-app-secret').value = '';
    document.getElementById('wacfg-bridge-key').value = '';
    closeModal('modal-whatsapp-config');
    showToast('Business WhatsApp settings saved.');
    await pollWhatsAppSync(false);
  } else {
    showToast(await readErrorText(res, 'Failed to save WhatsApp config'), true);
  }
}

async function loadWhatsAppBridgeQr() {
  const box = document.getElementById('wacfg-qr-box');
  box.innerHTML = `<span class="text-slate-400">Requesting QR code from bridge...</span>`;
  const res = await apiFetch('/api/whatsapp/bridge/qr');
  const data = await res.json();
  if (data.qr_data_url) {
    box.innerHTML = `<img src="${data.qr_data_url}" alt="Scan in WhatsApp Business" class="w-44 h-44 bg-white p-1.5 rounded mx-auto">`;
  } else {
    box.innerHTML = `<span class="text-rose-400">${escapeHtml(data.error || 'Could not fetch QR code')}</span>`;
  }
}
