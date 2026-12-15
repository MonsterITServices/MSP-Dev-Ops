(function () {
  window.MONSTER_SOUNDS_ACTIVE = true;

  const LCARS_STORAGE_KEY = 'monster_lcars_voice_v1';
  const BUILTIN_SOUNDS = [
    { id: 'builtin:alert_pulse', name: 'Built-in: Urgent Double Pulse (Tickets)' },
    { id: 'builtin:whatsapp_drop', name: 'Built-in: Crisp Double Drop (WhatsApp)' },
    { id: 'builtin:ding_dong', name: 'Built-in: Two-Note Doorbell (New Chat)' },
    { id: 'builtin:pop_bubble', name: 'Built-in: Soft Pop Bubble (Chat Reply)' },
    { id: 'builtin:chime_triad', name: 'Built-in: Classic Tri-Tone Chime' },
    { id: 'builtin:sonar_ping', name: 'Built-in: Sonar Ping' },
    { id: 'builtin:success_fanfare', name: 'Built-in: Rising Arpeggio' },
  ];

  const EVENT_META = [
    { key: 'ticket_new', icon: '🎫', title: 'New Ticket Incoming', desc: 'Plays when a new support ticket arrives in the queue.' },
    { key: 'whatsapp_msg', icon: '💬', title: 'New WhatsApp Message', desc: 'Plays when an inbound WhatsApp message appears.' },
    { key: 'livechat_new', icon: '🟢', title: 'New Live Chat Started', desc: 'Plays when a client opens a new Live Chat session.' },
    { key: 'livechat_reply', icon: '💭', title: 'New Live Chat Reply', desc: 'Plays when a visitor sends a message in an active Live Chat.' },
    { key: 'website_down', icon: '🚨', title: 'Website Down Alert', desc: 'Plays alongside the Star Trek computer voice when a site goes down.' },
  ];

  let SOUND_CFG = {
    master_enabled: true,
    master_volume: 0.85,
    events: {
      ticket_new: { enabled: true, sound: 'builtin:alert_pulse', volume: 0.9 },
      whatsapp_msg: { enabled: true, sound: 'builtin:whatsapp_drop', volume: 0.85 },
      livechat_new: { enabled: true, sound: 'builtin:ding_dong', volume: 0.9 },
      livechat_reply: { enabled: true, sound: 'builtin:pop_bubble', volume: 0.8 },
      website_down: { enabled: true, sound: 'builtin:alert_pulse', volume: 0.95 },
    },
  };
  let GLOBAL_OVERRIDE_ACTIVE = false;
  let CAN_MANAGE_GLOBAL = false;
  let CURRENT_SND_USER = '';
  let SOUND_REPO = [];
  let SHOW_BUILTIN_PRESETS = false;

  function loadLcarsPrefs() {
    try {
      const raw = localStorage.getItem(LCARS_STORAGE_KEY);
      if (raw) {
        const parsed = JSON.parse(raw);
        return {
          enabled: parsed.enabled !== undefined ? Boolean(parsed.enabled) : true,
          repeat_sec: Number(parsed.repeat_sec ?? 60),
        };
      }
    } catch (e) {}
    return { enabled: true, repeat_sec: 60 };
  }

  let LCARS_PREFS = loadLcarsPrefs();
  function saveLcarsPrefs() {
    try {
      localStorage.setItem(LCARS_STORAGE_KEY, JSON.stringify(LCARS_PREFS));
    } catch (e) {}
  }

  let AUDIO_CTX = null;
  let ACTIVE_AUDIO_EL = null;
  let WATERMARKS = null;
  let KNOWN_UNSILENCED_DOWN_IDS = null;
  let LAST_LCARS_SPOKEN_TS = 0;
  let POLL_TIMER = null;

  function ensureAudioContext() {
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (!Ctx) return null;
    if (!AUDIO_CTX) AUDIO_CTX = new Ctx();
    if (AUDIO_CTX.state === 'suspended') {
      AUDIO_CTX.resume().catch(() => {});
    }
    return AUDIO_CTX;
  }

  function unlockBrowserAudio() {
    const ctx = ensureAudioContext();
    if (ctx) {
      try {
        const buf = ctx.createBuffer(1, 1, 22050);
        const src = ctx.createBufferSource();
        src.buffer = buf;
        src.connect(ctx.destination);
        src.start(0);
      } catch (e) {}
    }
    if ('speechSynthesis' in window) {
      try { window.speechSynthesis.getVoices(); } catch (e) {}
    }
    updateHeaderSoundBadge();
  }

  ['pointerdown', 'keydown', 'touchstart'].forEach(evName => {
    document.addEventListener(evName, unlockBrowserAudio, { passive: true });
  });

  function playSynthPreset(presetId, gainLevel) {
    const ctx = ensureAudioContext();
    if (!ctx) return;
    const now = ctx.currentTime + 0.015;
    const vol = Math.max(0.01, Math.min(1.0, gainLevel));

    function tone(freq, startOffset, duration, type = 'triangle', peakMult = 0.45) {
      const osc = ctx.createOscillator();
      const g = ctx.createGain();
      osc.type = type;
      osc.frequency.setValueAtTime(freq, now + startOffset);
      g.gain.setValueAtTime(0.0008, now + startOffset);
      g.gain.exponentialRampToValueAtTime(Math.max(0.002, vol * peakMult), now + startOffset + 0.018);
      g.gain.exponentialRampToValueAtTime(0.0001, now + startOffset + duration);
      osc.connect(g);
      g.connect(ctx.destination);
      osc.start(now + startOffset);
      osc.stop(now + startOffset + duration + 0.02);
    }

    switch (presetId) {
      case 'builtin:alert_pulse':
        tone(880, 0.0, 0.14, 'sawtooth', 0.32);
        tone(1174.66, 0.16, 0.24, 'triangle', 0.5);
        tone(1174.66, 0.42, 0.28, 'triangle', 0.5);
        break;
      case 'builtin:whatsapp_drop':
        tone(987.77, 0.0, 0.13, 'sine', 0.5);
        tone(1318.51, 0.11, 0.26, 'sine', 0.55);
        break;
      case 'builtin:ding_dong':
        tone(783.99, 0.0, 0.34, 'triangle', 0.52);
        tone(659.25, 0.26, 0.48, 'triangle', 0.52);
        break;
      case 'builtin:pop_bubble':
        tone(587.33, 0.0, 0.09, 'sine', 0.48);
        tone(880.0, 0.07, 0.16, 'sine', 0.48);
        break;
      case 'builtin:sonar_ping':
        tone(1396.91, 0.0, 0.55, 'sine', 0.5);
        break;
      case 'builtin:success_fanfare':
        tone(523.25, 0.0, 0.16, 'triangle', 0.45);
        tone(659.25, 0.11, 0.16, 'triangle', 0.45);
        tone(783.99, 0.22, 0.18, 'triangle', 0.48);
        tone(1046.5, 0.33, 0.36, 'triangle', 0.55);
        break;
      case 'builtin:chime_triad':
      default:
        tone(1046.5, 0.0, 0.24, 'triangle', 0.45);
        tone(1318.51, 0.12, 0.24, 'triangle', 0.45);
        tone(1567.98, 0.24, 0.36, 'triangle', 0.5);
        break;
    }
  }

  function playSoundSpec(soundSpec, effectiveVolume = 0.85) {
    if (!soundSpec || soundSpec === 'builtin:none') return;
    const vol = Math.max(0.0, Math.min(1.0, Number(effectiveVolume) || 0.85));
    if (vol <= 0.005) return;

    if (soundSpec.startsWith('custom:')) {
      const fname = soundSpec.slice('custom:'.length);
      if (!fname) return;
      try {
        if (ACTIVE_AUDIO_EL) {
          ACTIVE_AUDIO_EL.pause();
          ACTIVE_AUDIO_EL.currentTime = 0;
        }
        const audio = new Audio(`/api/sounds/file/${encodeURIComponent(fname)}?t=${Date.now()}`);
        audio.volume = vol;
        ACTIVE_AUDIO_EL = audio;
        const p = audio.play();
        if (p && typeof p.catch === 'function') {
          p.catch(() => {});
        }
      } catch (e) {}
      return;
    }

    playSynthPreset(soundSpec, vol);
  }

  window.playMonsterSound = function (eventKey, forcePreview = false) {
    const ev = SOUND_CFG.events?.[eventKey];
    if (!ev) return;
    if (!forcePreview && (!SOUND_CFG.master_enabled || !ev.enabled)) return;
    const combinedVol = (Number(SOUND_CFG.master_volume ?? 0.85)) * (Number(ev.volume ?? 0.85));
    playSoundSpec(ev.sound, forcePreview ? Math.max(0.35, combinedVol) : combinedVol);
  };

  // --- STAR TREK LCARS COMPUTER VOICE ENGINE ---
  function playLcarsComputerChirp(gainLevel = 0.85) {
    const ctx = ensureAudioContext();
    if (!ctx) return;
    const now = ctx.currentTime + 0.015;
    const vol = Math.max(0.05, Math.min(1.0, gainLevel));

    function blip(freq, offset, dur) {
      const osc = ctx.createOscillator();
      const g = ctx.createGain();
      osc.type = 'sine';
      osc.frequency.setValueAtTime(freq, now + offset);
      g.gain.setValueAtTime(0.0008, now + offset);
      g.gain.exponentialRampToValueAtTime(vol * 0.42, now + offset + 0.012);
      g.gain.exponentialRampToValueAtTime(0.0001, now + offset + dur);
      osc.connect(g);
      g.connect(ctx.destination);
      osc.start(now + offset);
      osc.stop(now + offset + dur + 0.015);
    }

    blip(1318.51, 0.00, 0.08);
    blip(1760.00, 0.09, 0.11);
    blip(1318.51, 0.25, 0.08);
    blip(1975.53, 0.34, 0.14);
  }

  function pickStarTrekVoice() {
    if (!('speechSynthesis' in window)) return null;
    const voices = window.speechSynthesis.getVoices() || [];
    if (!voices.length) return null;

    const preferredNames = [
      'Google UK English Female',
      'Microsoft Sonia',
      'Microsoft Libby',
      'Samantha',
      'Microsoft Zira',
      'Google US English',
      'Karen',
      'Moira',
      'Victoria',
    ];
    for (const p of preferredNames) {
      const hit = voices.find(v => (v.name || '').includes(p));
      if (hit) return hit;
    }
    return (
      voices.find(v => /^en(-|_)/i.test(v.lang || '') && /female|woman|zira|sonia|libby|samantha/i.test(v.name || '')) ||
      voices.find(v => /^en(-|_)/i.test(v.lang || '')) ||
      voices[0]
    );
  }

  function formatSpokenSiteName(rawName) {
    let s = String(rawName || 'Monitored website').trim();
    s = s.replace(/^https?:\/\//i, '').replace(/^www\./i, '').replace(/\/+$/, '');
    s = s.replace(/[_-]+/g, ' ');
    return s || 'Monitored website';
  }

  window.stopStarTrekVoice = function () {
    if ('speechSynthesis' in window) {
      try { window.speechSynthesis.cancel(); } catch (e) {}
    }
  };

  window.announceStarTrekSiteDown = function (siteNames, forcePreview = false) {
    if (!forcePreview && (!SOUND_CFG.master_enabled || !LCARS_PREFS.enabled)) return;
    const names = (Array.isArray(siteNames) ? siteNames : [siteNames])
      .map(formatSpokenSiteName)
      .filter(Boolean);
    if (!names.length) return;

    const vol = Math.max(0.25, Math.min(1.0, Number(SOUND_CFG.master_volume ?? 0.85)));
    playLcarsComputerChirp(vol);

    if (!('speechSynthesis' in window)) return;
    window.stopStarTrekVoice();

    let text = '';
    if (names.length === 1) {
      text = `Warning. Website offline. ${names[0]} is not responding.`;
    } else if (names.length === 2) {
      text = `Warning. Multiple websites offline. ${names[0]}, and ${names[1]} are not responding.`;
    } else {
      text = `Warning. ${names.length} websites offline. ${names.slice(0, 3).join(', ')}, are not responding.`;
    }

    const utter = new SpeechSynthesisUtterance(text);
    const v = pickStarTrekVoice();
    if (v) utter.voice = v;
    utter.rate = 0.96;
    utter.pitch = 1.04;
    utter.volume = vol;

    setTimeout(() => {
      try {
        window.speechSynthesis.speak(utter);
      } catch (e) {}
    }, 460);
  };

  window.testStarTrekVoice = function () {
    unlockBrowserAudio();
    window.announceStarTrekSiteDown(['Monster IT Main Website'], true);
  };

  window.toggleLcarsVoiceEnabled = function (enabled) {
    LCARS_PREFS.enabled = Boolean(enabled);
    saveLcarsPrefs();
    if (!LCARS_PREFS.enabled) window.stopStarTrekVoice();
    syncUptimeVoiceControls();
  };

  window.setLcarsRepeatSeconds = function (sec) {
    LCARS_PREFS.repeat_sec = Math.max(0, Number(sec || 0));
    saveLcarsPrefs();
    syncUptimeVoiceControls();
  };

  function syncUptimeVoiceControls() {
    const chk1 = document.getElementById('lcars-voice-enabled-modal');
    const rep1 = document.getElementById('lcars-repeat-modal');
    if (chk1) chk1.checked = LCARS_PREFS.enabled;
    if (rep1) rep1.value = String(LCARS_PREFS.repeat_sec);

    const hdrBtn = document.getElementById('btn-uptime-lcars-toggle');
    if (hdrBtn) {
      hdrBtn.textContent = LCARS_PREFS.enabled ? '🖖 LCARS Voice: On' : '🖖 LCARS Voice: Off';
      hdrBtn.className = LCARS_PREFS.enabled
        ? 'px-2.5 py-1 text-xs font-semibold bg-amber-950/80 hover:bg-amber-800/80 text-amber-200 rounded border border-amber-700/60'
        : 'px-2.5 py-1 text-xs font-semibold bg-slate-900 hover:bg-slate-800 text-slate-400 rounded border border-slate-700';
    }
  }

  function renderLcarsAlertBanner(unsilencedSites) {
    let banner = document.getElementById('lcars-outage-banner');
    if (!unsilencedSites || !unsilencedSites.length) {
      if (banner) banner.remove();
      return;
    }

    if (!banner) {
      banner = document.createElement('div');
      banner.id = 'lcars-outage-banner';
      banner.className = 'mb-5 rounded-lg border-2 border-rose-500/90 bg-gradient-to-r from-rose-950/95 via-[#1b0f18] to-amber-950/80 p-3.5 shadow-2xl';
      const mainEl = document.querySelector('#main-app main');
      const headerEl = mainEl?.querySelector('header');
      if (headerEl && headerEl.parentElement) {
        headerEl.parentElement.insertBefore(banner, headerEl.nextSibling);
      } else if (mainEl) {
        mainEl.prepend(banner);
      }
    }

    const siteRows = unsilencedSites.map(s => `
      <div class="flex flex-wrap items-center justify-between gap-2 bg-slate-950/75 border border-rose-800/60 rounded px-3 py-2">
        <div class="min-w-0">
          <span class="font-bold text-white text-xs">🚨 ${escapeHtml(s.name)}</span>
          <span class="text-[11px] text-rose-300 font-mono ml-2">${escapeHtml(s.url)}</span>
          ${s.reason ? `<div class="text-[10px] text-rose-200/80 truncate">${escapeHtml(s.reason)}</div>` : ''}
        </div>
        <div class="flex items-center gap-1.5 shrink-0 text-[11px]">
          <button type="button" onclick="silenceUptimeSite(${Number(s.id)}, 60)" class="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-amber-200 border border-slate-700 font-semibold">💤 Snooze 1h</button>
          <button type="button" onclick="silenceUptimeSite(${Number(s.id)}, 0)" class="px-2.5 py-1 rounded bg-amber-600 hover:bg-amber-500 text-slate-950 font-bold">🔇 Silence Alert</button>
        </div>
      </div>
    `).join('');

    banner.innerHTML = `
      <div class="flex flex-wrap items-center justify-between gap-2 mb-2.5">
        <div class="flex items-center gap-2">
          <span class="px-2 py-0.5 rounded-full bg-amber-400 text-slate-950 font-extrabold text-[10px] tracking-wider uppercase animate-pulse">LCARS ALERT</span>
          <span class="font-bold text-white text-sm">${unsilencedSites.length} Website${unsilencedSites.length > 1 ? 's' : ''} Offline</span>
        </div>
        <div class="flex items-center gap-2 text-xs">
          <button type="button" onclick="announceStarTrekSiteDown(${escapeHtml(JSON.stringify(unsilencedSites.map(x => x.name)))}, true)" class="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-sky-300 border border-slate-700">🖖 Repeat Voice</button>
          <button type="button" onclick="silenceAllUptimeSites(0)" class="px-3 py-1 rounded bg-rose-600 hover:bg-rose-500 text-white font-bold">🔇 Silence All Down Alerts</button>
        </div>
      </div>
      <div class="space-y-1.5">${siteRows}</div>
    `;
  }

  window.silenceUptimeSite = async function (monitorId, durationMinutes = 0) {
    window.stopStarTrekVoice();
    const res = await apiFetch(`/api/uptime/monitors/${monitorId}/silence`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ duration_minutes: Number(durationMinutes) }),
    });
    if (res.ok) {
      const d = await res.json().catch(() => ({}));
      const msg = Number(durationMinutes) < 0
        ? `Unsilenced alerts for ${d.name || 'website'}.`
        : (Number(durationMinutes) > 0
          ? `Snoozed alerts for ${d.name || 'website'} for ${durationMinutes} mins.`
          : `Silenced alerts for ${d.name || 'website'} until it recovers.`);
      showToast(msg);
      await pollSoundEvents();
      if (typeof loadUptimeOverview === 'function') await loadUptimeOverview();
    }
  };

  window.silenceAllUptimeSites = async function (durationMinutes = 0) {
    window.stopStarTrekVoice();
    const res = await apiFetch('/api/uptime/silence-all', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ duration_minutes: Number(durationMinutes) }),
    });
    if (res.ok) {
      showToast('All current website down alerts silenced until recovery.');
      await pollSoundEvents();
      if (typeof loadUptimeOverview === 'function') await loadUptimeOverview();
    }
  };

  function updateHeaderSoundBadge() {
    const btn = document.getElementById('btn-sound-effects');
    if (!btn) return;
    const inDropdown = Boolean(btn.closest('#hdr-settings-menu'));
    if (inDropdown) {
      const statusTag = GLOBAL_OVERRIDE_ACTIVE
        ? '<span class="text-[10px] text-amber-400">Global</span>'
        : (SOUND_CFG.master_enabled
          ? '<span class="text-[10px] text-emerald-400">On</span>'
          : '<span class="text-[10px] text-slate-500">Off</span>');
      btn.innerHTML = `<span>${SOUND_CFG.master_enabled ? '🔊' : '🔇'} Sounds</span>${statusTag}`;
      btn.className = SOUND_CFG.master_enabled
        ? 'w-full text-left px-3.5 py-2 text-emerald-300 hover:bg-slate-800 flex items-center justify-between font-medium'
        : 'w-full text-left px-3.5 py-2 text-slate-400 hover:bg-slate-800 flex items-center justify-between font-medium';
      return;
    }
    if (!SOUND_CFG.master_enabled) {
      btn.textContent = '🔇 Sounds Off';
      btn.className = 'px-2.5 py-2 text-xs font-semibold bg-slate-800 hover:bg-slate-700 text-slate-400 rounded border border-slate-700';
    } else {
      btn.textContent = '🔊 Sounds';
      btn.className = 'px-2.5 py-2 text-xs font-semibold bg-emerald-950/70 hover:bg-emerald-800/80 text-emerald-200 rounded border border-emerald-700/60';
    }
  }

  function injectHeaderButton() {
    if (document.getElementById('btn-sound-effects')) {
      updateHeaderSoundBadge();
      return;
    }
    const headerBtns = document.querySelectorAll('header button');
    let anchor = null;
    for (const b of headerBtns) {
      const txt = (b.textContent || '').trim();
      if (txt.includes('Refresh All') || txt.includes('Branding') || txt.includes('Settings')) {
        anchor = b;
        break;
      }
    }
    const btn = document.createElement('button');
    btn.id = 'btn-sound-effects';
    btn.type = 'button';
    btn.onclick = () => window.openSoundsModal();
    if (anchor && anchor.parentElement) {
      anchor.parentElement.insertBefore(btn, anchor);
    }
    updateHeaderSoundBadge();
  }

  function ensureSoundsModalDom() {
    const toast = document.getElementById('toast');
    if (toast) toast.style.zIndex = '9999';
    if (document.getElementById('modal-sound-effects')) return;

    const modal = document.createElement('div');
    modal.id = 'modal-sound-effects';
    modal.className = 'fixed inset-0 modal-bg hidden items-center justify-center z-50 p-3 md:p-6';
    modal.innerHTML = `
      <div class="card max-w-4xl w-full h-[90vh] flex flex-col overflow-hidden shadow-2xl">
        <div class="p-4 border-b border-slate-800 flex flex-wrap items-center justify-between gap-2 bg-[#11151d]">
          <div>
            <h3 class="text-base font-bold text-white">🔊 Notification Sound Effects &amp; Custom Repository</h3>
            <div id="snd-modal-subtitle" class="text-[11px] text-slate-400 mt-0.5">Customize your personal alert sounds &amp; volumes, or preview sounds from the shared repository.</div>
          </div>
          <div class="flex flex-wrap items-center gap-2 text-xs">
            <button type="button" onclick="saveSoundConfig()" id="btn-snd-save" class="px-3 py-1.5 bg-emerald-600 hover:bg-emerald-500 text-white font-semibold rounded">Save My Sound Settings</button>
            <button type="button" onclick="closeModal('modal-sound-effects')" class="px-2 py-1 text-slate-400 hover:text-white text-sm">✕</button>
          </div>
        </div>

        <div class="flex-1 overflow-y-auto p-4 space-y-5 text-xs">
          <!-- STAFF NOTICE WHEN GLOBAL ADMIN OVERRIDE IS ACTIVE -->
          <div id="snd-staff-override-notice" class="hidden bg-amber-950/50 border border-amber-600/80 rounded-lg p-3.5 text-amber-200 flex items-center justify-between gap-3">
            <div>
              <div class="font-bold text-amber-300">🛡️ Global Admin Override Active</div>
              <div class="text-[11px] text-amber-100/90 mt-0.5">An administrator is currently enforcing global sound and volume settings across all staff. You can still preview all shared sounds below.</div>
            </div>
          </div>

          <!-- ADMIN GLOBAL OVERRIDE PANEL (FULL / MID ADMINS ONLY) -->
          <div id="snd-admin-override-box" class="hidden bg-indigo-950/35 border border-indigo-600/60 rounded-lg p-3.5 space-y-2.5">
            <div class="flex flex-wrap items-center justify-between gap-2">
              <label class="flex items-center gap-2.5 cursor-pointer font-bold text-indigo-200 text-xs">
                <input type="checkbox" id="snd-global-override-chk" class="rounded w-4 h-4">
                <span>🛡️ Global Admin Override (Enforce these sounds &amp; volumes for ALL staff)</span>
              </label>
              <div class="flex flex-wrap items-center gap-2">
                <button type="button" id="btn-snd-save-global" onclick="saveGlobalSoundConfig()" class="px-3 py-1.5 bg-indigo-600 hover:bg-indigo-500 text-white font-semibold rounded">Save Global Settings &amp; Override</button>
                <button type="button" onclick="resetAllStaffSounds()" class="px-2.5 py-1.5 bg-slate-800 hover:bg-slate-700 text-amber-300 border border-slate-700 rounded font-semibold">↻ Reset All Staff to Global</button>
              </div>
            </div>
            <div class="text-[11px] text-slate-300">
              When <strong>Global Admin Override</strong> is unchecked, each staff member can choose their own sounds and volume levels while your global settings act as the default template.
            </div>
          </div>

          <!-- MASTER CONTROLS -->
          <div class="bg-slate-900/90 border border-slate-800 rounded-lg p-3.5 flex flex-wrap items-center justify-between gap-4">
            <label class="flex items-center gap-2.5 cursor-pointer text-sm font-semibold text-white">
              <input type="checkbox" id="snd-master-enabled" class="rounded w-4 h-4">
              <span>Enable Portal Sound &amp; Voice Effects</span>
            </label>
            <div class="flex items-center gap-3 flex-1 min-w-[220px] max-w-sm">
              <span class="text-slate-400 whitespace-nowrap">Master Volume:</span>
              <input type="range" id="snd-master-vol" min="0" max="100" value="85" oninput="document.getElementById('snd-master-vol-lbl').textContent = this.value + '%'" class="flex-1">
              <span id="snd-master-vol-lbl" class="font-mono text-sky-300 w-10 text-right">85%</span>
            </div>
          </div>

          <!-- STAR TREK LCARS COMPUTER VOICE SETTINGS -->
          <div class="bg-amber-950/25 border border-amber-700/60 rounded-lg p-3.5 flex flex-wrap items-center justify-between gap-3">
            <div class="space-y-1">
              <label class="flex items-center gap-2 cursor-pointer font-bold text-amber-300 text-xs">
                <input type="checkbox" id="lcars-voice-enabled-modal" onchange="toggleLcarsVoiceEnabled(this.checked)" class="rounded w-4 h-4">
                <span>🖖 Star Trek LCARS Computer Voice (Announces Down Websites by Name)</span>
              </label>
              <div class="text-[11px] text-slate-300">Plays LCARS console chirps and speaks which site went offline until you click <strong>Silence</strong> or the site recovers.</div>
            </div>
            <div class="flex items-center gap-2">
              <select id="lcars-repeat-modal" onchange="setLcarsRepeatSeconds(this.value)" class="bg-slate-950 border border-slate-700 rounded px-2.5 py-1.5 text-white text-xs">
                <option value="0">Announce Once</option>
                <option value="45">Repeat Every 45s</option>
                <option value="60" selected>Repeat Every 60s</option>
                <option value="120">Repeat Every 2m</option>
              </select>
              <button type="button" onclick="testStarTrekVoice()" class="px-3 py-1.5 bg-amber-600 hover:bg-amber-500 text-slate-950 font-bold rounded">▶ Test Voice</button>
            </div>
          </div>

          <!-- PER-EVENT SOUND ASSIGNMENTS -->
          <div>
            <div class="flex flex-wrap items-center justify-between gap-2 mb-2">
              <h4 class="text-xs font-bold uppercase tracking-wider text-slate-400">Event Sound Triggers</h4>
              <label id="snd-show-builtins-wrap" class="flex items-center gap-1.5 text-[11px] text-slate-400 cursor-pointer">
                <input type="checkbox" id="snd-show-builtins" onchange="toggleShowBuiltinPresets(this.checked)" class="rounded">
                <span>Show built-in default presets when custom sound is chosen</span>
              </label>
            </div>
            <div id="snd-events-list" class="grid grid-cols-1 md:grid-cols-2 gap-3"></div>
          </div>

          <!-- SHARED CUSTOM SOUND REPOSITORY -->
          <div class="bg-slate-900/90 border border-indigo-800/50 rounded-lg p-4 space-y-3">
            <div class="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h4 class="text-sm font-bold text-indigo-300">📁 Shared Sound Repository (<span id="snd-repo-count">0</span> files)</h4>
                <div id="snd-repo-desc" class="text-[11px] text-slate-400">All uploaded sounds are visible to every staff member and appear in every trigger dropdown above.</div>
              </div>
              <div id="snd-repo-upload-controls">
                <input type="file" id="snd-repo-upload-input" multiple accept="audio/*,.mp3,.wav,.ogg,.m4a,.webm,.aac" class="hidden" onchange="handleSoundRepoUpload(event)">
                <button type="button" id="btn-snd-upload" onclick="document.getElementById('snd-repo-upload-input').click()" class="px-3 py-1.5 bg-indigo-600 hover:bg-indigo-500 text-white font-semibold rounded">⬆ Upload Sound Files</button>
              </div>
            </div>

            <div id="snd-repo-dropzone" class="border-2 border-dashed border-slate-700 hover:border-indigo-500 rounded-lg p-4 text-center text-slate-400 cursor-pointer transition" onclick="document.getElementById('snd-repo-upload-input').click()">
              Drag &amp; drop your custom sound folder / audio files here, or click to browse
            </div>

            <div id="snd-repo-list" class="divide-y divide-slate-800 bg-slate-950/70 border border-slate-800 rounded max-h-64 overflow-y-auto"></div>
          </div>
        </div>
      </div>
    `;
    document.body.appendChild(modal);

    const dz = document.getElementById('snd-repo-dropzone');
    if (dz) {
      dz.addEventListener('dragover', e => {
        e.preventDefault();
        dz.classList.add('border-indigo-400', 'bg-indigo-950/20');
      });
      dz.addEventListener('dragleave', () => {
        dz.classList.remove('border-indigo-400', 'bg-indigo-950/20');
      });
      dz.addEventListener('drop', e => {
        e.preventDefault();
        dz.classList.remove('border-indigo-400', 'bg-indigo-950/20');
        if (e.dataTransfer?.files?.length) {
          uploadSoundFiles(e.dataTransfer.files);
        }
      });
    }
  }

  window.toggleShowBuiltinPresets = function (checked) {
    SHOW_BUILTIN_PRESETS = Boolean(checked);
    syncFormToLocalCfg();
    renderSoundsModalBody();
  };

  window.onEventSoundChanged = function () {
    syncFormToLocalCfg();
    renderSoundsModalBody();
  };

  function buildSoundOptionsHtml(selectedVal) {
    const isCustomSelected = String(selectedVal || '').startsWith('custom:');
    const customOpts = SOUND_REPO.map(item => {
      const val = `custom:${item.filename}`;
      return `<option value="${escapeHtml(val)}" ${selectedVal === val ? 'selected' : ''}>Custom: ${escapeHtml(item.filename)}</option>`;
    }).join('');

    const silentOpt = `<option value="builtin:none" ${selectedVal === 'builtin:none' ? 'selected' : ''}>Silent (No Sound)</option>`;

    if (isCustomSelected && !SHOW_BUILTIN_PRESETS) {
      return `<optgroup label="Shared Sound Repository">${customOpts}</optgroup>${silentOpt}`;
    }

    const builtinOpts = BUILTIN_SOUNDS.map(b =>
      `<option value="${escapeHtml(b.id)}" ${selectedVal === b.id ? 'selected' : ''}>${escapeHtml(b.name)}</option>`
    ).join('');

    return (customOpts ? `<optgroup label="Shared Sound Repository">${customOpts}</optgroup>` : '') +
           `<optgroup label="Built-in Presets">${builtinOpts}${silentOpt}</optgroup>`;
  }

  function renderSoundsModalBody() {
    const lockedForStaff = GLOBAL_OVERRIDE_ACTIVE && !CAN_MANAGE_GLOBAL;

    const adminBox = document.getElementById('snd-admin-override-box');
    const staffNotice = document.getElementById('snd-staff-override-notice');
    const overrideChk = document.getElementById('snd-global-override-chk');
    const savePersonalBtn = document.getElementById('btn-snd-save');
    const subtitleEl = document.getElementById('snd-modal-subtitle');

    if (adminBox) adminBox.classList.toggle('hidden', !CAN_MANAGE_GLOBAL);
    if (staffNotice) staffNotice.classList.toggle('hidden', !lockedForStaff);
    if (overrideChk) overrideChk.checked = GLOBAL_OVERRIDE_ACTIVE;

    if (subtitleEl) {
      subtitleEl.textContent = CURRENT_SND_USER
        ? `Signed in as ${CURRENT_SND_USER} • Shared repository is visible to all staff.`
        : 'Customize your personal alert sounds & volumes, or preview sounds from the shared repository.';
    }

    if (savePersonalBtn) {
      savePersonalBtn.classList.toggle('hidden', lockedForStaff);
    }

    // Show upload/dropzone only to admins, while keeping repository file list & preview visible to all staff
    document.getElementById('snd-repo-upload-controls')?.classList.toggle('hidden', !CAN_MANAGE_GLOBAL);
    document.getElementById('snd-repo-dropzone')?.classList.toggle('hidden', !CAN_MANAGE_GLOBAL);

    const masterChk = document.getElementById('snd-master-enabled');
    const masterVol = document.getElementById('snd-master-vol');
    const masterLbl = document.getElementById('snd-master-vol-lbl');
    if (masterChk) {
      masterChk.checked = Boolean(SOUND_CFG.master_enabled);
      masterChk.disabled = lockedForStaff;
    }
    const mPct = Math.round((Number(SOUND_CFG.master_volume ?? 0.85)) * 100);
    if (masterVol) {
      masterVol.value = String(mPct);
      masterVol.disabled = lockedForStaff;
    }
    if (masterLbl) masterLbl.textContent = `${mPct}%`;

    syncUptimeVoiceControls();

    const showBuiltinsChk = document.getElementById('snd-show-builtins');
    if (showBuiltinsChk) showBuiltinsChk.checked = SHOW_BUILTIN_PRESETS;

    const evList = document.getElementById('snd-events-list');
    if (evList) {
      evList.innerHTML = EVENT_META.map(meta => {
        const cur = SOUND_CFG.events?.[meta.key] || { enabled: true, sound: 'builtin:chime_triad', volume: 0.85 };
        const vPct = Math.round((Number(cur.volume ?? 0.85)) * 100);
        return `
          <div class="bg-slate-950/80 border border-slate-800 rounded-lg p-3 space-y-2.5 ${lockedForStaff ? 'opacity-85' : ''}">
            <div class="flex items-start justify-between gap-2">
              <div>
                <div class="font-bold text-white text-xs">${meta.icon} ${escapeHtml(meta.title)}</div>
                <div class="text-[10px] text-slate-400 mt-0.5">${escapeHtml(meta.desc)}</div>
              </div>
              <label class="flex items-center gap-1.5 text-slate-200 cursor-pointer shrink-0">
                <input type="checkbox" id="snd-ev-en-${meta.key}" ${cur.enabled ? 'checked' : ''} ${lockedForStaff ? 'disabled' : ''} class="rounded"> Active
              </label>
            </div>

            <div class="flex items-center gap-2">
              <select id="snd-ev-sel-${meta.key}" onchange="onEventSoundChanged()" ${lockedForStaff ? 'disabled' : ''} class="flex-1 min-w-0 bg-slate-900 border border-slate-700 rounded px-2 py-1.5 text-white text-xs">
                ${buildSoundOptionsHtml(cur.sound)}
              </select>
              <button type="button" onclick="previewEventRowSound('${meta.key}')" class="px-2.5 py-1.5 bg-sky-700 hover:bg-sky-600 text-white font-semibold rounded shrink-0">▶ Test</button>
            </div>

            <div class="flex items-center gap-2">
              <span class="text-[10px] text-slate-400">Volume:</span>
              <input type="range" id="snd-ev-vol-${meta.key}" min="0" max="100" value="${vPct}" ${lockedForStaff ? 'disabled' : ''} oninput="document.getElementById('snd-ev-vollbl-${meta.key}').textContent = this.value + '%'" class="flex-1">
              <span id="snd-ev-vollbl-${meta.key}" class="text-[10px] font-mono text-slate-300 w-9 text-right">${vPct}%</span>
            </div>
          </div>
        `;
      }).join('');
    }

    const repoCount = document.getElementById('snd-repo-count');
    const repoList = document.getElementById('snd-repo-list');
    if (repoCount) repoCount.textContent = String(SOUND_REPO.length);
    if (repoList) {
      if (!SOUND_REPO.length) {
        repoList.innerHTML = `<div class="p-4 text-center text-slate-500">No custom audio files uploaded to the shared repository yet.</div>`;
      } else {
        repoList.innerHTML = SOUND_REPO.map(item => {
          const kb = Math.max(1, Math.round((item.size_bytes || 0) / 1024));
          const delBtn = CAN_MANAGE_GLOBAL
            ? `<button type="button" onclick="deleteCustomRepoFile('${escapeHtml(item.filename)}')" class="px-2 py-1 bg-rose-950/80 hover:bg-rose-700 text-rose-300 rounded">🗑</button>`
            : '';
          return `
            <div class="flex flex-wrap items-center justify-between gap-2 px-3 py-2 hover:bg-slate-900/70">
              <div class="min-w-0 flex items-center gap-2">
                <span class="px-1.5 py-0.5 rounded bg-indigo-950 text-indigo-300 border border-indigo-800/60 text-[10px] font-mono">${escapeHtml(item.ext)}</span>
                <span class="font-medium text-white truncate">${escapeHtml(item.filename)}</span>
                <span class="text-[10px] text-slate-500 font-mono">${kb} KB</span>
              </div>
              <div class="flex items-center gap-1.5 shrink-0">
                <button type="button" onclick="previewCustomRepoFile('${escapeHtml(item.filename)}')" class="px-2 py-1 bg-slate-800 hover:bg-slate-700 text-sky-300 rounded border border-slate-700">▶ Play</button>
                ${delBtn}
              </div>
            </div>
          `;
        }).join('');
      }
    }
  }

  window.previewEventRowSound = function (eventKey) {
    unlockBrowserAudio();
    const sel = document.getElementById(`snd-ev-sel-${eventKey}`)?.value || 'builtin:chime_triad';
    const mVol = Number(document.getElementById('snd-master-vol')?.value ?? 85) / 100;
    const eVol = Number(document.getElementById(`snd-ev-vol-${eventKey}`)?.value ?? 85) / 100;
    playSoundSpec(sel, Math.max(0.2, mVol * eVol));
  };

  window.previewCustomRepoFile = function (filename) {
    unlockBrowserAudio();
    const mVol = Number(document.getElementById('snd-master-vol')?.value ?? 85) / 100;
    playSoundSpec(`custom:${filename}`, Math.max(0.25, mVol));
  };

  async function uploadSoundFiles(fileList) {
    const filesArr = Array.from(fileList || []);
    if (!filesArr.length) return;
    const btn = document.getElementById('btn-snd-upload');
    if (btn) { btn.disabled = true; btn.textContent = `Uploading ${filesArr.length}...`; }

    try {
      const payloadFiles = [];
      for (const f of filesArr) {
        if (f.size > 8 * 1024 * 1024) {
          showToast(`Skipped ${f.name} (exceeds 8 MB limit).`, true);
          continue;
        }
        const dataUrl = await new Promise((resolve, reject) => {
          const reader = new FileReader();
          reader.onload = () => resolve(reader.result);
          reader.onerror = reject;
          reader.readAsDataURL(f);
        });
        payloadFiles.push({
          filename: f.name,
          mime_type: f.type || 'audio/mpeg',
          data_base64: dataUrl,
        });
      }
      if (!payloadFiles.length) return;

      syncFormToLocalCfg();

      const res = await apiFetch('/api/sounds/upload', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ files: payloadFiles }),
      });
      const data = await res.json().catch(() => ({}));
      if (res.ok) {
        SOUND_REPO = Array.isArray(data.repository) ? data.repository : SOUND_REPO;
        renderSoundsModalBody();
        showToast(`Uploaded ${(data.uploaded || []).length} sound file(s) to shared repository.`);
      } else {
        showToast(data.detail || 'Sound upload failed.', true);
      }
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = '⬆ Upload Sound Files'; }
    }
  }

  window.handleSoundRepoUpload = function (e) {
    const files = e.target.files;
    if (files && files.length) uploadSoundFiles(files);
    e.target.value = '';
  };

  window.deleteCustomRepoFile = async function (filename) {
    if (!confirm(`Delete '${filename}' from the shared sound repository?`)) return;
    syncFormToLocalCfg();
    const res = await apiFetch(`/api/sounds/file/${encodeURIComponent(filename)}`, { method: 'DELETE' });
    const data = await res.json().catch(() => ({}));
    if (res.ok) {
      applyServerSoundResponse(data);
      renderSoundsModalBody();
      showToast(`Deleted ${filename}.`);
    } else {
      showToast(data.detail || 'Failed to delete sound file.', true);
    }
  };

  function syncFormToLocalCfg() {
    const masterChk = document.getElementById('snd-master-enabled');
    const masterVol = document.getElementById('snd-master-vol');
    if (masterChk) SOUND_CFG.master_enabled = masterChk.checked;
    if (masterVol) SOUND_CFG.master_volume = Number(masterVol.value) / 100;

    for (const meta of EVENT_META) {
      const enEl = document.getElementById(`snd-ev-en-${meta.key}`);
      const selEl = document.getElementById(`snd-ev-sel-${meta.key}`);
      const volEl = document.getElementById(`snd-ev-vol-${meta.key}`);
      if (enEl && selEl && volEl) {
        SOUND_CFG.events[meta.key] = {
          enabled: enEl.checked,
          sound: selEl.value,
          volume: Number(volEl.value) / 100,
        };
      }
    }
  }

  function applyServerSoundResponse(data) {
    if (!data || typeof data !== 'object') return;
    CURRENT_SND_USER = String(data.username || CURRENT_SND_USER || '');
    GLOBAL_OVERRIDE_ACTIVE = Boolean(data.global_override);
    CAN_MANAGE_GLOBAL = Boolean(data.can_manage_global);
    SOUND_CFG = {
      master_enabled: Boolean(data.master_enabled),
      master_volume: Number(data.master_volume ?? 0.85),
      events: data.events || SOUND_CFG.events,
    };
    if (Array.isArray(data.repository)) {
      SOUND_REPO = data.repository;
    }
    updateHeaderSoundBadge();
  }

  window.saveSoundConfig = async function () {
    syncFormToLocalCfg();
    const btn = document.getElementById('btn-snd-save');
    if (btn) { btn.disabled = true; btn.textContent = 'Saving...'; }
    try {
      const res = await apiFetch('/api/sounds/config', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(SOUND_CFG),
      });
      const data = await res.json().catch(() => ({}));
      if (res.ok) {
        applyServerSoundResponse(data);
        showToast(GLOBAL_OVERRIDE_ACTIVE
          ? 'Personal preferences saved (currently overridden by Global Admin Override).'
          : 'Your personal sound & volume settings saved!');
        closeModal('modal-sound-effects');
      } else {
        showToast(data.detail || 'Failed to save sound settings.', true);
      }
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = 'Save My Sound Settings'; }
    }
  };

  window.saveGlobalSoundConfig = async function () {
    syncFormToLocalCfg();
    const overrideChk = document.getElementById('snd-global-override-chk');
    const overrideEnabled = Boolean(overrideChk?.checked);
    const btn = document.getElementById('btn-snd-save-global');
    if (btn) { btn.disabled = true; btn.textContent = 'Saving Global...'; }
    try {
      const res = await apiFetch('/api/sounds/global-config', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          master_enabled: SOUND_CFG.master_enabled,
          master_volume: SOUND_CFG.master_volume,
          global_override: overrideEnabled,
          events: SOUND_CFG.events,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (res.ok) {
        applyServerSoundResponse(data);
        renderSoundsModalBody();
        showToast(overrideEnabled
          ? 'Global Admin Override ENABLED — enforced across all staff!'
          : 'Global defaults saved (staff personal overrides allowed).');
      } else {
        showToast(data.detail || 'Failed to save global settings.', true);
      }
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = 'Save Global Settings & Override'; }
    }
  };

  window.resetAllStaffSounds = async function () {
    if (!confirm('Reset all staff members back to the global default sound & volume settings?')) return;
    const res = await apiFetch('/api/sounds/reset-all-users', { method: 'POST' });
    const data = await res.json().catch(() => ({}));
    if (res.ok) {
      applyServerSoundResponse(data);
      renderSoundsModalBody();
      showToast(`Reset ${data.cleared_users || 0} user override(s) to global defaults.`);
    } else {
      showToast(data.detail || 'Failed to reset staff settings.', true);
    }
  };

  async function loadSoundConfig() {
    try {
      const res = await apiFetch('/api/sounds/config');
      if (!res.ok) return;
      const data = await res.json();
      applyServerSoundResponse(data);
    } catch (e) {}
  }

  window.openSoundsModal = async function () {
    unlockBrowserAudio();
    ensureSoundsModalDom();
    await loadSoundConfig();
    SHOW_BUILTIN_PRESETS = false;
    renderSoundsModalBody();
    openModal('modal-sound-effects');
  };

  async function pollSoundEvents() {
    const mainApp = document.getElementById('main-app');
    if (!mainApp || mainApp.classList.contains('hidden')) return;

    try {
      const res = await apiFetch('/api/sounds/poll-state');
      if (!res.ok) return;
      const state = await res.json();

      const allDown = Array.isArray(state.down_sites) ? state.down_sites : [];
      const unsilencedDown = allDown.filter(s => !s.silenced);
      renderLcarsAlertBanner(unsilencedDown);

      if (!WATERMARKS) {
        WATERMARKS = {
          ticket_new: Number(state.ticket_new?.id || 0),
          whatsapp_msg: Number(state.whatsapp_msg?.id || 0),
          livechat_new: Number(state.livechat_new?.id || 0),
          livechat_reply: Number(state.livechat_reply?.id || 0),
          website_down: Number(state.website_down?.id || 0),
        };
        KNOWN_UNSILENCED_DOWN_IDS = new Set(unsilencedDown.map(s => Number(s.id)));
        return;
      }

      const currentUnsilencedIds = new Set(unsilencedDown.map(s => Number(s.id)));
      const newlyDownSites = unsilencedDown.filter(s => !KNOWN_UNSILENCED_DOWN_IDS.has(Number(s.id)));
      KNOWN_UNSILENCED_DOWN_IDS = currentUnsilencedIds;

      const latestIncId = Number(state.website_down?.id || 0);
      if (latestIncId > Number(WATERMARKS.website_down || 0)) {
        WATERMARKS.website_down = latestIncId;
      }

      let soundPlayedThisCycle = false;

      if (newlyDownSites.length > 0) {
        const names = newlyDownSites.map(s => s.name);
        if (LCARS_PREFS.enabled && SOUND_CFG.master_enabled) {
          window.announceStarTrekSiteDown(names, false);
        } else {
          window.playMonsterSound('website_down', false);
        }
        soundPlayedThisCycle = true;
        LAST_LCARS_SPOKEN_TS = Date.now();

        const joinedNames = names.join(', ');
        showToast(`🚨 WEBSITE DOWN: ${joinedNames}`, true);
        if ('Notification' in window && Notification.permission === 'granted') {
          try {
            new Notification(`🚨 Website Down: ${joinedNames}`, {
              body: `${joinedNames} failed continuous uptime probes.`,
              tag: `site-down-${Date.now()}`,
              renotify: true,
            });
          } catch (e) {}
        }
      } else if (
        unsilencedDown.length > 0 &&
        LCARS_PREFS.enabled &&
        SOUND_CFG.master_enabled &&
        LCARS_PREFS.repeat_sec > 0 &&
        (Date.now() - LAST_LCARS_SPOKEN_TS) >= (LCARS_PREFS.repeat_sec * 1000)
      ) {
        window.announceStarTrekSiteDown(unsilencedDown.map(s => s.name), false);
        LAST_LCARS_SPOKEN_TS = Date.now();
        soundPlayedThisCycle = true;
      }

      const priorityOrder = ['ticket_new', 'livechat_new', 'whatsapp_msg', 'livechat_reply'];
      for (const key of priorityOrder) {
        const latestId = Number(state[key]?.id || 0);
        const prevId = Number(WATERMARKS[key] || 0);
        if (latestId > prevId) {
          WATERMARKS[key] = latestId;
          if (!soundPlayedThisCycle) {
            window.playMonsterSound(key, false);
            soundPlayedThisCycle = true;
          }
          if (key === 'whatsapp_msg' && typeof pollWhatsAppSync === 'function') {
            pollWhatsAppSync(false);
          } else if ((key === 'livechat_new' || key === 'livechat_reply') && typeof pollLiveChatSync === 'function') {
            pollLiveChatSync();
          }
        }
      }
    } catch (e) {}
  }

  window.pollSoundEvents = pollSoundEvents;

  async function initSoundManager() {
    injectHeaderButton();
    syncUptimeVoiceControls();
    await loadSoundConfig();
    await pollSoundEvents();
    if (POLL_TIMER) clearInterval(POLL_TIMER);
    POLL_TIMER = setInterval(pollSoundEvents, 4000);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initSoundManager);
  } else {
    initSoundManager();
  }
})();
