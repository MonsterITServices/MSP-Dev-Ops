let LC_STATE = { total_unread: 0, sessions: [] };
let LC_ACTIVE_SESSION_ID = null;
let LC_ACTIVE_SESSION = null;
let LC_ACTIVE_MESSAGES = [];
let LC_FILTER = 'open'; // 'open' | 'all'
let LC_INITIALIZED = false;
const LC_SEEN_INBOUND_IDS = new Set();
let LC_SYNC_IN_FLIGHT = false;
let LC_REQ_SEQ = 0;
let LC_SOUND_MUTED = localStorage.getItem('monster_lc_muted') === '1';
let LC_AUDIO_CTX = null;
let LC_NOTIFY_AUDIO = null;

const LC_EMOJIS = [
  '👍','✅','❌','⚠️','😊','😂','🙏','👋','👌','🤔','😅','😢',
  '🔧','💻','🖥️','🖨️','📧','🔒','📶','🔄','⏳','🎉','👀','🔥',
  '❤️','🚀','💡','📞','🕒','📎'
];

function unlockLiveChatAudio() {
  try {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (AudioCtx) {
      if (!LC_AUDIO_CTX) LC_AUDIO_CTX = new AudioCtx();
      if (LC_AUDIO_CTX.state === 'suspended') LC_AUDIO_CTX.resume().catch(() => {});
    }
    if (!LC_NOTIFY_AUDIO) {
      LC_NOTIFY_AUDIO = new Audio('/livechat-notify');
      LC_NOTIFY_AUDIO.preload = 'auto';
    }
  } catch (e) {}
}

document.addEventListener('click', unlockLiveChatAudio, { passive: true });
document.addEventListener('keydown', unlockLiveChatAudio, { passive: true });

document.addEventListener('click', (e) => {
  const pop = document.getElementById('lc-emoji-pop');
  if (pop && !pop.classList.contains('hidden') && !pop.contains(e.target)) {
    pop.classList.add('hidden');
  }
});

function playLiveChatFallbackChime() {
  try {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;
    if (!LC_AUDIO_CTX) LC_AUDIO_CTX = new AudioCtx();

    const playNotes = () => {
      const now = LC_AUDIO_CTX.currentTime + 0.02;
      [1046.5, 1318.5, 1568.0].forEach((freq, idx) => {
        const osc = LC_AUDIO_CTX.createOscillator();
        const gain = LC_AUDIO_CTX.createGain();
        osc.type = 'triangle';
        osc.frequency.setValueAtTime(freq, now + idx * 0.11);
        gain.gain.setValueAtTime(0.001, now + idx * 0.11);
        gain.gain.exponentialRampToValueAtTime(0.32, now + idx * 0.11 + 0.015);
        gain.gain.exponentialRampToValueAtTime(0.0001, now + idx * 0.11 + 0.32);
        osc.connect(gain);
        gain.connect(LC_AUDIO_CTX.destination);
        osc.start(now + idx * 0.11);
        osc.stop(now + idx * 0.11 + 0.34);
      });
    };

    if (LC_AUDIO_CTX.state === 'suspended') {
      LC_AUDIO_CTX.resume().then(playNotes).catch(() => {});
    } else {
      playNotes();
    }
  } catch (e) {}
}

function playLiveChatChime(force = false) {
  if (window.MONSTER_SOUNDS_ACTIVE && typeof window.playMonsterSound === 'function') {
    if (force && !LC_SOUND_MUTED) window.playMonsterSound('livechat_reply', true);
    return;
  }
  if (LC_SOUND_MUTED && !force) return;
  try {
    if (!LC_NOTIFY_AUDIO) {
      LC_NOTIFY_AUDIO = new Audio('/livechat-notify');
    }
    LC_NOTIFY_AUDIO.volume = 1.0;
    LC_NOTIFY_AUDIO.currentTime = 0;
    const p = LC_NOTIFY_AUDIO.play();
    if (p && typeof p.catch === 'function') {
      p.catch(() => playLiveChatFallbackChime());
    }
  } catch (e) {
    playLiveChatFallbackChime();
  }
}

function toggleLiveChatSound() {
  LC_SOUND_MUTED = !LC_SOUND_MUTED;
  localStorage.setItem('monster_lc_muted', LC_SOUND_MUTED ? '1' : '0');
  updateLiveChatSoundButton();
  if (!LC_SOUND_MUTED) playLiveChatChime(true);
}

function updateLiveChatSoundButton() {
  const btn = document.getElementById('lc-sound-btn');
  if (!btn) return;
  btn.textContent = LC_SOUND_MUTED ? '🔇 Muted' : '🔔 Sound On';
  btn.className = LC_SOUND_MUTED
    ? 'px-2 py-1 text-xs rounded bg-slate-800 text-slate-400 border border-slate-700'
    : 'px-2 py-1 text-xs rounded bg-sky-950 text-sky-300 border border-sky-700/60';
}

function toggleLiveChatEmojiPicker(e) {
  if (e) e.stopPropagation();
  const pop = document.getElementById('lc-emoji-pop');
  if (pop) pop.classList.toggle('hidden');
}

function insertLiveChatEmoji(em) {
  const inp = document.getElementById('lc-msg-input');
  if (!inp) return;
  const start = inp.selectionStart ?? inp.value.length;
  const end = inp.selectionEnd ?? inp.value.length;
  inp.value = inp.value.slice(0, start) + em + inp.value.slice(end);
  inp.focus();
  inp.setSelectionRange(start + em.length, start + em.length);
  document.getElementById('lc-emoji-pop')?.classList.add('hidden');
}

function ensureLiveChatSettingsModalDom() {
  if (document.getElementById('modal-livechat-settings')) return;
  const days = [
    { v: 0, l: 'Mon' }, { v: 1, l: 'Tue' }, { v: 2, l: 'Wed' },
    { v: 3, l: 'Thu' }, { v: 4, l: 'Fri' }, { v: 5, l: 'Sat' }, { v: 6, l: 'Sun' }
  ];
  const dayCheckboxes = days.map(d => `
    <label class="flex items-center gap-1.5 px-2.5 py-1.5 rounded bg-slate-900 border border-slate-700 text-slate-200 cursor-pointer text-xs">
      <input type="checkbox" value="${d.v}" class="lc-set-day rounded">
      <span>${d.l}</span>
    </label>
  `).join('');

  const modal = document.createElement('div');
  modal.id = 'modal-livechat-settings';
  modal.className = 'fixed inset-0 modal-bg hidden items-center justify-center z-[60] p-4';
  modal.innerHTML = `
    <div class="card max-w-xl w-full p-5 max-h-[92vh] overflow-y-auto shadow-2xl">
      <div class="flex items-center justify-between gap-2 pb-3 mb-4 border-b border-slate-800">
        <div>
          <h3 class="text-base font-bold text-white">⏱ Live Chat Hours & Auto-Reply</h3>
          <div id="lc-set-status-pill" class="text-[11px] text-slate-400 mt-0.5">Loading schedule...</div>
        </div>
        <button type="button" onclick="closeModal('modal-livechat-settings')" class="text-slate-400 hover:text-white text-sm">✕</button>
      </div>

      <form onsubmit="saveLiveChatSettings(event)" class="space-y-4 text-xs">
        <label class="flex items-center justify-between gap-3 p-3 rounded bg-slate-900/80 border border-slate-800 cursor-pointer">
          <div>
            <div class="font-semibold text-white">Enable Automatic Replies</div>
            <div class="text-[11px] text-slate-400">Automatically reply to new client messages based on working hours</div>
          </div>
          <input type="checkbox" id="lc-set-enabled" class="w-4 h-4 rounded">
        </label>

        <div class="bg-slate-900/70 border border-slate-800 rounded p-3 space-y-3">
          <div class="font-bold text-sky-400 uppercase tracking-wider text-[11px]">Working Hours (UK Time)</div>
          <div class="flex flex-wrap gap-1.5">${dayCheckboxes}</div>
          <div class="grid grid-cols-2 sm:grid-cols-3 gap-2.5">
            <div>
              <label class="block text-slate-400 mb-1">Open Time</label>
              <input id="lc-set-start" type="time" required class="w-full bg-slate-950 border border-slate-700 rounded px-2.5 py-1.5 text-white">
            </div>
            <div>
              <label class="block text-slate-400 mb-1">Close Time</label>
              <input id="lc-set-end" type="time" required class="w-full bg-slate-950 border border-slate-700 rounded px-2.5 py-1.5 text-white">
            </div>
            <div class="col-span-2 sm:col-span-1">
              <label class="block text-slate-400 mb-1">Cooldown (mins)</label>
              <input id="lc-set-cooldown" type="number" min="1" max="1440" value="60" class="w-full bg-slate-950 border border-slate-700 rounded px-2.5 py-1.5 text-white">
            </div>
          </div>
          <div>
            <label class="block text-slate-400 mb-1">Typical Response Time Banner (shown in web chat header)</label>
            <input id="lc-set-resplabel" placeholder="e.g. Usually replies within 15 minutes" class="w-full bg-slate-950 border border-slate-700 rounded px-2.5 py-1.5 text-white">
          </div>
        </div>

        <div class="bg-slate-900/70 border border-slate-800 rounded p-3 space-y-2">
          <label class="flex items-center justify-between cursor-pointer">
            <span class="font-bold text-emerald-400 uppercase tracking-wider text-[11px]">In-Hours Auto-Reply</span>
            <input type="checkbox" id="lc-set-in-enabled" class="rounded">
          </label>
          <textarea id="lc-set-in-msg" rows="3" placeholder="Message sent automatically during working hours..." class="w-full bg-slate-950 border border-slate-700 rounded px-2.5 py-2 text-white"></textarea>
        </div>

        <div class="bg-slate-900/70 border border-slate-800 rounded p-3 space-y-2">
          <label class="flex items-center justify-between cursor-pointer">
            <span class="font-bold text-amber-400 uppercase tracking-wider text-[11px]">Out-of-Hours Auto-Reply</span>
            <input type="checkbox" id="lc-set-ooh-enabled" class="rounded">
          </label>
          <textarea id="lc-set-ooh-msg" rows="3" placeholder="Message sent automatically outside working hours..." class="w-full bg-slate-950 border border-slate-700 rounded px-2.5 py-2 text-white"></textarea>
        </div>

        <div class="flex justify-end gap-2 pt-2 border-t border-slate-800">
          <button type="button" onclick="closeModal('modal-livechat-settings')" class="px-4 py-2 bg-slate-800 hover:bg-slate-700 rounded text-slate-300">Cancel</button>
          <button type="submit" id="btn-lc-save-settings" class="px-4 py-2 bg-sky-600 hover:bg-sky-500 text-white font-semibold rounded">Save Settings</button>
        </div>
      </form>
    </div>
  `;
  document.body.appendChild(modal);
}

async function openLiveChatSettingsModal() {
  ensureLiveChatSettingsModalDom();
  openModal('modal-livechat-settings');
  const pill = document.getElementById('lc-set-status-pill');
  if (pill) pill.textContent = 'Loading current settings...';

  try {
    const res = await apiFetch('/api/livechat/settings');
    if (!res.ok) return showToast('Could not load Live Chat settings.', true);
    const d = await res.json();

    document.getElementById('lc-set-enabled').checked = Boolean(d.enabled);
    document.getElementById('lc-set-start').value = d.start_time || '09:00';
    document.getElementById('lc-set-end').value = d.end_time || '17:30';
    document.getElementById('lc-set-cooldown').value = Number(d.cooldown_minutes || 60);
    document.getElementById('lc-set-resplabel').value = d.response_time_label || '';
    document.getElementById('lc-set-in-enabled').checked = Boolean(d.in_hours_enabled);
    document.getElementById('lc-set-in-msg').value = d.in_hours_message || '';
    document.getElementById('lc-set-ooh-enabled').checked = Boolean(d.ooh_enabled);
    document.getElementById('lc-set-ooh-msg').value = d.ooh_message || '';

    const activeDays = new Set((d.work_days || []).map(Number));
    document.querySelectorAll('.lc-set-day').forEach(cb => {
      cb.checked = activeDays.has(Number(cb.value));
    });

    if (pill) {
      pill.innerHTML = d.currently_in_hours
        ? `<span class="text-emerald-400 font-semibold">● Currently Inside Working Hours</span> (${escapeHtml(d.current_local_time)} UK)`
        : `<span class="text-amber-400 font-semibold">● Currently Out of Hours</span> (${escapeHtml(d.current_local_time)} UK)`;
    }
  } catch (e) {
    showToast('Error loading Live Chat settings.', true);
  }
}

async function saveLiveChatSettings(e) {
  e.preventDefault();
  const btn = document.getElementById('btn-lc-save-settings');
  if (btn) { btn.disabled = true; btn.textContent = 'Saving...'; }

  const workDays = Array.from(document.querySelectorAll('.lc-set-day:checked')).map(cb => Number(cb.value));
  const payload = {
    enabled: document.getElementById('lc-set-enabled').checked,
    timezone: 'Europe/London',
    work_days: workDays,
    start_time: document.getElementById('lc-set-start').value || '09:00',
    end_time: document.getElementById('lc-set-end').value || '17:30',
    cooldown_minutes: Number(document.getElementById('lc-set-cooldown').value || 60),
    response_time_label: document.getElementById('lc-set-resplabel').value.trim(),
    in_hours_enabled: document.getElementById('lc-set-in-enabled').checked,
    in_hours_message: document.getElementById('lc-set-in-msg').value.trim(),
    ooh_enabled: document.getElementById('lc-set-ooh-enabled').checked,
    ooh_message: document.getElementById('lc-set-ooh-msg').value.trim()
  };

  try {
    const res = await apiFetch('/api/livechat/settings', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    if (res.ok) {
      closeModal('modal-livechat-settings');
      showToast('Live Chat working hours & auto-reply saved.');
    } else {
      const d = await res.json().catch(() => ({}));
      showToast(d.detail || 'Failed to save Live Chat settings.', true);
    }
  } catch (err) {
    showToast('Failed to save Live Chat settings.', true);
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = 'Save Settings'; }
  }
}

function ensureLiveChatDrawerDom() {
  if (document.getElementById('livechat-drawer')) return;
  const emojiButtonsHtml = LC_EMOJIS.map(em =>
    `<button type="button" onclick="insertLiveChatEmoji('${em}')" class="p-1 text-base rounded hover:bg-slate-800">${em}</button>`
  ).join('');

  const el = document.createElement('div');
  el.id = 'livechat-drawer';
  el.className = 'fixed inset-y-0 right-0 w-full max-w-4xl bg-[#11151d] border-l border-slate-800 shadow-2xl z-50 flex flex-col hidden';
  el.innerHTML = `
    <div class="px-4 py-3 border-b border-slate-800 flex flex-wrap items-center justify-between gap-2 bg-[#151921]">
      <div class="flex items-center gap-2.5">
        <span class="w-2.5 h-2.5 rounded-full bg-sky-400 animate-pulse"></span>
        <h3 class="text-base font-bold text-white">🛟 Live Support Chat (Web, Windows & Mac)</h3>
      </div>
      <div class="flex flex-wrap items-center gap-1.5">
        <button onclick="openLiveChatSettingsModal()" class="px-2 py-1 text-xs rounded bg-slate-800 hover:bg-slate-700 text-amber-300 border border-slate-700 font-semibold">⏱ Hours & Auto-Reply</button>
        <button id="lc-sound-btn" onclick="toggleLiveChatSound()" class="px-2 py-1 text-xs rounded bg-sky-950 text-sky-300 border border-sky-700/60">🔔 Sound On</button>
        <button onclick="requestLiveChatDesktopNotify()" class="px-2 py-1 text-xs rounded bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700">🖥 Desktop Alerts</button>
        <button onclick="toggleLiveChatDrawer()" class="ml-1 px-2.5 py-1 text-sm text-slate-400 hover:text-white">✕</button>
      </div>
    </div>

    <div class="flex-1 flex min-h-0 overflow-hidden">
      <div class="w-64 sm:w-72 shrink-0 border-r border-slate-800 flex flex-col bg-[#0e1219]">
        <div class="p-2.5 border-b border-slate-800 space-y-2">
          <input id="lc-search" oninput="renderLiveChatList()" placeholder="Search visitor, device..." class="w-full bg-slate-900 border border-slate-700 rounded px-2.5 py-1.5 text-xs text-white">
          <div class="flex gap-1 text-[11px]">
            <button id="lc-flt-open" onclick="setLiveChatFilter('open')" class="flex-1 py-1 rounded bg-sky-600 text-white font-semibold">Open</button>
            <button id="lc-flt-all" onclick="setLiveChatFilter('all')" class="flex-1 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-200">All Chats</button>
          </div>
        </div>
        <div id="lc-session-list" class="flex-1 overflow-y-auto"></div>
      </div>

      <div class="flex-1 flex flex-col min-w-0 bg-[#0b0e14] relative">
        <div class="px-4 py-2.5 border-b border-slate-800 flex flex-wrap items-center justify-between gap-2 bg-[#131720]">
          <div class="min-w-0">
            <div id="lc-active-name" class="font-bold text-white text-sm truncate">Select a live chat</div>
            <div id="lc-active-meta" class="text-[11px] text-slate-400 truncate">-</div>
          </div>
          <div class="flex flex-wrap items-center gap-1.5 text-xs">
            <a id="lc-rustdesk-btn" href="#" class="hidden px-2 py-1 rounded bg-amber-600/20 text-amber-300 border border-amber-500/40 hover:bg-amber-600 hover:text-white font-semibold">⚡ RustDesk</a>
            <button onclick="createWhmcsTicketFromLiveChat()" class="px-2 py-1 rounded bg-blue-600/20 text-blue-300 border border-blue-500/40 hover:bg-blue-600 hover:text-white">🎫 Ticket</button>
            <button id="lc-toggle-status-btn" onclick="toggleLiveChatSessionStatus()" class="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700">Close</button>
            <button onclick="deleteLiveChatSession()" class="px-2 py-1 rounded bg-rose-950/70 hover:bg-rose-700 text-rose-300 border border-rose-800/50">🗑</button>
          </div>
        </div>

        <div id="lc-thread-body" class="flex-1 overflow-y-auto p-4 space-y-2.5"></div>

        <div id="lc-emoji-pop" class="hidden absolute bottom-16 left-3 w-64 bg-[#151921] border border-slate-700 rounded-lg p-2 shadow-2xl z-30 grid grid-cols-6 gap-1">
          ${emojiButtonsHtml}
        </div>

        <form onsubmit="sendLiveChatReply(event)" class="p-3 border-t border-slate-800 bg-[#151921] flex items-center gap-2">
          <input type="file" id="lc-file-input" onchange="handleLiveChatFileUpload(event)" class="hidden">
          <button type="button" onclick="document.getElementById('lc-file-input').click()" title="Attach screenshot or file" class="px-2.5 py-2 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 text-xs">📎</button>
          <button type="button" onclick="toggleLiveChatEmojiPicker(event)" title="Insert emoji" class="px-2.5 py-2 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 text-xs">😊</button>
          <textarea id="lc-msg-input" rows="1" onkeydown="handleLiveChatKeydown(event)" onpaste="handleLiveChatPaste(event)" placeholder="Type reply or paste screenshot (Ctrl+V)..." class="flex-1 bg-slate-900 border border-slate-700 rounded px-3 py-2 text-xs text-white resize-none"></textarea>
          <button type="submit" id="lc-send-btn" class="px-4 py-2 bg-sky-600 hover:bg-sky-500 text-white text-xs font-semibold rounded">Send ➤</button>
        </form>
      </div>
    </div>
  `;
  document.body.appendChild(el);
}

function updateLiveChatBadges() {
  const unread = Number(LC_STATE.total_unread || 0);
  ['nav-count-livechat', 'hdr-count-livechat'].forEach(id => {
    const el = document.getElementById(id);
    if (!el) return;
    el.textContent = String(unread);
    if (unread > 0) {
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

  const waUnread = Number((typeof WA_STATE !== 'undefined' && WA_STATE.total_unread) || 0);
  const totalUnread = unread + waUnread;
  const brandTitle = (window.PORTAL_BRAND && window.PORTAL_BRAND.app_name) || 'Unified Operations Portal';
  document.title = totalUnread > 0 ? `(${totalUnread}) ${brandTitle}` : brandTitle;
}

async function requestLiveChatDesktopNotify() {
  unlockLiveChatAudio();
  if (!('Notification' in window)) return showToast('Desktop notifications not supported.', true);
  if (Notification.permission === 'denied') {
    return showToast('Notifications blocked for this site. Allow them via the address bar padlock.', true);
  }
  const perm = Notification.permission === 'granted' ? 'granted' : await Notification.requestPermission();
  if (perm === 'granted') {
    playLiveChatChime(true);
    new Notification((window.PORTAL_BRAND && window.PORTAL_BRAND.support_name) || 'Live Support', {
      body: 'Live Chat desktop & sound alerts are active.',
      icon: '/livechat-icon.png',
      tag: `lc-test-${Date.now()}`,
      renotify: true
    });
    showToast('Live Chat alerts active (test sent).');
  }
}

function fireLiveChatNotification(msg) {
  if (!('Notification' in window) || Notification.permission !== 'granted') return;
  try {
    const srcTag = msg.device_name ? ` (${msg.device_name})` : (msg.source === 'website' ? ' (Website)' : '');
    const preview = msg.body || (msg.media_orig_name ? `📎 ${msg.media_orig_name}` : 'New support message');
    const n = new Notification(`Live Chat: ${msg.sender_name || 'Customer'}${srcTag}`, {
      body: preview,
      icon: '/livechat-icon.png',
      tag: `lc-msg-${msg.id || Date.now()}`,
      renotify: true,
      requireInteraction: true
    });
    n.onclick = () => {
      window.focus();
      openLiveChatDrawer(msg.session_id);
      n.close();
    };
  } catch (e) {}
}

async function pollLiveChatSync() {
  const mainApp = document.getElementById('main-app');
  if (!mainApp || mainApp.classList.contains('hidden')) return;
  if (LC_SYNC_IN_FLIGHT) return;
  LC_SYNC_IN_FLIGHT = true;

  try {
    const res = await apiFetch('/api/livechat/sync');
    if (!res.ok) return;
    const data = await res.json();
    LC_STATE = data;
    updateLiveChatBadges();

    const recent = Array.isArray(data.recent_inbound) ? data.recent_inbound : [];
    let newMsgs = [];
    if (!LC_INITIALIZED) {
      recent.forEach(m => { if (m && m.id) LC_SEEN_INBOUND_IDS.add(Number(m.id)); });
      LC_INITIALIZED = true;
    } else {
      newMsgs = recent.filter(m => m && m.id && !LC_SEEN_INBOUND_IDS.has(Number(m.id)));
      newMsgs.forEach(m => LC_SEEN_INBOUND_IDS.add(Number(m.id)));
    }

    const drawer = document.getElementById('livechat-drawer');
    if (drawer && !drawer.classList.contains('hidden')) {
      renderLiveChatList();
    }

    if (newMsgs.length > 0) {
      const latest = newMsgs[newMsgs.length - 1];
      const snippet = latest.body || (latest.media_orig_name ? `📎 ${latest.media_orig_name}` : 'Attachment');
      playLiveChatChime(false);
      fireLiveChatNotification(latest);
      showToast(`🛟 Live Chat from ${latest.sender_name || 'Customer'}: ${snippet.slice(0, 70)}`);

      const isLcOpen = drawer && !drawer.classList.contains('hidden');
      if (isLcOpen && LC_ACTIVE_SESSION_ID && newMsgs.some(m => String(m.session_id) === String(LC_ACTIVE_SESSION_ID))) {
        await selectLiveChatSession(LC_ACTIVE_SESSION_ID, true);
      }
    }
  } catch (e) {
  } finally {
    LC_SYNC_IN_FLIGHT = false;
  }
}

function toggleLiveChatDrawer(sessionId = null) {
  unlockLiveChatAudio();
  ensureLiveChatDrawerDom();
  const drawer = document.getElementById('livechat-drawer');
  const opening = drawer.classList.contains('hidden');
  drawer.classList.toggle('hidden', !opening);
  if (!opening) {
    LC_ACTIVE_SESSION_ID = null;
  }
  updateLiveChatSoundButton();
  if (opening) {
    renderLiveChatList();
    if (sessionId) {
      selectLiveChatSession(sessionId);
    } else if (LC_ACTIVE_SESSION_ID) {
      selectLiveChatSession(LC_ACTIVE_SESSION_ID);
    } else if (LC_STATE.sessions && LC_STATE.sessions.length > 0) {
      selectLiveChatSession(LC_STATE.sessions[0].session_id);
    }
  }
}

function openLiveChatDrawer(sessionId = null) {
  unlockLiveChatAudio();
  ensureLiveChatDrawerDom();
  document.getElementById('livechat-drawer').classList.remove('hidden');
  updateLiveChatSoundButton();
  renderLiveChatList();
  if (sessionId) selectLiveChatSession(sessionId);
}

function setLiveChatFilter(mode) {
  LC_FILTER = mode;
  const openBtn = document.getElementById('lc-flt-open');
  const allBtn = document.getElementById('lc-flt-all');
  if (openBtn) openBtn.className = mode === 'open' ? 'flex-1 py-1 rounded bg-sky-600 text-white font-semibold' : 'flex-1 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-200';
  if (allBtn) allBtn.className = mode === 'all' ? 'flex-1 py-1 rounded bg-sky-600 text-white font-semibold' : 'flex-1 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-200';
  renderLiveChatList();
}

function liveChatSourceBadge(src) {
  if (src === 'windows') return '🪟 Win';
  if (src === 'macos') return '🍎 Mac';
  return '🌐 Web';
}

function renderLiveChatList() {
  const listEl = document.getElementById('lc-session-list');
  if (!listEl) return;
  const prevScroll = listEl.scrollTop;
  const q = (document.getElementById('lc-search')?.value || '').trim().toLowerCase();

  const items = (LC_STATE.sessions || []).filter(s => {
    if (LC_FILTER === 'open' && s.status !== 'open') return false;
    if (!q) return true;
    return `${s.visitor_name || ''} ${s.visitor_email || ''} ${s.device_name || ''} ${s.last_message || ''}`.toLowerCase().includes(q);
  });

  if (!items.length) {
    listEl.innerHTML = `<div class="p-4 text-xs text-slate-500 text-center">No ${LC_FILTER === 'open' ? 'open ' : ''}live chats yet.</div>`;
    return;
  }

  listEl.innerHTML = items.map(s => {
    const active = String(LC_ACTIVE_SESSION_ID) === String(s.session_id);
    const unread = Number(s.unread_count || 0);
    const ts = s.last_ts ? new Date(s.last_ts * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : '';
    const encId = safeJsArg(s.session_id);

    return `
      <div onclick="selectLiveChatSession(decodeURIComponent('${encId}'))" class="p-3 cursor-pointer border-b border-slate-800/70 transition ${active ? 'bg-sky-950/40 border-l-4 border-l-sky-400' : 'hover:bg-slate-800/60'}">
        <div class="flex items-center justify-between gap-1">
          <span class="font-semibold text-white text-xs truncate">${escapeHtml(s.visitor_name || 'Visitor')}</span>
          <span class="text-[10px] text-slate-500 shrink-0">${escapeHtml(ts)}</span>
        </div>
        <div class="flex items-center justify-between gap-1 mt-0.5">
          <span class="text-[10px] text-sky-400 truncate">${liveChatSourceBadge(s.source)}${s.device_name ? ` • ${escapeHtml(s.device_name)}` : ''}</span>
          ${s.status === 'closed' ? '<span class="text-[9px] px-1 rounded bg-slate-800 text-slate-400">Closed</span>' : ''}
        </div>
        <div class="flex items-center justify-between gap-1 mt-1">
          <span class="text-[11px] text-slate-400 truncate">${escapeHtml(s.last_message || '(Started chat)')}</span>
          ${unread > 0 ? `<span class="px-1.5 rounded-full bg-sky-400 text-slate-950 font-bold text-[10px] shrink-0">${unread}</span>` : ''}
        </div>
      </div>
    `;
  }).join('');
  listEl.scrollTop = prevScroll;
}

async function selectLiveChatSession(sessionId, silent = false) {
  const seq = ++LC_REQ_SEQ;
  LC_ACTIVE_SESSION_ID = String(sessionId);

  const localSess = (LC_STATE.sessions || []).find(s => String(s.session_id) === LC_ACTIVE_SESSION_ID);
  if (localSess && Number(localSess.unread_count || 0) > 0) {
    LC_STATE.total_unread = Math.max(0, Number(LC_STATE.total_unread || 0) - Number(localSess.unread_count || 0));
    localSess.unread_count = 0;
    updateLiveChatBadges();
  }
  renderLiveChatList();

  const bodyEl = document.getElementById('lc-thread-body');
  if (!silent && bodyEl) {
    bodyEl.innerHTML = `<div class="text-center text-xs text-slate-500 py-8">Loading messages...</div>`;
  }

  const res = await apiFetch(`/api/livechat/sessions/${encodeURIComponent(LC_ACTIVE_SESSION_ID)}/messages`);
  if (!res.ok) return;
  const data = await res.json();
  if (seq !== LC_REQ_SEQ) return;

  LC_ACTIVE_SESSION = data.session;
  LC_ACTIVE_MESSAGES = data.messages || [];

  LC_ACTIVE_MESSAGES.forEach(m => {
    if (m && m.direction === 'in' && m.id) LC_SEEN_INBOUND_IDS.add(Number(m.id));
  });

  const s = LC_ACTIVE_SESSION;
  document.getElementById('lc-active-name').textContent = s.visitor_name || 'Visitor';
  const metaParts = [liveChatSourceBadge(s.source)];
  if (s.visitor_email) metaParts.push(s.visitor_email);
  if (s.device_name) metaParts.push(`Device: ${s.device_name}`);
  if (s.os_user) metaParts.push(`User: ${s.os_user}`);
  if (s.rustdesk_id) metaParts.push(`RD: ${s.rustdesk_id}`);
  if (s.page_url) metaParts.push(s.page_url);
  document.getElementById('lc-active-meta').textContent = metaParts.join(' • ');

  const rdBtn = document.getElementById('lc-rustdesk-btn');
  if (rdBtn) {
    if (s.rustdesk_id) {
      rdBtn.href = `rustdesk://${encodeURIComponent(s.rustdesk_id)}`;
      rdBtn.classList.remove('hidden');
    } else {
      rdBtn.classList.add('hidden');
    }
  }

  const stBtn = document.getElementById('lc-toggle-status-btn');
  if (stBtn) stBtn.textContent = s.status === 'closed' ? 'Reopen' : 'Close';

  renderLiveChatMessages();
}

function renderLiveChatMessages() {
  const el = document.getElementById('lc-thread-body');
  if (!el) return;
  if (!LC_ACTIVE_MESSAGES.length) {
    el.innerHTML = `<div class="text-center text-xs text-slate-500 py-8">No messages yet.</div>`;
    return;
  }

  el.innerHTML = LC_ACTIVE_MESSAGES.map(m => {
    const isOut = m.direction === 'out';
    const isAuto = isOut && String(m.sender_name || '').endsWith('Auto-Reply');
    const ts = m.ts ? new Date(m.ts * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : '';
    let mediaHtml = '';
    if (m.media_file) {
      const mUrl = `/api/livechat/media/${encodeURIComponent(m.media_file)}`;
      const mime = (m.media_mime || '').toLowerCase();
      if (mime.startsWith('image/') && !mime.includes('svg')) {
        mediaHtml = `<a href="${mUrl}" target="_blank" rel="noopener noreferrer" class="block mb-1.5"><img src="${mUrl}" loading="lazy" alt="${escapeHtml(m.media_orig_name || 'Screenshot')}" class="max-h-60 max-w-full rounded border border-slate-700 object-contain bg-slate-950/60"></a>`;
      } else {
        mediaHtml = `<a href="${mUrl}" target="_blank" rel="noopener noreferrer" class="flex items-center gap-2 px-2.5 py-1.5 mb-1.5 rounded bg-slate-950/70 border border-slate-700 text-sky-300 hover:underline text-[11px]">📎 ${escapeHtml(m.media_orig_name || m.media_file)} ↗</a>`;
      }
    }
    const bodyHtml = m.body ? `<div class="whitespace-pre-wrap break-words leading-relaxed">${escapeHtml(m.body)}</div>` : '';
    const bubbleClass = isAuto
      ? 'bg-amber-950/40 border border-amber-700/50 text-amber-100'
      : (isOut ? 'bg-sky-900/50 border border-sky-700/50 text-white' : 'bg-slate-800/90 border border-slate-700/70 text-slate-100');
    const labelHtml = isAuto
      ? `<span class="text-amber-300">🤖 Auto-Reply</span>`
      : (isOut ? `<span class="text-sky-300">Staff: ${escapeHtml(m.sender_name || 'Admin')}</span>` : `<span class="text-emerald-300">${escapeHtml(m.sender_name || 'Customer')}</span>`);

    return `
      <div class="flex ${isOut ? 'justify-end' : 'justify-start'}">
        <div class="max-w-[80%] rounded-lg px-3 py-2 text-xs shadow ${bubbleClass}">
          <div class="text-[10px] font-semibold mb-0.5">${labelHtml}</div>
          ${mediaHtml}
          ${bodyHtml}
          <div class="text-right text-[9px] text-slate-400 mt-1">${escapeHtml(ts)}</div>
        </div>
      </div>
    `;
  }).join('');
  el.scrollTop = el.scrollHeight;
}

async function uploadLiveChatStaffFile(file) {
  if (!file || !LC_ACTIVE_SESSION_ID) return showToast('Select a live chat first.', true);
  if (file.size > 15 * 1024 * 1024) return showToast('Max file size is 15 MB.', true);

  const inp = document.getElementById('lc-msg-input');
  const btn = document.getElementById('lc-send-btn');
  const caption = inp?.value.trim() || '';
  const fname = file.name || `screenshot-${Date.now()}.png`;
  if (btn) { btn.disabled = true; btn.textContent = 'Uploading...'; }

  try {
    const dataUrl = await new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result);
      reader.onerror = reject;
      reader.readAsDataURL(file);
    });
    const res = await apiFetch(`/api/livechat/sessions/${encodeURIComponent(LC_ACTIVE_SESSION_ID)}/reply-media`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        filename: fname,
        mime_type: file.type || 'application/octet-stream',
        data_base64: dataUrl,
        caption
      })
    });
    if (res.ok) {
      if (inp) inp.value = '';
      showToast('Attachment sent to client.');
      await selectLiveChatSession(LC_ACTIVE_SESSION_ID, true);
      await pollLiveChatSync();
    } else {
      const d = await res.json().catch(() => ({}));
      showToast(d.detail || 'Failed to upload attachment.', true);
    }
  } catch (err) {
    showToast('Failed to upload attachment.', true);
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = 'Send ➤'; }
  }
}

function handleLiveChatFileUpload(e) {
  const file = e.target.files?.[0];
  e.target.value = '';
  if (file) uploadLiveChatStaffFile(file);
}

function handleLiveChatPaste(e) {
  const items = e.clipboardData?.items;
  if (!items) return;
  for (let i = 0; i < items.length; i++) {
    if (items[i].kind === 'file') {
      const file = items[i].getAsFile();
      if (file) {
        e.preventDefault();
        uploadLiveChatStaffFile(file);
        return;
      }
    }
  }
}

async function sendLiveChatReply(e) {
  e.preventDefault();
  if (!LC_ACTIVE_SESSION_ID) return showToast('Select a live chat first.', true);
  const inp = document.getElementById('lc-msg-input');
  const body = inp.value.trim();
  if (!body) return;
  inp.value = '';

  const res = await apiFetch(`/api/livechat/sessions/${encodeURIComponent(LC_ACTIVE_SESSION_ID)}/reply`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ body })
  });
  if (res.ok) {
    await selectLiveChatSession(LC_ACTIVE_SESSION_ID, true);
    await pollLiveChatSync();
  } else {
    inp.value = body;
    showToast('Failed to send reply.', true);
  }
}

function handleLiveChatKeydown(e) {
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault();
    sendLiveChatReply(e);
  }
}

async function toggleLiveChatSessionStatus() {
  if (!LC_ACTIVE_SESSION_ID || !LC_ACTIVE_SESSION) return;
  const nextStatus = LC_ACTIVE_SESSION.status === 'closed' ? 'open' : 'closed';
  const res = await apiFetch(`/api/livechat/sessions/${encodeURIComponent(LC_ACTIVE_SESSION_ID)}/meta`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ status: nextStatus })
  });
  if (res.ok) {
    showToast(`Live chat marked ${nextStatus}.`);
    await selectLiveChatSession(LC_ACTIVE_SESSION_ID, true);
    await pollLiveChatSync();
  }
}

async function deleteLiveChatSession() {
  if (!LC_ACTIVE_SESSION_ID) return;
  if (!confirm('Delete this live chat transcript?')) return;
  const res = await apiFetch(`/api/livechat/sessions/${encodeURIComponent(LC_ACTIVE_SESSION_ID)}`, { method: 'DELETE' });
  if (res.ok) {
    LC_ACTIVE_SESSION_ID = null;
    LC_ACTIVE_SESSION = null;
    LC_ACTIVE_MESSAGES = [];
    document.getElementById('lc-active-name').textContent = 'Select a live chat';
    document.getElementById('lc-active-meta').textContent = '-';
    document.getElementById('lc-thread-body').innerHTML = '';
    showToast('Live chat deleted.');
    await pollLiveChatSync();
  }
}

async function createWhmcsTicketFromLiveChat() {
  if (!LC_ACTIVE_SESSION) return showToast('Select a live chat first.', true);
  if (typeof openWhmcsHub !== 'function') return showToast('WHMCS Hub not loaded.', true);

  const s = LC_ACTIVE_SESSION;
  await openWhmcsHub('create');

  const lines = LC_ACTIVE_MESSAGES.map(m => {
    const dt = m.ts ? new Date(m.ts * 1000).toLocaleString([], { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' }) : '';
    const who = m.direction === 'out' ? `Staff (${m.sender_name || 'Admin'})` : (m.sender_name || s.visitor_name || 'Customer');
    const att = m.media_orig_name ? `[Attachment: ${m.media_orig_name}] ` : '';
    return `[${dt}] ${who}: ${att}${m.body || ''}`.trim();
  });

  const infoLines = [
    `Logged from Monster IT Live Support (${(s.source || 'website').toUpperCase()})`,
    `Name: ${s.visitor_name || 'Unknown'}`
  ];
  if (s.visitor_email) infoLines.push(`Email: ${s.visitor_email}`);
  if (s.device_name) infoLines.push(`Device: ${s.device_name} (User: ${s.os_user || '-'})`);
  if (s.rustdesk_id) infoLines.push(`RustDesk ID: ${s.rustdesk_id}`);
  if (s.page_url) infoLines.push(`Page: ${s.page_url}`);

  const nameEl = document.getElementById('wt-name');
  const emailEl = document.getElementById('wt-email');
  const subjEl = document.getElementById('wt-subject');
  const msgEl = document.getElementById('wt-msg');
  const lookupEl = document.getElementById('wt-client-lookup');

  if (nameEl) nameEl.value = s.visitor_name || '';
  if (emailEl && s.visitor_email) emailEl.value = s.visitor_email;
  if (subjEl) subjEl.value = `Live Chat Support: ${s.visitor_name || s.device_name || 'Customer'}`;
  if (msgEl) msgEl.value = `${infoLines.join('\n')}\n\n--- Live Chat Transcript ---\n${lines.join('\n')}`;
  if (lookupEl && (s.visitor_email || s.visitor_name)) {
    lookupEl.value = s.visitor_email || s.visitor_name;
    if (typeof searchWhmcsClientsForCreate === 'function') searchWhmcsClientsForCreate(lookupEl.value);
  }
}

setTimeout(pollLiveChatSync, 2500);
setInterval(pollLiveChatSync, 5000);
