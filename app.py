import os
import re
import ssl
import json
import time
import hmac
import socket
import base64
import hashlib
import secrets
import sqlite3
import asyncio
from datetime import datetime, timezone, timedelta
from urllib.parse import urlparse
from typing import List, Optional, Dict, Any

try:
    from zoneinfo import ZoneInfo
except Exception:
    ZoneInfo = None

import httpx
import pyotp
from fastapi import FastAPI, HTTPException, Request, Response, Depends
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel
from apscheduler.schedulers.asyncio import AsyncIOScheduler

DB_PATH = "/app/data/ops.db"
RUSTDESK_DB_PATH = "/app/rustdesk.sqlite3"

CACHE: Dict[str, Any] = {
    "whmcs": {},
    "whmcs_logs": [],
    "sites": {},
    "servers": {},
    "packages_20i": [],
    "rustdesk_online": {},
    "last_poll": None
}

CPU_STATE: Dict[int, Dict[str, float]] = {}
ALERT_COOLDOWN: Dict[str, float] = {}
LOGIN_ATTEMPTS: Dict[str, Dict[str, float]] = {}
MAX_ATTEMPTS = 5
LOCKOUT_SECONDS = 900

WEEKDAY_KEYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
HHMM_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")

ALLOWED_SETTINGS_KEYS = {
    "whmcs_status_url",
    "whmcs_status_token",
    "whmcs_tracker_url",
    "whmcs_tracker_key",
    "gemini_api_key",
    "gemini_model",
    "api_20i_key",
    "meshcentral_base_url",
    "meshcentral_login_key",
    "meshcentral_user",
    "rustdesk_web_url",
    "alert_webhook_url",
}
SECRET_SETTINGS_KEYS = {"gemini_api_key", "api_20i_key", "meshcentral_login_key"}

STATIC_CACHE_PREFIXES = ("/static/", "/img/", "/livechat-icon.", "/livechat-widget.js", "/livechat-notify")

app = FastAPI(title="Monster IT Operations Portal", docs_url=None, redoc_url=None, openapi_url=None)
HTTP_CLIENT: Optional[httpx.AsyncClient] = None
HTTP_CLIENT_INSECURE: Optional[httpx.AsyncClient] = None


def normalize_role(role: Optional[str]) -> str:
    r = (role or "").strip().lower()
    if r in ("full", "admin"):
        return "full"
    if r == "mid":
        return "mid"
    return "staff"


def default_work_hours() -> Dict[str, Any]:
    return {
        "enabled": False,
        "timezone": "Europe/London",
        "days": {
            "mon": {"enabled": True, "start": "09:00", "end": "17:30"},
            "tue": {"enabled": True, "start": "09:00", "end": "17:30"},
            "wed": {"enabled": True, "start": "09:00", "end": "17:30"},
            "thu": {"enabled": True, "start": "09:00", "end": "17:30"},
            "fri": {"enabled": True, "start": "09:00", "end": "17:30"},
            "sat": {"enabled": False, "start": "09:00", "end": "13:00"},
            "sun": {"enabled": False, "start": "09:00", "end": "13:00"},
        },
    }


def normalize_work_hours(raw: Any) -> Dict[str, Any]:
    base = default_work_hours()
    data: Dict[str, Any] = {}
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                data = parsed
        except Exception:
            data = {}
    elif isinstance(raw, dict):
        data = raw

    if not data:
        return base

    tz_val = str(data.get("timezone") or "Europe/London").strip()[:64] or "Europe/London"
    out_days: Dict[str, Dict[str, Any]] = {}
    raw_days = data.get("days") if isinstance(data.get("days"), dict) else {}

    for day_key in WEEKDAY_KEYS:
        d_def = base["days"][day_key]
        d_in = raw_days.get(day_key) if isinstance(raw_days.get(day_key), dict) else {}
        start_s = str(d_in.get("start") or d_def["start"]).strip()
        end_s = str(d_in.get("end") or d_def["end"]).strip()
        if not HHMM_RE.match(start_s):
            start_s = d_def["start"]
        if not HHMM_RE.match(end_s):
            end_s = d_def["end"]
        out_days[day_key] = {
            "enabled": bool(d_in.get("enabled", d_def["enabled"])),
            "start": start_s,
            "end": end_s,
        }

    return {
        "enabled": bool(data.get("enabled", False)),
        "timezone": tz_val,
        "days": out_days,
    }


def _now_in_timezone(tz_name: str) -> datetime:
    clean_tz = (tz_name or "Europe/London").strip()
    if ZoneInfo is not None:
        try:
            return datetime.now(ZoneInfo(clean_tz))
        except Exception:
            pass

    utc_now = datetime.now(timezone.utc)
    if clean_tz in ("UTC", "GMT", "Etc/UTC"):
        return utc_now

    # Pure-Python fallback for Europe/London & Europe/Dublin (BST/IST: last Sun Mar 01:00 UTC -> last Sun Oct 01:00 UTC)
    if clean_tz in ("Europe/London", "Europe/Dublin", "GB"):
        y = utc_now.year
        mar31 = datetime(y, 3, 31, 1, 0, tzinfo=timezone.utc)
        bst_start = mar31 - timedelta(days=(mar31.weekday() + 1) % 7)
        oct31 = datetime(y, 10, 31, 1, 0, tzinfo=timezone.utc)
        bst_end = oct31 - timedelta(days=(oct31.weekday() + 1) % 7)
        offset = timedelta(hours=1) if (bst_start <= utc_now < bst_end) else timedelta(0)
        return utc_now.astimezone(timezone(offset))

    return datetime.now()


def _hhmm_to_minutes(hhmm: str) -> int:
    h, m = hhmm.split(":", 1)
    return int(h) * 60 + int(m)


def evaluate_work_hours(raw: Any, include_schedule: bool = False) -> Dict[str, Any]:
    wh = normalize_work_hours(raw)
    now_local = _now_in_timezone(wh["timezone"])
    day_idx = now_local.weekday()
    today_key = WEEKDAY_KEYS[day_idx]
    prev_key = WEEKDAY_KEYS[(day_idx - 1) % 7]
    cur_mins = now_local.hour * 60 + now_local.minute

    if not wh["enabled"]:
        res = {
            "enabled": False,
            "in_hours": True,
            "muted": False,
            "timezone": wh["timezone"],
            "local_time": now_local.strftime("%H:%M"),
            "today_key": today_key,
            "today_window": "24/7",
        }
        if include_schedule:
            res["schedule"] = wh
        return res

    today_cfg = wh["days"][today_key]
    prev_cfg = wh["days"][prev_key]
    in_hours = False

    if today_cfg["enabled"]:
        t_start = _hhmm_to_minutes(today_cfg["start"])
        t_end = _hhmm_to_minutes(today_cfg["end"])
        if t_start == t_end:
            in_hours = True
        elif t_start < t_end:
            in_hours = t_start <= cur_mins < t_end
        else:
            in_hours = cur_mins >= t_start

    # Handle overnight shift spillover from yesterday (e.g. 22:00 -> 06:00)
    if not in_hours and prev_cfg["enabled"]:
        p_start = _hhmm_to_minutes(prev_cfg["start"])
        p_end = _hhmm_to_minutes(prev_cfg["end"])
        if p_start > p_end and cur_mins < p_end:
            in_hours = True

    today_window = f"{today_cfg['start']}–{today_cfg['end']}" if today_cfg["enabled"] else "Day Off"
    res = {
        "enabled": True,
        "in_hours": in_hours,
        "muted": not in_hours,
        "timezone": wh["timezone"],
        "local_time": now_local.strftime("%H:%M"),
        "today_key": today_key,
        "today_window": today_window,
    }
    if include_schedule:
        res["schedule"] = wh
    return res


def check_rbac(role: str, method: str, path: str):
    if role == "full":
        return

    p = (path or "/").rstrip("/") or "/"
    m = (method or "GET").upper()

    # Block API keys, integration configs, and user/role management for Mid and Staff
    if p == "/api/settings":
        raise HTTPException(status_code=403, detail="Insufficient permissions: Full access required for settings & API keys.")
    if p.startswith("/api/users") and p not in ("/api/users/change-password", "/api/users/me/working-hours"):
        raise HTTPException(status_code=403, detail="Insufficient permissions: Full access required for user management.")
    if (
        p.endswith("/config")
        or p.endswith("/key")
        or p.endswith("/api-key")
        or p.endswith("/credentials")
        or p.startswith("/api/email/oauth")
        or p == "/api/email/test"
        or p in ("/api/whatsapp/bridge/qr", "/api/whatsapp/media/purge")
    ):
        raise HTTPException(status_code=403, detail="Insufficient permissions: API key and integration configuration requires Full access.")

    # Additional restrictions for Staff: no deleting items (except WhatsApp, Live Chat & AI history)
    if role == "staff":
        if p.startswith("/api/backups"):
            raise HTTPException(status_code=403, detail="Insufficient permissions: Backup Manager requires Full or Mid access.")
        if p in ("/api/livechat/settings", "/api/whatsapp/autoreply/settings") and m != "GET":
            raise HTTPException(status_code=403, detail="Insufficient permissions: Mid or Full access required to edit auto-reply settings.")

        if m == "DELETE":
            allowed_staff_delete = (
                p.startswith("/api/whatsapp/chats/")
                or p.startswith("/api/livechat/sessions/")
                or p.startswith("/api/gemini")
                or p.startswith("/api/ai")
            )
            if not allowed_staff_delete:
                raise HTTPException(status_code=403, detail="Insufficient permissions: Staff accounts cannot delete this item.")

        if m == "POST" and (p.endswith("/delete") or p.endswith("/remove")):
            allowed_staff_post_del = (
                p.startswith("/api/whatsapp/")
                or p.startswith("/api/livechat/")
                or p.startswith("/api/gemini")
                or p.startswith("/api/ai")
            )
            if not allowed_staff_post_del:
                raise HTTPException(status_code=403, detail="Insufficient permissions: Staff accounts cannot delete this item.")


def hash_password(password: str, salt: Optional[str] = None) -> str:
    if not salt:
        salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 310000)
    return f"{salt}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        salt, _ = stored_hash.split("$", 1)
        return hmac.compare_digest(hash_password(password, salt), stored_hash)
    except Exception:
        return False


def get_client_ip(request: Request) -> str:
    real_ip = (request.headers.get("x-real-ip") or "").strip()
    if real_ip:
        return real_ip
    forwarded = (request.headers.get("x-forwarded-for") or "").strip()
    if forwarded:
        return forwarded.split(",")[-1].strip()
    return request.client.host if request.client else "unknown"


@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    path = request.url.path

    # Suppress Android app background alerts when the authenticated user is outside working hours
    if path == "/api/mobile/alerts" and request.method == "GET":
        token = request.cookies.get("monster_session")
        if token:
            try:
                conn = get_db()
                try:
                    row = conn.execute(
                        """SELECT u.work_hours
                           FROM sessions s
                           JOIN users u ON u.id = s.user_id
                           WHERE s.token=? AND s.expires_at > ?""",
                        (token, time.time())
                    ).fetchone()
                finally:
                    conn.close()
                if row and evaluate_work_hours(row["work_hours"])["muted"]:
                    muted_resp = Response(status_code=204)
                    muted_resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
                    muted_resp.headers["X-Frame-Options"] = "DENY"
                    muted_resp.headers["X-Content-Type-Options"] = "nosniff"
                    muted_resp.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
                    return muted_resp
            except Exception:
                pass

    response: Response = await call_next(request)

    if path.startswith(STATIC_CACHE_PREFIXES):
        if "cache-control" not in response.headers:
            response.headers["Cache-Control"] = "public, max-age=86400"
    else:
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"

    if path != "/chat":
        response.headers["X-Frame-Options"] = "DENY"

    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response


def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=15000")
    return conn


def ensure_column(cur, table: str, col_def: str):
    col_name = col_def.split()[0]
    existing = [r["name"] for r in cur.execute(f"PRAGMA table_info({table})").fetchall()]
    if col_name not in existing:
        cur.execute(f"ALTER TABLE {table} ADD COLUMN {col_def}")


def init_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = get_db()
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    cur = conn.cursor()

    cur.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)")

    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            display_name TEXT DEFAULT '',
            password_hash TEXT NOT NULL,
            role TEXT DEFAULT 'full',
            totp_secret TEXT DEFAULT '',
            totp_enabled INTEGER DEFAULT 0,
            work_hours TEXT DEFAULT '',
            created_at TEXT NOT NULL
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS sessions (
            token PRIMARY KEY,
            user_id INTEGER NOT NULL,
            username TEXT NOT NULL,
            csrf_token TEXT NOT NULL,
            expires_at REAL NOT NULL,
            ip TEXT DEFAULT ''
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS wp_sites (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            url TEXT NOT NULL,
            status_token TEXT DEFAULT '',
            bridge_token TEXT DEFAULT '',
            whmcs_client_url TEXT DEFAULT '',
            hosting_provider TEXT DEFAULT '20i',
            enabled INTEGER DEFAULT 1
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS servers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            hostname_ip TEXT NOT NULL,
            os_type TEXT DEFAULT 'linux',
            metrics_url TEXT DEFAULT '',
            backup_metrics_url TEXT DEFAULT '',
            provider TEXT DEFAULT 'IONOS',
            meshcentral_url TEXT DEFAULT '',
            rustdesk_id TEXT DEFAULT '',
            xcitium_url TEXT DEFAULT '',
            plesk_url TEXT DEFAULT '',
            backup_type TEXT DEFAULT 'none',
            enabled INTEGER DEFAULT 1
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS ai_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    """)

    ensure_column(cur, "users", "display_name TEXT DEFAULT ''")
    ensure_column(cur, "users", "work_hours TEXT DEFAULT ''")
    ensure_column(cur, "servers", "metrics_url TEXT DEFAULT ''")
    ensure_column(cur, "servers", "backup_metrics_url TEXT DEFAULT ''")
    ensure_column(cur, "servers", "plesk_url TEXT DEFAULT ''")
    ensure_column(cur, "servers", "enabled INTEGER DEFAULT 1")
    ensure_column(cur, "wp_sites", "enabled INTEGER DEFAULT 1")

    default_settings = {
        "whmcs_status_url": "https://www.monster-it.co.uk/grafana_status.php",
        "whmcs_status_token": os.environ.get("WHMCS_STATUS_TOKEN", ""),
        "whmcs_tracker_url": "https://www.monster-it.co.uk/index.php?m=ServerUpdateTracker",
        "whmcs_tracker_key": os.environ.get("WHMCS_TRACKER_KEY", ""),
        "agent_push_token": secrets.token_hex(20),
        "gemini_api_key": "",
        "gemini_model": "gemini-2.5-flash",
        "api_20i_key": "",
        "meshcentral_base_url": "",
        "meshcentral_login_key": "",
        "meshcentral_user": "user//admin",
        "alert_webhook_url": ""
    }
    for k, v in default_settings.items():
        cur.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (k, v))
        if v and k in ("whmcs_status_url", "whmcs_tracker_url", "agent_push_token", "gemini_model", "meshcentral_user"):
            cur.execute("UPDATE settings SET value=? WHERE key=? AND (value IS NULL OR value='')", (v, k))

    cur.execute("SELECT COUNT(*) as c FROM users")
    if cur.fetchone()["c"] == 0:
        init_pw = os.environ.get("MONSTER_INIT_PASSWORD") or secrets.token_urlsafe(16)
        cur.execute(
            "INSERT INTO users (username, display_name, password_hash, role, created_at) VALUES (?, ?, ?, 'full', ?)",
            ("admin", "Administrator", hash_password(init_pw), datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"))
        )
        print(f"[monster-ops] Initialized default admin account with generated password: {init_pw}")

    cur.execute("UPDATE users SET role='full' WHERE lower(COALESCE(role, ''))='admin' OR role IS NULL OR role=''")
    cur.execute("DELETE FROM sessions WHERE expires_at < ?", (time.time(),))

    conn.commit()
    conn.close()


def get_settings_dict() -> Dict[str, str]:
    conn = get_db()
    try:
        rows = conn.execute("SELECT key, value FROM settings").fetchall()
        return {r["key"]: r["value"] for r in rows}
    finally:
        conn.close()


def require_session(request: Request) -> Dict[str, Any]:
    token = request.cookies.get("monster_session")
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")

    conn = get_db()
    try:
        row = conn.execute(
            """SELECT s.*, u.role AS user_role, u.display_name AS user_display_name, u.work_hours AS user_work_hours
               FROM sessions s
               JOIN users u ON u.id = s.user_id
               WHERE s.token=?""",
            (token,)
        ).fetchone()
        if not row or row["expires_at"] < time.time():
            if row:
                conn.execute("DELETE FROM sessions WHERE token=?", (token,))
                conn.commit()
            raise HTTPException(status_code=401, detail="Session expired")
        session_data = dict(row)
    finally:
        conn.close()

    session_data["role"] = normalize_role(session_data.pop("user_role", "staff"))
    raw_disp = (session_data.pop("user_display_name", "") or "").strip()
    session_data["display_name"] = raw_disp or session_data["username"]
    raw_wh = session_data.pop("user_work_hours", "")
    session_data["work_hours"] = normalize_work_hours(raw_wh)
    session_data["work_hours_status"] = evaluate_work_hours(raw_wh, include_schedule=True)

    if request.method in ("POST", "PUT", "DELETE"):
        csrf_header = request.headers.get("x-csrf-token", "")
        if not hmac.compare_digest(csrf_header, session_data["csrf_token"]):
            raise HTTPException(status_code=403, detail="CSRF verification failed")

    check_rbac(session_data["role"], request.method, request.url.path)
    return session_data


def _get_http_client(verify: bool = True) -> httpx.AsyncClient:
    if verify and HTTP_CLIENT is not None:
        return HTTP_CLIENT
    if not verify and HTTP_CLIENT_INSECURE is not None:
        return HTTP_CLIENT_INSECURE
    return httpx.AsyncClient(verify=verify, follow_redirects=True, timeout=15.0)


# --- WEBHOOK ALERTING (DISCORD / SLACK / TEAMS) ---
async def send_alert(client: httpx.AsyncClient, cfg: Dict[str, str], alert_key: str, title: str, message: str):
    webhook = (cfg.get("alert_webhook_url") or "").strip()
    if not webhook:
        return
    now = time.time()
    if ALERT_COOLDOWN.get(alert_key, 0) > now:
        return
    ALERT_COOLDOWN[alert_key] = now + 3600
    try:
        payload = {
            "content": f"🚨 **{title}**\n{message}",
            "text": f"🚨 {title}: {message}"
        }
        await client.post(webhook, json=payload, timeout=8.0)
    except Exception:
        pass


# --- SSL CERTIFICATE EXPIRY CHECKER ---
def _sync_get_ssl_days(hostname: str, port: int = 443) -> Optional[int]:
    try:
        ctx = ssl.create_default_context()
        with socket.create_connection((hostname, port), timeout=4.0) as sock:
            with ctx.wrap_socket(sock, server_hostname=hostname) as ssock:
                cert = ssock.getpeercert()
                not_after = cert.get("notAfter")
                if not_after:
                    exp_dt = datetime.strptime(not_after, "%b %d %H:%M:%S %Y %Z").replace(tzinfo=timezone.utc)
                    return int((exp_dt - datetime.now(timezone.utc)).total_seconds() // 86400)
    except Exception:
        return None
    return None


async def get_ssl_days_remaining(url_str: str) -> Optional[int]:
    try:
        parsed = urlparse(url_str if "://" in url_str else f"https://{url_str}")
        host = parsed.hostname
        port = parsed.port or 443
        if not host:
            return None
        return await asyncio.to_thread(_sync_get_ssl_days, host, port)
    except Exception:
        return None


# --- LOCAL RUSTDESK SQLITE PEER CHECK ---
def _parse_rd_timestamp(val: Any) -> float:
    if val is None:
        return 0.0
    if isinstance(val, (int, float)):
        ts = float(val)
        return ts / 1000.0 if ts > 1e12 else ts
    s = str(val).strip()
    if not s:
        return 0.0
    try:
        ts = float(s)
        return ts / 1000.0 if ts > 1e12 else ts
    except ValueError:
        pass
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M:%S.%f"):
        try:
            return datetime.strptime(s.rstrip("Z"), fmt).replace(tzinfo=timezone.utc).timestamp()
        except ValueError:
            continue
    return 0.0


def read_rustdesk_peers() -> Dict[str, bool]:
    if not os.path.exists(RUSTDESK_DB_PATH):
        return {}
    online_map: Dict[str, bool] = {}
    try:
        uri = f"file:{RUSTDESK_DB_PATH}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=2.0)
        try:
            cur = conn.cursor()
            cols = [r[1] for r in cur.execute("PRAGMA table_info(peer)").fetchall()]
            if "id" in cols:
                ts_col = "last_online" if "last_online" in cols else ("updated_at" if "updated_at" in cols else None)
                query = f"SELECT id, {ts_col} FROM peer" if ts_col else "SELECT id, NULL FROM peer"
                now = time.time()
                for row in cur.execute(query).fetchall():
                    pid = str(row[0]).strip()
                    ts = _parse_rd_timestamp(row[1])
                    online_map[pid] = (now - ts) < 600 if ts > 0 else False
        finally:
            conn.close()
    except Exception:
        pass
    return online_map


# --- DIRECT PROMETHEUS EXPORTER PARSER ---
METRIC_LINE_RE = re.compile(r'^([a-zA-Z_:][a-zA-Z0-9_:]*)(\{.*?\})?\s+([-+]?[0-9]*\.?[0-9]+(?:[eE][-+]?[0-9]+)?)')


def parse_exporter_text(raw_text: str):
    parsed = []
    for line in raw_text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        m = METRIC_LINE_RE.match(line)
        if m:
            name, labels_raw, val_str = m.groups()
            try:
                val = float(val_str)
            except ValueError:
                continue
            labels = {}
            if labels_raw:
                for lm in re.finditer(r'([a-zA-Z0-9_]+)="([^"]*)"', labels_raw):
                    labels[lm.group(1)] = lm.group(2)
            parsed.append((name, labels, val))
    return parsed


async def tcp_ping(host_ip: str, default_port: int = 80) -> bool:
    host = host_ip.split("://")[-1].split("/")[0]
    port = default_port
    if ":" in host:
        h_part, p_part = host.rsplit(":", 1)
        host = h_part
        try:
            port = int(p_part)
        except ValueError:
            port = default_port
    try:
        fut = asyncio.open_connection(host, port)
        reader, writer = await asyncio.wait_for(fut, timeout=3.0)
        writer.close()
        await writer.wait_closed()
        return True
    except Exception:
        return False


async def poll_single_server(client: httpx.AsyncClient, insecure_client: httpx.AsyncClient, srv: Dict[str, Any], cfg: Dict[str, str]):
    sid = srv["id"]
    prev = CACHE["servers"].get(sid, {})
    last_push_ts = prev.get("last_push_ts", 0)

    rd_id = (srv.get("rustdesk_id") or "").replace(" ", "").strip()
    rd_status = CACHE["rustdesk_online"].get(rd_id) if rd_id else None

    s_stat = {
        **srv,
        "online": prev.get("online", False),
        "rustdesk_online": rd_status,
        "cpu_pct": prev.get("cpu_pct"),
        "cpu_cores": prev.get("cpu_cores"),
        "mem_pct": prev.get("mem_pct"),
        "ram_used_gb": prev.get("ram_used_gb"),
        "ram_total_gb": prev.get("ram_total_gb"),
        "disk_pct": prev.get("disk_pct"),
        "disk_count": prev.get("disk_count"),
        "disk_total_gb": prev.get("disk_total_gb"),
        "raid_type": prev.get("raid_type"),
        "disk_health": prev.get("disk_health"),
        "plesk_version": prev.get("plesk_version"),
        "plesk_domains": prev.get("plesk_domains"),
        "plesk_services": prev.get("plesk_services"),
        "ssl_days": prev.get("ssl_days"),
        "load1": prev.get("load1"),
        "backup_status": prev.get("backup_status", "None" if srv.get("backup_type") == "none" else "Waiting for Data"),
        "backup_last_run": prev.get("backup_last_run"),
        "backup_size_gb": prev.get("backup_size_gb"),
        "backup_snapshots": prev.get("backup_snapshots"),
        "last_push_ts": last_push_ts,
        "error": None
    }

    if srv.get("plesk_url"):
        s_stat["ssl_days"] = await get_ssl_days_remaining(srv["plesk_url"])

    metrics_url = (srv.get("metrics_url") or "").strip()
    if metrics_url:
        try:
            r = await insecure_client.get(metrics_url, timeout=8.0)
            if r.status_code == 200:
                s_stat["online"] = True
                items = parse_exporter_text(r.text)

                if srv.get("os_type") in ("linux", "plesk"):
                    cpu_total, cpu_idle, mem_total, mem_avail, fs_size, fs_avail = 0.0, 0.0, 0.0, 0.0, 0.0, 0.0
                    cpu_ids = set()
                    for name, lbls, val in items:
                        if name == "node_cpu_seconds_total":
                            cpu_total += val
                            if "cpu" in lbls:
                                cpu_ids.add(lbls["cpu"])
                            if lbls.get("mode") == "idle":
                                cpu_idle += val
                        elif name == "node_memory_MemTotal_bytes":
                            mem_total = val
                        elif name == "node_memory_MemAvailable_bytes":
                            mem_avail = val
                        elif name == "node_filesystem_size_bytes" and lbls.get("mountpoint") == "/":
                            fs_size = val
                        elif name == "node_filesystem_avail_bytes" and lbls.get("mountpoint") == "/":
                            fs_avail = val
                        elif name == "node_load1":
                            s_stat["load1"] = round(val, 2)
                        elif name == "zerobyte_status":
                            s_stat["backup_status"] = "OK" if int(val) == 1 else "Failed"
                        elif name == "zerobyte_backup_size":
                            s_stat["backup_size_gb"] = round(val / (1024**3), 2) if val > 1048576 else round(val, 2)
                        elif name == "zerobyte_snapshots_count":
                            s_stat["backup_snapshots"] = int(val)
                        elif name == "zerobyte_last_checked" and val > 0:
                            s_stat["backup_last_run"] = datetime.fromtimestamp(val, tz=timezone.utc).strftime("%Y-%m-%d %H:%M")

                    if cpu_ids:
                        s_stat["cpu_cores"] = len(cpu_ids)
                    if cpu_total > 0:
                        last_cpu = CPU_STATE.get(sid)
                        if last_cpu and cpu_total > last_cpu["total"]:
                            d_total = cpu_total - last_cpu["total"]
                            d_idle = cpu_idle - last_cpu["idle"]
                            s_stat["cpu_pct"] = round(max(0.0, min(100.0, (1.0 - (d_idle / d_total)) * 100.0)), 1)
                        CPU_STATE[sid] = {"total": cpu_total, "idle": cpu_idle}

                    if mem_total > 0:
                        s_stat["mem_pct"] = round((1.0 - (mem_avail / mem_total)) * 100.0, 1)
                        s_stat["ram_total_gb"] = round(mem_total / (1024**3), 1)
                        s_stat["ram_used_gb"] = round((mem_total - mem_avail) / (1024**3), 1)
                    if fs_size > 0:
                        s_stat["disk_pct"] = round((1.0 - (fs_avail / fs_size)) * 100.0, 1)
                        s_stat["disk_total_gb"] = round(fs_size / (1024**3), 1)

                elif srv.get("os_type") == "windows":
                    cpu_total, cpu_idle, mem_total, mem_free, c_size, c_free = 0.0, 0.0, 0.0, 0.0, 0.0, 0.0
                    for name, lbls, val in items:
                        if name in ("windows_cpu_time_total", "wmi_cpu_time_total"):
                            cpu_total += val
                            if lbls.get("mode") == "idle":
                                cpu_idle += val
                        elif name in ("windows_cs_physical_memory_bytes", "windows_os_visible_memory_bytes"):
                            mem_total = val
                        elif name in ("windows_os_physical_memory_free_bytes", "windows_memory_available_bytes"):
                            mem_free = val
                        elif name == "windows_logical_disk_size_bytes" and lbls.get("volume") == "C:":
                            c_size = val
                        elif name == "windows_logical_disk_free_bytes" and lbls.get("volume") == "C:":
                            c_free = val
                        elif name == "windows_backup_last_result":
                            s_stat["backup_status"] = "Healthy" if int(val) == 0 else f"Error ({int(val)})"
                        elif name == "windows_backup_last_success_timestamp_seconds" and val > 0:
                            s_stat["backup_last_run"] = datetime.fromtimestamp(val, tz=timezone.utc).strftime("%Y-%m-%d %H:%M")

                    if cpu_total > 0:
                        last_cpu = CPU_STATE.get(sid)
                        if last_cpu and cpu_total > last_cpu["total"]:
                            d_total = cpu_total - last_cpu["total"]
                            d_idle = cpu_idle - last_cpu["idle"]
                            s_stat["cpu_pct"] = round(max(0.0, min(100.0, (1.0 - (d_idle / d_total)) * 100.0)), 1)
                        CPU_STATE[sid] = {"total": cpu_total, "idle": cpu_idle}

                    if mem_total > 0:
                        s_stat["mem_pct"] = round((1.0 - (mem_free / mem_total)) * 100.0, 1)
                        s_stat["ram_total_gb"] = round(mem_total / (1024**3), 1)
                        s_stat["ram_used_gb"] = round((mem_total - mem_free) / (1024**3), 1)
                    if c_size > 0:
                        s_stat["disk_pct"] = round((1.0 - (c_free / c_size)) * 100.0, 1)
                        s_stat["disk_total_gb"] = round(c_size / (1024**3), 1)
        except Exception as e:
            s_stat["error"] = str(e)
            if (time.time() - last_push_ts) > 600:
                s_stat["online"] = False
    else:
        if (time.time() - last_push_ts) <= 600:
            s_stat["online"] = True
        else:
            default_port = 8443 if srv.get("os_type") == "plesk" else (3389 if srv.get("os_type") == "windows" else 22)
            s_stat["online"] = await tcp_ping(srv["hostname_ip"], default_port)

    b_url = (srv.get("backup_metrics_url") or "").strip()
    if srv.get("backup_type") == "zerobyte" and b_url:
        try:
            rb = await insecure_client.get(b_url, timeout=8.0)
            if rb.status_code == 200:
                for name, lbls, val in parse_exporter_text(rb.text):
                    if name == "zerobyte_status":
                        s_stat["backup_status"] = "OK" if int(val) == 1 else "Failed"
                    elif name == "zerobyte_backup_size":
                        s_stat["backup_size_gb"] = round(val / (1024**3), 2) if val > 1048576 else round(val, 2)
                    elif name == "zerobyte_snapshots_count":
                        s_stat["backup_snapshots"] = int(val)
                    elif name == "zerobyte_last_checked" and val > 0:
                        s_stat["backup_last_run"] = datetime.fromtimestamp(val, tz=timezone.utc).strftime("%Y-%m-%d %H:%M")
        except Exception:
            pass

    if not s_stat["online"]:
        await send_alert(client, cfg, f"srv_down_{sid}", f"Server Offline: {srv['name']}", f"Host `{srv['hostname_ip']}` is unreachable.")
    if s_stat.get("disk_pct") is not None and s_stat["disk_pct"] >= 90:
        await send_alert(client, cfg, f"srv_disk_{sid}", f"High Disk Usage: {srv['name']}", f"Storage is at **{s_stat['disk_pct']}%**.")
    if s_stat.get("backup_status") in ("Failed", "Error", "Agent Stopped"):
        await send_alert(client, cfg, f"srv_bkp_{sid}", f"Backup Failure: {srv['name']}", f"Backup status reported `{s_stat['backup_status']}`.")

    CACHE["servers"][sid] = s_stat


async def poll_single_wp_site(client: httpx.AsyncClient, site: Dict[str, Any], cfg: Dict[str, str]):
    base_url = site["url"].rstrip("/")
    ssl_days = await get_ssl_days_remaining(base_url)

    result = {
        "id": site["id"],
        "name": site["name"],
        "url": base_url,
        "hosting_provider": site.get("hosting_provider", "20i"),
        "whmcs_client_url": site.get("whmcs_client_url", ""),
        "online": False,
        "response_ms": 0,
        "http_code": 0,
        "ssl_days": ssl_days,
        "woocommerce_active": 0,
        "wordfence_issues": 0,
        "server_uptime_seconds": 0,
        "core_updates": 0,
        "plugin_updates": 0,
        "theme_updates": 0,
        "pending_plugins": [],
        "pending_themes": [],
        "pending_core": [],
        "last_checked": int(time.time()),
        "error": None
    }

    t0 = time.monotonic()
    try:
        if site.get("status_token"):
            status_url = f"{base_url}/wp-json/grafana/v1/status?token={site['status_token']}"
            r_stat = await client.get(status_url, timeout=10.0)
            result["response_ms"] = int((time.monotonic() - t0) * 1000)
            result["http_code"] = r_stat.status_code
            if r_stat.status_code == 200:
                sdata = r_stat.json()
                result["online"] = True
                result["woocommerce_active"] = sdata.get("woocommerce_active", 0)
                result["wordfence_issues"] = sdata.get("wordfence_new_issues", 0)
                result["server_uptime_seconds"] = sdata.get("server_uptime_seconds", 0)
                result["core_updates"] = sdata.get("core_updates_available", 0)
                result["plugin_updates"] = sdata.get("plugin_updates_available", 0)
                result["theme_updates"] = sdata.get("theme_updates_available", 0)
        else:
            r_ping = await client.get(base_url, timeout=10.0)
            result["response_ms"] = int((time.monotonic() - t0) * 1000)
            result["http_code"] = r_ping.status_code
            result["online"] = 200 <= r_ping.status_code < 400

        if site.get("bridge_token"):
            bridge_url = f"{base_url}/wp-json/grafana-bridge/v1/metrics?mgb_token={site['bridge_token']}"
            r_br = await client.get(bridge_url, timeout=12.0)
            if r_br.status_code == 200:
                bdata = r_br.json()
                result["online"] = True
                if result["http_code"] == 0:
                    result["http_code"] = 200
                updates = bdata.get("updates", {})
                plugins = updates.get("plugins", [])
                themes = updates.get("themes", [])
                core = updates.get("core", [])

                result["pending_plugins"] = plugins
                result["pending_themes"] = themes
                result["pending_core"] = core
                result["plugin_updates"] = len(plugins)
                result["theme_updates"] = len(themes)
                result["core_updates"] = len(core)

                wf = bdata.get("wordfence", {})
                if wf.get("active"):
                    result["wordfence_issues"] = wf.get("issues", result["wordfence_issues"])

        if result["online"] and not result["woocommerce_active"]:
            try:
                r_wp = await client.get(f"{base_url}/wp-json/", timeout=8.0)
                if r_wp.status_code == 200:
                    wp_data = r_wp.json()
                    namespaces = wp_data.get("namespaces", []) if isinstance(wp_data, dict) else []
                    if any(isinstance(ns, str) and ns.startswith("wc/") for ns in namespaces):
                        result["woocommerce_active"] = 1
            except Exception:
                pass
    except Exception as e:
        result["error"] = str(e)

    if not result["online"]:
        await send_alert(client, cfg, f"wp_down_{site['id']}", f"Website Down: {site['name']}", f"`{base_url}` returned HTTP {result['http_code']}.")
    if ssl_days is not None and ssl_days <= 14:
        await send_alert(client, cfg, f"wp_ssl_{site['id']}", f"SSL Expiring Soon: {site['name']}", f"SSL certificate for `{base_url}` expires in **{ssl_days} days**.")

    CACHE["sites"][site["id"]] = result


async def poll_whmcs_status(client: httpx.AsyncClient, cfg: Dict[str, str]):
    if not cfg.get("whmcs_status_url") or not cfg.get("whmcs_status_token"):
        return
    try:
        rw = await client.get(cfg["whmcs_status_url"], params={"token": cfg["whmcs_status_token"]}, timeout=10.0)
        if rw.status_code == 200:
            CACHE["whmcs"] = rw.json()
    except Exception:
        pass


async def poll_whmcs_logs(client: httpx.AsyncClient, cfg: Dict[str, str]):
    tracker_base = cfg.get("whmcs_tracker_url", "").split("&api=")[0]
    tracker_key = cfg.get("whmcs_tracker_key", "")
    if not tracker_base or not tracker_key:
        return
    try:
        r = await client.get(
            f"{tracker_base}&api=list&limit=25",
            headers={"X-WHMCS-API-Key": tracker_key},
            timeout=10.0
        )
        if r.status_code == 200:
            data = r.json()
            if data.get("status") == "success":
                CACHE["whmcs_logs"] = data.get("logs", [])
    except Exception:
        pass


async def poll_20i_packages(client: httpx.AsyncClient, cfg: Dict[str, str]):
    api_key = (cfg.get("api_20i_key") or "").strip()
    if not api_key:
        return
    try:
        bearer = base64.b64encode(api_key.encode("utf-8")).decode("ascii")
        r = await client.get(
            "https://api.20i.com/package",
            headers={"Authorization": f"Bearer {bearer}", "Accept": "application/json"},
            timeout=12.0
        )
        if r.status_code == 200:
            raw = r.json()
            if isinstance(raw, list):
                CACHE["packages_20i"] = [
                    {
                        "id": p.get("id"),
                        "name": p.get("name", ""),
                        "type": p.get("packageTypeName", ""),
                        "enabled": p.get("enabled", True),
                        "names": p.get("names", [])
                    }
                    for p in raw
                ]
    except Exception:
        pass


async def poll_all():
    cfg = get_settings_dict()
    CACHE["rustdesk_online"] = await asyncio.to_thread(read_rustdesk_peers)

    conn = get_db()
    try:
        sites = [dict(r) for r in conn.execute("SELECT * FROM wp_sites WHERE enabled=1").fetchall()]
        servers = [dict(r) for r in conn.execute("SELECT * FROM servers WHERE enabled=1").fetchall()]
    finally:
        conn.close()

    client = _get_http_client(verify=True)
    insecure_client = _get_http_client(verify=False)

    await asyncio.gather(
        poll_whmcs_status(client, cfg),
        poll_whmcs_logs(client, cfg),
        poll_20i_packages(client, cfg),
        *(poll_single_wp_site(client, s, cfg) for s in sites),
        *(poll_single_server(client, insecure_client, srv, cfg) for srv in servers),
        return_exceptions=True
    )

    CACHE["last_poll"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


@app.on_event("startup")
async def startup_event():
    global HTTP_CLIENT, HTTP_CLIENT_INSECURE
    init_db()
    HTTP_CLIENT = httpx.AsyncClient(verify=True, follow_redirects=True, timeout=15.0)
    HTTP_CLIENT_INSECURE = httpx.AsyncClient(verify=False, follow_redirects=True, timeout=15.0)
    scheduler = AsyncIOScheduler()
    scheduler.add_job(poll_all, "interval", seconds=60, next_run_time=datetime.now())
    scheduler.start()


@app.on_event("shutdown")
async def shutdown_event():
    if HTTP_CLIENT is not None:
        await HTTP_CLIENT.aclose()
    if HTTP_CLIENT_INSECURE is not None:
        await HTTP_CLIENT_INSECURE.aclose()


class LoginPayload(BaseModel):
    username: str
    password: str
    totp_code: Optional[str] = ""


class UserCreatePayload(BaseModel):
    username: str
    display_name: Optional[str] = ""
    password: str
    role: str = "staff"
    enable_2fa: bool = False


class UserRolePayload(BaseModel):
    role: str


class UserDisplayNamePayload(BaseModel):
    display_name: Optional[str] = ""


class UserWorkHoursPayload(BaseModel):
    enabled: bool = False
    timezone: str = "Europe/London"
    days: Dict[str, Dict[str, Any]] = {}


class PasswordChangePayload(BaseModel):
    new_password: str


class SiteCreate(BaseModel):
    name: str
    url: str
    status_token: Optional[str] = ""
    bridge_token: Optional[str] = ""
    whmcs_client_url: Optional[str] = ""
    hosting_provider: Optional[str] = "20i"


class ServerCreate(BaseModel):
    name: str
    hostname_ip: str
    os_type: Optional[str] = "linux"
    metrics_url: Optional[str] = ""
    backup_metrics_url: Optional[str] = ""
    provider: Optional[str] = "IONOS"
    meshcentral_url: Optional[str] = ""
    rustdesk_id: Optional[str] = ""
    xcitium_url: Optional[str] = ""
    plesk_url: Optional[str] = ""
    backup_type: Optional[str] = "none"


class WPUpdateRequest(BaseModel):
    site_id: int
    update_type: str
    slugs: List[str] = []


class ManualTrackerLog(BaseModel):
    server_name: str
    ip_address: Optional[str] = ""
    update_log: str


class AgentPushPayload(BaseModel):
    server_id: int
    cpu_pct: Optional[float] = None
    cpu_cores: Optional[int] = None
    mem_pct: Optional[float] = None
    ram_used_gb: Optional[float] = None
    ram_total_gb: Optional[float] = None
    disk_pct: Optional[float] = None
    disk_count: Optional[int] = None
    disk_total_gb: Optional[float] = None
    raid_type: Optional[str] = None
    disk_health: Optional[str] = None
    plesk_version: Optional[str] = None
    plesk_domains: Optional[int] = None
    plesk_services: Optional[str] = None
    backup_status: Optional[str] = None
    backup_last_run: Optional[str] = None
    backup_size_gb: Optional[float] = None
    backup_snapshots: Optional[int] = None


@app.get("/", response_class=HTMLResponse)
async def serve_ui():
    with open("/app/index.html", "r", encoding="utf-8") as f:
        return f.read()


@app.post("/api/auth/login")
async def login(payload: LoginPayload, request: Request, response: Response):
    ip = get_client_ip(request)
    now = time.time()
    attempt = LOGIN_ATTEMPTS.get(ip, {"count": 0, "locked_until": 0})

    if attempt["locked_until"] > now:
        rem = int(attempt["locked_until"] - now)
        raise HTTPException(status_code=429, detail=f"Too many failed attempts. Locked for {rem}s.")

    conn = get_db()
    try:
        user = conn.execute("SELECT * FROM users WHERE username=?", (payload.username.strip(),)).fetchone()

        if not user or not verify_password(payload.password, user["password_hash"]):
            attempt["count"] += 1
            if attempt["count"] >= MAX_ATTEMPTS:
                attempt["locked_until"] = now + LOCKOUT_SECONDS
            LOGIN_ATTEMPTS[ip] = attempt
            await asyncio.sleep(1.0)
            raise HTTPException(status_code=401, detail="Invalid username or password")

        if user["totp_enabled"] and user["totp_secret"]:
            if not payload.totp_code:
                return JSONResponse({"status": "2fa_required"}, status_code=200)
            totp = pyotp.TOTP(user["totp_secret"])
            if not totp.verify(payload.totp_code.strip(), valid_window=1):
                attempt["count"] += 1
                if attempt["count"] >= MAX_ATTEMPTS:
                    attempt["locked_until"] = now + LOCKOUT_SECONDS
                LOGIN_ATTEMPTS[ip] = attempt
                await asyncio.sleep(1.0)
                raise HTTPException(status_code=401, detail="Invalid 2FA Authenticator code")

        LOGIN_ATTEMPTS.pop(ip, None)
        session_token = secrets.token_urlsafe(48)
        csrf_token = secrets.token_hex(32)
        expires = now + (86400 * 7)

        conn.execute(
            "INSERT INTO sessions (token, user_id, username, csrf_token, expires_at, ip) VALUES (?, ?, ?, ?, ?, ?)",
            (session_token, user["id"], user["username"], csrf_token, expires, ip)
        )
        conn.commit()
        user_disp = (user["display_name"] or "").strip() if "display_name" in user.keys() else ""
        user_wh = user["work_hours"] if "work_hours" in user.keys() else ""
    finally:
        conn.close()

    is_https = (request.headers.get("x-forwarded-proto", "").lower() == "https") or (request.url.scheme == "https")
    response.set_cookie(
        key="monster_session",
        value=session_token,
        httponly=True,
        secure=is_https,
        samesite="strict",
        max_age=86400 * 7
    )
    return {
        "status": "ok",
        "username": user["username"],
        "display_name": user_disp or user["username"],
        "role": normalize_role(user["role"]),
        "work_hours_status": evaluate_work_hours(user_wh, include_schedule=True),
        "csrf_token": csrf_token
    }


@app.post("/api/auth/logout")
async def logout(request: Request, response: Response):
    token = request.cookies.get("monster_session")
    if token:
        conn = get_db()
        try:
            conn.execute("DELETE FROM sessions WHERE token=?", (token,))
            conn.commit()
        finally:
            conn.close()
    response.delete_cookie("monster_session")
    return {"status": "logged_out"}


@app.get("/api/users/me/working-hours")
async def get_my_working_hours(sess: Dict = Depends(require_session)):
    return sess["work_hours_status"]


@app.get("/api/users")
async def list_users(sess: Dict = Depends(require_session)):
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT id, username, display_name, role, totp_enabled, work_hours, created_at FROM users ORDER BY id ASC"
        ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["role"] = normalize_role(d.get("role"))
            d["display_name"] = (d.get("display_name") or "").strip()
            raw_wh = d.pop("work_hours", "")
            d["work_hours"] = normalize_work_hours(raw_wh)
            d["work_hours_status"] = evaluate_work_hours(raw_wh, include_schedule=False)
            out.append(d)
        return out
    finally:
        conn.close()


@app.post("/api/users")
async def create_user(payload: UserCreatePayload, sess: Dict = Depends(require_session)):
    if len(payload.password) < 10:
        raise HTTPException(status_code=400, detail="Password must be at least 10 characters.")
    clean_role = normalize_role(payload.role)
    clean_display = (payload.display_name or "").strip()[:80]
    totp_secret = pyotp.random_base32() if payload.enable_2fa else ""
    totp_enabled = 1 if payload.enable_2fa else 0
    conn = get_db()
    try:
        conn.execute(
            "INSERT INTO users (username, display_name, password_hash, role, totp_secret, totp_enabled, work_hours, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (payload.username.strip(), clean_display, hash_password(payload.password), clean_role, totp_secret, totp_enabled,
             json.dumps(default_work_hours()), datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"))
        )
        conn.commit()
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=400, detail="Username already exists.")
    finally:
        conn.close()

    provisioning_uri = ""
    if payload.enable_2fa:
        provisioning_uri = pyotp.totp.TOTP(totp_secret).provisioning_uri(
            name=payload.username.strip(),
            issuer_name=(get_branding_dict(get_db())["short_name"] if "get_branding_dict" in globals() else "Unified Ops")
        )
    return {
        "status": "created",
        "role": clean_role,
        "display_name": clean_display,
        "totp_secret": totp_secret,
        "totp_uri": provisioning_uri
    }


@app.put("/api/users/{user_id}/role")
async def update_user_role(user_id: int, payload: UserRolePayload, sess: Dict = Depends(require_session)):
    if user_id == sess["user_id"]:
        raise HTTPException(status_code=400, detail="You cannot change your own permission level.")
    raw_role = (payload.role or "").strip().lower()
    if raw_role not in ("full", "mid", "staff"):
        raise HTTPException(status_code=400, detail="Invalid role. Must be 'full', 'mid', or 'staff'.")
    conn = get_db()
    try:
        cur = conn.execute("UPDATE users SET role=? WHERE id=?", (raw_role, user_id))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="User not found")
        conn.commit()
    finally:
        conn.close()
    return {"status": "updated", "role": raw_role}


@app.put("/api/users/{user_id}/display-name")
async def update_user_display_name(user_id: int, payload: UserDisplayNamePayload, sess: Dict = Depends(require_session)):
    clean_display = (payload.display_name or "").strip()[:80]
    conn = get_db()
    try:
        cur = conn.execute("UPDATE users SET display_name=? WHERE id=?", (clean_display, user_id))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="User not found")
        conn.commit()
    finally:
        conn.close()
    return {"status": "updated", "display_name": clean_display}


@app.put("/api/users/{user_id}/working-hours")
async def update_user_working_hours(user_id: int, payload: UserWorkHoursPayload, sess: Dict = Depends(require_session)):
    clean_wh = normalize_work_hours({
        "enabled": payload.enabled,
        "timezone": payload.timezone,
        "days": payload.days,
    })
    conn = get_db()
    try:
        cur = conn.execute("UPDATE users SET work_hours=? WHERE id=?", (json.dumps(clean_wh), user_id))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="User not found")
        conn.commit()
    finally:
        conn.close()
    return {
        "status": "updated",
        "work_hours": clean_wh,
        "work_hours_status": evaluate_work_hours(clean_wh, include_schedule=True),
    }


@app.post("/api/users/{user_id}/password")
async def admin_reset_user_password(user_id: int, payload: PasswordChangePayload, sess: Dict = Depends(require_session)):
    if len(payload.new_password) < 10:
        raise HTTPException(status_code=400, detail="Password must be at least 10 characters.")
    conn = get_db()
    try:
        cur = conn.execute("UPDATE users SET password_hash=? WHERE id=?", (hash_password(payload.new_password), user_id))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="User not found")
        if user_id != sess["user_id"]:
            conn.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
        conn.commit()
    finally:
        conn.close()
    return {"status": "updated", "sessions_revoked": user_id != sess["user_id"]}


@app.post("/api/users/{user_id}/toggle-2fa")
async def toggle_user_2fa(user_id: int, sess: Dict = Depends(require_session)):
    conn = get_db()
    try:
        user = conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        if user["totp_enabled"]:
            conn.execute("UPDATE users SET totp_enabled=0, totp_secret='' WHERE id=?", (user_id,))
            conn.commit()
            return {"status": "disabled"}
        else:
            secret = pyotp.random_base32()
            conn.execute("UPDATE users SET totp_enabled=1, totp_secret=? WHERE id=?", (secret, user_id))
            conn.commit()
            uri = pyotp.totp.TOTP(secret).provisioning_uri(
                name=user["username"],
                issuer_name=(get_branding_dict(get_db())["short_name"] if "get_branding_dict" in globals() else "Unified Ops")
            )
            return {"status": "enabled", "totp_secret": secret, "totp_uri": uri}
    finally:
        conn.close()


@app.post("/api/users/change-password")
async def change_own_password(payload: PasswordChangePayload, sess: Dict = Depends(require_session)):
    if len(payload.new_password) < 10:
        raise HTTPException(status_code=400, detail="Password must be at least 10 characters.")
    conn = get_db()
    try:
        conn.execute("UPDATE users SET password_hash=? WHERE id=?", (hash_password(payload.new_password), sess["user_id"]))
        conn.commit()
    finally:
        conn.close()
    return {"status": "updated"}


@app.delete("/api/users/{user_id}")
async def delete_user(user_id: int, sess: Dict = Depends(require_session)):
    if user_id == sess["user_id"]:
        raise HTTPException(status_code=400, detail="You cannot delete your own account.")
    conn = get_db()
    try:
        conn.execute("DELETE FROM users WHERE id=?", (user_id,))
        conn.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
        conn.commit()
    finally:
        conn.close()
    return {"status": "deleted"}


@app.get("/api/dashboard")
async def get_dashboard_data(sess: Dict = Depends(require_session)):
    conn = get_db()
    try:
        db_sites = [dict(r) for r in conn.execute("SELECT * FROM wp_sites WHERE enabled=1").fetchall()]
        db_srvs = [dict(r) for r in conn.execute("SELECT * FROM servers WHERE enabled=1").fetchall()]
    finally:
        conn.close()

    sites_list = []
    for s in db_sites:
        cached = CACHE["sites"].get(s["id"], {})
        sites_list.append({
            "id": s["id"],
            "name": s["name"],
            "url": s["url"],
            "hosting_provider": s.get("hosting_provider", "20i"),
            "whmcs_client_url": s.get("whmcs_client_url", ""),
            "online": cached.get("online", False),
            "response_ms": cached.get("response_ms", 0),
            "http_code": cached.get("http_code", 0),
            "ssl_days": cached.get("ssl_days"),
            "woocommerce_active": cached.get("woocommerce_active", 0),
            "wordfence_issues": cached.get("wordfence_issues", 0),
            "server_uptime_seconds": cached.get("server_uptime_seconds", 0),
            "core_updates": cached.get("core_updates", 0),
            "plugin_updates": cached.get("plugin_updates", 0),
            "theme_updates": cached.get("theme_updates", 0),
            "pending_plugins": cached.get("pending_plugins", []),
            "pending_themes": cached.get("pending_themes", []),
            "pending_core": cached.get("pending_core", []),
        })

    servers_list = []
    for srv in db_srvs:
        cached = CACHE["servers"].get(srv["id"], {})
        servers_list.append({
            **srv,
            "online": cached.get("online", False),
            "rustdesk_online": cached.get("rustdesk_online"),
            "cpu_pct": cached.get("cpu_pct"),
            "cpu_cores": cached.get("cpu_cores"),
            "mem_pct": cached.get("mem_pct"),
            "ram_used_gb": cached.get("ram_used_gb"),
            "ram_total_gb": cached.get("ram_total_gb"),
            "disk_pct": cached.get("disk_pct"),
            "disk_count": cached.get("disk_count"),
            "disk_total_gb": cached.get("disk_total_gb"),
            "raid_type": cached.get("raid_type"),
            "disk_health": cached.get("disk_health"),
            "plesk_version": cached.get("plesk_version"),
            "plesk_domains": cached.get("plesk_domains"),
            "plesk_services": cached.get("plesk_services"),
            "ssl_days": cached.get("ssl_days"),
            "backup_status": cached.get("backup_status", "None" if srv.get("backup_type") == "none" else "Waiting for Data"),
            "backup_last_run": cached.get("backup_last_run"),
            "backup_size_gb": cached.get("backup_size_gb"),
            "backup_snapshots": cached.get("backup_snapshots"),
        })

    raw_cfg = get_settings_dict()
    if sess["role"] == "full":
        safe_cfg = {**raw_cfg}
        safe_cfg["has_gemini_key"] = bool(raw_cfg.get("gemini_api_key"))
        safe_cfg["has_20i_key"] = bool(raw_cfg.get("api_20i_key"))
        safe_cfg["has_mesh_key"] = bool(raw_cfg.get("meshcentral_login_key"))
        safe_cfg.pop("gemini_api_key", None)
        safe_cfg.pop("api_20i_key", None)
        safe_cfg.pop("meshcentral_login_key", None)
    else:
        safe_cfg = {
            "rustdesk_web_url": raw_cfg.get("rustdesk_web_url", ""),
            "has_gemini_key": bool(raw_cfg.get("gemini_api_key")),
            "has_20i_key": bool(raw_cfg.get("api_20i_key")),
            "has_mesh_key": bool(raw_cfg.get("meshcentral_login_key")),
        }

    return {
        "current_user": sess["username"],
        "current_display_name": sess["display_name"],
        "current_role": sess["role"],
        "work_hours_status": sess["work_hours_status"],
        "csrf_token": sess["csrf_token"],
        "last_poll": CACHE["last_poll"],
        "whmcs": CACHE["whmcs"],
        "whmcs_logs": CACHE["whmcs_logs"],
        "packages_20i": CACHE["packages_20i"],
        "sites": sites_list,
        "servers": servers_list,
        "settings": safe_cfg
    }


@app.post("/api/poll-now")
async def trigger_poll(sess: Dict = Depends(require_session)):
    await poll_all()
    return {"status": "ok", "last_poll": CACHE["last_poll"]}


from integrations import register_integrations
register_integrations(app, get_db, get_settings_dict, require_session, CACHE)
from whatsapp_autoreply import register_whatsapp_autoreply
register_whatsapp_autoreply(app, get_db, require_session)
from backup_api import register_backups
register_backups(app, get_db, require_session)
from branding_api import register_branding, get_branding_dict
register_branding(app, get_db, require_session)
from unifi_reports_api import register_unifi_reports
from sounds_api import register_sounds
from uptime_api import register_uptime
register_unifi_reports(app, get_db, require_session)
register_sounds(app, get_db, require_session)
register_uptime(app, get_db, require_session)


# --- AGENT PUSH & CRUD ROUTES ---
@app.post("/api/agent/push")
async def receive_agent_push(payload: AgentPushPayload, request: Request):
    cfg = get_settings_dict()
    token = request.headers.get("x-agent-token", "")
    expected = cfg.get("agent_push_token", "")
    if not expected or not hmac.compare_digest(token, expected):
        raise HTTPException(status_code=403, detail="Invalid agent push token")

    sid = payload.server_id
    conn = get_db()
    try:
        row = conn.execute("SELECT * FROM servers WHERE id=?", (sid,)).fetchone()
    finally:
        conn.close()
    if not row:
        raise HTTPException(status_code=404, detail="Server ID not found")

    srv = CACHE["servers"].get(sid, dict(row))
    srv["online"] = True
    srv["last_push_ts"] = time.time()
    if payload.cpu_pct is not None: srv["cpu_pct"] = round(payload.cpu_pct, 1)
    if payload.cpu_cores is not None: srv["cpu_cores"] = int(payload.cpu_cores)
    if payload.mem_pct is not None: srv["mem_pct"] = round(payload.mem_pct, 1)
    if payload.ram_used_gb is not None: srv["ram_used_gb"] = round(payload.ram_used_gb, 1)
    if payload.ram_total_gb is not None: srv["ram_total_gb"] = round(payload.ram_total_gb, 1)
    if payload.disk_pct is not None: srv["disk_pct"] = round(payload.disk_pct, 1)
    if payload.disk_count is not None: srv["disk_count"] = int(payload.disk_count)
    if payload.disk_total_gb is not None: srv["disk_total_gb"] = round(payload.disk_total_gb, 1)
    if payload.raid_type is not None: srv["raid_type"] = payload.raid_type
    if payload.disk_health is not None: srv["disk_health"] = payload.disk_health
    if payload.plesk_version is not None: srv["plesk_version"] = payload.plesk_version
    if payload.plesk_domains is not None: srv["plesk_domains"] = int(payload.plesk_domains)
    if payload.plesk_services is not None: srv["plesk_services"] = payload.plesk_services
    if payload.backup_status is not None: srv["backup_status"] = payload.backup_status
    if payload.backup_last_run is not None: srv["backup_last_run"] = payload.backup_last_run
    if payload.backup_size_gb is not None: srv["backup_size_gb"] = round(payload.backup_size_gb, 2)
    if payload.backup_snapshots is not None: srv["backup_snapshots"] = payload.backup_snapshots
    CACHE["servers"][sid] = srv
    return {"status": "ok"}


@app.post("/api/sites")
async def add_site(item: SiteCreate, sess: Dict = Depends(require_session)):
    conn = get_db()
    try:
        conn.execute(
            """INSERT INTO wp_sites (name, url, status_token, bridge_token, whmcs_client_url, hosting_provider)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (item.name.strip(), item.url.strip().rstrip("/"), (item.status_token or "").strip(),
             (item.bridge_token or "").strip(), (item.whmcs_client_url or "").strip(), (item.hosting_provider or "20i").strip())
        )
        conn.commit()
    finally:
        conn.close()
    asyncio.create_task(poll_all())
    return {"status": "added"}


@app.delete("/api/sites/{site_id}")
async def delete_site(site_id: int, sess: Dict = Depends(require_session)):
    conn = get_db()
    try:
        conn.execute("DELETE FROM wp_sites WHERE id=?", (site_id,))
        conn.commit()
    finally:
        conn.close()
    CACHE["sites"].pop(site_id, None)
    return {"status": "deleted"}


@app.post("/api/servers")
async def add_server(item: ServerCreate, sess: Dict = Depends(require_session)):
    conn = get_db()
    try:
        conn.execute(
            """INSERT INTO servers (name, hostname_ip, os_type, metrics_url, backup_metrics_url, provider, meshcentral_url, rustdesk_id, xcitium_url, plesk_url, backup_type)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (item.name.strip(), item.hostname_ip.strip(), item.os_type, (item.metrics_url or "").strip(),
             (item.backup_metrics_url or "").strip(), (item.provider or "IONOS").strip(), (item.meshcentral_url or "").strip(),
             (item.rustdesk_id or "").strip(), (item.xcitium_url or "").strip(), (item.plesk_url or "").strip(), item.backup_type)
        )
        conn.commit()
    finally:
        conn.close()
    asyncio.create_task(poll_all())
    return {"status": "added"}


@app.put("/api/servers/{server_id}")
async def update_server(server_id: int, item: ServerCreate, sess: Dict = Depends(require_session)):
    conn = get_db()
    try:
        conn.execute(
            """UPDATE servers SET name=?, hostname_ip=?, os_type=?, metrics_url=?, backup_metrics_url=?,
               provider=?, meshcentral_url=?, rustdesk_id=?, xcitium_url=?, plesk_url=?, backup_type=? WHERE id=?""",
            (item.name.strip(), item.hostname_ip.strip(), item.os_type, (item.metrics_url or "").strip(),
             (item.backup_metrics_url or "").strip(), (item.provider or "IONOS").strip(), (item.meshcentral_url or "").strip(),
             (item.rustdesk_id or "").strip(), (item.xcitium_url or "").strip(), (item.plesk_url or "").strip(), item.backup_type, server_id)
        )
        conn.commit()
    finally:
        conn.close()
    asyncio.create_task(poll_all())
    return {"status": "updated"}


@app.delete("/api/servers/{server_id}")
async def delete_server(server_id: int, sess: Dict = Depends(require_session)):
    conn = get_db()
    try:
        conn.execute("DELETE FROM servers WHERE id=?", (server_id,))
        conn.commit()
    finally:
        conn.close()
    CACHE["servers"].pop(server_id, None)
    return {"status": "deleted"}


@app.post("/api/settings")
async def update_settings(payload: Dict[str, str], sess: Dict = Depends(require_session)):
    conn = get_db()
    try:
        for k, v in payload.items():
            if k not in ALLOWED_SETTINGS_KEYS or v is None:
                continue
            val = str(v).strip()
            if k in SECRET_SETTINGS_KEYS and val == "":
                continue
            conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (k, val))
        conn.commit()
    finally:
        conn.close()
    asyncio.create_task(poll_all())
    return {"status": "saved"}


@app.post("/api/whmcs-logs")
async def add_manual_whmcs_log(item: ManualTrackerLog, sess: Dict = Depends(require_session)):
    cfg = get_settings_dict()
    tracker_base = cfg.get("whmcs_tracker_url", "").split("&api=")[0]
    tracker_key = cfg.get("whmcs_tracker_key", "")
    if not tracker_base or not tracker_key:
        raise HTTPException(status_code=400, detail="WHMCS Tracker URL/Key not configured.")

    client = _get_http_client(verify=True)
    r = await client.post(
        f"{tracker_base}&api=update",
        headers={"Content-Type": "application/json", "X-WHMCS-API-Key": tracker_key},
        json={
            "site": item.server_name.strip(),
            "slug": "manual",
            "changelog": item.update_log.strip(),
            "ip": (item.ip_address or "").strip(),
            "added_by": sess["display_name"]
        },
        timeout=15.0
    )
    if r.status_code != 200:
        raise HTTPException(status_code=500, detail=f"WHMCS Error: {r.text}")
    await poll_whmcs_logs(client, cfg)
    return {"status": "logged"}


@app.delete("/api/whmcs-logs/{log_id}")
async def delete_whmcs_log(log_id: int, sess: Dict = Depends(require_session)):
    cfg = get_settings_dict()
    tracker_base = cfg.get("whmcs_tracker_url", "").split("&api=")[0]
    tracker_key = cfg.get("whmcs_tracker_key", "")
    client = _get_http_client(verify=True)
    await client.post(
        f"{tracker_base}&api=delete",
        headers={"Content-Type": "application/json", "X-WHMCS-API-Key": tracker_key},
        json={"id": log_id},
        timeout=15.0
    )
    await poll_whmcs_logs(client, cfg)
    return {"status": "deleted"}


@app.post("/api/wp-update")
async def execute_wp_update(req: WPUpdateRequest, sess: Dict = Depends(require_session)):
    conn = get_db()
    try:
        row = conn.execute("SELECT * FROM wp_sites WHERE id=?", (req.site_id,)).fetchone()
    finally:
        conn.close()
    if not row:
        raise HTTPException(status_code=404, detail="Site not found")

    site = dict(row)
    if not site["bridge_token"]:
        raise HTTPException(status_code=400, detail="Missing Monster Grafana Bridge token for this site.")

    base_url = site["url"].rstrip("/")
    token = site["bridge_token"]
    cfg = get_settings_dict()
    tracker_base = cfg.get("whmcs_tracker_url", "").split("&api=")[0]
    whmcs_key = cfg.get("whmcs_tracker_key", "")

    client = _get_http_client(verify=True)
    update_url = f"{base_url}/wp-json/grafana-bridge/v1/update?mgb_token={token}"
    body = {"type": req.update_type, "slug": req.slugs if req.update_type != "core" else "core"}
    r_up = await client.post(update_url, json=body, timeout=90.0)

    if r_up.status_code >= 300:
        raise HTTPException(status_code=r_up.status_code, detail=f"WP Update Error: {r_up.text}")

    res_json = r_up.json()
    if not res_json.get("success", False):
        raise HTTPException(status_code=400, detail=res_json.get("message", "Update reported failure"))

    logged_items = []
    if tracker_base and whmcs_key:
        items_to_log = req.slugs if req.update_type != "core" else ["WordPress Core"]
        for slug in items_to_log:
            changelog_text = f"Updated {req.update_type}: {slug}"
            version_str = ""
            if req.update_type in ("plugin", "theme"):
                try:
                    cl_url = f"{base_url}/wp-json/grafana-bridge/v1/changelog"
                    r_cl = await client.get(cl_url, params={"mgb_token": token, "slug": slug, "type": req.update_type}, timeout=15.0)
                    if r_cl.status_code == 200:
                        cl_data = r_cl.json()
                        version_str = cl_data.get("version", "")
                        changelog_text = cl_data.get("changelog", changelog_text)
                except Exception:
                    pass

            try:
                await client.post(
                    f"{tracker_base}&api=update",
                    headers={"Content-Type": "application/json", "X-WHMCS-API-Key": whmcs_key},
                    json={
                        "site": site["name"],
                        "slug": slug,
                        "old_version": "",
                        "new_version": version_str,
                        "changelog": changelog_text[:1500],
                        "ip": base_url,
                        "added_by": sess["display_name"]
                    },
                    timeout=15.0
                )
                logged_items.append(slug)
            except Exception:
                pass

    await poll_single_wp_site(client, site, cfg)
    await poll_whmcs_logs(client, cfg)

    return {
        "status": "success",
        "message": res_json.get("message", "Update completed"),
        "whmcs_logged": logged_items
    }


@app.post("/api/wp-update-all")
async def batch_update_all_wp_plugins(sess: Dict = Depends(require_session)):
    conn = get_db()
    try:
        sites = [dict(r) for r in conn.execute("SELECT * FROM wp_sites WHERE enabled=1").fetchall()]
    finally:
        conn.close()

    updated_sites = []
    for s in sites:
        cached = CACHE["sites"].get(s["id"], {})
        pending = [p.get("slug") for p in cached.get("pending_plugins", []) if p.get("slug")]
        if pending and s.get("bridge_token"):
            try:
                await execute_wp_update(WPUpdateRequest(site_id=s["id"], update_type="plugin", slugs=pending), sess)
                updated_sites.append(f"{s['name']} ({len(pending)})")
            except Exception:
                pass

    return {"status": "ok", "updated_sites": updated_sites}
