(function () {
  window.WORK_HOURS_STATUS = { enabled: false, in_hours: true, muted: false };
  window.WORK_HOURS_MUTED = false;

  let lastUserGestureTs = 0;
  ['pointerdown', 'mousedown', 'keydown', 'touchstart'].forEach(evt => {
    window.addEventListener(evt, () => { lastUserGestureTs = Date.now(); }, { capture: true, passive: true });
  });

  function isRecentUserGesture() {
    return (Date.now() - lastUserGestureTs) < 1200;
  }

  // 1. Guard browser desktop notifications (Live Chat, WhatsApp, etc.)
  if (typeof window.Notification === 'function') {
    const NativeNotification = window.Notification;
    function GuardedNotification(title, options) {
      if (window.WORK_HOURS_MUTED) {
        return {
          title: String(title || ''),
          close() {},
          addEventListener() {},
          removeEventListener() {},
          onclick: null,
          onclose: null,
          onerror: null,
          onshow: null,
        };
      }
      return new NativeNotification(title, options);
    }
    GuardedNotification.prototype = NativeNotification.prototype;
    Object.defineProperty(GuardedNotification, 'permission', {
      get() { return NativeNotification.permission; },
      configurable: true,
    });
    GuardedNotification.requestPermission = function (...args) {
      return NativeNotification.requestPermission(...args);
    };
    if ('maxActions' in NativeNotification) {
      Object.defineProperty(GuardedNotification, 'maxActions', {
        get() { return NativeNotification.maxActions; },
        configurable: true,
      });
    }
    window.Notification = GuardedNotification;
  }

  // 2. Guard background <audio> alert chimes while still allowing manual playback of voice notes/videos
  if (window.HTMLMediaElement && typeof HTMLMediaElement.prototype.play === 'function') {
    const nativePlay = HTMLMediaElement.prototype.play;
    HTMLMediaElement.prototype.play = function (...args) {
      if (window.WORK_HOURS_MUTED) {
        const src = String(this.currentSrc || this.src || '').toLowerCase();
        const id = String(this.id || '').toLowerCase();
        const looksLikeAlertAudio = /notify|alert|chime|ding|ring/.test(src + ' ' + id);
        if (looksLikeAlertAudio || !isRecentUserGesture()) {
          return Promise.resolve();
        }
      }
      return nativePlay.apply(this, args);
    };
  }

  // 3. Guard Web Audio API fallback chimes when muted out-of-hours
  if (window.OscillatorNode && typeof OscillatorNode.prototype.start === 'function') {
    const nativeOscStart = OscillatorNode.prototype.start;
    OscillatorNode.prototype.start = function (...args) {
      if (window.WORK_HOURS_MUTED && !isRecentUserGesture()) {
        return;
      }
      return nativeOscStart.apply(this, args);
    };
  }

  function renderSidebarWorkHoursBadge(status) {
    const el = document.getElementById('work-hours-badge');
    if (!el) return;
    if (!status || !status.enabled) {
      el.classList.add('hidden');
      el.textContent = '';
      return;
    }
    el.classList.remove('hidden');
    if (status.muted) {
      el.className = 'text-[10px] px-2 py-1 rounded border bg-amber-950/60 border-amber-700/60 text-amber-300 font-medium';
      el.textContent = '🌙 Out of Hours — Alerts Muted';
      el.title = `Today: ${status.today_window || 'Day Off'} (${status.timezone || 'Europe/London'})`;
    } else {
      el.className = 'text-[10px] px-2 py-1 rounded border bg-emerald-950/40 border-emerald-800/60 text-emerald-300 font-medium';
      el.textContent = `🟢 On Shift (${status.today_window || 'Active'})`;
      el.title = `Notifications active (${status.timezone || 'Europe/London'})`;
    }
  }

  window.applyWorkHoursStatus = function (status) {
    if (!status || typeof status !== 'object') return;
    window.WORK_HOURS_STATUS = status;
    window.WORK_HOURS_MUTED = Boolean(status.enabled && status.muted);
    renderSidebarWorkHoursBadge(status);
  };

  async function pollMyWorkHours() {
    const mainApp = document.getElementById('main-app');
    if (!mainApp || mainApp.classList.contains('hidden')) return;
    try {
      const res = await fetch('/api/users/me/working-hours', { credentials: 'same-origin' });
      if (res.ok) {
        const data = await res.json();
        window.applyWorkHoursStatus(data);
      }
    } catch (_) {}
  }

  setInterval(pollMyWorkHours, 30000);
})();
