import os
import html
import json
import time
import base64
import struct
import secrets
from datetime import datetime, timezone, timedelta
from typing import Dict, Any, List, Optional

try:
    from zoneinfo import ZoneInfo
except Exception:
    ZoneInfo = None

from fastapi import APIRouter, HTTPException, Request, Depends
from fastapi.responses import HTMLResponse, Response, FileResponse
from pydantic import BaseModel

from branding_api import get_branding_dict

router = APIRouter()

ICON_PATH = "/app/data/LogoIcon.png"
LC_MEDIA_DIR = "/app/data/lc_media"
MAX_MEDIA_BYTES = 15 * 1024 * 1024
INLINE_IMAGE_MIMES = {"image/png", "image/jpeg", "image/jpg", "image/gif", "image/webp"}

DEFAULT_IN_HOURS_MSG = (
    "Thanks for contacting Support! A technician has been notified "
    "and will be with you shortly (typical response time: under 15 minutes)."
)
DEFAULT_OOH_MSG = (
    "Thanks for your message! Our support desk is currently closed "
    "(Mon–Fri, 09:00–17:30 UK time). We have received your message and a "
    "technician will reply as soon as we're back online."
)

NOTIFY_SOUND_CANDIDATES = (
    ("/app/data/livechat-notify.mp3", "audio/mpeg"),
    ("/app/data/livechat-notify.wav", "audio/wav"),
    ("/app/data/livechat-notify.ogg", "audio/ogg"),
    ("/app/data/livechat-notify.m4a", "audio/mp4"),
)

_LC_RATE_START: Dict[str, List[float]] = {}
_LC_RATE_SEND: Dict[str, List[float]] = {}


def _lc_client_ip(request: Request) -> str:
    real_ip = (request.headers.get("x-real-ip") or "").strip()
    if real_ip:
        return real_ip
    fwd = (request.headers.get("x-forwarded-for") or "").strip()
    if fwd:
        return fwd.split(",")[-1].strip()
    return request.client.host if request.client else "unknown"


def _lc_check_rate(bucket: Dict[str, List[float]], ip: str, limit: int, window_sec: int):
    now = time.time()
    cutoff = now - window_sec
    hits = [t for t in bucket.get(ip, []) if t > cutoff]
    if len(hits) >= limit:
        raise HTTPException(status_code=429, detail="Rate limit exceeded. Please wait a moment.")
    hits.append(now)
    bucket[ip] = hits
    if len(bucket) > 500:
        for k in list(bucket.keys()):
            if not bucket[k] or bucket[k][-1] < cutoff:
                bucket.pop(k, None)


def _last_sunday(year: int, month: int) -> int:
    d = datetime(year, month, 31, tzinfo=timezone.utc)
    return 31 - ((d.weekday() + 1) % 7)


def _get_local_now(tz_name: str = "Europe/London") -> datetime:
    if ZoneInfo is not None:
        try:
            return datetime.now(ZoneInfo(tz_name or "Europe/London"))
        except Exception:
            pass
    now_utc = datetime.now(timezone.utc)
    if (tz_name or "Europe/London") == "Europe/London":
        bst_start = datetime(now_utc.year, 3, _last_sunday(now_utc.year, 3), 1, 0, tzinfo=timezone.utc)
        bst_end = datetime(now_utc.year, 10, _last_sunday(now_utc.year, 10), 1, 0, tzinfo=timezone.utc)
        if bst_start <= now_utc < bst_end:
            return now_utc + timedelta(hours=1)
        return now_utc
    return datetime.now()


def _parse_hhmm(val: str, default_min: int) -> int:
    try:
        parts = str(val or "").strip().split(":")
        h = int(parts[0])
        m = int(parts[1])
        if 0 <= h <= 23 and 0 <= m <= 59:
            return h * 60 + m
    except Exception:
        pass
    return default_min


def _is_in_working_hours(cfg: Dict[str, Any]) -> tuple[bool, datetime]:
    now_local = _get_local_now(cfg.get("timezone") or "Europe/London")
    work_days = cfg.get("work_days") or [0, 1, 2, 3, 4]
    start_min = _parse_hhmm(cfg.get("start_time") or "09:00", 9 * 60)
    end_min = _parse_hhmm(cfg.get("end_time") or "17:30", 17 * 60 + 30)
    cur_min = now_local.hour * 60 + now_local.minute
    in_hours = (now_local.weekday() in work_days) and (start_min <= cur_min < end_min)
    return in_hours, now_local


def _ext_for_mime(mime: str, orig_name: str = "") -> str:
    m = (mime or "").lower().split(";")[0].strip()
    mapping = {
        "image/jpeg": ".jpg",
        "image/jpg": ".jpg",
        "image/png": ".png",
        "image/webp": ".webp",
        "image/gif": ".gif",
        "application/pdf": ".pdf",
        "text/plain": ".txt",
        "text/csv": ".csv",
        "application/zip": ".zip",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
    }
    if m in mapping:
        return mapping[m]
    ext = os.path.splitext(os.path.basename(orig_name or ""))[1].lower()
    if ext and len(ext) <= 8 and ext[1:].isalnum():
        return ext
    return ".bin"


def _save_uploaded_media(prefix: str, filename: str, mime_type: str, data_base64: str) -> tuple[str, str, str]:
    b64_clean = (data_base64 or "").split(",", 1)[-1].strip()
    if not b64_clean:
        raise HTTPException(status_code=400, detail="Missing file data.")
    try:
        raw_bytes = base64.b64decode(b64_clean)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid file encoding.")
    if len(raw_bytes) > MAX_MEDIA_BYTES:
        raise HTTPException(status_code=400, detail="File exceeds 15 MB limit.")

    mime = (mime_type or "application/octet-stream").split(";")[0].strip().lower()
    orig_name = os.path.basename((filename or "").strip()) or f"attachment{_ext_for_mime(mime)}"
    orig_name = orig_name[:180]
    stored_name = f"{prefix}_{int(time.time())}_{secrets.token_hex(5)}{_ext_for_mime(mime, orig_name)}"

    os.makedirs(LC_MEDIA_DIR, exist_ok=True)
    with open(os.path.join(LC_MEDIA_DIR, stored_name), "wb") as f:
        f.write(raw_bytes)

    return stored_name, mime, orig_name


class LiveChatStartPayload(BaseModel):
    session_id: Optional[str] = ""
    visitor_token: Optional[str] = ""
    visitor_name: Optional[str] = ""
    visitor_email: Optional[str] = ""
    source: Optional[str] = "website"
    device_name: Optional[str] = ""
    os_user: Optional[str] = ""
    rustdesk_id: Optional[str] = ""
    page_url: Optional[str] = ""


class LiveChatVisitorSendPayload(BaseModel):
    session_id: str
    visitor_token: str
    body: str
    visitor_name: Optional[str] = ""
    visitor_email: Optional[str] = ""


class LiveChatVisitorMediaPayload(BaseModel):
    session_id: str
    visitor_token: str
    filename: str
    mime_type: Optional[str] = "application/octet-stream"
    data_base64: str
    caption: Optional[str] = ""
    visitor_name: Optional[str] = ""
    visitor_email: Optional[str] = ""


class LiveChatStaffReplyPayload(BaseModel):
    body: str


class LiveChatStaffMediaPayload(BaseModel):
    filename: str
    mime_type: Optional[str] = "application/octet-stream"
    data_base64: str
    caption: Optional[str] = ""


class LiveChatMetaPayload(BaseModel):
    status: Optional[str] = None
    notes: Optional[str] = None
    visitor_name: Optional[str] = None
    visitor_email: Optional[str] = None


class LiveChatSettingsPayload(BaseModel):
    enabled: bool = True
    timezone: str = "Europe/London"
    work_days: List[int] = [0, 1, 2, 3, 4]
    start_time: str = "09:00"
    end_time: str = "17:30"
    response_time_label: str = "Usually replies within 15 minutes"
    in_hours_enabled: bool = True
    in_hours_message: str = DEFAULT_IN_HOURS_MSG
    ooh_enabled: bool = True
    ooh_message: str = DEFAULT_OOH_MSG
    cooldown_minutes: int = 60


SERVICE_WORKER_JS = r"""self.addEventListener('install', function() {
  self.skipWaiting();
});
self.addEventListener('activate', function(event) {
  event.waitUntil(self.clients.claim());
});
self.addEventListener('notificationclick', function(event) {
  event.notification.close();
  event.waitUntil(
    self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then(function(clientList) {
      for (var i = 0; i < clientList.length; i++) {
        var c = clientList[i];
        if (c.url.indexOf('/chat') !== -1 && 'focus' in c) {
          return c.focus();
        }
      }
      if (self.clients.openWindow) return self.clients.openWindow('/chat');
    })
  );
});
"""


CHAT_PAGE_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <link rel="manifest" href="/livechat-manifest.json">
  <link id="chat-favicon" rel="icon" type="image/png" href="/livechat-icon.png">
  <title>__SUPPORT_NAME_HTML__</title>
  <style>
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      background: #0b0e14;
      color: #e2e8f0;
      font-family: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      height: 100vh;
      display: flex;
      flex-direction: column;
      overflow: hidden;
    }
    .hdr {
      background: #151921;
      border-bottom: 1px solid #262c3a;
      padding: 10px 14px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
    }
    .hdr-left { display: flex; align-items: center; gap: 9px; min-width: 0; }
    .hdr-right { display: flex; align-items: center; gap: 6px; flex-shrink: 0; }
    .dot { width: 9px; height: 9px; border-radius: 50%; background: __ACCENT_COLOR__; flex-shrink: 0; box-shadow: 0 0 8px __ACCENT_COLOR__; }
    .dot.ooh { background: #f59e0b; box-shadow: 0 0 8px #f59e0b; }
    .title { font-size: 14px; font-weight: 700; color: #fff; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .sub { font-size: 11px; color: #94a3b8; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .pill {
      font-size: 10px; padding: 3px 7px; border-radius: 999px;
      background: #0f172a; border: 1px solid #334155; color: #38bdf8; white-space: nowrap;
    }
    .icon-btn {
      background: #0f172a; border: 1px solid #334155; color: #cbd5e1;
      border-radius: 6px; padding: 4px 7px; font-size: 11px; cursor: pointer;
    }
    .icon-btn:hover { background: #1e293b; color: #fff; }
    .icon-btn.active { border-color: __ACCENT_COLOR__; color: __ACCENT_HOVER__; }
    .icon-btn.warn { border-color: #f59e0b; color: #fbbf24; }
    .icon-btn.blocked { border-color: #ef4444; color: #f87171; }
    .alert-bar {
      background: #0c4a6e; border-bottom: 1px solid #0284c7; padding: 7px 14px;
      font-size: 11px; color: #e0f2fe; display: none; justify-content: space-between; align-items: center; gap: 8px;
    }
    .alert-bar.warn { background: #7c2d12; border-bottom-color: #ea580c; color: #ffedd5; }
    .alert-bar button {
      background: #38bdf8; color: #082f49; border: none; border-radius: 4px;
      padding: 4px 9px; font-size: 11px; font-weight: 700; cursor: pointer; white-space: nowrap;
    }
    .reply-toast {
      background: #065f46; border-bottom: 1px solid __ACCENT_COLOR__; padding: 8px 14px;
      font-size: 12px; color: #ecfdf5; display: none; align-items: center; justify-content: space-between; gap: 8px;
    }
    .intro {
      padding: 16px;
      display: flex;
      flex-direction: column;
      gap: 10px;
      flex: 1;
      overflow-y: auto;
    }
    .intro p { font-size: 12px; color: #94a3b8; line-height: 1.5; }
    .field label { display: block; font-size: 11px; color: #94a3b8; margin-bottom: 4px; }
    .field input, .field textarea {
      width: 100%; background: #11151d; border: 1px solid #334155;
      border-radius: 6px; padding: 9px 10px; color: #fff; font-size: 13px; outline: none;
    }
    .field input:focus, .field textarea:focus { border-color: __ACCENT_COLOR__; }
    .btn {
      background: __ACCENT_COLOR__; color: __ACCENT_TEXT__; border: none; border-radius: 6px;
      padding: 9px 13px; font-size: 13px; font-weight: 700; cursor: pointer; transition: background 0.2s ease;
    }
    .btn:hover { background: __ACCENT_HOVER__; }
    .btn:disabled { opacity: 0.5; cursor: not-allowed; }
    .tool-btn {
      background: #1e293b; color: #e2e8f0; border: 1px solid #334155; border-radius: 6px;
      padding: 7px 9px; font-size: 14px; cursor: pointer; line-height: 1;
    }
    .tool-btn:hover { background: #334155; color: #fff; }
    .chat-wrap { display: none; flex-direction: column; flex: 1; min-height: 0; position: relative; }
    .msgs {
      flex: 1; overflow-y: auto; padding: 12px 14px;
      display: flex; flex-direction: column; gap: 8px;
    }
    .row { display: flex; }
    .row.me { justify-content: flex-end; }
    .row.staff { justify-content: flex-start; }
    .bubble {
      max-width: 82%; border-radius: 10px; padding: 7px 11px; font-size: 13px; line-height: 1.4;
      word-break: break-word;
    }
    .msg-body { white-space: pre-wrap; word-break: break-word; }
    .row.me .bubble { background: #065f46; border: 1px solid #047857; color: #fff; }
    .row.staff .bubble { background: #1e293b; border: 1px solid #334155; color: #f1f5f9; }
    .meta { font-size: 10px; margin-bottom: 2px; font-weight: 600; }
    .row.me .meta { color: #a7f3d0; }
    .row.staff .meta { color: #38bdf8; }
    .ts { font-size: 9px; color: #94a3b8; text-align: right; margin-top: 3px; }
    .msg-img {
      display: block; max-width: 100%; max-height: 220px; border-radius: 6px;
      border: 1px solid rgba(255,255,255,0.15); margin: 4px 0; cursor: pointer; background: #0b0e14;
    }
    .msg-file {
      display: inline-flex; align-items: center; gap: 6px; padding: 6px 9px; margin: 4px 0;
      border-radius: 6px; background: rgba(15,23,42,0.75); border: 1px solid #334155;
      color: #7dd3fc; text-decoration: none; font-size: 12px;
    }
    .msg-file:hover { text-decoration: underline; }
    .composer {
      background: #151921; border-top: 1px solid #262c3a; padding: 8px 10px;
      display: flex; gap: 6px; align-items: flex-end; position: relative;
    }
    .composer textarea {
      flex: 1; background: #0b0e14; border: 1px solid #334155; border-radius: 6px;
      padding: 8px 10px; color: #fff; font-size: 13px; resize: none; max-height: 90px; outline: none;
      font-family: inherit;
    }
    .composer textarea:focus { border-color: __ACCENT_COLOR__; }
    .emoji-pop {
      display: none; position: absolute; bottom: 56px; left: 10px; width: 256px;
      background: #151921; border: 1px solid #334155; border-radius: 10px; padding: 8px;
      box-shadow: 0 14px 32px rgba(0,0,0,0.6); z-index: 30;
      grid-template-columns: repeat(6, 1fr); gap: 4px;
    }
    .emoji-pop.open { display: grid; }
    .emoji-btn {
      background: transparent; border: none; font-size: 18px; padding: 4px; border-radius: 6px; cursor: pointer;
    }
    .emoji-btn:hover { background: #1e293b; }
    .banner {
      background: #1e293b; border-bottom: 1px solid #334155; padding: 6px 14px;
      font-size: 11px; color: #cbd5e1; display: none; justify-content: space-between; align-items: center;
    }
    .new-btn {
      background: transparent; border: 1px solid #475569; color: #cbd5e1; border-radius: 4px;
      padding: 2px 7px; font-size: 10px; cursor: pointer;
    }
    .new-btn:hover { background: #334155; color: #fff; }
  </style>
</head>
<body>
  <audio id="notify-audio" preload="auto" src="/livechat-notify"></audio>

  <div class="hdr">
    <div class="hdr-left">
      <span class="dot" id="hdr-dot"></span>
      <div style="min-width:0;">
        <div class="title">__SUPPORT_NAME_HTML__</div>
        <div class="sub" id="hdr-sub">Direct line to our engineering desk</div>
      </div>
    </div>
    <div class="hdr-right">
      <span class="pill" id="hdr-device" style="display:none;"></span>
      <button type="button" id="btn-notify" class="icon-btn" onclick="enableDesktopAlerts(false)" title="Desktop Popups">🔔</button>
      <button type="button" id="btn-sound" class="icon-btn active" onclick="toggleSound()" title="Toggle sound">🔊</button>
    </div>
  </div>

  <div class="alert-bar" id="notify-bar">
    <span id="notify-bar-text">Turn on desktop popups so you don't miss our replies.</span>
    <button type="button" id="notify-bar-btn" onclick="enableDesktopAlerts(false)">Enable Popups</button>
  </div>

  <div class="reply-toast" id="reply-toast">
    <span id="reply-toast-text" style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis;"></span>
    <button type="button" class="new-btn" onclick="hideReplyToast()">OK</button>
  </div>

  <div class="banner" id="closed-banner">
    <span>This support chat has been marked closed.</span>
    <button class="new-btn" onclick="resetSession()">Start New Chat</button>
  </div>

  <form class="intro" id="intro-form" onsubmit="startChat(event)">
    <p id="intro-status-note">Enter your details below to start a live chat with __SHORT_NAME_HTML__ support.</p>
    <div class="field">
      <label>Your Name *</label>
      <input id="in-name" required placeholder="e.g. Sarah Smith">
    </div>
    <div class="field">
      <label>Email Address (optional, for ticket updates)</label>
      <input id="in-email" type="email" placeholder="you@company.com">
    </div>
    <div class="field">
      <label>How can we help? *</label>
      <textarea id="in-first" rows="3" required placeholder="Briefly describe your issue..."></textarea>
    </div>
    <button type="submit" class="btn" id="btn-start">Start Live Chat</button>
  </form>

  <div class="chat-wrap" id="chat-wrap">
    <div class="msgs" id="msgs"></div>
    <div id="emoji-pop" class="emoji-pop"></div>
    <form class="composer" onsubmit="sendMessage(event)">
      <input type="file" id="file-input" style="display:none;" onchange="handleFileInput(event)">
      <button type="button" class="tool-btn" onclick="document.getElementById('file-input').click()" title="Attach screenshot or file">📎</button>
      <button type="button" class="tool-btn" onclick="toggleEmojiPicker(event)" title="Insert emoji">😊</button>
      <textarea id="msg-input" rows="1" placeholder="Type message or paste screenshot (Ctrl+V)..." onkeydown="handleKey(event)" onpaste="handlePaste(event)"></textarea>
      <button type="submit" class="btn" id="btn-send">Send</button>
    </form>
  </div>

  <script>
    const params = new URLSearchParams(window.location.search);
    const SOURCE = (params.get('source') || 'website').toLowerCase();
    const DEVICE = (params.get('device') || '').trim();
    const OS_USER = (params.get('user') || '').trim();
    const RUSTDESK_ID = (params.get('rd') || '').trim();
    const PAGE_URL = (params.get('page') || '').trim();
    const STORAGE_KEY = 'monster_it_livechat_' + (DEVICE || 'web');
    const SUPPORT_NAME = __SUPPORT_NAME_JSON__;
    const SHORT_NAME = __SHORT_NAME_JSON__;
    const BASE_TITLE = SUPPORT_NAME;
    const EMOJIS = ['👍','✅','❌','⚠️','😊','😂','🙏','👋','👌','🤔','😅','😢','🔧','💻','🖥️','🖨️','📧','🔒','📶','🔄','⏳','🎉','👀','🔥','❤️','🚀','💡','📞','🕒','📎'];

    let SESSION_ID = '';
    let VISITOR_TOKEN = '';
    let INITIALIZED = false;
    let LAST_SEEN_OUT_ID = 0;
    let UNREAD_COUNT = 0;
    let SOUND_MUTED = localStorage.getItem('monster_lc_client_muted') === '1';
    let AUDIO_CTX = null;
    let AUDIO_PRIMED = false;
    let TITLE_FLASH_TIMER = null;
    let TOAST_TIMER = null;
    let SW_REG = null;

    const BASE_ICON_IMG = new Image();
    BASE_ICON_IMG.crossOrigin = 'anonymous';
    let BASE_ICON_READY = false;
    BASE_ICON_IMG.onload = () => {
      BASE_ICON_READY = true;
      if (UNREAD_COUNT > 0) updateTaskbarBadge(UNREAD_COUNT);
    };
    BASE_ICON_IMG.src = '/livechat-icon.png';

    if ('serviceWorker' in navigator) {
      navigator.serviceWorker.register('/livechat-sw.js', { scope: '/' })
        .then(reg => { SW_REG = reg; })
        .catch(() => {});
    }

    if (DEVICE) {
      const pill = document.getElementById('hdr-device');
      pill.textContent = DEVICE;
      pill.style.display = 'inline-block';
      document.getElementById('hdr-sub').textContent = OS_USER ? ('User: ' + OS_USER) : 'Connected from your device';
      document.getElementById('in-name').value = OS_USER || DEVICE;
    }

    async function loadPublicHoursStatus() {
      try {
        const r = await fetch('/api/livechat/public/status');
        if (!r.ok) return;
        const st = await r.json();
        const dot = document.getElementById('hdr-dot');
        const sub = document.getElementById('hdr-sub');
        const note = document.getElementById('intro-status-note');
        if (dot) dot.classList.toggle('ooh', !st.in_hours);
        if (sub && !DEVICE) {
          if (st.in_hours) {
            sub.textContent = st.response_time_label || 'Online — Direct line to our engineering desk';
          } else {
            sub.textContent = `Out of hours (${st.hours_summary}) — leave a message`;
          }
        }
        if (note && !st.in_hours) {
          note.textContent = `Our support desk is currently closed (${st.hours_summary}). Leave a message below and we'll reply as soon as we're back online.`;
        }
      } catch (e) {}
    }

    (function buildEmojiPicker() {
      const pop = document.getElementById('emoji-pop');
      if (!pop) return;
      pop.innerHTML = EMOJIS.map(em => `<button type="button" class="emoji-btn" onclick="insertEmoji('${em}')">${em}</button>`).join('');
    })();

    function toggleEmojiPicker(e) {
      if (e) e.stopPropagation();
      document.getElementById('emoji-pop')?.classList.toggle('open');
    }

    function insertEmoji(em) {
      const inp = document.getElementById('msg-input');
      if (!inp) return;
      const start = inp.selectionStart ?? inp.value.length;
      const end = inp.selectionEnd ?? inp.value.length;
      inp.value = inp.value.slice(0, start) + em + inp.value.slice(end);
      inp.focus();
      inp.setSelectionRange(start + em.length, start + em.length);
      document.getElementById('emoji-pop')?.classList.remove('open');
    }

    document.addEventListener('click', (e) => {
      const pop = document.getElementById('emoji-pop');
      if (pop && pop.classList.contains('open') && !pop.contains(e.target)) {
        pop.classList.remove('open');
      }
    });

    function esc(s) {
      return String(s || '')
        .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;').replace(/'/g, '&#039;');
    }

    function updateTaskbarBadge(count) {
      const n = Math.max(0, Number(count) || 0);
      try {
        if ('setAppBadge' in navigator) {
          if (n > 0) navigator.setAppBadge(n).catch(() => {});
          else if ('clearAppBadge' in navigator) navigator.clearAppBadge().catch(() => {});
        }
      } catch (e) {}

      const link = document.getElementById('chat-favicon');
      if (!link) return;
      if (n <= 0) {
        link.href = '/livechat-icon.png';
        return;
      }

      try {
        const size = 64;
        const canvas = document.createElement('canvas');
        canvas.width = size;
        canvas.height = size;
        const ctx = canvas.getContext('2d');
        ctx.clearRect(0, 0, size, size);
        if (BASE_ICON_READY) ctx.drawImage(BASE_ICON_IMG, 0, 0, size, size);
        const label = n > 99 ? '99+' : String(n);
        const r = label.length > 2 ? 21 : 19;
        const cx = size - r - 1;
        const cy = r + 1;
        ctx.beginPath();
        ctx.arc(cx, cy, r, 0, Math.PI * 2);
        ctx.fillStyle = '#ef4444';
        ctx.fill();
        ctx.lineWidth = 3;
        ctx.strokeStyle = '#ffffff';
        ctx.stroke();
        ctx.fillStyle = '#ffffff';
        ctx.font = `bold ${label.length > 2 ? 18 : (label.length === 2 ? 22 : 26)}px Inter, Arial, sans-serif`;
        ctx.textAlign = 'center';
        ctx.textBaseline = 'middle';
        ctx.fillText(label, cx, cy + 1);
        link.href = canvas.toDataURL('image/png');
      } catch (e) {}
    }

    function clearUnreadState() {
      UNREAD_COUNT = 0;
      updateTaskbarBadge(0);
      stopTitleFlash();
    }

    function updateSoundBtn() {
      const btn = document.getElementById('btn-sound');
      if (!btn) return;
      btn.textContent = SOUND_MUTED ? '🔇' : '🔊';
      btn.classList.toggle('active', !SOUND_MUTED);
    }

    function unlockAudio() {
      try {
        const Ctx = window.AudioContext || window.webkitAudioContext;
        if (Ctx) {
          if (!AUDIO_CTX) AUDIO_CTX = new Ctx();
          if (AUDIO_CTX.state === 'suspended') AUDIO_CTX.resume().catch(() => {});
        }
        if (!AUDIO_PRIMED) {
          const el = document.getElementById('notify-audio');
          if (el) {
            el.muted = true;
            const p = el.play();
            if (p && typeof p.then === 'function') {
              p.then(() => { el.pause(); el.currentTime = 0; el.muted = false; AUDIO_PRIMED = true; }).catch(() => { el.muted = false; });
            }
          }
        }
      } catch (e) {}
    }

    document.addEventListener('click', unlockAudio, { passive: true });
    document.addEventListener('keydown', unlockAudio, { passive: true });

    function playFallbackChime() {
      try {
        const Ctx = window.AudioContext || window.webkitAudioContext;
        if (!Ctx) return;
        if (!AUDIO_CTX) AUDIO_CTX = new Ctx();
        const run = () => {
          const now = AUDIO_CTX.currentTime + 0.02;
          [1046.5, 1318.5, 1568.0].forEach((freq, i) => {
            const osc = AUDIO_CTX.createOscillator();
            const g = AUDIO_CTX.createGain();
            osc.type = 'triangle';
            osc.frequency.setValueAtTime(freq, now + i * 0.11);
            g.gain.setValueAtTime(0.001, now + i * 0.11);
            g.gain.exponentialRampToValueAtTime(0.35, now + i * 0.11 + 0.015);
            g.gain.exponentialRampToValueAtTime(0.0001, now + i * 0.11 + 0.34);
            osc.connect(g);
            g.connect(AUDIO_CTX.destination);
            osc.start(now + i * 0.11);
            osc.stop(now + i * 0.11 + 0.36);
          });
        };
        if (AUDIO_CTX.state === 'suspended') AUDIO_CTX.resume().then(run).catch(() => {});
        else run();
      } catch (e) {}
    }

    function playNotifySound(force = false) {
      if (SOUND_MUTED && !force) return;
      const el = document.getElementById('notify-audio');
      if (el) {
        try {
          el.muted = false;
          el.volume = 1.0;
          el.currentTime = 0;
          const p = el.play();
          if (p && typeof p.catch === 'function') p.catch(() => playFallbackChime());
          return;
        } catch (e) {}
      }
      playFallbackChime();
    }

    function toggleSound() {
      unlockAudio();
      SOUND_MUTED = !SOUND_MUTED;
      localStorage.setItem('monster_lc_client_muted', SOUND_MUTED ? '1' : '0');
      updateSoundBtn();
      if (!SOUND_MUTED) playNotifySound(true);
    }

    function refreshNotifyUI() {
      const bar = document.getElementById('notify-bar');
      const barText = document.getElementById('notify-bar-text');
      const barBtn = document.getElementById('notify-bar-btn');
      const btn = document.getElementById('btn-notify');
      if (!('Notification' in window)) {
        if (bar) bar.style.display = 'none';
        if (btn) btn.style.display = 'none';
        return;
      }
      const perm = Notification.permission;
      if (btn) {
        btn.classList.remove('active', 'warn', 'blocked');
        if (perm === 'granted') {
          btn.textContent = '🔔';
          btn.classList.add('active');
          btn.title = 'Desktop popups enabled (click to test)';
        } else if (perm === 'denied') {
          btn.textContent = '🔕';
          btn.classList.add('blocked');
          btn.title = 'Desktop popups blocked in browser settings';
        } else {
          btn.textContent = '🔔';
          btn.classList.add('warn');
          btn.title = 'Click to enable desktop popups';
        }
      }
      if (bar) {
        bar.classList.remove('warn');
        if (perm === 'default') {
          barText.textContent = 'Turn on desktop popups so you don\'t miss our replies.';
          barBtn.style.display = 'inline-block';
          bar.style.display = 'flex';
        } else if (perm === 'denied') {
          barText.textContent = 'Desktop popups are blocked in your browser settings.';
          barBtn.style.display = 'none';
          bar.classList.add('warn');
          bar.style.display = 'flex';
        } else {
          bar.style.display = 'none';
        }
      }
    }

    async function showOsNotification(title, body, tag) {
      if (!('Notification' in window) || Notification.permission !== 'granted') return;
      const opts = {
        body: body,
        icon: '/livechat-icon.png',
        badge: '/livechat-icon.png',
        tag: tag,
        renotify: true,
        requireInteraction: true
      };
      try {
        if (SW_REG && typeof SW_REG.showNotification === 'function') {
          await SW_REG.showNotification(title, opts);
          return;
        }
      } catch (e) {}
      try {
        const n = new Notification(title, opts);
        n.onclick = () => {
          window.focus();
          clearUnreadState();
          n.close();
        };
      } catch (e) {}
    }

    async function enableDesktopAlerts(silent = false) {
      unlockAudio();
      if (!('Notification' in window)) return;
      if (Notification.permission === 'denied') {
        refreshNotifyUI();
        return;
      }
      let perm = Notification.permission;
      if (perm === 'default') {
        try { perm = await Notification.requestPermission(); } catch (e) {}
      }
      refreshNotifyUI();
      if (perm === 'granted' && !silent) {
        playNotifySound(true);
        await showOsNotification(SUPPORT_NAME, 'Desktop reply popups are active on this PC.', 'lc-test-' + Date.now());
      }
    }

    function fireDesktopPopup(msg) {
      const sender = msg.sender_name || SUPPORT_NAME;
      const body = (msg.body || (msg.media_orig_name ? ('📎 ' + msg.media_orig_name) : 'New support message')).slice(0, 180);
      showOsNotification('Reply from ' + sender, body, 'lc-reply-' + (msg.id || Date.now()));
    }

    function showReplyToast(msg) {
      const box = document.getElementById('reply-toast');
      const txt = document.getElementById('reply-toast-text');
      if (!box || !txt) return;
      const snippet = msg.body || (msg.media_orig_name ? ('📎 ' + msg.media_orig_name) : 'New message');
      txt.textContent = '💬 ' + (msg.sender_name || SHORT_NAME) + ': ' + snippet.slice(0, 90);
      box.style.display = 'flex';
      clearTimeout(TOAST_TIMER);
      TOAST_TIMER = setTimeout(hideReplyToast, 8000);
    }

    function hideReplyToast() {
      const box = document.getElementById('reply-toast');
      if (box) box.style.display = 'none';
    }

    function startTitleFlash() {
      if (!document.hidden && document.hasFocus()) return;
      stopTitleFlash();
      let on = true;
      document.title = `(${UNREAD_COUNT || 1}) New Reply — ${SHORT_NAME}`;
      TITLE_FLASH_TIMER = setInterval(() => {
        on = !on;
        document.title = on ? `(${UNREAD_COUNT || 1}) New Reply — ${SHORT_NAME}` : BASE_TITLE;
      }, 1000);
    }

    function stopTitleFlash() {
      if (TITLE_FLASH_TIMER) {
        clearInterval(TITLE_FLASH_TIMER);
        TITLE_FLASH_TIMER = null;
      }
      document.title = BASE_TITLE;
    }

    window.addEventListener('focus', clearUnreadState);
    document.addEventListener('visibilitychange', () => {
      if (!document.hidden && document.hasFocus()) clearUnreadState();
    });

    function notifyParentWidget(msg) {
      try {
        if (window.parent && window.parent !== window) {
          window.parent.postMessage({
            type: 'monster_lc_reply',
            sender: msg.sender_name || SUPPORT_NAME,
            body: msg.body || (msg.media_orig_name ? ('📎 ' + msg.media_orig_name) : 'New attachment')
          }, '*');
        }
      } catch (e) {}
    }

    function showChatView() {
      document.getElementById('intro-form').style.display = 'none';
      document.getElementById('chat-wrap').style.display = 'flex';
    }

    function resetSession() {
      localStorage.removeItem(STORAGE_KEY);
      SESSION_ID = '';
      VISITOR_TOKEN = '';
      INITIALIZED = false;
      LAST_SEEN_OUT_ID = 0;
      clearUnreadState();
      hideReplyToast();
      document.getElementById('closed-banner').style.display = 'none';
      document.getElementById('chat-wrap').style.display = 'none';
      document.getElementById('intro-form').style.display = 'flex';
      document.getElementById('in-first').value = '';
    }

    async function startChat(e) {
      e.preventDefault();
      unlockAudio();
      enableDesktopAlerts(true);

      const btn = document.getElementById('btn-start');
      const name = document.getElementById('in-name').value.trim();
      const email = document.getElementById('in-email').value.trim();
      const firstMsg = document.getElementById('in-first').value.trim();
      if (!name || !firstMsg) return;
      btn.disabled = true;
      btn.textContent = 'Connecting...';

      try {
        const r = await fetch('/api/livechat/public/start', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            visitor_name: name,
            visitor_email: email,
            source: SOURCE,
            device_name: DEVICE,
            os_user: OS_USER,
            rustdesk_id: RUSTDESK_ID,
            page_url: PAGE_URL
          })
        });
        const d = await r.json();
        if (!r.ok) throw new Error(d.detail || 'Could not start chat');
        SESSION_ID = d.session_id;
        VISITOR_TOKEN = d.visitor_token;
        localStorage.setItem(STORAGE_KEY, JSON.stringify({ session_id: SESSION_ID, visitor_token: VISITOR_TOKEN }));

        await fetch('/api/livechat/public/send', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            session_id: SESSION_ID,
            visitor_token: VISITOR_TOKEN,
            body: firstMsg,
            visitor_name: name,
            visitor_email: email
          })
        });
        showChatView();
        await pollMessages();
      } catch (err) {
        alert(err.message || 'Connection failed');
      } finally {
        btn.disabled = false;
        btn.textContent = 'Start Live Chat';
      }
    }

    async function uploadFile(file) {
      if (!file || !SESSION_ID || !VISITOR_TOKEN) return;
      if (file.size > 15 * 1024 * 1024) {
        alert('Max file size is 15 MB.');
        return;
      }
      const inp = document.getElementById('msg-input');
      const btn = document.getElementById('btn-send');
      const caption = inp.value.trim();
      btn.disabled = true;
      btn.textContent = 'Uploading...';

      try {
        const dataUrl = await new Promise((resolve, reject) => {
          const reader = new FileReader();
          reader.onload = () => resolve(reader.result);
          reader.onerror = reject;
          reader.readAsDataURL(file);
        });
        const fname = file.name || ('screenshot-' + Date.now() + '.png');
        const r = await fetch('/api/livechat/public/send-media', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            session_id: SESSION_ID,
            visitor_token: VISITOR_TOKEN,
            filename: fname,
            mime_type: file.type || 'application/octet-stream',
            data_base64: dataUrl,
            caption: caption
          })
        });
        if (r.ok) {
          inp.value = '';
          await pollMessages();
        } else {
          const d = await r.json().catch(() => ({}));
          alert(d.detail || 'Upload failed.');
        }
      } catch (err) {
        alert('Upload failed.');
      } finally {
        btn.disabled = false;
        btn.textContent = 'Send';
      }
    }

    function handleFileInput(e) {
      const file = e.target.files && e.target.files[0];
      e.target.value = '';
      if (file) uploadFile(file);
    }

    function handlePaste(e) {
      const items = e.clipboardData && e.clipboardData.items;
      if (!items) return;
      for (let i = 0; i < items.length; i++) {
        if (items[i].kind === 'file') {
          const file = items[i].getAsFile();
          if (file) {
            e.preventDefault();
            uploadFile(file);
            return;
          }
        }
      }
    }

    async function sendMessage(e) {
      e.preventDefault();
      unlockAudio();
      clearUnreadState();
      enableDesktopAlerts(true);

      if (!SESSION_ID || !VISITOR_TOKEN) return;
      const inp = document.getElementById('msg-input');
      const txt = inp.value.trim();
      if (!txt) return;
      inp.value = '';

      const r = await fetch('/api/livechat/public/send', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ session_id: SESSION_ID, visitor_token: VISITOR_TOKEN, body: txt })
      });
      if (r.ok) {
        await pollMessages();
      } else {
        inp.value = txt;
      }
    }

    function handleKey(e) {
      if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        sendMessage(e);
      }
    }

    async function pollMessages() {
      if (!SESSION_ID || !VISITOR_TOKEN) return;
      try {
        const r = await fetch(`/api/livechat/public/messages?session_id=${encodeURIComponent(SESSION_ID)}&token=${encodeURIComponent(VISITOR_TOKEN)}`);
        if (r.status === 404 || r.status === 403) {
          resetSession();
          return;
        }
        if (!r.ok) return;
        const d = await r.json();
        const msgs = d.messages || [];

        document.getElementById('closed-banner').style.display = (d.status === 'closed') ? 'flex' : 'none';

        const staffMsgs = msgs.filter(m => m && m.direction === 'out' && m.id);
        const maxOutId = staffMsgs.length ? Math.max(...staffMsgs.map(m => Number(m.id))) : 0;

        if (!INITIALIZED) {
          LAST_SEEN_OUT_ID = maxOutId;
          INITIALIZED = true;
        } else if (maxOutId > LAST_SEEN_OUT_ID) {
          const newStaffMsgs = staffMsgs.filter(m => Number(m.id) > LAST_SEEN_OUT_ID);
          const newest = newStaffMsgs[newStaffMsgs.length - 1];
          LAST_SEEN_OUT_ID = maxOutId;

          if (document.hidden || !document.hasFocus()) {
            UNREAD_COUNT += newStaffMsgs.length;
            updateTaskbarBadge(UNREAD_COUNT);
            startTitleFlash();
          }

          playNotifySound(false);
          fireDesktopPopup(newest);
          showReplyToast(newest);
          notifyParentWidget(newest);
        }

        const box = document.getElementById('msgs');
        const atBottom = (box.scrollHeight - box.scrollTop - box.clientHeight) < 80;
        box.innerHTML = msgs.length ? msgs.map(m => {
          const isMe = m.direction === 'in';
          const ts = m.ts ? new Date(m.ts * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : '';
          let mediaHtml = '';
          if (m.media_file) {
            const url = `/api/livechat/public/media/${encodeURIComponent(m.media_file)}?session_id=${encodeURIComponent(SESSION_ID)}&token=${encodeURIComponent(VISITOR_TOKEN)}`;
            const mime = (m.media_mime || '').toLowerCase();
            if (mime.startsWith('image/') && !mime.includes('svg')) {
              mediaHtml = `<a href="${url}" target="_blank" rel="noopener noreferrer"><img class="msg-img" src="${url}" loading="lazy" alt="${esc(m.media_orig_name || 'Screenshot')}"></a>`;
            } else {
              mediaHtml = `<a class="msg-file" href="${url}" target="_blank" rel="noopener noreferrer">📎 ${esc(m.media_orig_name || m.media_file)} ↗</a>`;
            }
          }
          const bodyHtml = m.body ? `<div class="msg-body">${esc(m.body)}</div>` : '';
          return `<div class="row ${isMe ? 'me' : 'staff'}"><div class="bubble"><div class="meta">${isMe ? 'You' : esc(m.sender_name || SUPPORT_NAME)}</div>${mediaHtml}${bodyHtml}<div class="ts">${esc(ts)}</div></div></div>`;
        }).join('') : '<div style="text-align:center;color:#64748b;font-size:12px;margin-top:20px;">Connected — send a message or paste a screenshot below.</div>';

        if (atBottom || msgs.length <= 2) box.scrollTop = box.scrollHeight;
      } catch (e) {}
    }

    (async function init() {
      updateSoundBtn();
      refreshNotifyUI();
      loadPublicHoursStatus();
      try {
        const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || 'null');
        if (saved && saved.session_id && saved.visitor_token) {
          SESSION_ID = saved.session_id;
          VISITOR_TOKEN = saved.visitor_token;
          showChatView();
          await pollMessages();
        } else if (DEVICE) {
          const r = await fetch('/api/livechat/public/start', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              visitor_name: OS_USER || DEVICE,
              source: SOURCE,
              device_name: DEVICE,
              os_user: OS_USER,
              rustdesk_id: RUSTDESK_ID
            })
          });
          if (r.ok) {
            const d = await r.json();
            SESSION_ID = d.session_id;
            VISITOR_TOKEN = d.visitor_token;
            localStorage.setItem(STORAGE_KEY, JSON.stringify({ session_id: SESSION_ID, visitor_token: VISITOR_TOKEN }));
            showChatView();
            await pollMessages();
          }
        }
      } catch (e) {}
      setInterval(pollMessages, 3000);
    })();
  </script>
</body>
</html>
"""


WIDGET_LOADER_JS = r"""(function() {
  if (window.__monsterItChatLoaded) return;
  window.__monsterItChatLoaded = true;

  var scriptEl = document.currentScript;
  var origin = (scriptEl && scriptEl.src) ? new URL(scriptEl.src).origin : window.location.origin;
  var SUPPORT_NAME = __SUPPORT_NAME_JSON__;
  var WIDGET_LABEL = __WIDGET_LABEL_JSON__;
  var ACCENT_BG = __ACCENT_COLOR_JSON__;
  var ACCENT_HOVER = __ACCENT_HOVER_JSON__;
  var ACCENT_TEXT = __ACCENT_TEXT_JSON__;
  var IS_RIGHT = __IS_RIGHT_BOOL__;

  var origTitle = document.title;
  var titleTimer = null;
  var unread = 0;

  var wrap = document.createElement('div');
  wrap.style.cssText = 'position:fixed;bottom:20px;' + (IS_RIGHT ? 'right:20px;align-items:flex-end;' : 'left:20px;align-items:flex-start;') + 'z-index:2147483000;font-family:Inter,system-ui,sans-serif;display:flex;flex-direction:column;';

  var frameBox = document.createElement('div');
  frameBox.style.cssText = 'display:none;width:370px;max-width:calc(100vw - 28px);height:540px;max-height:calc(100vh - 96px);margin-bottom:12px;border-radius:12px;overflow:hidden;box-shadow:0 20px 50px rgba(0,0,0,0.55);border:1px solid #262c3a;background:#0b0e14;';

  var iframe = document.createElement('iframe');
  iframe.style.cssText = 'width:100%;height:100%;border:0;display:block;';
  iframe.title = SUPPORT_NAME;
  var iframeLoaded = false;

  var popup = document.createElement('div');
  popup.style.cssText = 'display:none;max-width:300px;margin-bottom:10px;padding:11px 13px;border-radius:10px;background:#151921;color:#f1f5f9;border:1px solid ' + ACCENT_BG + ';box-shadow:0 12px 30px rgba(0,0,0,0.45);cursor:pointer;font-size:13px;line-height:1.4;';
  var popupTitle = document.createElement('div');
  popupTitle.style.cssText = 'font-size:11px;font-weight:700;color:' + ACCENT_HOVER + ';margin-bottom:4px;';
  var popupBody = document.createElement('div');
  popupBody.style.cssText = 'font-size:12px;color:#e2e8f0;word-break:break-word;';
  popup.appendChild(popupTitle);
  popup.appendChild(popupBody);

  var btn = document.createElement('button');
  btn.type = 'button';
  btn.setAttribute('aria-label', 'Open ' + SUPPORT_NAME);
  btn.style.cssText = 'position:relative;display:flex;align-items:center;gap:8px;' + (IS_RIGHT ? 'margin-left:auto;' : 'margin-right:auto;') + 'background:' + ACCENT_BG + ';color:' + ACCENT_TEXT + ';border:none;border-radius:999px;padding:12px 18px;font-size:14px;font-weight:700;cursor:pointer;transition:background 0.2s ease;box-shadow:0 10px 25px rgba(0,0,0,0.35);';
  var btnIcon = document.createElement('span');
  btnIcon.textContent = '💬';
  var btnText = document.createElement('span');
  btnText.textContent = WIDGET_LABEL;
  btn.appendChild(btnIcon);
  btn.appendChild(btnText);
  btn.addEventListener('mouseenter', function() { btn.style.setProperty('background', ACCENT_HOVER, 'important'); });
  btn.addEventListener('mouseleave', function() { btn.style.setProperty('background', ACCENT_BG, 'important'); });

  var badge = document.createElement('span');
  badge.style.cssText = 'display:none;position:absolute;top:-6px;right:-6px;min-width:20px;height:20px;padding:0 5px;border-radius:999px;background:#ef4444;color:#fff;font-size:11px;font-weight:700;align-items:center;justify-content:center;box-shadow:0 2px 6px rgba(0,0,0,0.4);';
  btn.appendChild(badge);

  function stopTitleFlash() {
    if (titleTimer) { clearInterval(titleTimer); titleTimer = null; }
    document.title = origTitle;
  }

  function clearUnread() {
    unread = 0;
    badge.style.display = 'none';
    popup.style.display = 'none';
    stopTitleFlash();
  }

  function openChat() {
    if (!iframeLoaded) {
      iframe.src = origin + '/chat?source=website&page=' + encodeURIComponent(window.location.href);
      iframeLoaded = true;
    }
    frameBox.style.display = 'block';
    btnIcon.textContent = '✕';
    btnText.textContent = 'Close Chat';
    clearUnread();
  }

  btn.addEventListener('click', function() {
    var opening = frameBox.style.display === 'none';
    if (opening) {
      openChat();
    } else {
      frameBox.style.display = 'none';
      btnIcon.textContent = '💬';
      btnText.textContent = WIDGET_LABEL;
    }
  });

  popup.addEventListener('click', openChat);

  window.addEventListener('message', function(ev) {
    if (ev.origin !== origin || !ev.data || ev.data.type !== 'monster_lc_reply') return;
    if (frameBox.style.display === 'none') {
      unread += 1;
      badge.textContent = String(unread);
      badge.style.display = 'flex';
      popupTitle.textContent = '💬 ' + (ev.data.sender || SUPPORT_NAME);
      popupBody.textContent = String(ev.data.body || 'New support message').slice(0, 140);
      popup.style.display = 'block';
      if (!titleTimer) {
        var on = true;
        titleTimer = setInterval(function() {
          on = !on;
          document.title = on ? '💬 New Support Reply!' : origTitle;
        }, 1000);
      }
    }
  });

  window.addEventListener('focus', stopTitleFlash);

  frameBox.appendChild(iframe);
  wrap.appendChild(frameBox);
  wrap.appendChild(popup);
  wrap.appendChild(btn);
  document.body.appendChild(wrap);
})();
"""


def register_livechat(app, get_db, require_session):
    os.makedirs(LC_MEDIA_DIR, exist_ok=True)

    def _ensure_tables():
        conn = get_db()
        try:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS livechat_sessions (
                    session_id TEXT PRIMARY KEY,
                    visitor_token TEXT NOT NULL,
                    visitor_name TEXT DEFAULT '',
                    visitor_email TEXT DEFAULT '',
                    source TEXT DEFAULT 'website',
                    device_name TEXT DEFAULT '',
                    os_user TEXT DEFAULT '',
                    rustdesk_id TEXT DEFAULT '',
                    page_url TEXT DEFAULT '',
                    status TEXT DEFAULT 'pending',
                    last_message TEXT DEFAULT '',
                    last_ts INTEGER DEFAULT 0,
                    unread_count INTEGER DEFAULT 0,
                    notes TEXT DEFAULT '',
                    last_auto_reply_ts INTEGER DEFAULT 0,
                    created_at INTEGER NOT NULL
                )
            """)
            sess_cols = {r["name"] for r in conn.execute("PRAGMA table_info(livechat_sessions)").fetchall()}
            if "last_auto_reply_ts" not in sess_cols:
                conn.execute("ALTER TABLE livechat_sessions ADD COLUMN last_auto_reply_ts INTEGER DEFAULT 0")

            conn.execute("""
                CREATE TABLE IF NOT EXISTS livechat_messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    direction TEXT NOT NULL,
                    sender_name TEXT DEFAULT '',
                    body TEXT NOT NULL,
                    media_file TEXT DEFAULT '',
                    media_mime TEXT DEFAULT '',
                    media_orig_name TEXT DEFAULT '',
                    ts INTEGER NOT NULL
                )
            """)
            existing_cols = {r["name"] for r in conn.execute("PRAGMA table_info(livechat_messages)").fetchall()}
            for col_def in (
                "media_file TEXT DEFAULT ''",
                "media_mime TEXT DEFAULT ''",
                "media_orig_name TEXT DEFAULT ''",
            ):
                if col_def.split()[0] not in existing_cols:
                    conn.execute(f"ALTER TABLE livechat_messages ADD COLUMN {col_def}")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_lc_msg_sess_ts ON livechat_messages(session_id, ts)")

            conn.execute("""
                CREATE TABLE IF NOT EXISTS livechat_settings (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    enabled INTEGER DEFAULT 1,
                    timezone TEXT DEFAULT 'Europe/London',
                    work_days TEXT DEFAULT '[0,1,2,3,4]',
                    start_time TEXT DEFAULT '09:00',
                    end_time TEXT DEFAULT '17:30',
                    response_time_label TEXT DEFAULT 'Usually replies within 15 minutes',
                    in_hours_enabled INTEGER DEFAULT 1,
                    in_hours_message TEXT DEFAULT '',
                    ooh_enabled INTEGER DEFAULT 1,
                    ooh_message TEXT DEFAULT '',
                    cooldown_minutes INTEGER DEFAULT 60
                )
            """)
            conn.execute(
                """INSERT OR IGNORE INTO livechat_settings
                   (id, enabled, timezone, work_days, start_time, end_time, response_time_label,
                    in_hours_enabled, in_hours_message, ooh_enabled, ooh_message, cooldown_minutes)
                   VALUES (1, 1, 'Europe/London', '[0,1,2,3,4]', '09:00', '17:30',
                           'Usually replies within 15 minutes', 1, ?, 1, ?, 60)""",
                (DEFAULT_IN_HOURS_MSG, DEFAULT_OOH_MSG)
            )

            conn.execute("""
                UPDATE livechat_sessions
                SET status='pending', unread_count=0
                WHERE status='open'
                  AND NOT EXISTS (SELECT 1 FROM livechat_messages m WHERE m.session_id = livechat_sessions.session_id)
            """)
            conn.commit()
        finally:
            conn.close()

    _ensure_tables()

    def _load_settings(conn) -> Dict[str, Any]:
        row = conn.execute("SELECT * FROM livechat_settings WHERE id=1").fetchone()
        if not row:
            return {
                "enabled": True,
                "timezone": "Europe/London",
                "work_days": [0, 1, 2, 3, 4],
                "start_time": "09:00",
                "end_time": "17:30",
                "response_time_label": "Usually replies within 15 minutes",
                "in_hours_enabled": True,
                "in_hours_message": DEFAULT_IN_HOURS_MSG,
                "ooh_enabled": True,
                "ooh_message": DEFAULT_OOH_MSG,
                "cooldown_minutes": 60,
            }
        try:
            days = json.loads(row["work_days"] or "[0,1,2,3,4]")
            days = sorted({int(d) for d in days if 0 <= int(d) <= 6})
        except Exception:
            days = [0, 1, 2, 3, 4]
        return {
            "enabled": bool(row["enabled"]),
            "timezone": row["timezone"] or "Europe/London",
            "work_days": days,
            "start_time": row["start_time"] or "09:00",
            "end_time": row["end_time"] or "17:30",
            "response_time_label": row["response_time_label"] or "Usually replies within 15 minutes",
            "in_hours_enabled": bool(row["in_hours_enabled"]),
            "in_hours_message": row["in_hours_message"] if row["in_hours_message"] is not None else DEFAULT_IN_HOURS_MSG,
            "ooh_enabled": bool(row["ooh_enabled"]),
            "ooh_message": row["ooh_message"] if row["ooh_message"] is not None else DEFAULT_OOH_MSG,
            "cooldown_minutes": max(1, int(row["cooldown_minutes"] or 60)),
        }

    def _format_hours_summary(cfg: Dict[str, Any]) -> str:
        day_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        days = cfg.get("work_days") or []
        if days == [0, 1, 2, 3, 4]:
            day_str = "Mon–Fri"
        elif days == [0, 1, 2, 3, 4, 5, 6]:
            day_str = "Every day"
        elif not days:
            day_str = "Closed"
        else:
            day_str = ", ".join(day_names[d] for d in days if 0 <= d <= 6)
        return f"{day_str} {cfg.get('start_time', '09:00')}–{cfg.get('end_time', '17:30')} UK"

    def _maybe_send_auto_reply(conn, session_id: str, now_ts: int):
        cfg = _load_settings(conn)
        if not cfg["enabled"]:
            return

        cooldown_sec = max(1, int(cfg["cooldown_minutes"])) * 60
        sess_row = conn.execute(
            "SELECT last_auto_reply_ts FROM livechat_sessions WHERE session_id=?",
            (session_id,)
        ).fetchone()
        last_auto = int(sess_row["last_auto_reply_ts"] or 0) if sess_row else 0
        if last_auto > 0 and (now_ts - last_auto) < cooldown_sec:
            return

        human_reply = conn.execute(
            """SELECT ts FROM livechat_messages
               WHERE session_id=? AND direction='out' AND sender_name NOT LIKE '%Auto-Reply'
               ORDER BY id DESC LIMIT 1""",
            (session_id,)
        ).fetchone()
        if human_reply and (now_ts - int(human_reply["ts"] or 0)) < cooldown_sec:
            return

        in_hours, _ = _is_in_working_hours(cfg)
        if in_hours:
            if not cfg["in_hours_enabled"]:
                return
            reply_text = (cfg["in_hours_message"] or "").strip()
        else:
            if not cfg["ooh_enabled"]:
                return
            reply_text = (cfg["ooh_message"] or "").strip()

        if not reply_text:
            return

        brand = get_branding_dict(conn)
        auto_sender = f"{brand['short_name']} Auto-Reply"
        conn.execute(
            "INSERT INTO livechat_messages (session_id, direction, sender_name, body, ts) VALUES (?, 'out', ?, ?, ?)",
            (session_id, auto_sender, reply_text[:4000], now_ts)
        )
        conn.execute(
            "UPDATE livechat_sessions SET last_auto_reply_ts=? WHERE session_id=?",
            (now_ts, session_id)
        )

    def _media_file_response(stored_name: str, mime: str, orig_name: str) -> FileResponse:
        safe = os.path.basename(stored_name)
        fpath = os.path.join(LC_MEDIA_DIR, safe)
        if not os.path.isfile(fpath):
            raise HTTPException(status_code=404, detail="Attachment not found")
        clean_mime = (mime or "application/octet-stream").split(";")[0].strip().lower()
        if clean_mime in INLINE_IMAGE_MIMES:
            return FileResponse(fpath, media_type=clean_mime)
        return FileResponse(fpath, media_type="application/octet-stream", filename=orig_name or safe)

    # --- PUBLIC CUSTOMER ROUTES ---
    @router.get("/api/livechat/public/status")
    async def get_public_livechat_status():
        conn = get_db()
        try:
            cfg = _load_settings(conn)
        finally:
            conn.close()
        in_hours, now_local = _is_in_working_hours(cfg)
        return {
            "in_hours": in_hours,
            "response_time_label": cfg["response_time_label"],
            "hours_summary": _format_hours_summary(cfg),
            "server_time": now_local.strftime("%a %H:%M"),
        }

    @router.get("/livechat-manifest.json")
    async def serve_livechat_manifest():
        conn = get_db()
        try:
            brand = get_branding_dict(conn)
        finally:
            conn.close()
        manifest = {
            "name": brand["support_name"],
            "short_name": brand["short_name"],
            "start_url": "/chat",
            "display": "standalone",
            "background_color": "#0b0e14",
            "theme_color": "#151921",
            "icons": [
                {"src": "/livechat-icon.png", "sizes": "192x192", "type": "image/png"},
                {"src": "/livechat-icon.png", "sizes": "512x512", "type": "image/png"}
            ]
        }
        return Response(
            content=json.dumps(manifest),
            media_type="application/manifest+json",
            headers={"Cache-Control": "no-cache"}
        )

    @router.get("/livechat-sw.js")
    async def serve_livechat_sw():
        return Response(
            content=SERVICE_WORKER_JS,
            media_type="application/javascript",
            headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"}
        )

    @router.get("/livechat-notify")
    async def serve_livechat_notify_sound():
        for fpath, mime in NOTIFY_SOUND_CANDIDATES:
            if os.path.isfile(fpath):
                return FileResponse(
                    fpath,
                    media_type=mime,
                    headers={"Cache-Control": "public, max-age=3600"}
                )
        raise HTTPException(status_code=404, detail="Notification sound not found")

    @router.get("/livechat-icon.png")
    async def serve_livechat_icon():
        if not os.path.isfile(ICON_PATH):
            raise HTTPException(status_code=404, detail="Icon not found")
        return FileResponse(
            ICON_PATH,
            media_type="image/png",
            headers={"Cache-Control": "public, max-age=3600"}
        )

    @router.get("/livechat-icon.ico")
    async def serve_livechat_ico():
        if not os.path.isfile(ICON_PATH):
            raise HTTPException(status_code=404, detail="Icon not found")
        with open(ICON_PATH, "rb") as f:
            png_bytes = f.read()
        if len(png_bytes) < 24 or png_bytes[:8] != b"\x89PNG\r\n\x1a\n":
            raise HTTPException(status_code=500, detail="LogoIcon.png is not a valid PNG")
        w, h = struct.unpack(">II", png_bytes[16:24])
        bw = 0 if w >= 256 else w
        bh = 0 if h >= 256 else h
        ico_header = struct.pack("<HHHBBBBHHII", 0, 1, 1, bw, bh, 0, 0, 1, 32, len(png_bytes), 22)
        return Response(
            content=ico_header + png_bytes,
            media_type="image/x-icon",
            headers={"Cache-Control": "public, max-age=3600"}
        )

    @router.get("/chat", response_class=HTMLResponse)
    async def serve_livechat_page():
        conn = get_db()
        try:
            b = get_branding_dict(conn)
        finally:
            conn.close()

        rendered = (
            CHAT_PAGE_HTML
            .replace("__SUPPORT_NAME_HTML__", html.escape(b["support_name"]))
            .replace("__SHORT_NAME_HTML__", html.escape(b["short_name"]))
            .replace("__SUPPORT_NAME_JSON__", json.dumps(b["support_name"]))
            .replace("__SHORT_NAME_JSON__", json.dumps(b["short_name"]))
            .replace("__ACCENT_COLOR__", b["accent_color"])
            .replace("__ACCENT_HOVER__", b["accent_hover"])
            .replace("__ACCENT_TEXT__", b["accent_text"])
        )
        embed = (b.get("embed_domains") or "").strip()
        csp_ancestors = f"'self' {embed} http://localhost:*" if embed else "'self' http://localhost:*"
        return HTMLResponse(
            content=rendered,
            headers={
                "Content-Security-Policy": f"frame-ancestors {csp_ancestors};",
                "Cache-Control": "no-store",
            }
        )

    @router.get("/livechat-widget.js")
    async def serve_livechat_widget_js():
        conn = get_db()
        try:
            b = get_branding_dict(conn)
        finally:
            conn.close()

        rendered_js = (
            WIDGET_LOADER_JS
            .replace("__SUPPORT_NAME_JSON__", json.dumps(b["support_name"]))
            .replace("__WIDGET_LABEL_JSON__", json.dumps(b["widget_label"]))
            .replace("__ACCENT_COLOR_JSON__", json.dumps(b["accent_color"]))
            .replace("__ACCENT_HOVER_JSON__", json.dumps(b["accent_hover"]))
            .replace("__ACCENT_TEXT_JSON__", json.dumps(b["accent_text"]))
            .replace("__IS_RIGHT_BOOL__", "true" if b.get("widget_position") == "right" else "false")
        )
        return Response(
            content=rendered_js,
            media_type="application/javascript",
            headers={"Cache-Control": "public, max-age=60"}
        )

    @router.post("/api/livechat/public/start")
    async def start_livechat_session(req: LiveChatStartPayload, request: Request):
        _lc_check_rate(_LC_RATE_START, _lc_client_ip(request), limit=20, window_sec=3600)
        now_ts = int(time.time())
        conn = get_db()
        try:
            if req.session_id and req.visitor_token:
                existing = conn.execute(
                    "SELECT * FROM livechat_sessions WHERE session_id=? AND visitor_token=?",
                    (req.session_id.strip(), req.visitor_token.strip())
                ).fetchone()
                if existing:
                    return {
                        "session_id": existing["session_id"],
                        "visitor_token": existing["visitor_token"],
                        "status": existing["status"],
                    }

            dev_name = (req.device_name or "").strip()[:120]
            os_user = (req.os_user or "").strip()[:120]

            if dev_name:
                pending = conn.execute(
                    """SELECT session_id, visitor_token, status FROM livechat_sessions
                       WHERE status='pending' AND device_name=? AND os_user=?
                       ORDER BY created_at DESC LIMIT 1""",
                    (dev_name, os_user)
                ).fetchone()
                if pending:
                    return {
                        "session_id": pending["session_id"],
                        "visitor_token": pending["visitor_token"],
                        "status": pending["status"],
                    }

            sid = f"lc_{secrets.token_hex(8)}"
            vtok = secrets.token_hex(16)
            src = (req.source or "website").strip().lower()
            if src not in ("website", "windows", "macos"):
                src = "website"
            name = (req.visitor_name or os_user or dev_name or "Website Visitor").strip()[:120]

            conn.execute(
                """INSERT INTO livechat_sessions
                   (session_id, visitor_token, visitor_name, visitor_email, source, device_name, os_user, rustdesk_id, page_url, status, last_ts, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)""",
                (
                    sid,
                    vtok,
                    name,
                    (req.visitor_email or "").strip()[:160],
                    src,
                    dev_name,
                    os_user,
                    (req.rustdesk_id or "").strip()[:60],
                    (req.page_url or "").strip()[:300],
                    now_ts,
                    now_ts,
                )
            )
            conn.commit()
            return {"session_id": sid, "visitor_token": vtok, "status": "pending"}
        finally:
            conn.close()

    @router.get("/api/livechat/public/messages")
    async def get_public_livechat_messages(session_id: str, token: str):
        conn = get_db()
        try:
            sess_row = conn.execute(
                "SELECT session_id, status, visitor_name FROM livechat_sessions WHERE session_id=? AND visitor_token=?",
                (session_id.strip(), token.strip())
            ).fetchone()
            if not sess_row:
                raise HTTPException(status_code=403, detail="Invalid chat session")
            msgs = [dict(r) for r in conn.execute(
                """SELECT id, direction, sender_name, body, media_file, media_mime, media_orig_name, ts
                   FROM livechat_messages WHERE session_id=? ORDER BY ts ASC, id ASC LIMIT 200""",
                (sess_row["session_id"],)
            ).fetchall()]
            return {"status": sess_row["status"], "messages": msgs}
        finally:
            conn.close()

    @router.post("/api/livechat/public/send")
    async def send_public_livechat_message(req: LiveChatVisitorSendPayload, request: Request):
        _lc_check_rate(_LC_RATE_SEND, _lc_client_ip(request), limit=30, window_sec=60)
        body = (req.body or "").strip()
        if not body:
            raise HTTPException(status_code=400, detail="Message cannot be empty")
        if len(body) > 4000:
            body = body[:4000]

        now_ts = int(time.time())
        conn = get_db()
        try:
            sess_row = conn.execute(
                "SELECT * FROM livechat_sessions WHERE session_id=? AND visitor_token=?",
                (req.session_id.strip(), req.visitor_token.strip())
            ).fetchone()
            if not sess_row:
                raise HTTPException(status_code=403, detail="Invalid chat session")

            sender = (req.visitor_name or sess_row["visitor_name"] or "Visitor").strip()[:120]
            email = (req.visitor_email or sess_row["visitor_email"] or "").strip()[:160]

            conn.execute(
                "INSERT INTO livechat_messages (session_id, direction, sender_name, body, ts) VALUES (?, 'in', ?, ?, ?)",
                (sess_row["session_id"], sender, body, now_ts)
            )
            conn.execute(
                """UPDATE livechat_sessions
                   SET visitor_name=?, visitor_email=?, status='open', last_message=?, last_ts=?, unread_count=unread_count+1
                   WHERE session_id=?""",
                (sender, email, body[:240], now_ts, sess_row["session_id"])
            )
            _maybe_send_auto_reply(conn, sess_row["session_id"], now_ts)
            conn.commit()
            return {"status": "sent"}
        finally:
            conn.close()

    @router.post("/api/livechat/public/send-media")
    async def send_public_livechat_media(req: LiveChatVisitorMediaPayload, request: Request):
        _lc_check_rate(_LC_RATE_SEND, _lc_client_ip(request), limit=15, window_sec=60)
        conn = get_db()
        try:
            sess_row = conn.execute(
                "SELECT * FROM livechat_sessions WHERE session_id=? AND visitor_token=?",
                (req.session_id.strip(), req.visitor_token.strip())
            ).fetchone()
            if not sess_row:
                raise HTTPException(status_code=403, detail="Invalid chat session")

            stored_name, mime, orig_name = _save_uploaded_media("in", req.filename, req.mime_type or "", req.data_base64)
            caption = (req.caption or "").strip()[:4000]
            sender = (req.visitor_name or sess_row["visitor_name"] or "Visitor").strip()[:120]
            email = (req.visitor_email or sess_row["visitor_email"] or "").strip()[:160]
            now_ts = int(time.time())
            preview = caption if caption else f"📎 {orig_name}"

            conn.execute(
                """INSERT INTO livechat_messages
                   (session_id, direction, sender_name, body, media_file, media_mime, media_orig_name, ts)
                   VALUES (?, 'in', ?, ?, ?, ?, ?, ?)""",
                (sess_row["session_id"], sender, caption, stored_name, mime, orig_name, now_ts)
            )
            conn.execute(
                """UPDATE livechat_sessions
                   SET visitor_name=?, visitor_email=?, status='open', last_message=?, last_ts=?, unread_count=unread_count+1
                   WHERE session_id=?""",
                (sender, email, preview[:240], now_ts, sess_row["session_id"])
            )
            _maybe_send_auto_reply(conn, sess_row["session_id"], now_ts)
            conn.commit()
            return {"status": "sent", "media_file": stored_name}
        finally:
            conn.close()

    @router.get("/api/livechat/public/media/{filename}")
    async def serve_public_livechat_media(filename: str, session_id: str, token: str):
        safe = os.path.basename(filename)
        conn = get_db()
        try:
            sess_row = conn.execute(
                "SELECT session_id FROM livechat_sessions WHERE session_id=? AND visitor_token=?",
                (session_id.strip(), token.strip())
            ).fetchone()
            if not sess_row:
                raise HTTPException(status_code=403, detail="Invalid chat session")
            msg_row = conn.execute(
                "SELECT media_mime, media_orig_name FROM livechat_messages WHERE session_id=? AND media_file=? LIMIT 1",
                (sess_row["session_id"], safe)
            ).fetchone()
            if not msg_row:
                raise HTTPException(status_code=404, detail="Attachment not found")
            return _media_file_response(safe, msg_row["media_mime"], msg_row["media_orig_name"])
        finally:
            conn.close()

    # --- STAFF AUTHENTICATED OPS PORTAL ROUTES ---
    @router.get("/api/livechat/settings")
    async def get_livechat_settings(sess: Dict = Depends(require_session)):
        conn = get_db()
        try:
            cfg = _load_settings(conn)
        finally:
            conn.close()
        in_hours, now_local = _is_in_working_hours(cfg)
        return {
            **cfg,
            "currently_in_hours": in_hours,
            "current_local_time": now_local.strftime("%a %H:%M"),
            "hours_summary": _format_hours_summary(cfg),
        }

    @router.post("/api/livechat/settings")
    async def save_livechat_settings(req: LiveChatSettingsPayload, sess: Dict = Depends(require_session)):
        clean_days = sorted({int(d) for d in req.work_days if 0 <= int(d) <= 6})
        start_t = req.start_time.strip() if len(req.start_time.strip()) == 5 else "09:00"
        end_t = req.end_time.strip() if len(req.end_time.strip()) == 5 else "17:30"
        cooldown = max(1, min(1440, int(req.cooldown_minutes or 60)))

        conn = get_db()
        try:
            conn.execute(
                """UPDATE livechat_settings
                   SET enabled=?, timezone=?, work_days=?, start_time=?, end_time=?,
                       response_time_label=?, in_hours_enabled=?, in_hours_message=?,
                       ooh_enabled=?, ooh_message=?, cooldown_minutes=?
                   WHERE id=1""",
                (
                    1 if req.enabled else 0,
                    (req.timezone or "Europe/London").strip()[:60],
                    json.dumps(clean_days),
                    start_t,
                    end_t,
                    (req.response_time_label or "").strip()[:140],
                    1 if req.in_hours_enabled else 0,
                    (req.in_hours_message or "").strip()[:2000],
                    1 if req.ooh_enabled else 0,
                    (req.ooh_message or "").strip()[:2000],
                    cooldown,
                )
            )
            conn.commit()
            cfg = _load_settings(conn)
        finally:
            conn.close()
        in_hours, now_local = _is_in_working_hours(cfg)
        return {
            "status": "saved",
            "currently_in_hours": in_hours,
            "current_local_time": now_local.strftime("%a %H:%M"),
        }

    @router.get("/api/livechat/media/{filename}")
    async def serve_staff_livechat_media(filename: str, sess: Dict = Depends(require_session)):
        safe = os.path.basename(filename)
        conn = get_db()
        try:
            msg_row = conn.execute(
                "SELECT media_mime, media_orig_name FROM livechat_messages WHERE media_file=? LIMIT 1",
                (safe,)
            ).fetchone()
            mime = msg_row["media_mime"] if msg_row else "application/octet-stream"
            orig = msg_row["media_orig_name"] if msg_row else safe
            return _media_file_response(safe, mime, orig)
        finally:
            conn.close()

    @router.get("/api/livechat/sync")
    async def sync_livechat_staff(sess: Dict = Depends(require_session)):
        recent_cutoff = int(time.time()) - 600
        conn = get_db()
        try:
            sessions = [dict(r) for r in conn.execute(
                """SELECT session_id, visitor_name, visitor_email, source, device_name, os_user,
                          rustdesk_id, page_url, status, last_message, last_ts, unread_count, notes, created_at
                   FROM livechat_sessions
                   WHERE status != 'pending'
                     AND EXISTS (SELECT 1 FROM livechat_messages m WHERE m.session_id = livechat_sessions.session_id)
                   ORDER BY CASE WHEN status='open' THEN 0 ELSE 1 END, last_ts DESC
                   LIMIT 100"""
            ).fetchall()]
            recent_in = [dict(r) for r in conn.execute(
                """SELECT m.id, m.session_id, m.sender_name, m.body, m.media_orig_name, m.ts, s.source, s.device_name
                   FROM livechat_messages m
                   JOIN livechat_sessions s ON s.session_id = m.session_id
                   WHERE m.direction='in' AND m.ts >= ?
                   ORDER BY m.ts ASC, m.id ASC LIMIT 20""",
                (recent_cutoff,)
            ).fetchall()]
            unread_row = conn.execute(
                """SELECT COALESCE(SUM(unread_count), 0) AS total_unread
                   FROM livechat_sessions
                   WHERE status != 'pending'
                     AND EXISTS (SELECT 1 FROM livechat_messages m WHERE m.session_id = livechat_sessions.session_id)"""
            ).fetchone()
        finally:
            conn.close()

        return {
            "total_unread": int(unread_row["total_unread"]) if unread_row else 0,
            "recent_inbound": recent_in,
            "sessions": sessions,
        }

    @router.get("/api/livechat/sessions/{session_id}/messages")
    async def get_livechat_session_messages(session_id: str, sess: Dict = Depends(require_session)):
        conn = get_db()
        try:
            s = conn.execute(
                """SELECT session_id, visitor_name, visitor_email, source, device_name, os_user,
                          rustdesk_id, page_url, status, last_message, last_ts, unread_count, notes, created_at
                   FROM livechat_sessions WHERE session_id=?""",
                (session_id,)
            ).fetchone()
            if not s:
                raise HTTPException(status_code=404, detail="Chat session not found")
            msgs = [dict(r) for r in conn.execute(
                """SELECT id, session_id, direction, sender_name, body, media_file, media_mime, media_orig_name, ts
                   FROM livechat_messages WHERE session_id=? ORDER BY ts ASC, id ASC LIMIT 200""",
                (session_id,)
            ).fetchall()]
            conn.execute("UPDATE livechat_sessions SET unread_count=0 WHERE session_id=?", (session_id,))
            conn.commit()
            return {"session": dict(s), "messages": msgs}
        finally:
            conn.close()

    @router.post("/api/livechat/sessions/{session_id}/reply")
    async def reply_livechat_staff(session_id: str, req: LiveChatStaffReplyPayload, sess: Dict = Depends(require_session)):
        body = (req.body or "").strip()
        if not body:
            raise HTTPException(status_code=400, detail="Reply cannot be empty")
        now_ts = int(time.time())
        conn = get_db()
        try:
            s = conn.execute("SELECT session_id FROM livechat_sessions WHERE session_id=?", (session_id,)).fetchone()
            if not s:
                raise HTTPException(status_code=404, detail="Chat session not found")
            conn.execute(
                "INSERT INTO livechat_messages (session_id, direction, sender_name, body, ts) VALUES (?, 'out', ?, ?, ?)",
                (session_id, (sess.get("display_name") or sess["username"]), body, now_ts)
            )
            conn.execute(
                "UPDATE livechat_sessions SET status='open', last_message=?, last_ts=?, unread_count=0 WHERE session_id=?",
                (body[:240], now_ts, session_id)
            )
            conn.commit()
            return {"status": "sent"}
        finally:
            conn.close()

    @router.post("/api/livechat/sessions/{session_id}/reply-media")
    async def reply_livechat_staff_media(session_id: str, req: LiveChatStaffMediaPayload, sess: Dict = Depends(require_session)):
        conn = get_db()
        try:
            s = conn.execute("SELECT session_id FROM livechat_sessions WHERE session_id=?", (session_id,)).fetchone()
            if not s:
                raise HTTPException(status_code=404, detail="Chat session not found")
            stored_name, mime, orig_name = _save_uploaded_media("out", req.filename, req.mime_type or "", req.data_base64)
            caption = (req.caption or "").strip()[:4000]
            now_ts = int(time.time())
            preview = caption if caption else f"📎 {orig_name}"

            conn.execute(
                """INSERT INTO livechat_messages
                   (session_id, direction, sender_name, body, media_file, media_mime, media_orig_name, ts)
                   VALUES (?, 'out', ?, ?, ?, ?, ?, ?)""",
                (session_id, (sess.get("display_name") or sess["username"]), caption, stored_name, mime, orig_name, now_ts)
            )
            conn.execute(
                "UPDATE livechat_sessions SET status='open', last_message=?, last_ts=?, unread_count=0 WHERE session_id=?",
                (preview[:240], now_ts, session_id)
            )
            conn.commit()
            return {"status": "sent", "media_file": stored_name}
        finally:
            conn.close()

    @router.post("/api/livechat/sessions/{session_id}/meta")
    async def update_livechat_meta(session_id: str, req: LiveChatMetaPayload, sess: Dict = Depends(require_session)):
        conn = get_db()
        try:
            s = conn.execute("SELECT * FROM livechat_sessions WHERE session_id=?", (session_id,)).fetchone()
            if not s:
                raise HTTPException(status_code=404, detail="Chat session not found")
            new_status = req.status if req.status in ("open", "closed") else s["status"]
            new_notes = req.notes.strip() if req.notes is not None else s["notes"]
            new_name = req.visitor_name.strip() if req.visitor_name is not None else s["visitor_name"]
            new_email = req.visitor_email.strip() if req.visitor_email is not None else s["visitor_email"]
            conn.execute(
                "UPDATE livechat_sessions SET status=?, notes=?, visitor_name=?, visitor_email=? WHERE session_id=?",
                (new_status, new_notes, new_name, new_email, session_id)
            )
            conn.commit()
            return {"status": "updated"}
        finally:
            conn.close()

    @router.delete("/api/livechat/sessions/{session_id}")
    async def delete_livechat_session(session_id: str, sess: Dict = Depends(require_session)):
        conn = get_db()
        try:
            media_files = [
                os.path.basename(r["media_file"])
                for r in conn.execute(
                    "SELECT media_file FROM livechat_messages WHERE session_id=? AND media_file != ''",
                    (session_id,)
                ).fetchall()
                if r["media_file"]
            ]
            conn.execute("DELETE FROM livechat_messages WHERE session_id=?", (session_id,))
            conn.execute("DELETE FROM livechat_sessions WHERE session_id=?", (session_id,))
            conn.commit()
        finally:
            conn.close()

        for fname in media_files:
            fpath = os.path.join(LC_MEDIA_DIR, fname)
            if os.path.isfile(fpath):
                try:
                    os.remove(fpath)
                except OSError:
                    pass
        return {"status": "deleted"}

    app.include_router(router)
