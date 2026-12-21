import os
import re
import ssl
import hmac
import json
import time
import socket
import hashlib
import secrets
import asyncio
import smtplib
from email.message import EmailMessage
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional, Tuple
from urllib.parse import urlparse, urlunparse, urlencode, parse_qsl

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

router = APIRouter()


class UptimeMonitorPayload(BaseModel):
    name: str
    url: str
    origin_ip: str = ""
    check_mode: str = "http"          # http | tcp | both | heartbeat
    tcp_port: int = 443
    interval_sec: int = 60            # 30, 60, 120, 300
    timeout_sec: int = 12
    fail_threshold: int = 2
    expected_keyword: str = ""
    verify_ssl: bool = True
    enabled: bool = True
    alert_email: bool = True
    alert_webhook: bool = True
    alert_whatsapp_to: str = ""


def _normalize_url(raw: str) -> str:
    u = str(raw or "").strip()
    if not u:
        raise HTTPException(status_code=400, detail="Website URL is required.")
    if not u.lower().startswith(("http://", "https://")):
        u = "https://" + u
    parsed = urlparse(u)
    if not parsed.hostname:
        raise HTTPException(status_code=400, detail="Invalid website URL.")
    return u


def _canonical_host(url: str) -> str:
    try:
        host = (urlparse(url).hostname or "").lower().strip()
        return host[4:] if host.startswith("www.") else host
    except Exception:
        return ""


def _append_cache_buster(url: str) -> str:
    parsed = urlparse(url)
    q = dict(parse_qsl(parsed.query, keep_blank_values=True))
    q["_m_up"] = str(int(time.time() * 1000))
    return urlunparse(parsed._replace(query=urlencode(q)))


def _check_ssl_days_sync(host: str, port: int = 443, connect_ip: str = "") -> Optional[int]:
    target = connect_ip.strip() or host
    try:
        ctx = ssl.create_default_context()
        with socket.create_connection((target, port), timeout=5.0) as raw_sock:
            with ctx.wrap_socket(raw_sock, server_hostname=host) as ssock:
                cert = ssock.getpeercert()
                not_after = cert.get("notAfter") if cert else None
                if not not_after:
                    return None
                exp_dt = datetime.strptime(not_after, "%b %d %H:%M:%S %Y %Z").replace(tzinfo=timezone.utc)
                return max(0, int((exp_dt - datetime.now(timezone.utc)).total_seconds() // 86400))
    except Exception:
        return None


async def _tcp_ping(host: str, port: int, timeout_sec: float) -> Tuple[bool, int, str]:
    t0 = time.monotonic()
    try:
        reader, writer = await asyncio.wait_for(asyncio.open_connection(host, port), timeout=timeout_sec)
        ms = max(1, int(round((time.monotonic() - t0) * 1000)))
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass
        return True, ms, f"TCP :{port} OK ({ms}ms)"
    except asyncio.TimeoutError:
        ms = max(1, int(round((time.monotonic() - t0) * 1000)))
        return False, ms, f"TCP :{port} timeout after {timeout_sec}s"
    except Exception as e:
        ms = max(1, int(round((time.monotonic() - t0) * 1000)))
        return False, ms, f"TCP :{port} refused/unreachable: {str(e)[:120]}"


async def _http_origin_probe(
    url: str,
    origin_ip: str,
    timeout_sec: float,
    expected_keyword: str,
    verify_ssl: bool,
) -> Tuple[bool, int, Optional[int], str]:
    parsed = urlparse(url)
    hostname = parsed.hostname or ""
    scheme = (parsed.scheme or "https").lower()
    default_port = 443 if scheme == "https" else 80
    port = parsed.port or default_port
    busted_url = _append_cache_buster(url)

    headers = {
        "User-Agent": "MonsterIT-UptimeMonitor/1.0 (+https://status.monster-it.co.uk)",
        "Cache-Control": "no-cache, no-store, must-revalidate, max-age=0",
        "Pragma": "no-cache",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    }

    target_url = busted_url
    extensions = {}
    if origin_ip.strip():
        ip_clean = origin_ip.strip()
        netloc = f"[{ip_clean}]:{port}" if ":" in ip_clean else f"{ip_clean}:{port}"
        target_url = urlunparse(urlparse(busted_url)._replace(netloc=netloc))
        headers["Host"] = hostname if port == default_port else f"{hostname}:{port}"
        if scheme == "https":
            extensions["sni_hostname"] = hostname

    t0 = time.monotonic()
    try:
        async with httpx.AsyncClient(
            verify=verify_ssl,
            follow_redirects=True,
            timeout=httpx.Timeout(timeout_sec),
        ) as client:
            resp = await client.get(target_url, headers=headers, extensions=extensions)
        ms = max(1, int(round((time.monotonic() - t0) * 1000)))
        code = int(resp.status_code)

        if code >= 400:
            return False, ms, code, f"HTTP {code} error"

        kw = (expected_keyword or "").strip()
        if kw:
            body_txt = resp.text or ""
            if kw.lower() not in body_txt.lower():
                return False, ms, code, f"HTTP {code} but missing expected text '{kw[:40]}'"

        via = f"Origin {origin_ip.strip()}" if origin_ip.strip() else "Direct HTTPS"
        return True, ms, code, f"{via} HTTP {code} ({ms}ms)"
    except httpx.TimeoutException:
        ms = max(1, int(round((time.monotonic() - t0) * 1000)))
        return False, ms, None, f"Timeout after {timeout_sec}s"
    except httpx.ConnectError as e:
        ms = max(1, int(round((time.monotonic() - t0) * 1000)))
        return False, ms, None, f"Connection refused/failed: {str(e)[:120]}"
    except Exception as e:
        ms = max(1, int(round((time.monotonic() - t0) * 1000)))
        return False, ms, None, f"Probe error: {str(e)[:120]}"


async def _run_single_probe(mon: Dict[str, Any]) -> Dict[str, Any]:
    url = str(mon.get("url") or "")
    parsed = urlparse(url)
    hostname = parsed.hostname or ""
    origin_ip = str(mon.get("origin_ip") or "").strip()
    mode = str(mon.get("check_mode") or "http").lower()
    port = int(mon.get("tcp_port") or (443 if (parsed.scheme or "https").lower() == "https" else 80))
    timeout_sec = float(mon.get("timeout_sec") or 12)
    keyword = str(mon.get("expected_keyword") or "")
    verify_ssl = bool(mon.get("verify_ssl", 1))

    if mode == "heartbeat":
        now_ts = int(time.time())
        last_hb = int(mon.get("last_heartbeat_ts") or 0)
        interval = max(30, int(mon.get("interval_sec") or 60))
        grace = interval + 30
        if last_hb <= 0:
            return {"ok": False, "latency_ms": 0, "http_code": None, "note": "Awaiting first WP heartbeat...", "ssl_days": None}
        age = max(0, now_ts - last_hb)
        if age <= grace:
            info = str(mon.get("heartbeat_info") or "WP Heartbeat OK")
            return {"ok": True, "latency_ms": 1, "http_code": 200, "note": f"{info} ({age}s ago)", "ssl_days": None}
        return {"ok": False, "latency_ms": 0, "http_code": None, "note": f"No WP heartbeat for {age}s (limit {grace}s)", "ssl_days": None}

    tcp_target = origin_ip or hostname
    ssl_days = None

    if mode == "tcp":
        ok, ms, note = await _tcp_ping(tcp_target, port, timeout_sec)
        return {"ok": ok, "latency_ms": ms, "http_code": None, "note": note, "ssl_days": None}

    if mode == "both":
        tcp_ok, tcp_ms, tcp_note = await _tcp_ping(tcp_target, port, min(timeout_sec, 6.0))
        if not tcp_ok:
            return {"ok": False, "latency_ms": tcp_ms, "http_code": None, "note": tcp_note, "ssl_days": None}

    ok, ms, code, note = await _http_origin_probe(url, origin_ip, timeout_sec, keyword, verify_ssl)
    if ok and (parsed.scheme or "").lower() == "https" and hostname:
        last_ssl_check = int(mon.get("last_ssl_check_ts") or 0)
        if (time.time() - last_ssl_check) > 21600 or mon.get("ssl_days_left") is None:
            ssl_days = await asyncio.to_thread(_check_ssl_days_sync, hostname, port, origin_ip)

    return {"ok": ok, "latency_ms": ms, "http_code": code, "note": note, "ssl_days": ssl_days}


def register_uptime(app, get_db, require_session):
    def _ensure_tables():
        conn = get_db()
        try:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS uptime_monitors (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    url TEXT NOT NULL,
                    origin_ip TEXT DEFAULT '',
                    check_mode TEXT DEFAULT 'http',
                    tcp_port INTEGER DEFAULT 443,
                    interval_sec INTEGER DEFAULT 60,
                    timeout_sec INTEGER DEFAULT 12,
                    fail_threshold INTEGER DEFAULT 2,
                    expected_keyword TEXT DEFAULT '',
                    verify_ssl INTEGER DEFAULT 1,
                    enabled INTEGER DEFAULT 1,
                    alert_email INTEGER DEFAULT 1,
                    alert_webhook INTEGER DEFAULT 1,
                    alert_whatsapp_to TEXT DEFAULT '',
                    current_status TEXT DEFAULT 'pending',
                    consecutive_failures INTEGER DEFAULT 0,
                    last_check_ts INTEGER DEFAULT 0,
                    last_latency_ms INTEGER DEFAULT 0,
                    last_http_code INTEGER,
                    last_error TEXT DEFAULT '',
                    last_down_ts INTEGER DEFAULT 0,
                    ssl_days_left INTEGER,
                    last_ssl_check_ts INTEGER DEFAULT 0,
                    created_at INTEGER NOT NULL
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS uptime_checks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    monitor_id INTEGER NOT NULL,
                    ts INTEGER NOT NULL,
                    ok INTEGER NOT NULL,
                    latency_ms INTEGER DEFAULT 0,
                    http_code INTEGER,
                    note TEXT DEFAULT ''
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_uptime_checks_mon_ts ON uptime_checks(monitor_id, ts)")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS uptime_incidents (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    monitor_id INTEGER NOT NULL,
                    monitor_name TEXT NOT NULL,
                    url TEXT NOT NULL,
                    started_at INTEGER NOT NULL,
                    resolved_at INTEGER,
                    duration_sec INTEGER,
                    reason TEXT DEFAULT ''
                )
            """)
            for col_def in (
                "silenced_until INTEGER DEFAULT 0",
                "last_heartbeat_ts INTEGER DEFAULT 0",
                "heartbeat_info TEXT DEFAULT ''",
                "heartbeat_secret TEXT DEFAULT ''",
            ):
                try:
                    conn.execute(f"ALTER TABLE uptime_monitors ADD COLUMN {col_def}")
                except Exception:
                    pass

            # Backfill unique per-site secrets for any existing monitors
            missing_rows = conn.execute(
                "SELECT id FROM uptime_monitors WHERE heartbeat_secret IS NULL OR heartbeat_secret = ''"
            ).fetchall()
            for r in missing_rows:
                conn.execute(
                    "UPDATE uptime_monitors SET heartbeat_secret=? WHERE id=?",
                    (secrets.token_hex(32), r["id"]),
                )

            tables = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            if "settings" in tables:
                row = conn.execute("SELECT value FROM settings WHERE key='heartbeat_secret'").fetchone()
                if not row or not (row["value"] or "").strip():
                    conn.execute(
                        "INSERT OR REPLACE INTO settings (key, value) VALUES ('heartbeat_secret', ?)",
                        (secrets.token_hex(32),),
                    )
            conn.commit()
        finally:
            conn.close()

    def _get_global_heartbeat_secret(conn) -> str:
        row = conn.execute("SELECT value FROM settings WHERE key='heartbeat_secret'").fetchone()
        if row and (row["value"] or "").strip():
            return str(row["value"]).strip()
        return ""

    _ensure_tables()

    async def _dispatch_outage_alerts(mon: Dict[str, Any], is_down: bool, reason: str, duration_sec: int = 0):
        name = mon.get("name") or mon.get("url")
        url = mon.get("url") or ""
        origin_ip = (mon.get("origin_ip") or "").strip()
        target_info = f"{url} (Origin IP: {origin_ip})" if origin_ip else url
        now_uk = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        if is_down:
            subject = f"🚨 WEBSITE DOWN: {name}"
            text_body = (
                f"ALERT: Monitored website is DOWN.\n\n"
                f"Site: {name}\n"
                f"Target: {target_info}\n"
                f"Reason: {reason}\n"
                f"Detected: {now_uk}\n"
            )
        else:
            mins = max(1, round(duration_sec / 60)) if duration_sec else 0
            subject = f"✅ WEBSITE RECOVERED: {name}"
            text_body = (
                f"RECOVERY: Monitored website is back ONLINE.\n\n"
                f"Site: {name}\n"
                f"Target: {target_info}\n"
                f"Downtime: ~{mins} min(s)\n"
                f"Recovered: {now_uk}\n"
            )

        conn = get_db()
        try:
            tables = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}

            # 1. Discord / Teams Webhook from settings
            if mon.get("alert_webhook") and "settings" in tables:
                srow = conn.execute("SELECT value FROM settings WHERE key='alert_webhook_url'").fetchone()
                webhook_url = (srow["value"] or "").strip() if srow else ""
                if webhook_url.startswith(("http://", "https://")):
                    try:
                        async with httpx.AsyncClient(timeout=10.0) as client:
                            await client.post(webhook_url, json={"content": f"**{subject}**\n{text_body}"})
                    except Exception:
                        pass

            # 2. Email Alert (via app email helper or SMTP fallback)
            if mon.get("alert_email") and "email_config" in tables:
                erow = conn.execute("SELECT * FROM email_config WHERE id=1").fetchone()
                ecfg = dict(erow) if erow else {}
                alert_to = (ecfg.get("alert_to") or "").strip()
                if alert_to:
                    sent_via_app = False
                    for fn_name in ("send_alert_email", "send_email_notification", "send_system_email"):
                        fn = getattr(app.state, fn_name, None) or globals().get(fn_name)
                        if callable(fn):
                            try:
                                res = fn(subject, text_body)
                                if asyncio.iscoroutine(res):
                                    await res
                                sent_via_app = True
                                break
                            except Exception:
                                pass
                    if not sent_via_app and ecfg.get("provider") == "smtp" and ecfg.get("smtp_host"):
                        try:
                            msg = EmailMessage()
                            msg["Subject"] = subject
                            msg["From"] = ecfg.get("from_email") or ecfg.get("smtp_user") or "alerts@monster-it.co.uk"
                            msg["To"] = alert_to
                            msg.set_content(text_body)

                            def _smtp_send():
                                with smtplib.SMTP(ecfg["smtp_host"], int(ecfg.get("smtp_port") or 587), timeout=12) as srv:
                                    if ecfg.get("smtp_tls", 1):
                                        srv.starttls()
                                    if ecfg.get("smtp_user") and ecfg.get("smtp_pass"):
                                        srv.login(ecfg["smtp_user"], ecfg["smtp_pass"])
                                    srv.send_message(msg)

                            await asyncio.to_thread(_smtp_send)
                        except Exception:
                            pass

            # 3. Optional WhatsApp Alert via WAHA bridge
            wa_to = re.sub(r"[^0-9]", "", str(mon.get("alert_whatsapp_to") or ""))
            if wa_to and "whatsapp_config" in tables:
                wrow = conn.execute("SELECT * FROM whatsapp_config WHERE id=1").fetchone()
                wcfg = dict(wrow) if wrow else {}
                if wcfg.get("mode") == "bridge":
                    bridge_url = (wcfg.get("bridge_url") or "http://waha:3000").rstrip("/")
                    session_name = wcfg.get("bridge_session") or "default"
                    api_key = wcfg.get("bridge_api_key") or os.environ.get("WAHA_API_KEY", "")
                    if wa_to.startswith("07") and len(wa_to) == 11:
                        wa_to = "44" + wa_to[1:]
                    chat_id = f"{wa_to}@c.us"
                    try:
                        async with httpx.AsyncClient(timeout=10.0) as client:
                            await client.post(
                                f"{bridge_url}/api/sendText",
                                headers={"X-Api-Key": api_key} if api_key else {},
                                json={"session": session_name, "chatId": chat_id, "text": f"{subject}\n{text_body}"},
                            )
                    except Exception:
                        pass
        finally:
            conn.close()

    _mon_locks: Dict[int, asyncio.Lock] = {}

    def _get_mon_lock(mon_id: int) -> asyncio.Lock:
        lk = _mon_locks.get(mon_id)
        if lk is None:
            lk = asyncio.Lock()
            _mon_locks[mon_id] = lk
        return lk

    async def _record_probe_result(mon_id: int, res: Dict[str, Any], hb_ts: Optional[int] = None, hb_info: Optional[str] = None):
        now_ts = int(time.time())
        trigger_down = False
        trigger_up = False
        outage_duration = 0
        latest_mon: Optional[Dict[str, Any]] = None

        conn = get_db()
        try:
            cur_row = conn.execute("SELECT * FROM uptime_monitors WHERE id=?", (mon_id,)).fetchone()
            if not cur_row:
                return
            latest_mon = dict(cur_row)
            prev_status = str(latest_mon.get("current_status") or "pending")
            prev_fails = int(latest_mon.get("consecutive_failures") or 0)
            threshold = max(1, int(latest_mon.get("fail_threshold") or 2))

            if res["ok"]:
                new_fails = 0
                new_status = "up"
                last_error = ""
                last_down_ts = int(latest_mon.get("last_down_ts") or 0)
                if prev_status == "down":
                    trigger_up = True
                    outage_duration = max(0, now_ts - last_down_ts) if last_down_ts > 0 else 0
            else:
                new_fails = prev_fails + 1
                last_error = res["note"]
                last_down_ts = int(latest_mon.get("last_down_ts") or 0)
                if new_fails >= threshold:
                    new_status = "down"
                    if prev_status != "down":
                        trigger_down = True
                        last_down_ts = now_ts
                else:
                    new_status = prev_status if prev_status in ("up", "down") else "degraded"

            conn.execute(
                """INSERT INTO uptime_checks (monitor_id, ts, ok, latency_ms, http_code, note)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (mon_id, now_ts, 1 if res["ok"] else 0, res["latency_ms"], res["http_code"], res["note"]),
            )
            conn.execute("DELETE FROM uptime_checks WHERE ts < ?", (now_ts - 7 * 86400,))

            if res.get("ssl_days") is not None:
                conn.execute(
                    """UPDATE uptime_monitors
                       SET current_status=?, consecutive_failures=?, last_check_ts=?,
                           last_latency_ms=?, last_http_code=?, last_error=?, last_down_ts=?,
                           ssl_days_left=?, last_ssl_check_ts=?
                       WHERE id=?""",
                    (
                        new_status, new_fails, now_ts,
                        res["latency_ms"], res["http_code"], last_error, last_down_ts,
                        res["ssl_days"], now_ts, mon_id,
                    ),
                )
            else:
                conn.execute(
                    """UPDATE uptime_monitors
                       SET current_status=?, consecutive_failures=?, last_check_ts=?,
                           last_latency_ms=?, last_http_code=?, last_error=?, last_down_ts=?
                       WHERE id=?""",
                    (
                        new_status, new_fails, now_ts,
                        res["latency_ms"], res["http_code"], last_error, last_down_ts, mon_id,
                    ),
                )

            if hb_ts is not None:
                conn.execute(
                    "UPDATE uptime_monitors SET last_heartbeat_ts=?, heartbeat_info=? WHERE id=?",
                    (hb_ts, hb_info or "", mon_id),
                )

            if trigger_up:
                conn.execute("UPDATE uptime_monitors SET silenced_until=0 WHERE id=?", (mon_id,))

            if trigger_down:
                conn.execute(
                    """INSERT INTO uptime_incidents (monitor_id, monitor_name, url, started_at, reason)
                       VALUES (?, ?, ?, ?, ?)""",
                    (mon_id, latest_mon["name"], latest_mon["url"], now_ts, res["note"]),
                )
            elif trigger_up:
                open_inc = conn.execute(
                    "SELECT id, started_at FROM uptime_incidents WHERE monitor_id=? AND resolved_at IS NULL ORDER BY id DESC LIMIT 1",
                    (mon_id,),
                ).fetchone()
                if open_inc:
                    dur = max(0, now_ts - int(open_inc["started_at"] or now_ts))
                    conn.execute(
                        "UPDATE uptime_incidents SET resolved_at=?, duration_sec=? WHERE id=?",
                        (now_ts, dur, open_inc["id"]),
                    )
            conn.commit()
        finally:
            conn.close()

        if latest_mon:
            if trigger_down:
                await _dispatch_outage_alerts(latest_mon, True, res["note"], 0)
            elif trigger_up:
                await _dispatch_outage_alerts(latest_mon, False, "", outage_duration)

    async def _evaluate_monitor(mon: Dict[str, Any]):
        mon_id = int(mon["id"])
        async with _get_mon_lock(mon_id):
            conn = get_db()
            try:
                pre_row = conn.execute("SELECT * FROM uptime_monitors WHERE id=?", (mon_id,)).fetchone()
            finally:
                conn.close()
            if not pre_row:
                return
            fresh_mon = dict(pre_row)
            res = await _run_single_probe(fresh_mon)
            await _record_probe_result(mon_id, res)

    async def _uptime_scheduler_loop():
        await asyncio.sleep(5)
        sem = asyncio.Semaphore(12)

        async def _bounded_eval(m_dict):
            async with sem:
                try:
                    await _evaluate_monitor(m_dict)
                except Exception:
                    pass

        while True:
            try:
                now_ts = int(time.time())
                conn = get_db()
                try:
                    rows = conn.execute("SELECT * FROM uptime_monitors WHERE enabled=1").fetchall()
                    due = []
                    for r in rows:
                        d = dict(r)
                        mode = str(d.get("check_mode") or "http").lower()
                        interval = max(20, int(d.get("interval_sec") or 60))
                        last_chk = int(d.get("last_check_ts") or 0)
                        if mode == "heartbeat":
                            # Don't alert before the first heartbeat has ever been received
                            if int(d.get("last_heartbeat_ts") or 0) <= 0:
                                continue
                            if (now_ts - last_chk) >= interval:
                                due.append(d)
                        elif (now_ts - last_chk) >= interval:
                            due.append(d)
                finally:
                    conn.close()

                if due:
                    await asyncio.gather(*[_bounded_eval(m) for m in due])
            except Exception:
                pass
            await asyncio.sleep(10)

    @router.on_event("startup")
    async def _start_uptime_loop():
        asyncio.create_task(_uptime_scheduler_loop())

    @router.post("/api/heartbeat")
    async def receive_wp_heartbeat(request: Request):
        raw_body = await request.body()
        if not raw_body or len(raw_body) > 65536:
            raise HTTPException(status_code=400, detail="Invalid payload size.")

        provided_sig = (request.headers.get("x-monster-signature") or "").strip()
        if not provided_sig:
            raise HTTPException(status_code=401, detail="Invalid heartbeat signature.")

        try:
            data = json.loads(raw_body.decode("utf-8"))
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid JSON payload.")

        site_url = str(data.get("site_url") or "").strip().rstrip("/")
        if not site_url:
            raise HTTPException(status_code=400, detail="Missing site_url.")

        now_ts = int(time.time())
        ts = int(data.get("timestamp") or 0)
        if abs(now_ts - ts) > 300:
            raise HTTPException(status_code=401, detail="Timestamp out of range (clock skew > 5m).")

        norm_in = site_url.lower()
        host_in = _canonical_host(site_url)

        conn = get_db()
        try:
            global_secret = _get_global_heartbeat_secret(conn)
            rows = conn.execute(
                "SELECT * FROM uptime_monitors WHERE enabled=1 AND check_mode='heartbeat'"
            ).fetchall()
            matched = None
            for r in rows:
                d = dict(r)
                if str(d.get("url") or "").strip().rstrip("/").lower() == norm_in:
                    matched = d
                    break
            if matched is None and host_in:
                for r in rows:
                    d = dict(r)
                    if _canonical_host(str(d.get("url") or "")) == host_in:
                        matched = d
                        break
        finally:
            conn.close()

        if matched is None:
            raise HTTPException(
                status_code=404,
                detail=f"No active Push Heartbeat monitor found for {site_url}. Edit the monitor and set Probe Method to Push Heartbeat.",
            )

        # Verify against per-site unique secret first, then global secret fallback for smooth migration
        site_secret = str(matched.get("heartbeat_secret") or "").strip()
        sig_valid = False
        if site_secret:
            expected_site_sig = hmac.new(site_secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
            if hmac.compare_digest(expected_site_sig, provided_sig):
                sig_valid = True
        if not sig_valid and global_secret:
            expected_global_sig = hmac.new(global_secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
            if hmac.compare_digest(expected_global_sig, provided_sig):
                sig_valid = True

        if not sig_valid:
            raise HTTPException(status_code=401, detail="Invalid heartbeat signature.")

        db_ok = bool(data.get("db_ok", True))
        wp_ver = str(data.get("wp_version") or "")
        php_ver = str(data.get("php_version") or "")
        hb_info = f"WP {wp_ver} / PHP {php_ver}".strip(" /") or "WP Heartbeat OK"

        mon_id = int(matched["id"])
        res = {
            "ok": db_ok,
            "latency_ms": 1,
            "http_code": 200 if db_ok else 500,
            "note": f"Heartbeat OK ({hb_info})" if db_ok else f"Heartbeat DB check failed ({hb_info})",
            "ssl_days": None,
        }
        async with _get_mon_lock(mon_id):
            await _record_probe_result(mon_id, res, hb_ts=now_ts, hb_info=hb_info)

        return {"ok": True, "monitor_id": mon_id, "status": "up" if db_ok else "down"}

    @router.get("/api/uptime/overview")
    async def get_uptime_overview(sess: Dict = Depends(require_session)):
        conn = get_db()
        try:
            mons = [dict(r) for r in conn.execute("SELECT * FROM uptime_monitors ORDER BY current_status='down' DESC, name ASC").fetchall()]
            cutoff_24h = int(time.time()) - 86400
            can_view_secrets = sess.get("role") in ("full", "mid")

            for m in mons:
                mid = int(m["id"])
                if not can_view_secrets:
                    m["heartbeat_secret"] = ""
                checks = [
                    dict(c)
                    for c in conn.execute(
                        "SELECT ts, ok, latency_ms, http_code, note FROM uptime_checks WHERE monitor_id=? AND ts>=? ORDER BY ts ASC",
                        (mid, cutoff_24h),
                    ).fetchall()
                ]
                total_c = len(checks)
                ok_c = sum(1 for c in checks if c["ok"])
                m["uptime_24h_pct"] = round((ok_c / total_c) * 100.0, 2) if total_c > 0 else 100.0
                ok_lats = [int(c["latency_ms"]) for c in checks if c["ok"] and c["latency_ms"]]
                m["avg_latency_ms"] = int(round(sum(ok_lats) / len(ok_lats))) if ok_lats else int(m.get("last_latency_ms") or 0)
                if len(checks) > 48:
                    step = len(checks) / 48.0
                    sampled = [checks[int(i * step)] for i in range(48)]
                    sampled[-1] = checks[-1]
                    m["history"] = sampled
                else:
                    m["history"] = checks

            incidents = [
                dict(i)
                for i in conn.execute("SELECT * FROM uptime_incidents ORDER BY id DESC LIMIT 25").fetchall()
            ]
            now_ov = int(time.time())
            for m in mons:
                su = int(m.get("silenced_until") or 0)
                m["silenced_until"] = su
                m["is_silenced"] = (su == -1) or (su > now_ov)
            up_cnt = sum(1 for m in mons if m.get("current_status") == "up")
            down_cnt = sum(1 for m in mons if m.get("current_status") == "down")
            down_unsilenced = sum(1 for m in mons if m.get("current_status") == "down" and not m.get("is_silenced"))
            return {
                "monitors": mons,
                "incidents": incidents,
                "stats": {
                    "total": len(mons),
                    "up": up_cnt,
                    "down": down_cnt,
                    "down_unsilenced": down_unsilenced,
                },
            }
        finally:
            conn.close()

    @router.post("/api/uptime/monitors")
    async def create_uptime_monitor(req: UptimeMonitorPayload, sess: Dict = Depends(require_session)):
        if sess.get("role") not in ("full", "mid"):
            raise HTTPException(status_code=403, detail="Full or Mid admin permissions required.")
        clean_url = _normalize_url(req.url)
        mode = req.check_mode if req.check_mode in ("http", "tcp", "both", "heartbeat") else "http"
        site_secret = secrets.token_hex(32)
        conn = get_db()
        try:
            cur = conn.execute(
                """INSERT INTO uptime_monitors (
                    name, url, origin_ip, check_mode, tcp_port, interval_sec, timeout_sec,
                    fail_threshold, expected_keyword, verify_ssl, enabled, alert_email,
                    alert_webhook, alert_whatsapp_to, heartbeat_secret, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    req.name.strip(),
                    clean_url,
                    req.origin_ip.strip(),
                    mode,
                    max(1, min(65535, int(req.tcp_port or 443))),
                    max(20, min(3600, int(req.interval_sec or 60))),
                    max(3, min(45, int(req.timeout_sec or 12))),
                    max(1, min(10, int(req.fail_threshold or 2))),
                    req.expected_keyword.strip(),
                    1 if req.verify_ssl else 0,
                    1 if req.enabled else 0,
                    1 if req.alert_email else 0,
                    1 if req.alert_webhook else 0,
                    req.alert_whatsapp_to.strip(),
                    site_secret,
                    int(time.time()),
                ),
            )
            new_id = cur.lastrowid
            conn.commit()
            mon = dict(conn.execute("SELECT * FROM uptime_monitors WHERE id=?", (new_id,)).fetchone())
        finally:
            conn.close()

        if mode != "heartbeat":
            await _evaluate_monitor(mon)
        return {"status": "created", "id": new_id, "heartbeat_secret": site_secret}

    @router.put("/api/uptime/monitors/{monitor_id}")
    async def update_uptime_monitor(monitor_id: int, req: UptimeMonitorPayload, sess: Dict = Depends(require_session)):
        if sess.get("role") not in ("full", "mid"):
            raise HTTPException(status_code=403, detail="Full or Mid admin permissions required.")
        clean_url = _normalize_url(req.url)
        mode = req.check_mode if req.check_mode in ("http", "tcp", "both", "heartbeat") else "http"
        conn = get_db()
        try:
            row = conn.execute("SELECT id FROM uptime_monitors WHERE id=?", (monitor_id,)).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Monitor not found.")
            conn.execute(
                """UPDATE uptime_monitors SET
                    name=?, url=?, origin_ip=?, check_mode=?, tcp_port=?, interval_sec=?,
                    timeout_sec=?, fail_threshold=?, expected_keyword=?, verify_ssl=?,
                    enabled=?, alert_email=?, alert_webhook=?, alert_whatsapp_to=?
                   WHERE id=?""",
                (
                    req.name.strip(),
                    clean_url,
                    req.origin_ip.strip(),
                    mode,
                    max(1, min(65535, int(req.tcp_port or 443))),
                    max(20, min(3600, int(req.interval_sec or 60))),
                    max(3, min(45, int(req.timeout_sec or 12))),
                    max(1, min(10, int(req.fail_threshold or 2))),
                    req.expected_keyword.strip(),
                    1 if req.verify_ssl else 0,
                    1 if req.enabled else 0,
                    1 if req.alert_email else 0,
                    1 if req.alert_webhook else 0,
                    req.alert_whatsapp_to.strip(),
                    monitor_id,
                ),
            )
            conn.commit()
        finally:
            conn.close()
        return {"status": "updated"}

    @router.post("/api/uptime/monitors/{monitor_id}/rotate-secret")
    async def rotate_uptime_heartbeat_secret(monitor_id: int, sess: Dict = Depends(require_session)):
        if sess.get("role") not in ("full", "mid"):
            raise HTTPException(status_code=403, detail="Full or Mid admin permissions required.")
        new_secret = secrets.token_hex(32)
        conn = get_db()
        try:
            row = conn.execute("SELECT id FROM uptime_monitors WHERE id=?", (monitor_id,)).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Monitor not found.")
            conn.execute("UPDATE uptime_monitors SET heartbeat_secret=? WHERE id=?", (new_secret, monitor_id))
            conn.commit()
        finally:
            conn.close()
        return {"status": "rotated", "heartbeat_secret": new_secret}

    @router.delete("/api/uptime/monitors/{monitor_id}")
    async def delete_uptime_monitor(monitor_id: int, sess: Dict = Depends(require_session)):
        if sess.get("role") not in ("full", "mid"):
            raise HTTPException(status_code=403, detail="Full or Mid admin permissions required.")
        conn = get_db()
        try:
            conn.execute("DELETE FROM uptime_checks WHERE monitor_id=?", (monitor_id,))
            conn.execute("DELETE FROM uptime_incidents WHERE monitor_id=?", (monitor_id,))
            conn.execute("DELETE FROM uptime_monitors WHERE id=?", (monitor_id,))
            conn.commit()
        finally:
            conn.close()
        return {"status": "deleted"}

    @router.post("/api/uptime/check-now")
    async def check_uptime_now(monitor_id: Optional[int] = None, sess: Dict = Depends(require_session)):
        conn = get_db()
        try:
            if monitor_id is not None:
                rows = conn.execute("SELECT * FROM uptime_monitors WHERE id=?", (monitor_id,)).fetchall()
            else:
                rows = conn.execute("SELECT * FROM uptime_monitors WHERE enabled=1").fetchall()
            targets = [dict(r) for r in rows]
        finally:
            conn.close()

        if targets:
            await asyncio.gather(*[_evaluate_monitor(m) for m in targets])
        return {"status": "checked", "count": len(targets)}

    @router.post("/api/uptime/import-wp")
    async def import_wordpress_sites_to_uptime(request: Request, sess: Dict = Depends(require_session)):
        if sess.get("role") not in ("full", "mid"):
            raise HTTPException(status_code=403, detail="Full or Mid admin permissions required.")

        try:
            body = await request.json()
        except Exception:
            body = {}
        client_sites = body.get("sites") if isinstance(body, dict) and isinstance(body.get("sites"), list) else []

        conn = get_db()
        added = 0
        candidates: List[Tuple[str, str]] = []
        try:
            for item in client_sites:
                if isinstance(item, dict):
                    u = str(item.get("url") or item.get("site_url") or item.get("base_url") or "").strip()
                    n = str(item.get("name") or item.get("site_name") or item.get("title") or u).strip()
                    if u:
                        candidates.append((n, u))

            tables = [
                r["name"]
                for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            ]
            for tbl in ("sites", "wp_sites", "wordpress_sites"):
                if tbl not in tables:
                    continue
                cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({tbl})").fetchall()}
                url_col = next((c for c in ("url", "site_url", "base_url", "domain") if c in cols), None)
                name_col = next((c for c in ("name", "site_name", "title") if c in cols), None)
                if not url_col:
                    continue
                sel_name = name_col if name_col else url_col
                for r in conn.execute(f"SELECT {sel_name} AS n, {url_col} AS u FROM {tbl}").fetchall():
                    u = str(r["u"] or "").strip()
                    n = str(r["n"] or u).strip()
                    if u:
                        candidates.append((n, u))

            existing_urls = {
                str(r["url"] or "").rstrip("/").lower()
                for r in conn.execute("SELECT url FROM uptime_monitors").fetchall()
            }
            now_ts = int(time.time())
            seen_batch = set()

            for raw_name, raw_url in candidates:
                try:
                    clean_url = _normalize_url(raw_url)
                except Exception:
                    continue
                norm = clean_url.rstrip("/").lower()
                if norm in existing_urls or norm in seen_batch:
                    continue
                seen_batch.add(norm)
                conn.execute(
                    """INSERT INTO uptime_monitors (
                        name, url, origin_ip, check_mode, tcp_port, interval_sec,
                        timeout_sec, fail_threshold, verify_ssl, enabled, alert_email,
                        alert_webhook, heartbeat_secret, created_at
                    ) VALUES (?, ?, '', 'both', 443, 60, 12, 2, 1, 1, 1, 1, ?, ?)""",
                    (raw_name or clean_url, clean_url, secrets.token_hex(32), now_ts),
                )
                existing_urls.add(norm)
                added += 1

            conn.commit()
            new_mons = [dict(r) for r in conn.execute("SELECT * FROM uptime_monitors WHERE current_status='pending' AND check_mode!='heartbeat'").fetchall()]
        finally:
            conn.close()

        if new_mons:
            async def _bg_probe(mons_list):
                sem = asyncio.Semaphore(6)
                async def _one(m):
                    async with sem:
                        try:
                            await _evaluate_monitor(m)
                        except Exception:
                            pass
                await asyncio.gather(*[_one(m) for m in mons_list])

            asyncio.create_task(_bg_probe(new_mons))

        return {"status": "ok", "added": added, "total_found": len(seen_batch) + (len(candidates) - len(seen_batch))}

    @router.post("/api/uptime/monitors/{monitor_id}/silence")
    async def silence_uptime_monitor(monitor_id: int, request: Request, sess: Dict = Depends(require_session)):
        try:
            body = await request.json()
        except Exception:
            body = {}
        mins = int(body.get("duration_minutes", 0)) if isinstance(body, dict) else 0
        now_ts = int(time.time())
        if mins < 0:
            new_val = 0
        elif mins == 0:
            new_val = -1
        else:
            new_val = now_ts + (mins * 60)

        conn = get_db()
        try:
            row = conn.execute("SELECT id, name FROM uptime_monitors WHERE id=?", (monitor_id,)).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Monitor not found.")
            conn.execute("UPDATE uptime_monitors SET silenced_until=? WHERE id=?", (new_val, monitor_id))
            conn.commit()
            name = row["name"]
        finally:
            conn.close()
        return {"status": "ok", "monitor_id": monitor_id, "name": name, "silenced_until": new_val}

    @router.post("/api/uptime/silence-all")
    async def silence_all_down_monitors(request: Request, sess: Dict = Depends(require_session)):
        try:
            body = await request.json()
        except Exception:
            body = {}
        mins = int(body.get("duration_minutes", 0)) if isinstance(body, dict) else 0
        now_ts = int(time.time())
        new_val = -1 if mins <= 0 else (now_ts + mins * 60)
        conn = get_db()
        try:
            cur = conn.execute(
                "UPDATE uptime_monitors SET silenced_until=? WHERE enabled=1 AND current_status='down'",
                (new_val,),
            )
            affected = cur.rowcount
            conn.commit()
        finally:
            conn.close()
        return {"status": "ok", "silenced_count": affected, "silenced_until": new_val}

    app.include_router(router)
