import os
import re
import ssl
<<<<<<< HEAD
=======
import json
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
import time
import hmac
import socket
import base64
import hashlib
import secrets
import sqlite3
import asyncio
from datetime import datetime, timezone
<<<<<<< HEAD
from urllib.parse import urlparse
=======
from urllib.parse import urlparse, quote
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
from typing import List, Optional, Dict, Any

import httpx
import pyotp
<<<<<<< HEAD
=======
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from google import genai
from google.genai import types
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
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

<<<<<<< HEAD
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


def check_rbac(role: str, method: str, path: str):
    if role == "full":
        return

    p = (path or "/").rstrip("/") or "/"
    m = (method or "GET").upper()

    # Block API keys, integration configs, and user/role management for Mid and Staff
    if p == "/api/settings":
        raise HTTPException(status_code=403, detail="Insufficient permissions: Full access required for settings & API keys.")
    if p.startswith("/api/users") and p != "/api/users/change-password":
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

=======
app = FastAPI(title="Monster IT Operations Portal", docs_url=None, redoc_url=None, openapi_url=None)
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a

def hash_password(password: str, salt: Optional[str] = None) -> str:
    if not salt:
        salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 310000)
    return f"{salt}${dk.hex()}"

<<<<<<< HEAD

=======
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
def verify_password(password: str, stored_hash: str) -> bool:
    try:
        salt, _ = stored_hash.split("$", 1)
        return hmac.compare_digest(hash_password(password, salt), stored_hash)
    except Exception:
        return False

<<<<<<< HEAD

def get_client_ip(request: Request) -> str:
    # Prefer Nginx-overwritten X-Real-IP, then rightmost X-Forwarded-For (cannot be spoofed by client)
    real_ip = (request.headers.get("x-real-ip") or "").strip()
    if real_ip:
        return real_ip
    forwarded = (request.headers.get("x-forwarded-for") or "").strip()
    if forwarded:
        return forwarded.split(",")[-1].strip()
    return request.client.host if request.client else "unknown"


@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    response: Response = await call_next(request)
    path = request.url.path

    if path.startswith(STATIC_CACHE_PREFIXES):
        if "cache-control" not in response.headers:
            response.headers["Cache-Control"] = "public, max-age=86400"
    else:
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"

    # Allow /chat to be embedded via CSP frame-ancestors without conflicting X-Frame-Options: DENY
    if path != "/chat":
        response.headers["X-Frame-Options"] = "DENY"

=======
def get_client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"

@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    response: Response = await call_next(request)
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["X-Frame-Options"] = "DENY"
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response

<<<<<<< HEAD

def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=15000")
    return conn


=======
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
def ensure_column(cur, table: str, col_def: str):
    col_name = col_def.split()[0]
    existing = [r["name"] for r in cur.execute(f"PRAGMA table_info({table})").fetchall()]
    if col_name not in existing:
        cur.execute(f"ALTER TABLE {table} ADD COLUMN {col_def}")

<<<<<<< HEAD

def init_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = get_db()
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
=======
def init_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = get_db()
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
    cur = conn.cursor()

    cur.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)")

    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
<<<<<<< HEAD
            role TEXT DEFAULT 'full',
=======
            role TEXT DEFAULT 'admin',
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
            totp_secret TEXT DEFAULT '',
            totp_enabled INTEGER DEFAULT 0,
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

    ensure_column(cur, "servers", "metrics_url TEXT DEFAULT ''")
    ensure_column(cur, "servers", "backup_metrics_url TEXT DEFAULT ''")
    ensure_column(cur, "servers", "plesk_url TEXT DEFAULT ''")
    ensure_column(cur, "servers", "enabled INTEGER DEFAULT 1")
    ensure_column(cur, "wp_sites", "enabled INTEGER DEFAULT 1")

    default_settings = {
        "whmcs_status_url": "https://www.monster-it.co.uk/grafana_status.php",
<<<<<<< HEAD
        "whmcs_status_token": os.environ.get("WHMCS_STATUS_TOKEN", ""),
        "whmcs_tracker_url": "https://www.monster-it.co.uk/index.php?m=ServerUpdateTracker",
        "whmcs_tracker_key": os.environ.get("WHMCS_TRACKER_KEY", ""),
=======
        "whmcs_status_token": "8f3ke91a-xyz-monster-it",
        "whmcs_tracker_url": "https://www.monster-it.co.uk/index.php?m=ServerUpdateTracker",
        "whmcs_tracker_key": "8f3ke91a-xyz-monster-it",
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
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
<<<<<<< HEAD
        if v and k in ("whmcs_status_url", "whmcs_tracker_url", "agent_push_token", "gemini_model", "meshcentral_user"):
=======
        if k in ("whmcs_status_url", "whmcs_status_token", "whmcs_tracker_url", "whmcs_tracker_key", "agent_push_token", "gemini_model", "meshcentral_user"):
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
            cur.execute("UPDATE settings SET value=? WHERE key=? AND (value IS NULL OR value='')", (v, k))

    cur.execute("SELECT COUNT(*) as c FROM users")
    if cur.fetchone()["c"] == 0:
<<<<<<< HEAD
        init_pw = os.environ.get("MONSTER_INIT_PASSWORD") or secrets.token_urlsafe(16)
        cur.execute(
            "INSERT INTO users (username, password_hash, role, created_at) VALUES (?, ?, 'full', ?)",
            ("admin", hash_password(init_pw), datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"))
        )
        print(f"[monster-ops] Initialized default admin account with generated password: {init_pw}")

    # Normalize legacy 'admin' role to 'full'
    cur.execute("UPDATE users SET role='full' WHERE lower(COALESCE(role, ''))='admin' OR role IS NULL OR role=''")

    # Prune expired sessions on startup
    cur.execute("DELETE FROM sessions WHERE expires_at < ?", (time.time(),))
=======
        cur.execute(
            "INSERT INTO users (username, password_hash, role, created_at) VALUES (?, ?, 'admin', ?)",
            ("admin", hash_password("MonsterIT2026!"), datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"))
        )
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a

    conn.commit()
    conn.close()

<<<<<<< HEAD

def get_settings_dict() -> Dict[str, str]:
    conn = get_db()
    try:
        rows = conn.execute("SELECT key, value FROM settings").fetchall()
        return {r["key"]: r["value"] for r in rows}
    finally:
        conn.close()

=======
def get_settings_dict() -> Dict[str, str]:
    conn = get_db()
    rows = conn.execute("SELECT key, value FROM settings").fetchall()
    conn.close()
    return {r["key"]: r["value"] for r in rows}
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a

def require_session(request: Request) -> Dict[str, Any]:
    token = request.cookies.get("monster_session")
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")

    conn = get_db()
<<<<<<< HEAD
    try:
        row = conn.execute(
            """SELECT s.*, u.role AS user_role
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

=======
    row = conn.execute("SELECT * FROM sessions WHERE token=?", (token,)).fetchone()
    if not row or row["expires_at"] < time.time():
        if row:
            conn.execute("DELETE FROM sessions WHERE token=?", (token,))
            conn.commit()
        conn.close()
        raise HTTPException(status_code=401, detail="Session expired")
    conn.close()

    if request.method in ("POST", "PUT", "DELETE"):
        csrf_header = request.headers.get("x-csrf-token", "")
        if not hmac.compare_digest(csrf_header, row["csrf_token"]):
            raise HTTPException(status_code=403, detail="CSRF verification failed")

    return dict(row)
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a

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

<<<<<<< HEAD

=======
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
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

<<<<<<< HEAD

=======
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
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

<<<<<<< HEAD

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


=======
# --- LOCAL RUSTDESK SQLITE PEER CHECK ---
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
def read_rustdesk_peers() -> Dict[str, bool]:
    if not os.path.exists(RUSTDESK_DB_PATH):
        return {}
    online_map: Dict[str, bool] = {}
    try:
        uri = f"file:{RUSTDESK_DB_PATH}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=2.0)
<<<<<<< HEAD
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
=======
        cur = conn.cursor()
        cols = [r[1] for r in cur.execute("PRAGMA table_info(peer)").fetchall()]
        if "id" in cols:
            query = "SELECT id, updated_at FROM peer" if "updated_at" in cols else "SELECT id, NULL FROM peer"
            for row in cur.execute(query).fetchall():
                pid = str(row[0]).strip()
                upd = row[1]
                is_live = True
                if upd is not None:
                    try:
                        ts = float(upd)
                        if ts > 1e12:
                            ts = ts / 1000.0
                        is_live = (time.time() - ts) < 600
                    except Exception:
                        is_live = True
                online_map[pid] = is_live
        conn.close()
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
    except Exception:
        pass
    return online_map

<<<<<<< HEAD
=======
# --- MESHCENTRAL LOGIN TOKEN GENERATOR ---
def mint_meshcentral_login_token(login_key_hex: str, mesh_user: str) -> str:
    key_bytes = bytes.fromhex(login_key_hex.strip())
    if len(key_bytes) < 32:
        key_bytes = hashlib.sha256(login_key_hex.strip().encode("utf-8")).digest()
    else:
        key_bytes = key_bytes[:32]
    iv = os.urandom(12)
    payload = json.dumps({"u": mesh_user.strip(), "t": int(time.time())}).encode("utf-8")
    aesgcm = AESGCM(key_bytes)
    ct_and_tag = aesgcm.encrypt(iv, payload, None)
    raw = iv + ct_and_tag
    return base64.b64encode(raw).decode("ascii").replace("+", "@").replace("/", "$")
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a

# --- DIRECT PROMETHEUS EXPORTER PARSER ---
METRIC_LINE_RE = re.compile(r'^([a-zA-Z_:][a-zA-Z0-9_:]*)(\{.*?\})?\s+([-+]?[0-9]*\.?[0-9]+(?:[eE][-+]?[0-9]+)?)')

<<<<<<< HEAD

=======
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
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

<<<<<<< HEAD

=======
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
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

<<<<<<< HEAD

async def poll_single_server(client: httpx.AsyncClient, insecure_client: httpx.AsyncClient, srv: Dict[str, Any], cfg: Dict[str, str]):
=======
async def poll_single_server(client: httpx.AsyncClient, srv: Dict[str, Any], cfg: Dict[str, str]):
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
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
<<<<<<< HEAD
            r = await insecure_client.get(metrics_url, timeout=8.0)
=======
            r = await client.get(metrics_url, timeout=8.0)
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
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
<<<<<<< HEAD
            rb = await insecure_client.get(b_url, timeout=8.0)
=======
            rb = await client.get(b_url, timeout=8.0)
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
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

<<<<<<< HEAD

=======
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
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
<<<<<<< HEAD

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
=======
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
    except Exception as e:
        result["error"] = str(e)

    if not result["online"]:
        await send_alert(client, cfg, f"wp_down_{site['id']}", f"Website Down: {site['name']}", f"`{base_url}` returned HTTP {result['http_code']}.")
    if ssl_days is not None and ssl_days <= 14:
        await send_alert(client, cfg, f"wp_ssl_{site['id']}", f"SSL Expiring Soon: {site['name']}", f"SSL certificate for `{base_url}` expires in **{ssl_days} days**.")

    CACHE["sites"][site["id"]] = result

<<<<<<< HEAD

async def poll_whmcs_status(client: httpx.AsyncClient, cfg: Dict[str, str]):
    if not cfg.get("whmcs_status_url") or not cfg.get("whmcs_status_token"):
        return
    try:
        rw = await client.get(cfg["whmcs_status_url"], params={"token": cfg["whmcs_status_token"]}, timeout=10.0)
        if rw.status_code == 200:
            CACHE["whmcs"] = rw.json()
    except Exception:
        pass


=======
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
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

<<<<<<< HEAD

=======
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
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
<<<<<<< HEAD
                CACHE["packages_20i"] = [
                    {
=======
                pkgs = []
                for p in raw:
                    pkgs.append({
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
                        "id": p.get("id"),
                        "name": p.get("name", ""),
                        "type": p.get("packageTypeName", ""),
                        "enabled": p.get("enabled", True),
                        "names": p.get("names", [])
<<<<<<< HEAD
                    }
                    for p in raw
                ]
    except Exception:
        pass


=======
                    })
                CACHE["packages_20i"] = pkgs
    except Exception:
        pass

>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
async def poll_all():
    cfg = get_settings_dict()
    CACHE["rustdesk_online"] = await asyncio.to_thread(read_rustdesk_peers)

    conn = get_db()
<<<<<<< HEAD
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
=======
    sites = [dict(r) for r in conn.execute("SELECT * FROM wp_sites WHERE enabled=1").fetchall()]
    servers = [dict(r) for r in conn.execute("SELECT * FROM servers WHERE enabled=1").fetchall()]
    conn.close()

    async with httpx.AsyncClient(verify=False, follow_redirects=True) as client:
        if cfg.get("whmcs_status_url") and cfg.get("whmcs_status_token"):
            try:
                rw = await client.get(cfg["whmcs_status_url"], params={"token": cfg["whmcs_status_token"]}, timeout=10.0)
                if rw.status_code == 200:
                    CACHE["whmcs"] = rw.json()
            except Exception:
                pass

        await poll_whmcs_logs(client, cfg)
        await poll_20i_packages(client, cfg)
        await asyncio.gather(
            *(poll_single_wp_site(client, s, cfg) for s in sites),
            *(poll_single_server(client, srv, cfg) for srv in servers),
            return_exceptions=True
        )

    CACHE["last_poll"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

@app.on_event("startup")
async def startup_event():
    init_db()
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
    scheduler = AsyncIOScheduler()
    scheduler.add_job(poll_all, "interval", seconds=60, next_run_time=datetime.now())
    scheduler.start()

<<<<<<< HEAD

@app.on_event("shutdown")
async def shutdown_event():
    if HTTP_CLIENT is not None:
        await HTTP_CLIENT.aclose()
    if HTTP_CLIENT_INSECURE is not None:
        await HTTP_CLIENT_INSECURE.aclose()


=======
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
class LoginPayload(BaseModel):
    username: str
    password: str
    totp_code: Optional[str] = ""

<<<<<<< HEAD

class UserCreatePayload(BaseModel):
    username: str
    password: str
    role: str = "staff"
    enable_2fa: bool = False


class UserRolePayload(BaseModel):
    role: str


class PasswordChangePayload(BaseModel):
    new_password: str


=======
class UserCreatePayload(BaseModel):
    username: str
    password: str
    enable_2fa: bool = False

class PasswordChangePayload(BaseModel):
    new_password: str

>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
class SiteCreate(BaseModel):
    name: str
    url: str
    status_token: Optional[str] = ""
    bridge_token: Optional[str] = ""
    whmcs_client_url: Optional[str] = ""
    hosting_provider: Optional[str] = "20i"

<<<<<<< HEAD

=======
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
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

<<<<<<< HEAD

=======
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
class WPUpdateRequest(BaseModel):
    site_id: int
    update_type: str
    slugs: List[str] = []

<<<<<<< HEAD

=======
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
class ManualTrackerLog(BaseModel):
    server_name: str
    ip_address: Optional[str] = ""
    update_log: str

<<<<<<< HEAD
=======
class AIChatRequest(BaseModel):
    message: str
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a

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

<<<<<<< HEAD

=======
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
@app.get("/", response_class=HTMLResponse)
async def serve_ui():
    with open("/app/index.html", "r", encoding="utf-8") as f:
        return f.read()

<<<<<<< HEAD

=======
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
@app.post("/api/auth/login")
async def login(payload: LoginPayload, request: Request, response: Response):
    ip = get_client_ip(request)
    now = time.time()
    attempt = LOGIN_ATTEMPTS.get(ip, {"count": 0, "locked_until": 0})

    if attempt["locked_until"] > now:
        rem = int(attempt["locked_until"] - now)
        raise HTTPException(status_code=429, detail=f"Too many failed attempts. Locked for {rem}s.")

    conn = get_db()
<<<<<<< HEAD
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
        "role": normalize_role(user["role"]),
        "csrf_token": csrf_token
    }

=======
    user = conn.execute("SELECT * FROM users WHERE username=?", (payload.username.strip(),)).fetchone()

    if not user or not verify_password(payload.password, user["password_hash"]):
        attempt["count"] += 1
        if attempt["count"] >= MAX_ATTEMPTS:
            attempt["locked_until"] = now + LOCKOUT_SECONDS
        LOGIN_ATTEMPTS[ip] = attempt
        conn.close()
        await asyncio.sleep(1.0)
        raise HTTPException(status_code=401, detail="Invalid username or password")

    if user["totp_enabled"] and user["totp_secret"]:
        if not payload.totp_code:
            conn.close()
            return JSONResponse({"status": "2fa_required"}, status_code=200)
        totp = pyotp.TOTP(user["totp_secret"])
        if not totp.verify(payload.totp_code.strip(), valid_window=1):
            attempt["count"] += 1
            LOGIN_ATTEMPTS[ip] = attempt
            conn.close()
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
    conn.close()

    response.set_cookie(key="monster_session", value=session_token, httponly=True, samesite="strict", max_age=86400 * 7)
    return {"status": "ok", "username": user["username"], "csrf_token": csrf_token}
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a

@app.post("/api/auth/logout")
async def logout(request: Request, response: Response):
    token = request.cookies.get("monster_session")
    if token:
        conn = get_db()
<<<<<<< HEAD
        try:
            conn.execute("DELETE FROM sessions WHERE token=?", (token,))
            conn.commit()
        finally:
            conn.close()
    response.delete_cookie("monster_session")
    return {"status": "logged_out"}


@app.get("/api/users")
async def list_users(sess: Dict = Depends(require_session)):
    conn = get_db()
    try:
        rows = conn.execute("SELECT id, username, role, totp_enabled, created_at FROM users ORDER BY id ASC").fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["role"] = normalize_role(d.get("role"))
            out.append(d)
        return out
    finally:
        conn.close()

=======
        conn.execute("DELETE FROM sessions WHERE token=?", (token,))
        conn.commit()
        conn.close()
    response.delete_cookie("monster_session")
    return {"status": "logged_out"}

@app.get("/api/users")
async def list_users(sess: Dict = Depends(require_session)):
    conn = get_db()
    rows = conn.execute("SELECT id, username, role, totp_enabled, created_at FROM users ORDER BY id ASC").fetchall()
    conn.close()
    return [dict(r) for r in rows]
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a

@app.post("/api/users")
async def create_user(payload: UserCreatePayload, sess: Dict = Depends(require_session)):
    if len(payload.password) < 10:
        raise HTTPException(status_code=400, detail="Password must be at least 10 characters.")
<<<<<<< HEAD
    clean_role = normalize_role(payload.role)
=======
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
    totp_secret = pyotp.random_base32() if payload.enable_2fa else ""
    totp_enabled = 1 if payload.enable_2fa else 0
    conn = get_db()
    try:
        conn.execute(
<<<<<<< HEAD
            "INSERT INTO users (username, password_hash, role, totp_secret, totp_enabled, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (payload.username.strip(), hash_password(payload.password), clean_role, totp_secret, totp_enabled,
=======
            "INSERT INTO users (username, password_hash, role, totp_secret, totp_enabled, created_at) VALUES (?, ?, 'admin', ?, ?, ?)",
            (payload.username.strip(), hash_password(payload.password), totp_secret, totp_enabled,
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
             datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"))
        )
        conn.commit()
    except sqlite3.IntegrityError:
<<<<<<< HEAD
        raise HTTPException(status_code=400, detail="Username already exists.")
    finally:
        conn.close()

    provisioning_uri = ""
    if payload.enable_2fa:
        provisioning_uri = pyotp.totp.TOTP(totp_secret).provisioning_uri(name=payload.username.strip(), issuer_name=(get_branding_dict(get_db())["short_name"] if "get_branding_dict" in globals() else "Unified Ops"))
    return {"status": "created", "role": clean_role, "totp_secret": totp_secret, "totp_uri": provisioning_uri}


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

=======
        conn.close()
        raise HTTPException(status_code=400, detail="Username already exists.")
    conn.close()

    provisioning_uri = ""
    if payload.enable_2fa:
        provisioning_uri = pyotp.totp.TOTP(totp_secret).provisioning_uri(name=payload.username.strip(), issuer_name="Monster IT Ops")
    return {"status": "created", "totp_secret": totp_secret, "totp_uri": provisioning_uri}
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a

@app.post("/api/users/{user_id}/toggle-2fa")
async def toggle_user_2fa(user_id: int, sess: Dict = Depends(require_session)):
    conn = get_db()
<<<<<<< HEAD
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
            uri = pyotp.totp.TOTP(secret).provisioning_uri(name=user["username"], issuer_name=(get_branding_dict(get_db())["short_name"] if "get_branding_dict" in globals() else "Unified Ops"))
            return {"status": "enabled", "totp_secret": secret, "totp_uri": uri}
    finally:
        conn.close()

=======
    user = conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    if not user:
        conn.close()
        raise HTTPException(status_code=404, detail="User not found")
    if user["totp_enabled"]:
        conn.execute("UPDATE users SET totp_enabled=0, totp_secret='' WHERE id=?", (user_id,))
        conn.commit()
        conn.close()
        return {"status": "disabled"}
    else:
        secret = pyotp.random_base32()
        conn.execute("UPDATE users SET totp_enabled=1, totp_secret=? WHERE id=?", (secret, user_id))
        conn.commit()
        conn.close()
        uri = pyotp.totp.TOTP(secret).provisioning_uri(name=user["username"], issuer_name="Monster IT Ops")
        return {"status": "enabled", "totp_secret": secret, "totp_uri": uri}
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a

@app.post("/api/users/change-password")
async def change_own_password(payload: PasswordChangePayload, sess: Dict = Depends(require_session)):
    if len(payload.new_password) < 10:
        raise HTTPException(status_code=400, detail="Password must be at least 10 characters.")
    conn = get_db()
<<<<<<< HEAD
    try:
        conn.execute("UPDATE users SET password_hash=? WHERE id=?", (hash_password(payload.new_password), sess["user_id"]))
        conn.commit()
    finally:
        conn.close()
    return {"status": "updated"}


=======
    conn.execute("UPDATE users SET password_hash=? WHERE id=?", (hash_password(payload.new_password), sess["user_id"]))
    conn.commit()
    conn.close()
    return {"status": "updated"}

>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
@app.delete("/api/users/{user_id}")
async def delete_user(user_id: int, sess: Dict = Depends(require_session)):
    if user_id == sess["user_id"]:
        raise HTTPException(status_code=400, detail="You cannot delete your own account.")
    conn = get_db()
<<<<<<< HEAD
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
=======
    conn.execute("DELETE FROM users WHERE id=?", (user_id,))
    conn.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
    conn.commit()
    conn.close()
    return {"status": "deleted"}

@app.get("/api/dashboard")
async def get_dashboard_data(sess: Dict = Depends(require_session)):
    conn = get_db()
    db_sites = [dict(r) for r in conn.execute("SELECT * FROM wp_sites WHERE enabled=1").fetchall()]
    db_srvs = [dict(r) for r in conn.execute("SELECT * FROM servers WHERE enabled=1").fetchall()]
    conn.close()
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a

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
<<<<<<< HEAD
    if sess["role"] == "full":
        safe_cfg = {**raw_cfg}
        safe_cfg["has_gemini_key"] = bool(raw_cfg.get("gemini_api_key"))
        safe_cfg["has_20i_key"] = bool(raw_cfg.get("api_20i_key"))
        safe_cfg["has_mesh_key"] = bool(raw_cfg.get("meshcentral_login_key"))
        safe_cfg.pop("gemini_api_key", None)
        safe_cfg.pop("api_20i_key", None)
        safe_cfg.pop("meshcentral_login_key", None)
    else:
        # Never expose tokens, keys, or webhooks to Mid or Staff accounts
        safe_cfg = {
            "rustdesk_web_url": raw_cfg.get("rustdesk_web_url", ""),
            "has_gemini_key": bool(raw_cfg.get("gemini_api_key")),
            "has_20i_key": bool(raw_cfg.get("api_20i_key")),
            "has_mesh_key": bool(raw_cfg.get("meshcentral_login_key")),
        }

    return {
        "current_user": sess["username"],
        "current_role": sess["role"],
=======
    safe_cfg = {**raw_cfg}
    safe_cfg["has_gemini_key"] = bool(raw_cfg.get("gemini_api_key"))
    safe_cfg["has_20i_key"] = bool(raw_cfg.get("api_20i_key"))
    safe_cfg["has_mesh_key"] = bool(raw_cfg.get("meshcentral_login_key"))
    safe_cfg.pop("gemini_api_key", None)
    safe_cfg.pop("api_20i_key", None)
    safe_cfg.pop("meshcentral_login_key", None)

    return {
        "current_user": sess["username"],
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
        "csrf_token": sess["csrf_token"],
        "last_poll": CACHE["last_poll"],
        "whmcs": CACHE["whmcs"],
        "whmcs_logs": CACHE["whmcs_logs"],
        "packages_20i": CACHE["packages_20i"],
        "sites": sites_list,
        "servers": servers_list,
        "settings": safe_cfg
    }

<<<<<<< HEAD

=======
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
@app.post("/api/poll-now")
async def trigger_poll(sess: Dict = Depends(require_session)):
    await poll_all()
    return {"status": "ok", "last_poll": CACHE["last_poll"]}

<<<<<<< HEAD

from integrations import register_integrations
register_integrations(app, get_db, get_settings_dict, require_session, CACHE)
from whatsapp_autoreply import register_whatsapp_autoreply
register_whatsapp_autoreply(app, get_db, require_session)
from backup_api import register_backups
register_backups(app, get_db, require_session)
from branding_api import register_branding, get_branding_dict
register_branding(app, get_db, require_session)

=======
from integrations import register_integrations
register_integrations(app, get_db, get_settings_dict, require_session, CACHE)
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a

# --- AGENT PUSH & CRUD ROUTES ---
@app.post("/api/agent/push")
async def receive_agent_push(payload: AgentPushPayload, request: Request):
    cfg = get_settings_dict()
    token = request.headers.get("x-agent-token", "")
<<<<<<< HEAD
    expected = cfg.get("agent_push_token", "")
    if not expected or not hmac.compare_digest(token, expected):
=======
    if not hmac.compare_digest(token, cfg.get("agent_push_token", "")):
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
        raise HTTPException(status_code=403, detail="Invalid agent push token")

    sid = payload.server_id
    conn = get_db()
<<<<<<< HEAD
    try:
        row = conn.execute("SELECT * FROM servers WHERE id=?", (sid,)).fetchone()
    finally:
        conn.close()
=======
    row = conn.execute("SELECT * FROM servers WHERE id=?", (sid,)).fetchone()
    conn.close()
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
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

<<<<<<< HEAD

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


=======
@app.post("/api/sites")
async def add_site(item: SiteCreate, sess: Dict = Depends(require_session)):
    conn = get_db()
    conn.execute(
        """INSERT INTO wp_sites (name, url, status_token, bridge_token, whmcs_client_url, hosting_provider)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (item.name.strip(), item.url.strip().rstrip("/"), item.status_token.strip(),
         item.bridge_token.strip(), item.whmcs_client_url.strip(), item.hosting_provider.strip())
    )
    conn.commit()
    conn.close()
    asyncio.create_task(poll_all())
    return {"status": "added"}

@app.delete("/api/sites/{site_id}")
async def delete_site(site_id: int, sess: Dict = Depends(require_session)):
    conn = get_db()
    conn.execute("DELETE FROM wp_sites WHERE id=?", (site_id,))
    conn.commit()
    conn.close()
    CACHE["sites"].pop(site_id, None)
    return {"status": "deleted"}

@app.post("/api/servers")
async def add_server(item: ServerCreate, sess: Dict = Depends(require_session)):
    conn = get_db()
    conn.execute(
        """INSERT INTO servers (name, hostname_ip, os_type, metrics_url, backup_metrics_url, provider, meshcentral_url, rustdesk_id, xcitium_url, plesk_url, backup_type)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (item.name.strip(), item.hostname_ip.strip(), item.os_type, item.metrics_url.strip(),
         item.backup_metrics_url.strip(), item.provider.strip(), item.meshcentral_url.strip(),
         item.rustdesk_id.strip(), item.xcitium_url.strip(), item.plesk_url.strip(), item.backup_type)
    )
    conn.commit()
    conn.close()
    asyncio.create_task(poll_all())
    return {"status": "added"}

@app.put("/api/servers/{server_id}")
async def update_server(server_id: int, item: ServerCreate, sess: Dict = Depends(require_session)):
    conn = get_db()
    conn.execute(
        """UPDATE servers SET name=?, hostname_ip=?, os_type=?, metrics_url=?, backup_metrics_url=?,
           provider=?, meshcentral_url=?, rustdesk_id=?, xcitium_url=?, plesk_url=?, backup_type=? WHERE id=?""",
        (item.name.strip(), item.hostname_ip.strip(), item.os_type, item.metrics_url.strip(),
         item.backup_metrics_url.strip(), item.provider.strip(), item.meshcentral_url.strip(),
         item.rustdesk_id.strip(), item.xcitium_url.strip(), item.plesk_url.strip(), item.backup_type, server_id)
    )
    conn.commit()
    conn.close()
    asyncio.create_task(poll_all())
    return {"status": "updated"}

@app.delete("/api/servers/{server_id}")
async def delete_server(server_id: int, sess: Dict = Depends(require_session)):
    conn = get_db()
    conn.execute("DELETE FROM servers WHERE id=?", (server_id,))
    conn.commit()
    conn.close()
    CACHE["servers"].pop(server_id, None)
    return {"status": "deleted"}

@app.post("/api/settings")
async def update_settings(payload: Dict[str, str], sess: Dict = Depends(require_session)):
    conn = get_db()
    for k, v in payload.items():
        if v is not None and str(v).strip() != "":
            conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (k, str(v).strip()))
    conn.commit()
    conn.close()
    asyncio.create_task(poll_all())
    return {"status": "saved"}

>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
@app.post("/api/whmcs-logs")
async def add_manual_whmcs_log(item: ManualTrackerLog, sess: Dict = Depends(require_session)):
    cfg = get_settings_dict()
    tracker_base = cfg.get("whmcs_tracker_url", "").split("&api=")[0]
    tracker_key = cfg.get("whmcs_tracker_key", "")
    if not tracker_base or not tracker_key:
        raise HTTPException(status_code=400, detail="WHMCS Tracker URL/Key not configured.")

<<<<<<< HEAD
    client = _get_http_client(verify=True)
    r = await client.post(
        f"{tracker_base}&api=update",
        headers={"Content-Type": "application/json", "X-WHMCS-API-Key": tracker_key},
        json={
            "site": item.server_name.strip(),
            "slug": "manual",
            "changelog": item.update_log.strip(),
            "ip": (item.ip_address or "").strip(),
            "added_by": sess["username"]
        },
        timeout=15.0
    )
    if r.status_code != 200:
        raise HTTPException(status_code=500, detail=f"WHMCS Error: {r.text}")
    await poll_whmcs_logs(client, cfg)
    return {"status": "logged"}


=======
    async with httpx.AsyncClient(verify=False, timeout=15.0) as client:
        r = await client.post(
            f"{tracker_base}&api=update",
            headers={"Content-Type": "application/json", "X-WHMCS-API-Key": tracker_key},
            json={
                "site": item.server_name.strip(),
                "slug": "manual",
                "changelog": item.update_log.strip(),
                "ip": item.ip_address.strip(),
                "added_by": sess["username"]
            }
        )
        if r.status_code != 200:
            raise HTTPException(status_code=500, detail=f"WHMCS Error: {r.text}")
        await poll_whmcs_logs(client, cfg)
    return {"status": "logged"}

>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
@app.delete("/api/whmcs-logs/{log_id}")
async def delete_whmcs_log(log_id: int, sess: Dict = Depends(require_session)):
    cfg = get_settings_dict()
    tracker_base = cfg.get("whmcs_tracker_url", "").split("&api=")[0]
    tracker_key = cfg.get("whmcs_tracker_key", "")
<<<<<<< HEAD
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
=======
    async with httpx.AsyncClient(verify=False, timeout=15.0) as client:
        await client.post(
            f"{tracker_base}&api=delete",
            headers={"Content-Type": "application/json", "X-WHMCS-API-Key": tracker_key},
            json={"id": log_id}
        )
        await poll_whmcs_logs(client, cfg)
    return {"status": "deleted"}

@app.post("/api/wp-update")
async def execute_wp_update(req: WPUpdateRequest, sess: Dict = Depends(require_session)):
    conn = get_db()
    row = conn.execute("SELECT * FROM wp_sites WHERE id=?", (req.site_id,)).fetchone()
    conn.close()
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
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

<<<<<<< HEAD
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
            if req.update_type == "plugin":
                try:
                    cl_url = f"{base_url}/wp-json/grafana-bridge/v1/changelog"
                    r_cl = await client.get(cl_url, params={"mgb_token": token, "slug": slug, "type": "plugin"}, timeout=15.0)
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
                        "added_by": sess["username"]
                    },
                    timeout=15.0
                )
                logged_items.append(slug)
            except Exception:
                pass

    await poll_single_wp_site(client, site, cfg)
    await poll_whmcs_logs(client, cfg)
=======
    async with httpx.AsyncClient(verify=False, timeout=90.0) as client:
        update_url = f"{base_url}/wp-json/grafana-bridge/v1/update?mgb_token={token}"
        body = {"type": req.update_type, "slug": req.slugs if req.update_type != "core" else "core"}
        r_up = await client.post(update_url, json=body)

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
                if req.update_type == "plugin":
                    try:
                        cl_url = f"{base_url}/wp-json/grafana-bridge/v1/changelog"
                        r_cl = await client.get(cl_url, params={"mgb_token": token, "slug": slug, "type": "plugin"}, timeout=15.0)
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
                            "added_by": sess["username"]
                        },
                        timeout=15.0
                    )
                    logged_items.append(slug)
                except Exception:
                    pass

        await poll_single_wp_site(client, site, cfg)
        await poll_whmcs_logs(client, cfg)
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a

    return {
        "status": "success",
        "message": res_json.get("message", "Update completed"),
        "whmcs_logged": logged_items
    }

<<<<<<< HEAD

@app.post("/api/wp-update-all")
async def batch_update_all_wp_plugins(sess: Dict = Depends(require_session)):
    conn = get_db()
    try:
        sites = [dict(r) for r in conn.execute("SELECT * FROM wp_sites WHERE enabled=1").fetchall()]
    finally:
        conn.close()
=======
@app.post("/api/wp-update-all")
async def batch_update_all_wp_plugins(sess: Dict = Depends(require_session)):
    conn = get_db()
    sites = [dict(r) for r in conn.execute("SELECT * FROM wp_sites WHERE enabled=1").fetchall()]
    conn.close()
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a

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
