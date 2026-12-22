import os
import re
import hmac
import json
import time
import base64
import asyncio
import hashlib
import secrets
import urllib.parse
from typing import Dict, Any, List, Optional, Tuple

import httpx
from fastapi import APIRouter, HTTPException, Request, Depends
from fastapi.responses import PlainTextResponse, FileResponse
from pydantic import BaseModel

router = APIRouter()

MEDIA_DIR = "/app/data/wa_media"
MEDIA_RETENTION_DAYS = 15
MEDIA_PURGE_INTERVAL_SEC = 6 * 3600
BG_SYNC_INTERVAL_SEC = 5


class WhatsAppConfigPayload(BaseModel):
    mode: str = "cloud"  # 'cloud' (Meta Official Graph API) or 'bridge' (WAHA self-hosted QR)
    phone_number_id: Optional[str] = ""
    waba_id: Optional[str] = ""
    access_token: Optional[str] = ""
    app_secret: Optional[str] = ""
    verify_token: Optional[str] = ""
    graph_version: Optional[str] = "v26.0"
    bridge_url: Optional[str] = "http://waha:3000"
    bridge_session: Optional[str] = "default"
    bridge_api_key: Optional[str] = ""


class WhatsAppSendTextPayload(BaseModel):
    chat_id: str
    text: str
    display_name: Optional[str] = ""
    reply_to_id: Optional[str] = ""
    reply_to_raw_id: Optional[str] = ""
    reply_to_sender: Optional[str] = ""
    reply_to_body: Optional[str] = ""


class WhatsAppSendMediaPayload(BaseModel):
    chat_id: str
    filename: str
    mime_type: str
    data_base64: str
    caption: Optional[str] = ""
    display_name: Optional[str] = ""
    reply_to_id: Optional[str] = ""
    reply_to_raw_id: Optional[str] = ""
    reply_to_sender: Optional[str] = ""
    reply_to_body: Optional[str] = ""


class WhatsAppSendTemplatePayload(BaseModel):
    chat_id: str
    template_name: str
    language_code: str = "en_GB"
    body_params: List[str] = []
    display_name: Optional[str] = ""


class WhatsAppForwardPayload(BaseModel):
    message_id: int
    target_chat_id: str
    display_name: Optional[str] = ""


class WhatsAppChatNotesPayload(BaseModel):
    display_name: Optional[str] = None
    notes: Optional[str] = None


def _extract_str_id(raw: Any) -> str:
    if isinstance(raw, dict):
        return str(raw.get("_serialized") or raw.get("id") or "")
    return str(raw or "")


def _normalize_chat_id(raw: Any) -> str:
    val = _extract_str_id(raw).strip()
    if not val:
        return ""
    if "@g.us" in val:
        grp_base = val.split("@g.us", 1)[0].split(":")[0].strip()
        return f"{grp_base}@g.us" if grp_base else ""
    if "@lid" in val:
        lid_num = val.split("@")[0].split(":")[0].strip()
        return f"{lid_num}@lid" if lid_num else ""
    val = val.split("@")[0].split(":")[0]
    digits = re.sub(r"\D+", "", val)
    if digits.startswith("0") and len(digits) == 11:
        digits = "44" + digits[1:]
    return digits


def _target_jid(chat_id: str) -> str:
    if "@" in chat_id:
        return chat_id
    return f"{chat_id}@c.us"


def _format_phone_display(chat_id: str) -> str:
    if "@g.us" in chat_id:
        return "WhatsApp Group"
    if "@lid" in chat_id:
        return chat_id.split("@")[0]
    if chat_id.isdigit():
        return f"+{chat_id}"
    return chat_id


def _normalize_ts(raw_ts: Any) -> int:
    try:
        val = int(float(raw_ts))
        if val > 10_000_000_000:
            val = val // 1000
        return val
    except Exception:
        return int(time.time())


def _extract_canonical_msg_id(payload: Any) -> str:
    if isinstance(payload, dict):
        raw_data = payload.get("_data") if isinstance(payload.get("_data"), dict) else {}
        info = raw_data.get("Info") if isinstance(raw_data.get("Info"), dict) else {}
        if info.get("ID"):
            return str(info["ID"]).strip()
        key = raw_data.get("key") if isinstance(raw_data.get("key"), dict) else {}
        if key.get("id"):
            return str(key["id"]).strip()
        raw_id = _extract_str_id(payload.get("id")).strip()
    else:
        raw_id = _extract_str_id(payload).strip()

    if raw_id and (raw_id.startswith("true_") or raw_id.startswith("false_")):
        parts = raw_id.split("_")
        if len(parts) >= 3 and parts[2]:
            return parts[2]
    return raw_id or f"br_{secrets.token_hex(8)}"


def _extract_raw_msg_id(payload: Any) -> str:
    if isinstance(payload, dict):
        raw = _extract_str_id(payload.get("id")).strip()
        if raw:
            return raw
    return ""


def _extract_bridge_chat_jid(payload: Dict[str, Any], from_me: bool, me_data: Optional[Dict[str, Any]] = None) -> str:
    """Resolve the true conversation JID (@g.us for groups, remote peer for DMs) from WAHA payloads."""
    if not isinstance(payload, dict):
        return ""

    raw_data = payload.get("_data") if isinstance(payload.get("_data"), dict) else {}
    info = raw_data.get("Info") if isinstance(raw_data.get("Info"), dict) else {}
    key = raw_data.get("key") if isinstance(raw_data.get("key"), dict) else {}

    # 1. Engine-authoritative conversation JID (GOWS Info.Chat / NOWEB key.remoteJid)
    for direct in (info.get("Chat"), key.get("remoteJid"), payload.get("chatId")):
        s = _extract_str_id(direct).strip()
        if s:
            return s

    # 2. Parse WAHA serialized message ID: {true|false}_{chatId}_{msgId}[_{participant}]
    raw_msg_id = _extract_str_id(payload.get("id")).strip()
    id_chat = ""
    if raw_msg_id.startswith(("true_", "false_")):
        parts = raw_msg_id.split("_")
        if len(parts) >= 3 and "@" in parts[1]:
            id_chat = parts[1].strip()

    p_from = _extract_str_id(payload.get("from")).strip()
    p_to = _extract_str_id(payload.get("to")).strip()

    # 3. Group chats ALWAYS use the @g.us JID regardless of fromMe
    for cand in (id_chat, p_from, p_to):
        if "@g.us" in cand:
            return cand

    if id_chat:
        return id_chat

    # 4. For 1:1 DMs, avoid matching the connected account's own JID/LID when from/to are inverted
    me_norms = set()
    if isinstance(me_data, dict):
        for k in ("id", "lid"):
            n = _normalize_chat_id(me_data.get(k))
            if n:
                me_norms.add(n)

    preferred = [p_to, p_from] if from_me else [p_from, p_to]
    if me_norms:
        for cand in preferred:
            if cand and _normalize_chat_id(cand) not in me_norms:
                return cand

    for cand in preferred:
        if cand:
            return cand
    return ""


def _extract_quoted_info(payload: Dict[str, Any]) -> Tuple[str, str, str]:
    """Return (reply_to_id, reply_to_sender, reply_to_body) from WAHA message payloads."""
    if not isinstance(payload, dict):
        return "", "", ""

    rt = payload.get("replyTo")
    if isinstance(rt, dict):
        rt_id = _extract_canonical_msg_id(rt.get("id") or "")
        rt_part = _normalize_chat_id(rt.get("participant") or "")
        rt_sender = _format_phone_display(rt_part) if rt_part else ""
        rt_body = str(rt.get("body") or "").strip()
        if not rt_body and rt.get("hasMedia"):
            rt_body = "[Media]"
        if rt_id or rt_body:
            return rt_id, rt_sender, rt_body[:300]

    raw_data = payload.get("_data") if isinstance(payload.get("_data"), dict) else {}
    msg_obj = raw_data.get("Message") or raw_data.get("message")
    if isinstance(msg_obj, dict):
        ctx = None
        for key in (
            "extendedTextMessage", "imageMessage", "videoMessage",
            "documentMessage", "audioMessage", "stickerMessage",
            "buttonsResponseMessage", "listResponseMessage"
        ):
            sub = msg_obj.get(key)
            if isinstance(sub, dict) and isinstance(sub.get("contextInfo"), dict):
                ctx = sub["contextInfo"]
                break
        if ctx:
            stanza_id = str(ctx.get("stanzaId") or ctx.get("stanzaID") or "").strip()
            part = _normalize_chat_id(ctx.get("participant") or "")
            q_sender = _format_phone_display(part) if part else ""
            qm = ctx.get("quotedMessage") if isinstance(ctx.get("quotedMessage"), dict) else {}
            q_body = ""
            if qm:
                if qm.get("conversation"):
                    q_body = str(qm["conversation"])
                elif isinstance(qm.get("extendedTextMessage"), dict):
                    q_body = str(qm["extendedTextMessage"].get("text") or "")
                elif isinstance(qm.get("imageMessage"), dict):
                    q_body = str(qm["imageMessage"].get("caption") or "[Image]")
                elif isinstance(qm.get("videoMessage"), dict):
                    q_body = str(qm["videoMessage"].get("caption") or "[Video]")
                elif isinstance(qm.get("documentMessage"), dict):
                    q_body = str(qm["documentMessage"].get("caption") or qm["documentMessage"].get("fileName") or "[Document]")
                elif isinstance(qm.get("audioMessage"), dict):
                    q_body = "[Audio]"
                elif isinstance(qm.get("stickerMessage"), dict):
                    q_body = "[Sticker]"
            q_body = q_body.strip()
            if stanza_id or q_body:
                return stanza_id, q_sender, (q_body or "[Quoted message]")[:300]

    qm_legacy = raw_data.get("quotedMsg") or payload.get("quotedMsg")
    if isinstance(qm_legacy, dict):
        q_body = str(qm_legacy.get("body") or qm_legacy.get("caption") or "").strip()
        q_id = str(raw_data.get("quotedStanzaID") or "").strip()
        q_part = _normalize_chat_id(raw_data.get("quotedParticipant") or "")
        q_sender = _format_phone_display(q_part) if q_part else ""
        if q_id or q_body:
            return q_id, q_sender, (q_body or "[Media]")[:300]

    return "", "", ""


def _extract_alt_phone_from_payload(payload: Dict[str, Any], from_me: bool) -> str:
    raw_data = payload.get("_data") if isinstance(payload.get("_data"), dict) else {}
    info = raw_data.get("Info") if isinstance(raw_data.get("Info"), dict) else {}
    key = raw_data.get("key") if isinstance(raw_data.get("key"), dict) else {}

    if from_me:
        candidates = [
            info.get("RecipientAlt"),
            info.get("Chat"),
            key.get("remoteJidAlt"),
            payload.get("to"),
        ]
    else:
        candidates = [
            info.get("SenderAlt"),
            info.get("Chat"),
            key.get("senderPn"),
            key.get("remoteJidAlt"),
            payload.get("from"),
        ]

    for cand in candidates:
        s = _extract_str_id(cand).strip()
        if not s or "@g.us" in s or "@lid" in s:
            continue
        if "@s.whatsapp.net" in s or "@c.us" in s:
            norm = _normalize_chat_id(s)
            if norm and norm.isdigit():
                return norm
    return ""


def _map_waha_ack(ack: Any, from_me: bool) -> str:
    if not from_me:
        return "received"
    try:
        a = int(ack)
        if a >= 3:
            return "read"
        if a == 2:
            return "delivered"
        if a == -1:
            return "failed"
    except Exception:
        pass
    return "sent"


def _ext_for_mime(mime: str) -> str:
    m = (mime or "").lower().split(";")[0].strip()
    mapping = {
        "image/jpeg": ".jpg",
        "image/jpg": ".jpg",
        "image/png": ".png",
        "image/webp": ".webp",
        "image/gif": ".gif",
        "application/pdf": ".pdf",
        "audio/ogg": ".ogg",
        "audio/mpeg": ".mp3",
        "audio/mp4": ".m4a",
        "video/mp4": ".mp4",
        "text/plain": ".txt",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
    }
    return mapping.get(m, ".bin")


def _media_category(mime: str) -> str:
    m = (mime or "").lower()
    if m.startswith("image/"):
        return "image"
    if m.startswith("audio/"):
        return "audio"
    if m.startswith("video/"):
        return "video"
    return "document"


def register_whatsapp(app, get_db, require_session):
    os.makedirs(MEDIA_DIR, exist_ok=True)
    bridge_sync_state: Dict[str, Any] = {"last_ts": 0.0, "status": "", "error": ""}
    bridge_sync_lock = asyncio.Lock()
    lid_cache: Dict[str, str] = {}
    lid_cache_state: Dict[str, float] = {"last_ts": 0.0}
    group_name_cache: Dict[str, str] = {}
    group_cache_state: Dict[str, float] = {"last_ts": 0.0}
    contacts_sync_state: Dict[str, float] = {"last_ts": 0.0}
    media_purge_state: Dict[str, float] = {"last_ts": 0.0}
    bg_sync_task: Optional[asyncio.Task] = None

    def _ensure_tables():
        conn = get_db()
        try:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS whatsapp_config (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    mode TEXT DEFAULT 'cloud',
                    phone_number_id TEXT DEFAULT '',
                    waba_id TEXT DEFAULT '',
                    access_token TEXT DEFAULT '',
                    app_secret TEXT DEFAULT '',
                    verify_token TEXT DEFAULT '',
                    graph_version TEXT DEFAULT 'v26.0',
                    bridge_url TEXT DEFAULT 'http://waha:3000',
                    bridge_session TEXT DEFAULT 'default',
                    bridge_api_key TEXT DEFAULT ''
                )
            """)
            conn.execute("INSERT OR IGNORE INTO whatsapp_config (id, verify_token) VALUES (1, ?)", (secrets.token_hex(16),))
            conn.execute("UPDATE whatsapp_config SET verify_token=? WHERE id=1 AND (verify_token IS NULL OR verify_token='')", (secrets.token_hex(16),))

            conn.execute("""
                CREATE TABLE IF NOT EXISTS whatsapp_chats (
                    chat_id TEXT PRIMARY KEY,
                    display_name TEXT DEFAULT '',
                    phone_display TEXT DEFAULT '',
                    is_group INTEGER DEFAULT 0,
                    last_message TEXT DEFAULT '',
                    last_ts INTEGER DEFAULT 0,
                    last_inbound_ts INTEGER DEFAULT 0,
                    unread_count INTEGER DEFAULT 0,
                    notes TEXT DEFAULT ''
                )
            """)

            conn.execute("""
                CREATE TABLE IF NOT EXISTS whatsapp_hidden_chats (
                    chat_id TEXT PRIMARY KEY,
                    hidden_at INTEGER NOT NULL
                )
            """)

            conn.execute("""
                CREATE TABLE IF NOT EXISTS whatsapp_messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    wa_msg_id TEXT UNIQUE,
                    raw_msg_id TEXT DEFAULT '',
                    chat_id TEXT NOT NULL,
                    direction TEXT NOT NULL,
                    sender_name TEXT DEFAULT '',
                    msg_type TEXT DEFAULT 'text',
                    body TEXT DEFAULT '',
                    media_file TEXT DEFAULT '',
                    media_mime TEXT DEFAULT '',
                    media_orig_name TEXT DEFAULT '',
                    reply_to_id TEXT DEFAULT '',
                    reply_to_sender TEXT DEFAULT '',
                    reply_to_body TEXT DEFAULT '',
                    status TEXT DEFAULT 'sent',
                    error_text TEXT DEFAULT '',
                    ts INTEGER NOT NULL
                )
            """)
            existing_cols = {r["name"] for r in conn.execute("PRAGMA table_info(whatsapp_messages)").fetchall()}
            for col_def in (
                "raw_msg_id TEXT DEFAULT ''",
                "reply_to_id TEXT DEFAULT ''",
                "reply_to_sender TEXT DEFAULT ''",
                "reply_to_body TEXT DEFAULT ''",
            ):
                if col_def.split()[0] not in existing_cols:
                    conn.execute(f"ALTER TABLE whatsapp_messages ADD COLUMN {col_def}")

            conn.execute("CREATE INDEX IF NOT EXISTS idx_wa_msg_chat_ts ON whatsapp_messages(chat_id, ts)")

            conn.execute("""
                CREATE TABLE IF NOT EXISTS whatsapp_contacts (
                    chat_id TEXT PRIMARY KEY,
                    name TEXT DEFAULT '',
                    pushname TEXT DEFAULT '',
                    phone_display TEXT DEFAULT '',
                    is_my_contact INTEGER DEFAULT 0
                )
            """)
            conn.commit()
        finally:
            conn.close()

    def _purge_expired_and_orphan_media(force: bool = False) -> int:
        now = time.time()
        if not force and (now - media_purge_state["last_ts"]) < MEDIA_PURGE_INTERVAL_SEC:
            return 0

        cutoff_ts = int(now) - (MEDIA_RETENTION_DAYS * 86400)
        conn = get_db()
        try:
            conn.execute(
                """UPDATE whatsapp_messages
                   SET media_file='',
                       body=CASE
                              WHEN TRIM(COALESCE(body, ''))='' OR body IN ('[Media attachment]', '[Media]')
                              THEN '[Media purged after 15 days]'
                              ELSE body
                            END
                   WHERE media_file != '' AND ts < ?""",
                (cutoff_ts,)
            )
            referenced = {
                os.path.basename(r["media_file"])
                for r in conn.execute("SELECT DISTINCT media_file FROM whatsapp_messages WHERE media_file != ''").fetchall()
                if r["media_file"]
            }
            conn.commit()
        finally:
            conn.close()

        removed = 0
        min_orphan_age = 0 if force else 300
        if os.path.isdir(MEDIA_DIR):
            for fname in os.listdir(MEDIA_DIR):
                if fname in referenced:
                    continue
                fpath = os.path.join(MEDIA_DIR, fname)
                if not os.path.isfile(fpath):
                    continue
                try:
                    if min_orphan_age > 0 and (now - os.path.getmtime(fpath)) < min_orphan_age:
                        continue
                    os.remove(fpath)
                    removed += 1
                except OSError:
                    pass

        media_purge_state["last_ts"] = now
        return removed

    _ensure_tables()
    _purge_expired_and_orphan_media(force=True)

    def _get_cfg() -> Dict[str, str]:
        conn = get_db()
        try:
            row = conn.execute("SELECT * FROM whatsapp_config WHERE id=1").fetchone()
            return dict(row) if row else {}
        finally:
            conn.close()

    def _bridge_headers(cfg: Dict[str, str]) -> Dict[str, str]:
        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        b_key = (cfg.get("bridge_api_key") or "").strip()
        if b_key:
            headers["X-Api-Key"] = b_key
        return headers

    async def _mark_bridge_chat_read(cfg: Dict[str, str], chat_id: str):
        b_url = (cfg.get("bridge_url") or "http://waha:3000").strip().rstrip("/")
        b_sess = (cfg.get("bridge_session") or "default").strip()
        headers = _bridge_headers(cfg)
        jid = _target_jid(chat_id)
        encoded_jid = urllib.parse.quote(jid, safe="")
        async with httpx.AsyncClient(timeout=10.0) as client:
            try:
                r = await client.post(
                    f"{b_url}/api/{b_sess}/chats/{encoded_jid}/messages/read",
                    headers=headers,
                    json={}
                )
                if r.status_code < 300:
                    return
            except Exception:
                pass
            try:
                await client.post(
                    f"{b_url}/api/sendSeen",
                    headers=headers,
                    json={"session": b_sess, "chatId": jid}
                )
            except Exception:
                pass

    async def _download_bridge_media(client: httpx.AsyncClient, cfg: Dict[str, str], media_obj: Any) -> Dict[str, str]:
        if not isinstance(media_obj, dict):
            return {}
        raw_url = str(media_obj.get("url") or "").strip()
        if not raw_url:
            return {}

        b_url = (cfg.get("bridge_url") or "http://waha:3000").strip().rstrip("/")
        parsed = urllib.parse.urlparse(raw_url)
        if parsed.path:
            dl_url = f"{b_url}{parsed.path}" + (f"?{parsed.query}" if parsed.query else "")
        else:
            dl_url = raw_url

        dl_headers = {}
        b_key = (cfg.get("bridge_api_key") or "").strip()
        if b_key:
            dl_headers["X-Api-Key"] = b_key

        try:
            r = await client.get(dl_url, headers=dl_headers, timeout=20.0)
            if r.status_code != 200 or not r.content:
                return {}
            mime = str(media_obj.get("mimetype") or r.headers.get("content-type") or "application/octet-stream").split(";")[0].strip()
            ext = _ext_for_mime(mime)
            orig_name = os.path.basename(str(media_obj.get("filename") or f"attachment{ext}"))
            fname = f"br_{int(time.time())}_{secrets.token_hex(4)}{ext}"
            with open(os.path.join(MEDIA_DIR, fname), "wb") as f:
                f.write(r.content)
            return {"media_file": fname, "media_mime": mime, "media_orig_name": orig_name}
        except Exception:
            return {}

    async def _refresh_lid_cache(client: httpx.AsyncClient, cfg: Dict[str, str], force: bool = False):
        now = time.time()
        if not force and (now - lid_cache_state["last_ts"]) < 60.0:
            return
        b_url = (cfg.get("bridge_url") or "http://waha:3000").strip().rstrip("/")
        b_sess = (cfg.get("bridge_session") or "default").strip()
        try:
            r = await client.get(
                f"{b_url}/api/{b_sess}/lids",
                headers=_bridge_headers(cfg),
                params={"limit": 500, "offset": 0}
            )
            if r.status_code == 200 and isinstance(r.json(), list):
                for row in r.json():
                    if not isinstance(row, dict):
                        continue
                    lid_raw = _normalize_chat_id(row.get("lid"))
                    pn_raw = _normalize_chat_id(row.get("pn"))
                    if lid_raw.endswith("@lid") and pn_raw and pn_raw.isdigit():
                        lid_cache[lid_raw] = pn_raw
                lid_cache_state["last_ts"] = now
        except Exception:
            pass

    async def _refresh_group_names(client: httpx.AsyncClient, cfg: Dict[str, str], force: bool = False):
        now = time.time()
        if not force and (now - group_cache_state["last_ts"]) < 120.0:
            return
        b_url = (cfg.get("bridge_url") or "http://waha:3000").strip().rstrip("/")
        b_sess = (cfg.get("bridge_session") or "default").strip()
        try:
            r = await client.get(
                f"{b_url}/api/{b_sess}/groups",
                headers=_bridge_headers(cfg),
                params={"limit": 200, "offset": 0}
            )
            if r.status_code == 200:
                payload = r.json()
                items = payload if isinstance(payload, list) else (list(payload.values()) if isinstance(payload, dict) else [])
                for g in items:
                    if not isinstance(g, dict):
                        continue
                    gid = _normalize_chat_id(g.get("id") or g.get("JID") or g.get("jid"))
                    subj = str(g.get("subject") or g.get("Name") or g.get("name") or "").strip()
                    if gid.endswith("@g.us") and subj:
                        group_name_cache[gid] = subj
                group_cache_state["last_ts"] = now
        except Exception:
            pass

    async def _resolve_lid_to_pn(client: httpx.AsyncClient, cfg: Dict[str, str], lid_cid: str) -> str:
        if not lid_cid.endswith("@lid"):
            return lid_cid
        if lid_cid in lid_cache:
            return lid_cache[lid_cid]
        b_url = (cfg.get("bridge_url") or "http://waha:3000").strip().rstrip("/")
        b_sess = (cfg.get("bridge_session") or "default").strip()
        encoded_lid = urllib.parse.quote(lid_cid, safe="")
        try:
            r = await client.get(f"{b_url}/api/{b_sess}/lids/{encoded_lid}", headers=_bridge_headers(cfg))
            if r.status_code == 200 and isinstance(r.json(), dict):
                pn_val = _normalize_chat_id(r.json().get("pn"))
                if pn_val and pn_val.isdigit():
                    lid_cache[lid_cid] = pn_val
                    return pn_val
        except Exception:
            pass
        return lid_cid

    def _merge_lid_chat_into_pn(conn, lid_cid: str, pn_cid: str):
        if not lid_cid or not pn_cid or lid_cid == pn_cid:
            return
        lid_row = conn.execute("SELECT * FROM whatsapp_chats WHERE chat_id=?", (lid_cid,)).fetchone()
        if not lid_row:
            return
        pn_row = conn.execute("SELECT * FROM whatsapp_chats WHERE chat_id=?", (pn_cid,)).fetchone()

        lid_msgs = conn.execute("SELECT * FROM whatsapp_messages WHERE chat_id=?", (lid_cid,)).fetchall()
        for m in lid_msgs:
            dup = conn.execute(
                """SELECT 1 FROM whatsapp_messages
                   WHERE chat_id=? AND (wa_msg_id=? OR (direction=? AND body=? AND ABS(ts - ?) <= 2))
                   LIMIT 1""",
                (pn_cid, m["wa_msg_id"], m["direction"], m["body"], m["ts"])
            ).fetchone()
            if not dup:
                conn.execute("UPDATE whatsapp_messages SET chat_id=? WHERE id=?", (pn_cid, m["id"]))
            else:
                conn.execute("DELETE FROM whatsapp_messages WHERE id=?", (m["id"],))

        if pn_row:
            new_ts = max(pn_row["last_ts"], lid_row["last_ts"])
            new_in_ts = max(pn_row["last_inbound_ts"], lid_row["last_inbound_ts"])
            new_msg = lid_row["last_message"] if lid_row["last_ts"] > pn_row["last_ts"] else pn_row["last_message"]
            new_notes = pn_row["notes"] or lid_row["notes"]
            conn.execute(
                "UPDATE whatsapp_chats SET last_message=?, last_ts=?, last_inbound_ts=?, notes=? WHERE chat_id=?",
                (new_msg, new_ts, new_in_ts, new_notes, pn_cid)
            )
        else:
            phone_disp = _format_phone_display(pn_cid)
            disp = lid_row["display_name"]
            if not disp or disp == lid_cid.split("@")[0]:
                disp = phone_disp
            conn.execute(
                """INSERT INTO whatsapp_chats
                   (chat_id, display_name, phone_display, is_group, last_message, last_ts, last_inbound_ts, unread_count, notes)
                   VALUES (?, ?, ?, 0, ?, ?, ?, ?, ?)""",
                (pn_cid, disp, phone_disp, lid_row["last_message"], lid_row["last_ts"], lid_row["last_inbound_ts"], lid_row["unread_count"], lid_row["notes"])
            )
        conn.execute("DELETE FROM whatsapp_chats WHERE chat_id=?", (lid_cid,))

    def _enrich_reply_from_db(conn, reply_to_id: str, reply_to_sender: str, reply_to_body: str) -> Tuple[str, str]:
        if reply_to_id and (not reply_to_body or not reply_to_sender):
            orig = conn.execute(
                "SELECT sender_name, body, msg_type, media_orig_name, direction FROM whatsapp_messages WHERE wa_msg_id=? OR raw_msg_id=? LIMIT 1",
                (reply_to_id, reply_to_id)
            ).fetchone()
            if orig:
                if not reply_to_sender:
                    reply_to_sender = orig["sender_name"] or ("You" if orig["direction"] == "out" else "Contact")
                if not reply_to_body:
                    reply_to_body = (orig["body"] or "").strip() or (f"[{orig['msg_type'].upper()}] {orig['media_orig_name']}".strip())
        return reply_to_sender, reply_to_body

    def _store_message(
        wa_msg_id: str,
        chat_id: str,
        direction: str,
        sender_name: str,
        msg_type: str,
        body: str,
        ts: int,
        status: str = "sent",
        media_file: str = "",
        media_mime: str = "",
        media_orig_name: str = "",
        contact_name: str = "",
        bump_unread: bool = True,
        merge_from_lid: str = "",
        raw_msg_id: str = "",
        reply_to_id: str = "",
        reply_to_sender: str = "",
        reply_to_body: str = "",
        force_unhide: bool = False
    ) -> bool:
        if not chat_id:
            return False
        conn = get_db()
        try:
            hidden_row = conn.execute(
                "SELECT hidden_at FROM whatsapp_hidden_chats WHERE chat_id=?",
                (chat_id,)
            ).fetchone()
            if hidden_row:
                if force_unhide or ts > int(hidden_row["hidden_at"] or 0):
                    conn.execute("DELETE FROM whatsapp_hidden_chats WHERE chat_id=?", (chat_id,))
                else:
                    return False

            if merge_from_lid and merge_from_lid.endswith("@lid") and chat_id != merge_from_lid:
                _merge_lid_chat_into_pn(conn, merge_from_lid, chat_id)

            reply_to_sender, reply_to_body = _enrich_reply_from_db(conn, reply_to_id, reply_to_sender, reply_to_body)

            existing_msg = conn.execute(
                "SELECT id, media_file, raw_msg_id, reply_to_body FROM whatsapp_messages WHERE wa_msg_id=? LIMIT 1",
                (wa_msg_id,)
            ).fetchone()

            if not existing_msg and body.strip():
                existing_msg = conn.execute(
                    """SELECT id, media_file, raw_msg_id, reply_to_body FROM whatsapp_messages
                       WHERE chat_id=? AND direction=? AND body=? AND ABS(ts - ?) <= 2
                       LIMIT 1""",
                    (chat_id, direction, body, ts)
                ).fetchone()

            if existing_msg:
                inserted = False
                if media_file and not (existing_msg["media_file"] or "").strip():
                    conn.execute(
                        "UPDATE whatsapp_messages SET media_file=?, media_mime=?, media_orig_name=?, msg_type=? WHERE id=?",
                        (media_file, media_mime, media_orig_name, msg_type, existing_msg["id"])
                    )
                if raw_msg_id and not (existing_msg["raw_msg_id"] or "").strip():
                    conn.execute("UPDATE whatsapp_messages SET raw_msg_id=? WHERE id=?", (raw_msg_id, existing_msg["id"]))
                if reply_to_body and not (existing_msg["reply_to_body"] or "").strip():
                    conn.execute(
                        "UPDATE whatsapp_messages SET reply_to_id=?, reply_to_sender=?, reply_to_body=? WHERE id=?",
                        (reply_to_id, reply_to_sender, reply_to_body, existing_msg["id"])
                    )
            else:
                cur = conn.execute(
                    """INSERT OR IGNORE INTO whatsapp_messages
                       (wa_msg_id, raw_msg_id, chat_id, direction, sender_name, msg_type, body,
                        media_file, media_mime, media_orig_name, reply_to_id, reply_to_sender, reply_to_body, status, ts)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        wa_msg_id, raw_msg_id, chat_id, direction, sender_name, msg_type, body,
                        media_file, media_mime, media_orig_name, reply_to_id, reply_to_sender, reply_to_body, status, ts
                    )
                )
                inserted = cur.rowcount > 0

            existing = conn.execute("SELECT * FROM whatsapp_chats WHERE chat_id=?", (chat_id,)).fetchone()
            phone_disp = _format_phone_display(chat_id)
            is_grp = 1 if "@g.us" in chat_id else 0
            grp_title = group_name_cache.get(chat_id, "") if is_grp else ""

            if inserted:
                preview = body.strip() if body.strip() else f"[{msg_type.upper()}] {media_orig_name}".strip()
                if is_grp:
                    resolved_name = (
                        grp_title
                        or (existing["display_name"] if existing and existing["display_name"] != phone_disp else "")
                        or phone_disp
                    ).strip()
                else:
                    resolved_name = (contact_name or (existing["display_name"] if existing else "") or phone_disp).strip()

                if existing:
                    if direction == "out":
                        new_unread = 0
                    elif bump_unread:
                        new_unread = existing["unread_count"] + 1
                    else:
                        new_unread = existing["unread_count"]
                    new_in_ts = max(existing["last_inbound_ts"], ts) if direction == "in" else existing["last_inbound_ts"]
                    new_last_msg = preview[:240] if ts >= existing["last_ts"] else existing["last_message"]
                    conn.execute(
                        """UPDATE whatsapp_chats
                           SET display_name=?, last_message=?, last_ts=?, last_inbound_ts=?, unread_count=?
                           WHERE chat_id=?""",
                        (resolved_name, new_last_msg, max(existing["last_ts"], ts), new_in_ts, new_unread, chat_id)
                    )
                else:
                    conn.execute(
                        """INSERT INTO whatsapp_chats
                           (chat_id, display_name, phone_display, is_group, last_message, last_ts, last_inbound_ts, unread_count)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                        (
                            chat_id,
                            resolved_name,
                            phone_disp,
                            is_grp,
                            preview[:240],
                            ts,
                            ts if direction == "in" else 0,
                            (1 if (direction == "in" and bump_unread) else 0)
                        )
                    )
            elif existing:
                if is_grp and grp_title and (not existing["display_name"] or existing["display_name"] == phone_disp):
                    conn.execute("UPDATE whatsapp_chats SET display_name=? WHERE chat_id=?", (grp_title, chat_id))
                elif not is_grp and contact_name and (not existing["display_name"] or existing["display_name"] == phone_disp):
                    conn.execute("UPDATE whatsapp_chats SET display_name=? WHERE chat_id=?", (contact_name.strip(), chat_id))

            conn.commit()
            return inserted
        finally:
            conn.close()

    async def _sync_bridge_contacts(cfg: Dict[str, str], force: bool = False) -> Tuple[int, str]:
        now = time.time()
        if not force and (now - contacts_sync_state["last_ts"]) < 120.0:
            return 0, ""

        b_url = (cfg.get("bridge_url") or "http://waha:3000").strip().rstrip("/")
        b_sess = (cfg.get("bridge_session") or "default").strip()
        headers = _bridge_headers(cfg)
        err_msg = ""
        raw_contacts: List[Dict[str, Any]] = []

        async with httpx.AsyncClient(timeout=20.0) as client:
            await _refresh_lid_cache(client, cfg, force=force)
            await _refresh_group_names(client, cfg, force=force)
            try:
                r = await client.get(
                    f"{b_url}/api/contacts/all",
                    headers=headers,
                    params={"session": b_sess}
                )
                if r.status_code == 200 and isinstance(r.json(), list):
                    raw_contacts = r.json()
                else:
                    r2 = await client.get(
                        f"{b_url}/api/contacts/all",
                        headers=headers,
                        params={"session": b_sess, "limit": 250, "offset": 0}
                    )
                    if r2.status_code == 200 and isinstance(r2.json(), list):
                        raw_contacts = r2.json()
                    else:
                        err_msg = f"Contacts sync HTTP {r.status_code}: {r.text[:160]}"
            except Exception as e:
                err_msg = f"Contacts sync failed: {type(e).__name__}"

        if not raw_contacts:
            return 0, err_msg

        deduped: Dict[str, Dict[str, Any]] = {}
        for item in raw_contacts:
            if not isinstance(item, dict):
                continue
            if item.get("isMe") or item.get("isGroup"):
                continue
            raw_id = _extract_str_id(item.get("id"))
            if not raw_id or "@g.us" in raw_id or "status@broadcast" in raw_id or "@newsletter" in raw_id:
                continue

            cid = _normalize_chat_id(raw_id)
            if cid.endswith("@lid"):
                mapped_pn = lid_cache.get(cid, "")
                if mapped_pn:
                    cid = mapped_pn
            if not cid:
                num_fallback = _normalize_chat_id(item.get("number") or "")
                if num_fallback:
                    cid = num_fallback
                else:
                    continue

            name = str(
                item.get("name")
                or item.get("fullName")
                or item.get("businessName")
                or item.get("shortName")
                or item.get("firstName")
                or ""
            ).strip()
            pushname = str(item.get("pushname") or item.get("pushName") or "").strip()
            is_my = 1 if item.get("isMyContact") else 0
            best_name = name or pushname

            if not best_name and (cid.endswith("@lid") or not is_my):
                continue

            prev = deduped.get(cid)
            if not prev or (name and not prev["name"]) or (is_my and not prev["is_my_contact"]):
                deduped[cid] = {
                    "chat_id": cid,
                    "name": name or (prev["name"] if prev else ""),
                    "pushname": pushname or (prev["pushname"] if prev else ""),
                    "phone_display": _format_phone_display(cid),
                    "is_my_contact": max(is_my, prev["is_my_contact"] if prev else 0),
                }

        conn = get_db()
        try:
            for c in deduped.values():
                conn.execute(
                    """INSERT INTO whatsapp_contacts (chat_id, name, pushname, phone_display, is_my_contact)
                       VALUES (?, ?, ?, ?, ?)
                       ON CONFLICT(chat_id) DO UPDATE SET
                         name=CASE WHEN excluded.name != '' THEN excluded.name ELSE whatsapp_contacts.name END,
                         pushname=CASE WHEN excluded.pushname != '' THEN excluded.pushname ELSE whatsapp_contacts.pushname END,
                         is_my_contact=MAX(whatsapp_contacts.is_my_contact, excluded.is_my_contact)""",
                    (c["chat_id"], c["name"], c["pushname"], c["phone_display"], c["is_my_contact"])
                )
                best_label = c["name"] or c["pushname"]
                if best_label:
                    conn.execute(
                        """UPDATE whatsapp_chats
                           SET display_name=?
                           WHERE chat_id=? AND is_group=0 AND (display_name='' OR display_name=phone_display OR display_name=chat_id)""",
                        (best_label, c["chat_id"])
                    )
            for gid, gsubj in group_name_cache.items():
                conn.execute(
                    "UPDATE whatsapp_chats SET display_name=? WHERE chat_id=? AND is_group=1",
                    (gsubj, gid)
                )
            conn.commit()
        finally:
            conn.close()

        contacts_sync_state["last_ts"] = now
        return len(deduped), ""

    async def _sync_bridge_chats(cfg: Dict[str, str], force: bool = False) -> Tuple[int, str, str]:
        async with bridge_sync_lock:
            now = time.time()
            if not force and (now - bridge_sync_state["last_ts"]) < 3.0:
                return 0, bridge_sync_state["status"], bridge_sync_state["error"]

            b_url = (cfg.get("bridge_url") or "http://waha:3000").strip().rstrip("/")
            b_sess = (cfg.get("bridge_session") or "default").strip()
            headers = _bridge_headers(cfg)
            sess_status = ""
            err_msg = ""
            synced = 0
            fetch_ok = False
            pruned_any = False

            async with httpx.AsyncClient(timeout=12.0) as client:
                try:
                    r_st = await client.get(f"{b_url}/api/sessions/{b_sess}", headers=headers)
                    if r_st.status_code == 200:
                        st_data = r_st.json()
                        if isinstance(st_data, dict):
                            sess_status = str(st_data.get("status") or "")
                    elif r_st.status_code in (401, 403):
                        err_msg = "WAHA API Key mismatch (HTTP 401). Check Bridge API Key in Setup."
                        bridge_sync_state.update({"last_ts": now, "status": "AUTH_ERROR", "error": err_msg})
                        return 0, "AUTH_ERROR", err_msg
                except Exception as e:
                    err_msg = f"Cannot reach WAHA at {b_url}: {type(e).__name__}"
                    bridge_sync_state.update({"last_ts": now, "status": "OFFLINE", "error": err_msg})
                    return 0, "OFFLINE", err_msg

                if sess_status and sess_status != "WORKING":
                    bridge_sync_state.update({"last_ts": now, "status": sess_status, "error": f"WAHA session status: {sess_status}"})
                    return 0, sess_status, bridge_sync_state["error"]

                await _refresh_lid_cache(client, cfg, force=force)
                await _refresh_group_names(client, cfg, force=force)

                chats_payload: List[Dict[str, Any]] = []
                try:
                    r_ov = await client.get(
                        f"{b_url}/api/{b_sess}/chats/overview",
                        headers=headers,
                        params={"limit": 500, "offset": 0}
                    )
                    if r_ov.status_code == 200 and isinstance(r_ov.json(), list):
                        chats_payload = r_ov.json()
                        fetch_ok = True
                    else:
                        txt = r_ov.text[:220]
                        r_ch = await client.get(
                            f"{b_url}/api/{b_sess}/chats",
                            headers=headers,
                            params={"limit": 500, "offset": 0}
                        )
                        if r_ch.status_code == 200 and isinstance(r_ch.json(), list):
                            chats_payload = r_ch.json()
                            fetch_ok = True
                        else:
                            err_msg = f"Chat sync HTTP {r_ov.status_code}: {txt}"
                except Exception as e:
                    err_msg = f"Chat sync failed: {str(e)}"

                resolved_items: List[Tuple[str, str, Dict[str, Any]]] = []
                live_chat_ids = set()
                for item in chats_payload:
                    if not isinstance(item, dict):
                        continue
                    raw_id = _extract_str_id(item.get("id"))
                    if not raw_id or "status@broadcast" in raw_id or "@newsletter" in raw_id:
                        continue
                    norm_id = _normalize_chat_id(raw_id)
                    if not norm_id:
                        continue
                    orig_lid = norm_id if norm_id.endswith("@lid") else ""
                    if orig_lid:
                        last_msg = item.get("lastMessage") if isinstance(item.get("lastMessage"), dict) else {}
                        alt_pn = _extract_alt_phone_from_payload(last_msg, bool(last_msg.get("fromMe", False))) if last_msg else ""
                        if alt_pn:
                            lid_cache[orig_lid] = alt_pn
                            norm_id = alt_pn
                        else:
                            norm_id = await _resolve_lid_to_pn(client, cfg, orig_lid)
                    live_chat_ids.add(norm_id)
                    resolved_items.append((norm_id, orig_lid, item))

                conn_check = get_db()
                try:
                    existing_lids = [r["chat_id"] for r in conn_check.execute("SELECT chat_id FROM whatsapp_chats WHERE chat_id LIKE '%@lid'").fetchall()]
                finally:
                    conn_check.close()
                for ex_lid in existing_lids:
                    await _resolve_lid_to_pn(client, cfg, ex_lid)

            now_sec = int(time.time())
            conn = get_db()
            try:
                hidden_map = {
                    r["chat_id"]: int(r["hidden_at"] or 0)
                    for r in conn.execute("SELECT chat_id, hidden_at FROM whatsapp_hidden_chats").fetchall()
                }

                for lid_key, pn_val in list(lid_cache.items()):
                    _merge_lid_chat_into_pn(conn, lid_key, pn_val)

                for cid, orig_lid, item in resolved_items:
                    if orig_lid and cid != orig_lid:
                        _merge_lid_chat_into_pn(conn, orig_lid, cid)

                    last_msg = item.get("lastMessage") if isinstance(item.get("lastMessage"), dict) else {}
                    chat_meta = item.get("_chat") if isinstance(item.get("_chat"), dict) else {}
                    lm_ts = _normalize_ts(last_msg.get("timestamp") or chat_meta.get("timestamp") or 0) if (last_msg.get("timestamp") or chat_meta.get("timestamp")) else 0

                    if cid in hidden_map:
                        if lm_ts <= hidden_map[cid]:
                            continue
                        conn.execute("DELETE FROM whatsapp_hidden_chats WHERE chat_id=?", (cid,))
                        hidden_map.pop(cid, None)

                    phone_disp = _format_phone_display(cid)
                    is_grp = 1 if "@g.us" in cid else 0
                    raw_name = (item.get("name") or chat_meta.get("name") or "").strip()
                    if is_grp and group_name_cache.get(cid):
                        raw_name = group_name_cache[cid]
                    if orig_lid and raw_name == orig_lid.split("@")[0]:
                        raw_name = ""
                    name = raw_name or phone_disp

                    lm_body = (last_msg.get("body") or "").strip()
                    if not lm_body and last_msg.get("hasMedia"):
                        lm_body = "[Media]"

                    raw_lm_id = _extract_str_id(last_msg.get("id")) if last_msg else ""
                    lm_from_me = bool(last_msg.get("fromMe", False)) or raw_lm_id.startswith("true_") if last_msg else False

                    has_unread_field = False
                    unread_raw = None
                    if "unreadCount" in item and item.get("unreadCount") is not None:
                        unread_raw = item.get("unreadCount")
                        has_unread_field = True
                    elif "unreadCount" in chat_meta and chat_meta.get("unreadCount") is not None:
                        unread_raw = chat_meta.get("unreadCount")
                        has_unread_field = True

                    try:
                        unread_val = max(0, int(unread_raw or 0))
                    except Exception:
                        unread_val = 0

                    if last_msg and lm_body and lm_ts >= (now_sec - 600):
                        if not lm_from_me:
                            lm_canon_id = _extract_canonical_msg_id(last_msg)
                            dup_lm = conn.execute(
                                """SELECT 1 FROM whatsapp_messages
                                   WHERE wa_msg_id=? OR (chat_id=? AND direction='in' AND body=? AND ABS(ts - ?) <= 2)
                                   LIMIT 1""",
                                (lm_canon_id, cid, lm_body, lm_ts)
                            ).fetchone()
                            if not dup_lm:
                                lm_raw_data = last_msg.get("_data") if isinstance(last_msg.get("_data"), dict) else {}
                                lm_info = lm_raw_data.get("Info") if isinstance(lm_raw_data.get("Info"), dict) else {}
                                lm_sender = str(lm_info.get("PushName") or lm_raw_data.get("notifyName") or name or phone_disp).strip()
                                lm_has_media = bool(last_msg.get("hasMedia", False))
                                rt_id, rt_sender, rt_body = _extract_quoted_info(last_msg)
                                rt_sender, rt_body = _enrich_reply_from_db(conn, rt_id, rt_sender, rt_body)
                                conn.execute(
                                    """INSERT OR IGNORE INTO whatsapp_messages
                                       (wa_msg_id, raw_msg_id, chat_id, direction, sender_name, msg_type, body,
                                        media_file, media_mime, media_orig_name, reply_to_id, reply_to_sender, reply_to_body, status, ts)
                                       VALUES (?, ?, ?, 'in', ?, ?, ?, '', '', '', ?, ?, ?, 'received', ?)""",
                                    (lm_canon_id, raw_lm_id, cid, lm_sender, "media" if lm_has_media else "text", lm_body, rt_id, rt_sender, rt_body, lm_ts)
                                )
                                if not has_unread_field and unread_val == 0:
                                    unread_val = 1

                    existing = conn.execute("SELECT * FROM whatsapp_chats WHERE chat_id=?", (cid,)).fetchone()
                    if existing:
                        if is_grp and group_name_cache.get(cid):
                            final_name = group_name_cache[cid]
                        else:
                            final_name = existing["display_name"] if (existing["display_name"] and existing["display_name"] != phone_disp and name == phone_disp) else name
                        final_ts = max(existing["last_ts"], lm_ts)
                        final_msg = lm_body[:240] if (lm_body and lm_ts >= existing["last_ts"]) else existing["last_message"]

                        if lm_from_me and lm_ts >= existing["last_ts"]:
                            final_unread = 0
                        elif has_unread_field:
                            final_unread = unread_val
                        elif lm_ts > existing["last_ts"]:
                            final_unread = max(existing["unread_count"], unread_val)
                        else:
                            final_unread = existing["unread_count"]

                        conn.execute(
                            """UPDATE whatsapp_chats
                               SET display_name=?, last_message=?, last_ts=?, unread_count=?
                               WHERE chat_id=?""",
                            (final_name, final_msg, final_ts, final_unread, cid)
                        )
                    else:
                        conn.execute(
                            """INSERT INTO whatsapp_chats
                               (chat_id, display_name, phone_display, is_group, last_message, last_ts, last_inbound_ts, unread_count)
                               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                            (cid, name, phone_disp, is_grp, lm_body[:240], lm_ts, lm_ts if not lm_from_me else 0, 0 if lm_from_me else unread_val)
                        )
                    synced += 1

                if fetch_ok and not err_msg and (sess_status in ("", "WORKING")) and len(chats_payload) < 500:
                    local_rows = conn.execute("SELECT chat_id, last_ts FROM whatsapp_chats").fetchall()
                    for row in local_rows:
                        l_cid = row["chat_id"]
                        if row["last_ts"] > 0 and l_cid not in live_chat_ids:
                            conn.execute("DELETE FROM whatsapp_messages WHERE chat_id=?", (l_cid,))
                            conn.execute("DELETE FROM whatsapp_chats WHERE chat_id=?", (l_cid,))
                            pruned_any = True

                conn.commit()
            finally:
                conn.close()

            if pruned_any:
                _purge_expired_and_orphan_media(force=True)

            bridge_sync_state.update({"last_ts": now, "status": sess_status or "WORKING", "error": err_msg})
            return synced, bridge_sync_state["status"], err_msg

    async def _background_bridge_sync_loop():
        await asyncio.sleep(4)
        while True:
            try:
                cfg = _get_cfg()
                if (cfg.get("mode") or "cloud") == "bridge" and (cfg.get("bridge_url") or "").strip():
                    await _sync_bridge_chats(cfg, force=False)
            except Exception:
                pass
            await asyncio.sleep(BG_SYNC_INTERVAL_SEC)

    @app.on_event("startup")
    async def _start_whatsapp_bg_sync():
        nonlocal bg_sync_task
        if bg_sync_task is None or bg_sync_task.done():
            bg_sync_task = asyncio.create_task(_background_bridge_sync_loop())

    @app.on_event("shutdown")
    async def _stop_whatsapp_bg_sync():
        if bg_sync_task is not None and not bg_sync_task.done():
            bg_sync_task.cancel()

    async def _sync_bridge_messages_for_chat(cfg: Dict[str, str], chat_id: str) -> int:
        b_url = (cfg.get("bridge_url") or "http://waha:3000").strip().rstrip("/")
        b_sess = (cfg.get("bridge_session") or "default").strip()
        headers = _bridge_headers(cfg)
        jid = _target_jid(chat_id)
        encoded_jid = urllib.parse.quote(jid, safe="")
        count = 0
        is_grp = "@g.us" in chat_id
        media_cutoff = int(time.time()) - (MEDIA_RETENTION_DAYS * 86400)

        conn_check = get_db()
        try:
            existing_media_ids = {
                r["wa_msg_id"]
                for r in conn_check.execute(
                    "SELECT wa_msg_id FROM whatsapp_messages WHERE chat_id=? AND media_file != ''",
                    (chat_id,)
                ).fetchall()
            }
        finally:
            conn_check.close()

        async with httpx.AsyncClient(timeout=20.0) as client:
            try:
                r = await client.get(
                    f"{b_url}/api/{b_sess}/chats/{encoded_jid}/messages",
                    headers=headers,
                    params={"limit": 50, "downloadMedia": "true"}
                )
                if r.status_code != 200:
                    return 0
                msgs = r.json()
                if not isinstance(msgs, list):
                    return 0
            except Exception:
                return 0

            live_ids = set()
            min_ts = None
            for m in reversed(msgs):
                if not isinstance(m, dict):
                    continue
                wa_id = _extract_canonical_msg_id(m)
                if wa_id:
                    live_ids.add(wa_id)
                m_ts = _normalize_ts(m.get("timestamp"))
                if m_ts > 0 and (min_ts is None or m_ts < min_ts):
                    min_ts = m_ts
                raw_id = _extract_raw_msg_id(m)
                from_me = bool(m.get("fromMe", False))
                body = (m.get("body") or "").strip()
                has_media = bool(m.get("hasMedia", False))
                media_obj = m.get("media") if isinstance(m.get("media"), dict) else None
                ts = _normalize_ts(m.get("timestamp"))

                media_file = ""
                media_mime = ""
                media_orig = ""
                msg_type = "text"

                if has_media and media_obj and wa_id not in existing_media_ids and ts >= media_cutoff:
                    dl = await _download_bridge_media(client, cfg, media_obj)
                    if dl:
                        media_file = dl.get("media_file", "")
                        media_mime = dl.get("media_mime", "")
                        media_orig = dl.get("media_orig_name", "")
                        msg_type = _media_category(media_mime)
                elif has_media:
                    msg_type = _media_category(media_obj.get("mimetype", "")) if media_obj else "media"

                if not body and has_media:
                    body = "[Media purged after 15 days]" if ts < media_cutoff else "[Media attachment]"
                if not body and not media_file:
                    continue

                raw_data = m.get("_data") if isinstance(m.get("_data"), dict) else {}
                info = raw_data.get("Info") if isinstance(raw_data.get("Info"), dict) else {}
                notify_name = str(info.get("PushName") or raw_data.get("notifyName") or "").strip()
                if is_grp and not from_me and not notify_name:
                    part = _normalize_chat_id(m.get("participant") or info.get("Sender") or "")
                    notify_name = _format_phone_display(part) if part else "Group Member"
                sender = "WhatsApp" if from_me else (notify_name or _format_phone_display(chat_id))
                status = _map_waha_ack(m.get("ack"), from_me)
                rt_id, rt_sender, rt_body = _extract_quoted_info(m)

                if _store_message(
                    wa_msg_id=wa_id,
                    chat_id=chat_id,
                    direction="out" if from_me else "in",
                    sender_name=sender,
                    msg_type=msg_type,
                    body=body,
                    ts=ts,
                    status=status,
                    media_file=media_file,
                    media_mime=media_mime,
                    media_orig_name=media_orig,
                    contact_name="" if (from_me or is_grp) else notify_name,
                    bump_unread=False,
                    raw_msg_id=raw_id,
                    reply_to_id=rt_id,
                    reply_to_sender=rt_sender,
                    reply_to_body=rt_body,
                    force_unhide=True
                ):
                    count += 1

            if live_ids and min_ts is not None:
                safe_now = int(time.time()) - 10
                conn_prune = get_db()
                try:
                    local_msgs = conn_prune.execute(
                        "SELECT id, wa_msg_id FROM whatsapp_messages WHERE chat_id=? AND ts>=? AND ts<?",
                        (chat_id, min_ts, safe_now)
                    ).fetchall()
                    for lm in local_msgs:
                        if lm["wa_msg_id"] and lm["wa_msg_id"] not in live_ids:
                            conn_prune.execute("DELETE FROM whatsapp_messages WHERE id=?", (lm["id"],))
                    conn_prune.commit()
                finally:
                    conn_prune.close()
        return count

    async def _download_cloud_media(client: httpx.AsyncClient, cfg: Dict[str, str], media_id: str, mime_hint: str = "") -> Dict[str, str]:
        token = (cfg.get("access_token") or "").strip()
        ver = (cfg.get("graph_version") or "v26.0").strip()
        if not token or not media_id:
            return {}
        headers = {"Authorization": f"Bearer {token}"}
        try:
            r_meta = await client.get(f"https://graph.facebook.com/{ver}/{media_id}", headers=headers, timeout=15.0)
            if r_meta.status_code != 200:
                return {}
            meta = r_meta.json()
            dl_url = meta.get("url")
            mime = meta.get("mime_type") or mime_hint or "application/octet-stream"
            if not dl_url:
                return {}
            r_bin = await client.get(dl_url, headers=headers, timeout=25.0)
            if r_bin.status_code != 200:
                return {}
            ext = _ext_for_mime(mime)
            fname = f"in_{int(time.time())}_{secrets.token_hex(4)}{ext}"
            fpath = os.path.join(MEDIA_DIR, fname)
            with open(fpath, "wb") as f:
                f.write(r_bin.content)
            return {"media_file": fname, "media_mime": mime}
        except Exception:
            return {}

    # --- PUBLIC META CLOUD API WEBHOOK HANDSHAKE & RECEIVER ---
    @router.get("/api/whatsapp/webhook")
    async def verify_whatsapp_webhook(request: Request):
        params = request.query_params
        mode = params.get("hub.mode")
        token = params.get("hub.verify_token")
        challenge = params.get("hub.challenge")
        cfg = _get_cfg()
        if mode == "subscribe" and token and hmac.compare_digest(token, (cfg.get("verify_token") or "").strip()):
            return PlainTextResponse(content=challenge or "", status_code=200)
        raise HTTPException(status_code=403, detail="Webhook verification failed")

    @router.post("/api/whatsapp/webhook")
    async def receive_whatsapp_webhook(request: Request):
        raw_body = await request.body()
        cfg = _get_cfg()
        secret = (cfg.get("app_secret") or "").strip()
        if secret:
            sig_header = request.headers.get("x-hub-signature-256", "")
            expected = "sha256=" + hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
            if not hmac.compare_digest(sig_header, expected):
                raise HTTPException(status_code=403, detail="Invalid X-Hub-Signature-256")

        try:
            payload = json.loads(raw_body.decode("utf-8"))
        except Exception:
            return {"status": "ignored"}

        async with httpx.AsyncClient(timeout=20.0) as client:
            for entry in payload.get("entry", []):
                for change in entry.get("changes", []):
                    val = change.get("value", {})
                    contacts_map: Dict[str, str] = {}
                    for c in val.get("contacts", []):
                        wa_id = _normalize_chat_id(c.get("wa_id", ""))
                        cname = c.get("profile", {}).get("name", "")
                        if wa_id and cname:
                            contacts_map[wa_id] = cname

                    for msg in val.get("messages", []):
                        wa_msg_id = msg.get("id") or f"in_{secrets.token_hex(8)}"
                        from_id = _normalize_chat_id(msg.get("from", ""))
                        ts = _normalize_ts(msg.get("timestamp"))
                        mtype = msg.get("type", "text")
                        cname = contacts_map.get(from_id, "")
                        rt_id = str((msg.get("context") or {}).get("id") or "").strip()
                        body_txt = ""
                        media_file = ""
                        media_mime = ""
                        media_orig = ""

                        if mtype == "text":
                            body_txt = msg.get("text", {}).get("body", "")
                        elif mtype == "button":
                            body_txt = msg.get("button", {}).get("text", "")
                        elif mtype == "interactive":
                            inter = msg.get("interactive", {})
                            body_txt = (
                                inter.get("button_reply", {}).get("title")
                                or inter.get("list_reply", {}).get("title")
                                or "[Interactive Reply]"
                            )
                        elif mtype in ("image", "document", "audio", "video", "sticker"):
                            mobj = msg.get(mtype, {})
                            body_txt = mobj.get("caption", "")
                            media_orig = mobj.get("filename", f"{mtype}")
                            dl = await _download_cloud_media(client, cfg, mobj.get("id", ""), mobj.get("mime_type", ""))
                            media_file = dl.get("media_file", "")
                            media_mime = dl.get("media_mime", mobj.get("mime_type", ""))
                        elif mtype == "location":
                            loc = msg.get("location", {})
                            body_txt = f"📍 Location: {loc.get('latitude')}, {loc.get('longitude')}"
                        elif mtype == "reaction":
                            body_txt = f"Reacted {msg.get('reaction', {}).get('emoji', '')}"
                        else:
                            body_txt = f"[{mtype}]"

                        _store_message(
                            wa_msg_id=wa_msg_id,
                            chat_id=from_id,
                            direction="in",
                            sender_name=cname or _format_phone_display(from_id),
                            msg_type=mtype,
                            body=body_txt,
                            ts=ts,
                            status="received",
                            media_file=media_file,
                            media_mime=media_mime,
                            media_orig_name=media_orig,
                            contact_name=cname,
                            raw_msg_id=wa_msg_id,
                            reply_to_id=rt_id
                        )

                    for st in val.get("statuses", []):
                        st_id = st.get("id")
                        st_val = st.get("status")
                        errs = st.get("errors", [])
                        err_msg = errs[0].get("message", "") if errs and isinstance(errs[0], dict) else ""
                        if st_id and st_val:
                            conn = get_db()
                            try:
                                conn.execute(
                                    "UPDATE whatsapp_messages SET status=?, error_text=? WHERE wa_msg_id=?",
                                    (st_val, err_msg, st_id)
                                )
                                conn.commit()
                            finally:
                                conn.close()

        return {"status": "ok"}

    # --- SELF-HOSTED WAHA QR BRIDGE WEBHOOK RECEIVER (INTERNAL DOCKER NETWORK ONLY) ---
    @router.post("/api/whatsapp/webhook/bridge")
    async def receive_waha_bridge_webhook(request: Request):
        if request.headers.get("x-forwarded-for") or request.headers.get("x-real-ip"):
            raise HTTPException(status_code=403, detail="Internal bridge endpoint only")
        try:
            data = await request.json()
        except Exception:
            return {"status": "ignored"}

        event = data.get("event")
        payload = data.get("payload", {})
        me_data = data.get("me") if isinstance(data.get("me"), dict) else None

        if event == "message.revoked" and isinstance(payload, dict):
            revoke_ids = set()
            for obj in (payload.get("before"), payload.get("after"), payload):
                if isinstance(obj, dict):
                    cid_id = _extract_canonical_msg_id(obj)
                    raw_id = _extract_raw_msg_id(obj)
                    if cid_id and not cid_id.startswith("br_"):
                        revoke_ids.add(cid_id)
                    if raw_id:
                        revoke_ids.add(raw_id)
            if revoke_ids:
                conn = get_db()
                try:
                    for rid in revoke_ids:
                        conn.execute("DELETE FROM whatsapp_messages WHERE wa_msg_id=? OR raw_msg_id=?", (rid, rid))
                    conn.commit()
                finally:
                    conn.close()
            return {"status": "ok"}

        if event == "message.ack" and isinstance(payload, dict):
            wa_msg_id = _extract_canonical_msg_id(payload)
            raw_id = _extract_raw_msg_id(payload)
            from_me = bool(payload.get("fromMe", False))
            ack_val = payload.get("ack")
            new_status = _map_waha_ack(ack_val, from_me)
            peer_raw = _extract_bridge_chat_jid(payload, from_me, me_data)
            chat_id = _normalize_chat_id(peer_raw)
            if chat_id.endswith("@lid") and chat_id in lid_cache:
                chat_id = lid_cache[chat_id]

            conn = get_db()
            try:
                if from_me and (wa_msg_id or raw_id):
                    conn.execute(
                        "UPDATE whatsapp_messages SET status=? WHERE wa_msg_id=? OR raw_msg_id=?",
                        (new_status, wa_msg_id, raw_id)
                    )
                try:
                    if not from_me and int(ack_val or 0) >= 3 and chat_id:
                        conn.execute("UPDATE whatsapp_chats SET unread_count=0 WHERE chat_id=?", (chat_id,))
                except Exception:
                    pass
                conn.commit()
            finally:
                conn.close()
            return {"status": "ok"}

        if event in ("message", "message.any") and isinstance(payload, dict):
            from_me = bool(payload.get("fromMe", False))
            raw_peer = _extract_bridge_chat_jid(payload, from_me, me_data)
            if not raw_peer or "status@broadcast" in raw_peer or "@newsletter" in raw_peer:
                return {"status": "ignored"}

            chat_id = _normalize_chat_id(raw_peer)
            if not chat_id:
                return {"status": "ignored"}

            cfg = _get_cfg()
            is_grp = "@g.us" in chat_id
            orig_lid = chat_id if chat_id.endswith("@lid") else ""
            media_file = ""
            media_mime = ""
            media_orig = ""
            has_media = bool(payload.get("hasMedia", False))
            media_obj = payload.get("media") if isinstance(payload.get("media"), dict) else None

            async with httpx.AsyncClient(timeout=20.0) as client:
                if orig_lid:
                    alt_pn = _extract_alt_phone_from_payload(payload, from_me)
                    if alt_pn:
                        lid_cache[orig_lid] = alt_pn
                        chat_id = alt_pn
                    else:
                        chat_id = await _resolve_lid_to_pn(client, cfg, orig_lid)
                        if chat_id.endswith("@lid"):
                            await _refresh_lid_cache(client, cfg, force=True)
                            chat_id = lid_cache.get(orig_lid, chat_id)

                if is_grp and chat_id not in group_name_cache:
                    await _refresh_group_names(client, cfg, force=True)

                if has_media and media_obj:
                    dl = await _download_bridge_media(client, cfg, media_obj)
                    media_file = dl.get("media_file", "")
                    media_mime = dl.get("media_mime", "")
                    media_orig = dl.get("media_orig_name", "")

            wa_msg_id = _extract_canonical_msg_id(payload)
            raw_id = _extract_raw_msg_id(payload)
            body_txt = (payload.get("body") or "").strip()
            msg_type = _media_category(media_mime) if media_mime else ("media" if has_media else "text")

            if not body_txt and has_media:
                body_txt = "[Media attachment]"
            if not body_txt and not media_file:
                return {"status": "ignored"}

            ts = _normalize_ts(payload.get("timestamp"))
            raw_data = payload.get("_data") if isinstance(payload.get("_data"), dict) else {}
            info = raw_data.get("Info") if isinstance(raw_data.get("Info"), dict) else {}
            notify_name = str(info.get("PushName") or raw_data.get("notifyName") or "").strip()
            if is_grp and not from_me and not notify_name:
                part = _normalize_chat_id(payload.get("participant") or info.get("Sender") or "")
                notify_name = _format_phone_display(part) if part else "Group Member"
            rt_id, rt_sender, rt_body = _extract_quoted_info(payload)

            _store_message(
                wa_msg_id=wa_msg_id,
                chat_id=chat_id,
                direction="out" if from_me else "in",
                sender_name="Mobile App" if from_me else (notify_name or _format_phone_display(chat_id)),
                msg_type=msg_type,
                body=body_txt,
                ts=ts,
                status="delivered" if from_me else "received",
                media_file=media_file,
                media_mime=media_mime,
                media_orig_name=media_orig,
                contact_name="" if (from_me or is_grp) else notify_name,
                bump_unread=not from_me,
                merge_from_lid=orig_lid,
                raw_msg_id=raw_id,
                reply_to_id=rt_id,
                reply_to_sender=rt_sender,
                reply_to_body=rt_body
            )
        return {"status": "ok"}

    # --- SHARED OUTBOUND DISPATCH HELPERS ---
    async def _dispatch_text(cfg: Dict[str, str], cid: str, text: str, reply_to_raw: str = "") -> Tuple[str, str]:
        mode = cfg.get("mode") or "cloud"
        wa_msg_id = f"out_{secrets.token_hex(8)}"
        raw_id = ""
        async with httpx.AsyncClient(timeout=20.0) as client:
            if mode == "cloud":
                token = (cfg.get("access_token") or "").strip()
                phone_id = (cfg.get("phone_number_id") or "").strip()
                ver = (cfg.get("graph_version") or "v26.0").strip()
                if not token or not phone_id:
                    raise HTTPException(status_code=400, detail="Configure WhatsApp Cloud API Token and Phone Number ID first.")
                payload: Dict[str, Any] = {
                    "messaging_product": "whatsapp",
                    "recipient_type": "individual",
                    "to": cid,
                    "type": "text",
                    "text": {"preview_url": True, "body": text},
                }
                if reply_to_raw:
                    payload["context"] = {"message_id": reply_to_raw}
                r = await client.post(
                    f"https://graph.facebook.com/{ver}/{phone_id}/messages",
                    headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                    json=payload
                )
                if r.status_code >= 300:
                    raise HTTPException(status_code=r.status_code, detail=f"Meta API Error: {r.text[:250]}")
                rdata = r.json()
                wa_msg_id = rdata.get("messages", [{}])[0].get("id") or wa_msg_id
                raw_id = wa_msg_id
            else:
                b_url = (cfg.get("bridge_url") or "http://waha:3000").strip().rstrip("/")
                b_sess = (cfg.get("bridge_session") or "default").strip()
                body_json: Dict[str, Any] = {"session": b_sess, "chatId": _target_jid(cid), "text": text}
                if reply_to_raw:
                    body_json["reply_to"] = reply_to_raw
                r = await client.post(f"{b_url}/api/sendText", headers=_bridge_headers(cfg), json=body_json)
                if r.status_code >= 300:
                    raise HTTPException(status_code=r.status_code, detail=f"Bridge Error: {r.text[:250]}")
                try:
                    rdata = r.json()
                    if isinstance(rdata, dict):
                        wa_msg_id = _extract_canonical_msg_id(rdata)
                        raw_id = _extract_raw_msg_id(rdata)
                except Exception:
                    pass
        return wa_msg_id, raw_id

    async def _dispatch_media(
        cfg: Dict[str, str],
        cid: str,
        raw_bytes: bytes,
        b64_clean: str,
        orig_name: str,
        mime: str,
        caption: str = "",
        reply_to_raw: str = ""
    ) -> Tuple[str, str]:
        mode = cfg.get("mode") or "cloud"
        media_cat = _media_category(mime)
        wa_msg_id = f"out_{secrets.token_hex(8)}"
        raw_id = ""
        async with httpx.AsyncClient(timeout=35.0) as client:
            if mode == "cloud":
                token = (cfg.get("access_token") or "").strip()
                phone_id = (cfg.get("phone_number_id") or "").strip()
                ver = (cfg.get("graph_version") or "v26.0").strip()
                if not token or not phone_id:
                    raise HTTPException(status_code=400, detail="Configure WhatsApp Cloud API Token and Phone Number ID first.")

                r_up = await client.post(
                    f"https://graph.facebook.com/{ver}/{phone_id}/media",
                    headers={"Authorization": f"Bearer {token}"},
                    data={"messaging_product": "whatsapp"},
                    files={"file": (orig_name, raw_bytes, mime)}
                )
                if r_up.status_code >= 300:
                    raise HTTPException(status_code=r_up.status_code, detail=f"Media Upload Error: {r_up.text[:250]}")
                media_id = r_up.json().get("id")

                media_payload: Dict[str, Any] = {"id": media_id}
                if caption and media_cat in ("image", "video", "document"):
                    media_payload["caption"] = caption
                if media_cat == "document":
                    media_payload["filename"] = orig_name

                body_json: Dict[str, Any] = {
                    "messaging_product": "whatsapp",
                    "to": cid,
                    "type": media_cat,
                    media_cat: media_payload,
                }
                if reply_to_raw:
                    body_json["context"] = {"message_id": reply_to_raw}
                r_msg = await client.post(
                    f"https://graph.facebook.com/{ver}/{phone_id}/messages",
                    headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                    json=body_json
                )
                if r_msg.status_code >= 300:
                    raise HTTPException(status_code=r_msg.status_code, detail=f"Media Send Error: {r_msg.text[:250]}")
                wa_msg_id = r_msg.json().get("messages", [{}])[0].get("id") or wa_msg_id
                raw_id = wa_msg_id
            else:
                b_url = (cfg.get("bridge_url") or "http://waha:3000").strip().rstrip("/")
                b_sess = (cfg.get("bridge_session") or "default").strip()
                endpoint = "/api/sendImage" if media_cat == "image" else "/api/sendFile"
                body_json = {
                    "session": b_sess,
                    "chatId": _target_jid(cid),
                    "file": {"mimetype": mime, "filename": orig_name, "data": b64_clean},
                    "caption": caption,
                }
                if reply_to_raw:
                    body_json["reply_to"] = reply_to_raw
                r = await client.post(f"{b_url}{endpoint}", headers=_bridge_headers(cfg), json=body_json)
                if r.status_code >= 300:
                    raise HTTPException(status_code=r.status_code, detail=f"Bridge Media Error ({r.status_code}): {r.text[:250]}")
                try:
                    rdata = r.json()
                    if isinstance(rdata, dict):
                        wa_msg_id = _extract_canonical_msg_id(rdata)
                        raw_id = _extract_raw_msg_id(rdata)
                except Exception:
                    pass
        return wa_msg_id, raw_id

    # --- STAFF AUTHENTICATED ROUTES ---
    @router.get("/api/whatsapp/config")
    async def get_whatsapp_config(request: Request, sess: Dict = Depends(require_session)):
        cfg = _get_cfg()
        host = request.headers.get("x-forwarded-host") or request.headers.get("host") or "status.monster-it.co.uk"
        proto = request.headers.get("x-forwarded-proto") or "https"
        return {
            "mode": cfg.get("mode") or "cloud",
            "configured": bool((cfg.get("access_token") or "").strip()) if (cfg.get("mode") or "cloud") == "cloud" else bool((cfg.get("bridge_url") or "").strip()),
            "phone_number_id": cfg.get("phone_number_id") or "",
            "waba_id": cfg.get("waba_id") or "",
            "has_access_token": bool((cfg.get("access_token") or "").strip()),
            "has_app_secret": bool((cfg.get("app_secret") or "").strip()),
            "verify_token": cfg.get("verify_token") or "",
            "graph_version": cfg.get("graph_version") or "v26.0",
            "bridge_url": cfg.get("bridge_url") or "http://waha:3000",
            "bridge_session": cfg.get("bridge_session") or "default",
            "has_bridge_key": bool((cfg.get("bridge_api_key") or "").strip()),
            "webhook_url": f"{proto}://{host}/api/whatsapp/webhook",
            "bridge_webhook_url": "http://monster-ops:8050/api/whatsapp/webhook/bridge",
        }

    @router.post("/api/whatsapp/config")
    async def save_whatsapp_config(req: WhatsAppConfigPayload, sess: Dict = Depends(require_session)):
        cfg = _get_cfg()
        new_tok = req.access_token.strip() if req.access_token and req.access_token.strip() else (cfg.get("access_token") or "")
        new_sec = req.app_secret.strip() if req.app_secret and req.app_secret.strip() else (cfg.get("app_secret") or "")
        new_bkey = req.bridge_api_key.strip() if req.bridge_api_key and req.bridge_api_key.strip() else (cfg.get("bridge_api_key") or "")
        new_vtok = req.verify_token.strip() if req.verify_token and req.verify_token.strip() else (cfg.get("verify_token") or secrets.token_hex(16))

        conn = get_db()
        try:
            conn.execute(
                """UPDATE whatsapp_config
                   SET mode=?, phone_number_id=?, waba_id=?, access_token=?, app_secret=?,
                       verify_token=?, graph_version=?, bridge_url=?, bridge_session=?, bridge_api_key=?
                   WHERE id=1""",
                (
                    (req.mode or "cloud").strip(),
                    (req.phone_number_id or "").strip(),
                    (req.waba_id or "").strip(),
                    new_tok,
                    new_sec,
                    new_vtok,
                    (req.graph_version or "v26.0").strip(),
                    (req.bridge_url or "http://waha:3000").strip().rstrip("/"),
                    (req.bridge_session or "default").strip(),
                    new_bkey,
                )
            )
            conn.commit()
        finally:
            conn.close()
        bridge_sync_state["last_ts"] = 0.0
        contacts_sync_state["last_ts"] = 0.0
        group_cache_state["last_ts"] = 0.0
        return {"status": "saved"}

    @router.post("/api/whatsapp/media/purge")
    async def trigger_whatsapp_media_purge(sess: Dict = Depends(require_session)):
        removed = _purge_expired_and_orphan_media(force=True)
        return {"status": "ok", "deleted_files": removed, "retention_days": MEDIA_RETENTION_DAYS}

    @router.get("/api/whatsapp/contacts")
    async def get_whatsapp_contacts(refresh: int = 0, sess: Dict = Depends(require_session)):
        cfg = _get_cfg()
        err = ""
        if (cfg.get("mode") or "cloud") == "bridge":
            _, err = await _sync_bridge_contacts(cfg, force=bool(refresh))

        conn = get_db()
        try:
            c_rows = conn.execute(
                "SELECT chat_id, name, pushname, phone_display, is_my_contact FROM whatsapp_contacts"
            ).fetchall()
            chat_rows = conn.execute(
                "SELECT chat_id, display_name, phone_display FROM whatsapp_chats WHERE is_group=0"
            ).fetchall()
        finally:
            conn.close()

        merged: Dict[str, Dict[str, Any]] = {}
        for r in c_rows:
            label = (r["name"] or r["pushname"] or r["phone_display"] or r["chat_id"]).strip()
            merged[r["chat_id"]] = {
                "chat_id": r["chat_id"],
                "name": label,
                "phone_display": r["phone_display"] or _format_phone_display(r["chat_id"]),
                "is_my_contact": bool(r["is_my_contact"]),
            }
        for r in chat_rows:
            cid = r["chat_id"]
            if not cid or "@g.us" in cid:
                continue
            if cid not in merged:
                merged[cid] = {
                    "chat_id": cid,
                    "name": (r["display_name"] or r["phone_display"] or cid).strip(),
                    "phone_display": r["phone_display"] or _format_phone_display(cid),
                    "is_my_contact": False,
                }

        contacts_list = sorted(merged.values(), key=lambda x: (x["name"] or "").lower())
        return {"contacts": contacts_list, "count": len(contacts_list), "error": err}

    @router.post("/api/whatsapp/bridge/sync")
    async def force_sync_bridge_chats(sess: Dict = Depends(require_session)):
        cfg = _get_cfg()
        if (cfg.get("mode") or "cloud") != "bridge":
            raise HTTPException(status_code=400, detail="Bridge sync is only available in WAHA QR Bridge mode.")
        synced, status, err = await _sync_bridge_chats(cfg, force=True)
        await _sync_bridge_contacts(cfg, force=True)
        _purge_expired_and_orphan_media(force=False)
        return {"synced": synced, "bridge_status": status, "error": err}

    @router.get("/api/whatsapp/sync")
    async def sync_whatsapp_state(sess: Dict = Depends(require_session)):
        _purge_expired_and_orphan_media(force=False)

        cfg = _get_cfg()
        mode = cfg.get("mode") or "cloud"
        configured = bool((cfg.get("access_token") or "").strip() and (cfg.get("phone_number_id") or "").strip()) if mode == "cloud" else bool((cfg.get("bridge_url") or "").strip())

        bridge_status = ""
        bridge_error = ""
        if mode == "bridge" and configured:
            _, bridge_status, bridge_error = await _sync_bridge_chats(cfg, force=False)

        recent_cutoff = int(time.time()) - 600
        conn = get_db()
        try:
            chats = [dict(r) for r in conn.execute("SELECT * FROM whatsapp_chats ORDER BY last_ts DESC LIMIT 200").fetchall()]
            recent_rows = conn.execute(
                "SELECT id, chat_id, sender_name, body, msg_type, ts FROM whatsapp_messages WHERE direction='in' AND ts >= ? ORDER BY ts ASC, id ASC LIMIT 20",
                (recent_cutoff,)
            ).fetchall()
            recent_inbound = [dict(r) for r in recent_rows]
            latest_in = recent_inbound[-1] if recent_inbound else None
            unread_row = conn.execute("SELECT COALESCE(SUM(unread_count), 0) as total_unread FROM whatsapp_chats").fetchone()
        finally:
            conn.close()

        return {
            "configured": configured,
            "mode": mode,
            "bridge_status": bridge_status,
            "bridge_error": bridge_error,
            "total_unread": int(unread_row["total_unread"]) if unread_row else 0,
            "latest_inbound": latest_in,
            "recent_inbound": recent_inbound,
            "chats": chats,
        }

    @router.get("/api/whatsapp/chats/{chat_id}/messages")
    async def get_whatsapp_chat_messages(chat_id: str, sess: Dict = Depends(require_session)):
        cid = _normalize_chat_id(chat_id)
        cfg = _get_cfg()
        if (cfg.get("mode") or "cloud") == "bridge":
            try:
                await asyncio.wait_for(_sync_bridge_messages_for_chat(cfg, cid), timeout=6.0)
            except Exception:
                pass
            asyncio.create_task(_mark_bridge_chat_read(cfg, cid))

        conn = get_db()
        try:
            conn.execute("DELETE FROM whatsapp_hidden_chats WHERE chat_id=?", (cid,))
            chat = conn.execute("SELECT * FROM whatsapp_chats WHERE chat_id=?", (cid,)).fetchone()
            msgs = [dict(r) for r in conn.execute(
                "SELECT * FROM whatsapp_messages WHERE chat_id=? ORDER BY ts ASC, id ASC LIMIT 200",
                (cid,)
            ).fetchall()]
            conn.execute("UPDATE whatsapp_chats SET unread_count=0 WHERE chat_id=?", (cid,))
            conn.commit()
        finally:
            conn.close()
        return {"chat": dict(chat) if chat else {"chat_id": cid, "display_name": _format_phone_display(cid)}, "messages": msgs}

    @router.delete("/api/whatsapp/chats/{chat_id}")
    async def delete_whatsapp_chat(chat_id: str, sess: Dict = Depends(require_session)):
        cid = _normalize_chat_id(chat_id)
        cfg = _get_cfg()
        if (cfg.get("mode") or "cloud") == "bridge":
            b_url = (cfg.get("bridge_url") or "http://waha:3000").strip().rstrip("/")
            b_sess = (cfg.get("bridge_session") or "default").strip()
            encoded_jid = urllib.parse.quote(_target_jid(cid), safe="")
            try:
                async with httpx.AsyncClient(timeout=8.0) as client:
                    await client.delete(f"{b_url}/api/{b_sess}/chats/{encoded_jid}", headers=_bridge_headers(cfg))
            except Exception:
                pass

        conn = get_db()
        try:
            chat_row = conn.execute("SELECT last_ts FROM whatsapp_chats WHERE chat_id=?", (cid,)).fetchone()
            hide_ts = max(int(time.time()), int(chat_row["last_ts"] or 0) if chat_row else 0)
            conn.execute(
                "INSERT OR REPLACE INTO whatsapp_hidden_chats (chat_id, hidden_at) VALUES (?, ?)",
                (cid, hide_ts)
            )
            conn.execute("DELETE FROM whatsapp_messages WHERE chat_id=?", (cid,))
            conn.execute("DELETE FROM whatsapp_chats WHERE chat_id=?", (cid,))
            conn.commit()
        finally:
            conn.close()

        _purge_expired_and_orphan_media(force=True)
        return {"status": "deleted"}

    @router.post("/api/whatsapp/chats/{chat_id}/meta")
    async def update_whatsapp_chat_meta(chat_id: str, req: WhatsAppChatNotesPayload, sess: Dict = Depends(require_session)):
        cid = _normalize_chat_id(chat_id)
        conn = get_db()
        try:
            conn.execute("DELETE FROM whatsapp_hidden_chats WHERE chat_id=?", (cid,))
            row = conn.execute("SELECT * FROM whatsapp_chats WHERE chat_id=?", (cid,)).fetchone()
            if not row:
                conn.execute(
                    "INSERT INTO whatsapp_chats (chat_id, display_name, phone_display, notes) VALUES (?, ?, ?, ?)",
                    (cid, (req.display_name or _format_phone_display(cid)).strip(), _format_phone_display(cid), (req.notes or "").strip())
                )
            else:
                new_name = req.display_name.strip() if req.display_name is not None else row["display_name"]
                new_notes = req.notes.strip() if req.notes is not None else row["notes"]
                conn.execute("UPDATE whatsapp_chats SET display_name=?, notes=? WHERE chat_id=?", (new_name, new_notes, cid))
            conn.commit()
        finally:
            conn.close()
        return {"status": "updated"}

    @router.post("/api/whatsapp/send")
    async def send_whatsapp_text(req: WhatsAppSendTextPayload, sess: Dict = Depends(require_session)):
        cid = _normalize_chat_id(req.chat_id)
        text = (req.text or "").strip()
        if not cid or not text:
            raise HTTPException(status_code=400, detail="Recipient number and message text are required.")

        cfg = _get_cfg()
        reply_raw = (req.reply_to_raw_id or req.reply_to_id or "").strip()
        wa_msg_id, raw_id = await _dispatch_text(cfg, cid, text, reply_to_raw=reply_raw)

        _store_message(
            wa_msg_id=wa_msg_id,
            chat_id=cid,
            direction="out",
            sender_name=(sess.get("display_name") or sess["username"]),
            msg_type="text",
            body=text,
            ts=int(time.time()),
            status="sent",
            contact_name=(req.display_name or "").strip(),
            raw_msg_id=raw_id,
            reply_to_id=(req.reply_to_id or "").strip(),
            reply_to_sender=(req.reply_to_sender or "").strip(),
            reply_to_body=(req.reply_to_body or "").strip(),
            force_unhide=True
        )
        return {"status": "sent", "wa_msg_id": wa_msg_id}

    @router.post("/api/whatsapp/send-media")
    async def send_whatsapp_media(req: WhatsAppSendMediaPayload, sess: Dict = Depends(require_session)):
        cid = _normalize_chat_id(req.chat_id)
        if not cid or not req.data_base64:
            raise HTTPException(status_code=400, detail="Missing recipient or file data.")

        b64_clean = req.data_base64.split(",", 1)[-1]
        try:
            raw_bytes = base64.b64decode(b64_clean)
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid file encoding.")

        if len(raw_bytes) > 15 * 1024 * 1024:
            raise HTTPException(status_code=400, detail="File exceeds 15 MB WhatsApp limit.")

        mime = (req.mime_type or "application/octet-stream").strip()
        orig_name = os.path.basename(req.filename or f"attachment{_ext_for_mime(mime)}")
        stored_name = f"out_{int(time.time())}_{secrets.token_hex(4)}{_ext_for_mime(mime)}"
        try:
            os.makedirs(MEDIA_DIR, exist_ok=True)
            with open(os.path.join(MEDIA_DIR, stored_name), "wb") as f:
                f.write(raw_bytes)
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Cannot save media to {MEDIA_DIR}: {e}")

        media_cat = _media_category(mime)
        cfg = _get_cfg()
        caption = (req.caption or "").strip()
        reply_raw = (req.reply_to_raw_id or req.reply_to_id or "").strip()

        wa_msg_id, raw_id = await _dispatch_media(
            cfg, cid, raw_bytes, b64_clean, orig_name, mime, caption=caption, reply_to_raw=reply_raw
        )

        _store_message(
            wa_msg_id=wa_msg_id,
            chat_id=cid,
            direction="out",
            sender_name=(sess.get("display_name") or sess["username"]),
            msg_type=media_cat,
            body=caption,
            ts=int(time.time()),
            status="sent",
            media_file=stored_name,
            media_mime=mime,
            media_orig_name=orig_name,
            contact_name=(req.display_name or "").strip(),
            raw_msg_id=raw_id,
            reply_to_id=(req.reply_to_id or "").strip(),
            reply_to_sender=(req.reply_to_sender or "").strip(),
            reply_to_body=(req.reply_to_body or "").strip(),
            force_unhide=True
        )
        return {"status": "sent"}

    @router.post("/api/whatsapp/forward")
    async def forward_whatsapp_message(req: WhatsAppForwardPayload, sess: Dict = Depends(require_session)):
        target_cid = _normalize_chat_id(req.target_chat_id)
        if not target_cid:
            raise HTTPException(status_code=400, detail="Target chat is required.")

        conn = get_db()
        try:
            orig = conn.execute("SELECT * FROM whatsapp_messages WHERE id=?", (int(req.message_id),)).fetchone()
        finally:
            conn.close()

        if not orig:
            raise HTTPException(status_code=404, detail="Original message not found.")

        cfg = _get_cfg()
        media_file = (orig["media_file"] or "").strip()
        body_txt = (orig["body"] or "").strip()
        if body_txt in ("[Media attachment]", "[Media]") and media_file:
            body_txt = ""

        if media_file:
            fpath = os.path.join(MEDIA_DIR, os.path.basename(media_file))
            if not os.path.isfile(fpath):
                raise HTTPException(status_code=404, detail="Original media file is no longer on disk (purged after 15 days).")
            with open(fpath, "rb") as f:
                raw_bytes = f.read()
            b64_clean = base64.b64encode(raw_bytes).decode("ascii")
            mime = (orig["media_mime"] or "application/octet-stream").strip()
            orig_name = (orig["media_orig_name"] or media_file).strip()
            wa_msg_id, raw_id = await _dispatch_media(
                cfg, target_cid, raw_bytes, b64_clean, orig_name, mime, caption=body_txt
            )
            _store_message(
                wa_msg_id=wa_msg_id,
                chat_id=target_cid,
                direction="out",
                sender_name=(sess.get("display_name") or sess["username"]),
                msg_type=_media_category(mime),
                body=body_txt,
                ts=int(time.time()),
                status="sent",
                media_file=media_file,
                media_mime=mime,
                media_orig_name=orig_name,
                contact_name=(req.display_name or "").strip(),
                raw_msg_id=raw_id,
                force_unhide=True
            )
        else:
            if not body_txt:
                raise HTTPException(status_code=400, detail="Message has no text or media to forward.")
            wa_msg_id, raw_id = await _dispatch_text(cfg, target_cid, body_txt)
            _store_message(
                wa_msg_id=wa_msg_id,
                chat_id=target_cid,
                direction="out",
                sender_name=(sess.get("display_name") or sess["username"]),
                msg_type="text",
                body=body_txt,
                ts=int(time.time()),
                status="sent",
                contact_name=(req.display_name or "").strip(),
                raw_msg_id=raw_id,
                force_unhide=True
            )

        return {"status": "forwarded", "target_chat_id": target_cid}

    @router.get("/api/whatsapp/templates")
    async def list_whatsapp_templates(sess: Dict = Depends(require_session)):
        cfg = _get_cfg()
        token = (cfg.get("access_token") or "").strip()
        waba_id = (cfg.get("waba_id") or "").strip()
        ver = (cfg.get("graph_version") or "v26.0").strip()
        if not token or not waba_id:
            return {"templates": [{"name": "hello_world", "language": "en_US", "status": "APPROVED"}]}

        async with httpx.AsyncClient(timeout=15.0) as client:
            r = await client.get(
                f"https://graph.facebook.com/{ver}/{waba_id}/message_templates",
                headers={"Authorization": f"Bearer {token}"},
                params={"limit": 50}
            )
            if r.status_code != 200:
                return {"templates": [{"name": "hello_world", "language": "en_US", "status": "APPROVED"}], "error": r.text[:160]}
            items = r.json().get("data", [])
            approved = [
                {"name": t.get("name"), "language": t.get("language", "en_GB"), "status": t.get("status")}
                for t in items if t.get("status") == "APPROVED"
            ]
            return {"templates": approved or [{"name": "hello_world", "language": "en_US", "status": "APPROVED"}]}

    @router.post("/api/whatsapp/send-template")
    async def send_whatsapp_template(req: WhatsAppSendTemplatePayload, sess: Dict = Depends(require_session)):
        cid = _normalize_chat_id(req.chat_id)
        cfg = _get_cfg()
        token = (cfg.get("access_token") or "").strip()
        phone_id = (cfg.get("phone_number_id") or "").strip()
        ver = (cfg.get("graph_version") or "v26.0").strip()
        if not token or not phone_id:
            raise HTTPException(status_code=400, detail="Templates require Meta Cloud API Token and Phone Number ID.")

        tpl_obj: Dict[str, Any] = {
            "name": req.template_name.strip(),
            "language": {"code": req.language_code.strip() or "en_GB"},
        }
        clean_params = [p.strip() for p in req.body_params if p.strip()]
        if clean_params:
            tpl_obj["components"] = [
                {"type": "body", "parameters": [{"type": "text", "text": p} for p in clean_params]}
            ]

        async with httpx.AsyncClient(timeout=20.0) as client:
            r = await client.post(
                f"https://graph.facebook.com/{ver}/{phone_id}/messages",
                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                json={"messaging_product": "whatsapp", "to": cid, "type": "template", "template": tpl_obj}
            )
            if r.status_code >= 300:
                raise HTTPException(status_code=r.status_code, detail=f"Template Error: {r.text[:250]}")
            wa_msg_id = r.json().get("messages", [{}])[0].get("id") or f"tpl_{secrets.token_hex(8)}"

        summary = f"📋 Template: {req.template_name}" + (f" ({', '.join(clean_params)})" if clean_params else "")
        _store_message(
            wa_msg_id=wa_msg_id,
            chat_id=cid,
            direction="out",
            sender_name=(sess.get("display_name") or sess["username"]),
            msg_type="template",
            body=summary,
            ts=int(time.time()),
            status="sent",
            contact_name=(req.display_name or "").strip(),
            force_unhide=True
        )
        return {"status": "sent"}

    @router.get("/api/whatsapp/media/{filename}")
    async def serve_whatsapp_media(filename: str, sess: Dict = Depends(require_session)):
        safe = os.path.basename(filename)
        fpath = os.path.join(MEDIA_DIR, safe)
        if not os.path.isfile(fpath):
            raise HTTPException(status_code=404, detail="Media file not found")
        return FileResponse(fpath)

    @router.get("/api/whatsapp/bridge/qr")
    async def get_waha_bridge_qr(sess: Dict = Depends(require_session)):
        cfg = _get_cfg()
        b_url = (cfg.get("bridge_url") or "http://waha:3000").strip().rstrip("/")
        b_sess = (cfg.get("bridge_session") or "default").strip()
        headers = _bridge_headers(cfg)

        async with httpx.AsyncClient(timeout=15.0) as client:
            try:
                r = await client.get(f"{b_url}/api/{b_sess}/auth/qr", headers=headers)
                if r.status_code == 422 and ("FAILED" in r.text or "STOPPED" in r.text):
                    await client.post(f"{b_url}/api/sessions/{b_sess}/restart", headers=headers)
                    await asyncio.sleep(3.5)
                    r = await client.get(f"{b_url}/api/{b_sess}/auth/qr", headers=headers)

                if r.status_code == 200:
                    ctype = r.headers.get("content-type", "")
                    if "image/" in ctype:
                        b64 = base64.b64encode(r.content).decode("ascii")
                        return {"qr_data_url": f"data:{ctype};base64,{b64}"}
                    data = r.json()
                    if data.get("data"):
                        return {"qr_data_url": f"data:image/png;base64,{data['data']}"}
                return {"error": f"Bridge returned HTTP {r.status_code}: {r.text[:200]}"}
            except Exception as e:
                return {"error": f"Cannot reach WAHA bridge at {b_url}: {str(e)}"}

    app.include_router(router)
