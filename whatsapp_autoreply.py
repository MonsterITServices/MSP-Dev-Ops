import asyncio
import json
import re
import time
from datetime import datetime, timezone, timedelta
from typing import Dict, Any, List, Optional, Tuple

try:
    from zoneinfo import ZoneInfo
except Exception:
    ZoneInfo = None

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

router = APIRouter()

AUTO_REPLY_SENDER = "Monster IT Auto-Reply"

DEFAULT_WA_IN_HOURS_MSG = (
    "Thanks for messaging Monster IT Support! We've received your message and a "
    "technician will be with you shortly (typical response time: under 15 minutes)."
)
DEFAULT_WA_OOH_MSG = (
    "Thanks for messaging Monster IT Support! Our helpdesk is currently closed "
    "(Mon–Fri, 09:00–17:30 UK time). Your message is logged in our shared inbox "
    "and a technician will reply as soon as we're back online."
)


class WhatsAppAutoReplySettingsPayload(BaseModel):
    enabled: bool = False
    force_ooh: bool = False
    timezone: str = "Europe/London"
    work_days: List[int] = [0, 1, 2, 3, 4]
    start_time: str = "09:00"
    end_time: str = "17:30"
    in_hours_enabled: bool = True
    in_hours_message: str = DEFAULT_WA_IN_HOURS_MSG
    ooh_enabled: bool = True
    ooh_message: str = DEFAULT_WA_OOH_MSG
    cooldown_minutes: int = 120
    ignore_groups: bool = True
    ignored_numbers: str = ""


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


def _is_in_working_hours(cfg: Dict[str, Any]) -> Tuple[bool, datetime]:
    now_local = _get_local_now(cfg.get("timezone") or "Europe/London")
    if cfg.get("force_ooh"):
        return False, now_local
    work_days = cfg.get("work_days") or [0, 1, 2, 3, 4]
    start_min = _parse_hhmm(cfg.get("start_time") or "09:00", 9 * 60)
    end_min = _parse_hhmm(cfg.get("end_time") or "17:30", 17 * 60 + 30)
    cur_min = now_local.hour * 60 + now_local.minute
    in_hours = (now_local.weekday() in work_days) and (start_min <= cur_min < end_min)
    return in_hours, now_local


def _digits_only(val: str) -> str:
    return re.sub(r"\D+", "", str(val or ""))


def _is_ignored_chat(chat_id: str, cfg: Dict[str, Any]) -> bool:
    cid = (chat_id or "").strip().lower()
    if not cid:
        return True
    if cid == "status@broadcast" or cid.endswith("@broadcast") or cid.endswith("@newsletter"):
        return True
    if cfg.get("ignore_groups", True) and cid.endswith("@g.us"):
        return True

    raw_ignored = (cfg.get("ignored_numbers") or "").strip()
    if raw_ignored:
        chat_digits = _digits_only(cid.split("@", 1)[0])
        for entry in re.split(r"[,\n;]+", raw_ignored):
            e = entry.strip().lower()
            if not e:
                continue
            if e == cid:
                return True
            ed = _digits_only(e)
            if ed and chat_digits:
                # Match full number or UK local 07... vs 447...
                if ed == chat_digits:
                    return True
                if ed.startswith("0") and len(ed) >= 10 and chat_digits.endswith(ed[1:]):
                    return True
                if chat_digits.startswith("0") and len(chat_digits) >= 10 and ed.endswith(chat_digits[1:]):
                    return True
    return False


def _read_whatsapp_transport_cfg(conn) -> Dict[str, str]:
    """Read active WhatsApp Cloud API or WAHA Bridge credentials from existing tables."""
    cfg: Dict[str, str] = {
        "mode": "bridge",
        "bridge_url": "http://waha:3000",
        "bridge_session": "default",
        "bridge_api_key": "",
        "phone_number_id": "",
        "access_token": "",
    }

    # 1. Check dedicated whatsapp_config table (if present)
    try:
        tables = [
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND lower(name) LIKE '%whatsapp%config%'"
            ).fetchall()
        ]
        for tbl in tables:
            row = conn.execute(f"SELECT * FROM {tbl} LIMIT 1").fetchone()
            if row:
                d = dict(row)
                if d.get("mode"):
                    cfg["mode"] = str(d["mode"]).strip().lower()
                for k in ("bridge_url", "waha_url"):
                    if d.get(k):
                        cfg["bridge_url"] = str(d[k]).strip().rstrip("/")
                for k in ("bridge_session", "waha_session", "session_name"):
                    if d.get(k):
                        cfg["bridge_session"] = str(d[k]).strip()
                for k in ("bridge_api_key", "bridge_key", "waha_api_key"):
                    if d.get(k):
                        cfg["bridge_api_key"] = str(d[k]).strip()
                for k in ("phone_number_id", "phone_id"):
                    if d.get(k):
                        cfg["phone_number_id"] = str(d[k]).strip()
                for k in ("access_token", "token"):
                    if d.get(k):
                        cfg["access_token"] = str(d[k]).strip()
                return cfg
    except Exception:
        pass

    # 2. Fallback: check key/value settings table
    try:
        rows = conn.execute(
            "SELECT key, value FROM settings WHERE lower(key) LIKE 'wa_%' OR lower(key) LIKE 'whatsapp_%'"
        ).fetchall()
        kv = {str(r["key"]).lower(): str(r["value"] or "").strip() for r in rows}
        for k in ("wa_mode", "whatsapp_mode"):
            if kv.get(k):
                cfg["mode"] = kv[k].lower()
        for k in ("wa_bridge_url", "whatsapp_bridge_url"):
            if kv.get(k):
                cfg["bridge_url"] = kv[k].rstrip("/")
        for k in ("wa_bridge_session", "whatsapp_bridge_session"):
            if kv.get(k):
                cfg["bridge_session"] = kv[k]
        for k in ("wa_bridge_key", "wa_bridge_api_key", "whatsapp_bridge_key"):
            if kv.get(k):
                cfg["bridge_api_key"] = kv[k]
        for k in ("wa_phone_id", "wa_phone_number_id", "whatsapp_phone_number_id"):
            if kv.get(k):
                cfg["phone_number_id"] = kv[k]
        for k in ("wa_access_token", "whatsapp_access_token"):
            if kv.get(k):
                cfg["access_token"] = kv[k]
    except Exception:
        pass

    return cfg


def register_whatsapp_autoreply(app, get_db, require_session):
    worker_task: Optional[asyncio.Task] = None

    def _ensure_tables():
        conn = get_db()
        try:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS whatsapp_autoreply_settings (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    enabled INTEGER DEFAULT 0,
                    force_ooh INTEGER DEFAULT 0,
                    timezone TEXT DEFAULT 'Europe/London',
                    work_days TEXT DEFAULT '[0,1,2,3,4]',
                    start_time TEXT DEFAULT '09:00',
                    end_time TEXT DEFAULT '17:30',
                    in_hours_enabled INTEGER DEFAULT 1,
                    in_hours_message TEXT DEFAULT '',
                    ooh_enabled INTEGER DEFAULT 1,
                    ooh_message TEXT DEFAULT '',
                    cooldown_minutes INTEGER DEFAULT 120,
                    ignore_groups INTEGER DEFAULT 1,
                    ignored_numbers TEXT DEFAULT ''
                )
            """)
            conn.execute(
                """INSERT OR IGNORE INTO whatsapp_autoreply_settings
                   (id, enabled, force_ooh, timezone, work_days, start_time, end_time,
                    in_hours_enabled, in_hours_message, ooh_enabled, ooh_message,
                    cooldown_minutes, ignore_groups, ignored_numbers)
                   VALUES (1, 0, 0, 'Europe/London', '[0,1,2,3,4]', '09:00', '17:30',
                           1, ?, 1, ?, 120, 1, '')""",
                (DEFAULT_WA_IN_HOURS_MSG, DEFAULT_WA_OOH_MSG),
            )
            conn.execute("""
                CREATE TABLE IF NOT EXISTS whatsapp_autoreply_state (
                    chat_id TEXT PRIMARY KEY,
                    last_auto_ts INTEGER DEFAULT 0
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS whatsapp_autoreply_meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS whatsapp_autoreply_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    chat_id TEXT NOT NULL,
                    display_name TEXT DEFAULT '',
                    mode TEXT NOT NULL,
                    status TEXT NOT NULL,
                    detail TEXT DEFAULT '',
                    ts INTEGER NOT NULL
                )
            """)
            conn.commit()
        finally:
            conn.close()

    _ensure_tables()

    def _load_settings(conn) -> Dict[str, Any]:
        row = conn.execute("SELECT * FROM whatsapp_autoreply_settings WHERE id=1").fetchone()
        if not row:
            return {
                "enabled": False,
                "force_ooh": False,
                "timezone": "Europe/London",
                "work_days": [0, 1, 2, 3, 4],
                "start_time": "09:00",
                "end_time": "17:30",
                "in_hours_enabled": True,
                "in_hours_message": DEFAULT_WA_IN_HOURS_MSG,
                "ooh_enabled": True,
                "ooh_message": DEFAULT_WA_OOH_MSG,
                "cooldown_minutes": 120,
                "ignore_groups": True,
                "ignored_numbers": "",
            }
        try:
            days = json.loads(row["work_days"] or "[0,1,2,3,4]")
            days = sorted({int(d) for d in days if 0 <= int(d) <= 6})
        except Exception:
            days = [0, 1, 2, 3, 4]
        return {
            "enabled": bool(row["enabled"]),
            "force_ooh": bool(row["force_ooh"]),
            "timezone": row["timezone"] or "Europe/London",
            "work_days": days,
            "start_time": row["start_time"] or "09:00",
            "end_time": row["end_time"] or "17:30",
            "in_hours_enabled": bool(row["in_hours_enabled"]),
            "in_hours_message": row["in_hours_message"] if row["in_hours_message"] is not None else DEFAULT_WA_IN_HOURS_MSG,
            "ooh_enabled": bool(row["ooh_enabled"]),
            "ooh_message": row["ooh_message"] if row["ooh_message"] is not None else DEFAULT_WA_OOH_MSG,
            "cooldown_minutes": max(1, int(row["cooldown_minutes"] or 120)),
            "ignore_groups": bool(row["ignore_groups"]),
            "ignored_numbers": row["ignored_numbers"] or "",
        }

    def _log_event(conn, chat_id: str, display_name: str, mode: str, status: str, detail: str = ""):
        conn.execute(
            """INSERT INTO whatsapp_autoreply_logs (chat_id, display_name, mode, status, detail, ts)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (chat_id, display_name[:120], mode, status, detail[:240], int(time.time())),
        )
        conn.execute(
            "DELETE FROM whatsapp_autoreply_logs WHERE id NOT IN (SELECT id FROM whatsapp_autoreply_logs ORDER BY id DESC LIMIT 40)"
        )

    async def _send_outbound_whatsapp(transport: Dict[str, str], chat_id: str, text: str) -> Tuple[bool, str, bool]:
        """Returns (ok, detail, needs_db_insert)."""
        mode = transport.get("mode", "bridge")
        async with httpx.AsyncClient(verify=True, timeout=15.0) as client:
            if mode == "cloud":
                phone_id = transport.get("phone_number_id", "")
                token = transport.get("access_token", "")
                if not phone_id or not token:
                    return False, "Meta Cloud API Phone ID or Access Token missing", False
                to_digits = _digits_only(chat_id.split("@", 1)[0])
                if not to_digits:
                    return False, f"Invalid recipient number: {chat_id}", False
                r = await client.post(
                    f"https://graph.facebook.com/v21.0/{phone_id}/messages",
                    headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                    json={
                        "messaging_product": "whatsapp",
                        "to": to_digits,
                        "type": "text",
                        "text": {"body": text},
                    },
                )
                if 200 <= r.status_code < 300:
                    return True, "Sent via Cloud API", True
                return False, f"Cloud API HTTP {r.status_code}: {r.text[:160]}", False

            # Default: WAHA QR Bridge
            base_url = (transport.get("bridge_url") or "http://waha:3000").rstrip("/")
            session_name = transport.get("bridge_session") or "default"
            api_key = transport.get("bridge_api_key") or ""
            target_cid = chat_id if "@" in chat_id else f"{_digits_only(chat_id)}@c.us"
            headers = {"Content-Type": "application/json"}
            if api_key:
                headers["X-Api-Key"] = api_key

            r = await client.post(
                f"{base_url}/api/sendText",
                headers=headers,
                json={"session": session_name, "chatId": target_cid, "text": text},
            )
            if 200 <= r.status_code < 300:
                # WAHA webhook (message.any) usually logs outbound messages automatically
                return True, "Sent via WAHA Bridge", False
            return False, f"WAHA HTTP {r.status_code}: {r.text[:160]}", False

    async def _poll_whatsapp_inbound_once():
        conn = get_db()
        pending_replies: List[Tuple[str, str, str, str, int]] = []
        transport: Dict[str, str] = {}
        try:
            # Verify whatsapp_messages table exists before querying
            tbl = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='whatsapp_messages'"
            ).fetchone()
            if not tbl:
                return

            meta_row = conn.execute(
                "SELECT value FROM whatsapp_autoreply_meta WHERE key='last_msg_id'"
            ).fetchone()
            if not meta_row:
                max_row = conn.execute("SELECT COALESCE(MAX(id), 0) AS m FROM whatsapp_messages").fetchone()
                conn.execute(
                    "INSERT OR REPLACE INTO whatsapp_autoreply_meta (key, value) VALUES ('last_msg_id', ?)",
                    (str(int(max_row["m"]) if max_row else 0),),
                )
                conn.commit()
                return

            last_id = int(meta_row["value"] or 0)
            new_rows = conn.execute(
                """SELECT m.id, m.chat_id, m.sender_name, m.ts, c.display_name
                   FROM whatsapp_messages m
                   LEFT JOIN whatsapp_chats c ON c.chat_id = m.chat_id
                   WHERE m.id > ? AND m.direction = 'in'
                   ORDER BY m.id ASC LIMIT 30""",
                (last_id,),
            ).fetchall()

            if not new_rows:
                return

            max_seen_id = max(int(r["id"]) for r in new_rows)
            conn.execute(
                "INSERT OR REPLACE INTO whatsapp_autoreply_meta (key, value) VALUES ('last_msg_id', ?)",
                (str(max_seen_id),),
            )

            cfg = _load_settings(conn)
            if not cfg["enabled"]:
                conn.commit()
                return

            now_ts = int(time.time())
            cooldown_sec = max(1, int(cfg["cooldown_minutes"])) * 60
            in_hours, _ = _is_in_working_hours(cfg)

            if in_hours:
                if not cfg["in_hours_enabled"]:
                    conn.commit()
                    return
                reply_text = (cfg["in_hours_message"] or "").strip()
                reply_mode = "In-Hours"
            else:
                if not cfg["ooh_enabled"]:
                    conn.commit()
                    return
                reply_text = (cfg["ooh_message"] or "").strip()
                reply_mode = "Out-of-Hours" + (" (Override)" if cfg["force_ooh"] else "")

            if not reply_text:
                conn.commit()
                return

            # Deduplicate multiple rapid inbound messages from the same chat in one batch
            seen_chats_in_batch = set()
            for r in new_rows:
                cid = str(r["chat_id"] or "").strip()
                if not cid or cid in seen_chats_in_batch:
                    continue
                seen_chats_in_batch.add(cid)

                # Ignore stale messages older than 5 minutes (e.g. after a WAHA history sync)
                msg_ts = int(r["ts"] or 0)
                if msg_ts > 0 and (now_ts - msg_ts) > 300:
                    continue

                if _is_ignored_chat(cid, cfg):
                    continue

                # Check auto-reply cooldown
                st = conn.execute(
                    "SELECT last_auto_ts FROM whatsapp_autoreply_state WHERE chat_id=?",
                    (cid,),
                ).fetchone()
                last_auto = int(st["last_auto_ts"] or 0) if st else 0
                if last_auto > 0 and (now_ts - last_auto) < cooldown_sec:
                    continue

                # Skip if a human technician replied recently
                human = conn.execute(
                    """SELECT ts FROM whatsapp_messages
                       WHERE chat_id=? AND direction='out' AND COALESCE(sender_name, '') != ?
                       ORDER BY id DESC LIMIT 1""",
                    (cid, AUTO_REPLY_SENDER),
                ).fetchone()
                if human and (now_ts - int(human["ts"] or 0)) < cooldown_sec:
                    continue

                disp = (r["display_name"] or r["sender_name"] or cid).strip()
                conn.execute(
                    "INSERT OR REPLACE INTO whatsapp_autoreply_state (chat_id, last_auto_ts) VALUES (?, ?)",
                    (cid, now_ts),
                )
                pending_replies.append((cid, disp, reply_mode, reply_text, now_ts))

            if pending_replies:
                transport = _read_whatsapp_transport_cfg(conn)
            conn.commit()
        finally:
            conn.close()

        # Send outbound WhatsApp messages outside the SQLite lock
        for cid, disp, reply_mode, reply_text, sent_ts in pending_replies:
            try:
                ok, detail, needs_insert = await _send_outbound_whatsapp(transport, cid, reply_text)
            except Exception as e:
                ok, detail, needs_insert = False, str(e), False

            conn2 = get_db()
            try:
                if ok:
                    _log_event(conn2, cid, disp, reply_mode, "sent", detail)
                    if needs_insert:
                        try:
                            cols = {r["name"] for r in conn2.execute("PRAGMA table_info(whatsapp_messages)").fetchall()}
                            if {"chat_id", "direction", "sender_name", "body", "ts"}.issubset(cols):
                                if "msg_type" in cols:
                                    conn2.execute(
                                        """INSERT INTO whatsapp_messages (chat_id, direction, sender_name, body, msg_type, ts)
                                           VALUES (?, 'out', ?, ?, 'text', ?)""",
                                        (cid, AUTO_REPLY_SENDER, reply_text, sent_ts),
                                    )
                                else:
                                    conn2.execute(
                                        """INSERT INTO whatsapp_messages (chat_id, direction, sender_name, body, ts)
                                           VALUES (?, 'out', ?, ?, ?)""",
                                        (cid, AUTO_REPLY_SENDER, reply_text, sent_ts),
                                    )
                        except Exception:
                            pass
                else:
                    # Roll back cooldown timestamp on failure so it can retry
                    conn2.execute("DELETE FROM whatsapp_autoreply_state WHERE chat_id=?", (cid,))
                    _log_event(conn2, cid, disp, reply_mode, "error", detail)
                conn2.commit()
            finally:
                conn2.close()

    async def _worker_loop():
        await asyncio.sleep(5)
        while True:
            try:
                await _poll_whatsapp_inbound_once()
            except Exception as e:
                print(f"[whatsapp-autoreply] loop error: {e}")
            await asyncio.sleep(4)

    @app.on_event("startup")
    async def _start_wa_autoreply_worker():
        nonlocal worker_task
        if worker_task is None or worker_task.done():
            worker_task = asyncio.create_task(_worker_loop())

    @app.on_event("shutdown")
    async def _stop_wa_autoreply_worker():
        if worker_task is not None and not worker_task.done():
            worker_task.cancel()

    @router.get("/api/whatsapp/autoreply/settings")
    async def get_wa_autoreply_settings(sess: Dict = Depends(require_session)):
        conn = get_db()
        try:
            cfg = _load_settings(conn)
            logs = [
                dict(r)
                for r in conn.execute(
                    "SELECT id, chat_id, display_name, mode, status, detail, ts FROM whatsapp_autoreply_logs ORDER BY id DESC LIMIT 10"
                ).fetchall()
            ]
        finally:
            conn.close()
        in_hours, now_local = _is_in_working_hours(cfg)
        return {
            **cfg,
            "currently_in_hours": in_hours,
            "current_local_time": now_local.strftime("%a %H:%M"),
            "recent_logs": logs,
        }

    @router.post("/api/whatsapp/autoreply/settings")
    async def save_wa_autoreply_settings(req: WhatsAppAutoReplySettingsPayload, sess: Dict = Depends(require_session)):
        clean_days = sorted({int(d) for d in req.work_days if 0 <= int(d) <= 6})
        start_t = req.start_time.strip() if len(req.start_time.strip()) == 5 else "09:00"
        end_t = req.end_time.strip() if len(req.end_time.strip()) == 5 else "17:30"
        cooldown = max(1, min(1440, int(req.cooldown_minutes or 120)))

        conn = get_db()
        try:
            conn.execute(
                """UPDATE whatsapp_autoreply_settings
                   SET enabled=?, force_ooh=?, timezone=?, work_days=?, start_time=?, end_time=?,
                       in_hours_enabled=?, in_hours_message=?, ooh_enabled=?, ooh_message=?,
                       cooldown_minutes=?, ignore_groups=?, ignored_numbers=?
                   WHERE id=1""",
                (
                    1 if req.enabled else 0,
                    1 if req.force_ooh else 0,
                    (req.timezone or "Europe/London").strip()[:60],
                    json.dumps(clean_days),
                    start_t,
                    end_t,
                    1 if req.in_hours_enabled else 0,
                    (req.in_hours_message or "").strip()[:2000],
                    1 if req.ooh_enabled else 0,
                    (req.ooh_message or "").strip()[:2000],
                    cooldown,
                    1 if req.ignore_groups else 0,
                    (req.ignored_numbers or "").strip()[:1000],
                ),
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

    app.include_router(router)
