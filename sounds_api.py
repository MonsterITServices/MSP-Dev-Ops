import os
import re
import json
import time
import base64
import mimetypes
from typing import Dict, Any, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

router = APIRouter()

SOUNDS_DIR = "/app/data/sounds" if os.path.isdir("/app/data") else os.path.abspath("data/sounds")
ALLOWED_EXTS = {".mp3", ".wav", ".ogg", ".m4a", ".webm", ".aac"}
MAX_SOUND_BYTES = 8 * 1024 * 1024  # 8 MB per audio file
SAFE_NAME_RE = re.compile(r"^[A-Za-z0-9._-]{1,96}$")

DEFAULT_EVENTS: Dict[str, Dict[str, Any]] = {
    "ticket_new": {
        "label": "New Ticket Incoming",
        "enabled": True,
        "sound": "builtin:alert_pulse",
        "volume": 0.9,
    },
    "whatsapp_msg": {
        "label": "New WhatsApp Message",
        "enabled": True,
        "sound": "builtin:whatsapp_drop",
        "volume": 0.85,
    },
    "livechat_new": {
        "label": "New Live Chat Started",
        "enabled": True,
        "sound": "builtin:ding_dong",
        "volume": 0.9,
    },
    "livechat_reply": {
        "label": "New Live Chat Reply",
        "enabled": True,
        "sound": "builtin:pop_bubble",
        "volume": 0.8,
    },
    "website_down": {
        "label": "Website Down Alert",
        "enabled": True,
        "sound": "builtin:alert_pulse",
        "volume": 0.95,
    },
}


class SoundUploadItem(BaseModel):
    filename: str
    mime_type: Optional[str] = ""
    data_base64: str


class SoundBatchUploadPayload(BaseModel):
    files: List[SoundUploadItem]


class EventSoundSetting(BaseModel):
    enabled: bool = True
    sound: str = "builtin:chime_triad"
    volume: float = 0.85


class SoundConfigPayload(BaseModel):
    master_enabled: bool = True
    master_volume: float = 0.85
    events: Dict[str, EventSoundSetting]


def _sanitize_filename(raw: str) -> str:
    base = os.path.basename(str(raw or "").strip())
    stem, ext = os.path.splitext(base)
    ext_low = ext.lower()
    if ext_low not in ALLOWED_EXTS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported audio format '{ext}'. Allowed: {', '.join(sorted(ALLOWED_EXTS))}",
        )
    clean_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._-") or f"sound_{int(time.time())}"
    clean_stem = clean_stem[:72]
    return f"{clean_stem}{ext_low}"


def _list_repository_files() -> List[Dict[str, Any]]:
    os.makedirs(SOUNDS_DIR, exist_ok=True)
    items: List[Dict[str, Any]] = []
    for entry in sorted(os.scandir(SOUNDS_DIR), key=lambda e: e.name.lower()):
        if not entry.is_file():
            continue
        ext = os.path.splitext(entry.name)[1].lower()
        if ext not in ALLOWED_EXTS or not SAFE_NAME_RE.match(entry.name):
            continue
        st = entry.stat()
        items.append({
            "filename": entry.name,
            "display_name": os.path.splitext(entry.name)[0].replace("_", " ").replace("-", " "),
            "ext": ext.lstrip(".").upper(),
            "size_bytes": int(st.st_size),
            "updated_at": int(st.st_mtime),
            "url": f"/api/sounds/file/{entry.name}",
        })
    return items


def register_sounds(app, get_db, require_session):
    os.makedirs(SOUNDS_DIR, exist_ok=True)

    def _ensure_table():
        conn = get_db()
        try:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS sound_effects_config (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    master_enabled INTEGER DEFAULT 1,
                    master_volume REAL DEFAULT 0.85,
                    events_json TEXT NOT NULL,
                    updated_at INTEGER NOT NULL
                )
            """)
            row = conn.execute("SELECT id FROM sound_effects_config WHERE id=1").fetchone()
            if not row:
                conn.execute(
                    "INSERT INTO sound_effects_config (id, master_enabled, master_volume, events_json, updated_at) VALUES (1, 1, 0.85, ?, ?)",
                    (json.dumps(DEFAULT_EVENTS), int(time.time())),
                )
            conn.commit()
        finally:
            conn.close()

    _ensure_table()

    def _load_config() -> Dict[str, Any]:
        conn = get_db()
        try:
            row = conn.execute("SELECT * FROM sound_effects_config WHERE id=1").fetchone()
        finally:
            conn.close()

        master_enabled = bool(row["master_enabled"]) if row else True
        master_volume = float(row["master_volume"]) if row and row["master_volume"] is not None else 0.85
        saved_events: Dict[str, Any] = {}
        if row and row["events_json"]:
            try:
                parsed = json.loads(row["events_json"])
                if isinstance(parsed, dict):
                    saved_events = parsed
            except Exception:
                pass

        merged_events: Dict[str, Dict[str, Any]] = {}
        for key, default_cfg in DEFAULT_EVENTS.items():
            cur = saved_events.get(key) if isinstance(saved_events.get(key), dict) else {}
            merged_events[key] = {
                "label": default_cfg["label"],
                "enabled": bool(cur.get("enabled", default_cfg["enabled"])),
                "sound": str(cur.get("sound") or default_cfg["sound"]),
                "volume": max(0.0, min(1.0, float(cur.get("volume", default_cfg["volume"])))),
            }

        return {
            "master_enabled": master_enabled,
            "master_volume": max(0.0, min(1.0, master_volume)),
            "events": merged_events,
        }

    @router.get("/api/sounds/config")
    async def get_sound_config(sess: Dict = Depends(require_session)):
        cfg = _load_config()
        repo = _list_repository_files()
        return {
            **cfg,
            "repository": repo,
            "can_manage": sess.get("role") in ("full", "mid"),
        }

    @router.put("/api/sounds/config")
    async def update_sound_config(req: SoundConfigPayload, sess: Dict = Depends(require_session)):
        if sess.get("role") not in ("full", "mid"):
            raise HTTPException(status_code=403, detail="Full or Mid admin permissions required to save sound settings.")

        existing = _load_config()["events"]
        updated_events: Dict[str, Dict[str, Any]] = {}
        for key, default_cfg in DEFAULT_EVENTS.items():
            incoming = req.events.get(key)
            if incoming is not None:
                snd = (incoming.sound or default_cfg["sound"]).strip()
                if snd.startswith("custom:"):
                    fname = snd.split(":", 1)[1]
                    if not SAFE_NAME_RE.match(fname) or not os.path.isfile(os.path.join(SOUNDS_DIR, fname)):
                        snd = default_cfg["sound"]
                updated_events[key] = {
                    "label": default_cfg["label"],
                    "enabled": bool(incoming.enabled),
                    "sound": snd,
                    "volume": max(0.0, min(1.0, float(incoming.volume))),
                }
            else:
                updated_events[key] = existing[key]

        conn = get_db()
        try:
            conn.execute(
                """UPDATE sound_effects_config
                   SET master_enabled=?, master_volume=?, events_json=?, updated_at=?
                   WHERE id=1""",
                (
                    1 if req.master_enabled else 0,
                    max(0.0, min(1.0, float(req.master_volume))),
                    json.dumps(updated_events),
                    int(time.time()),
                ),
            )
            conn.commit()
        finally:
            conn.close()

        return {"status": "saved", **_load_config()}

    @router.post("/api/sounds/upload")
    async def upload_custom_sounds(req: SoundBatchUploadPayload, sess: Dict = Depends(require_session)):
        if sess.get("role") not in ("full", "mid"):
            raise HTTPException(status_code=403, detail="Full or Mid admin permissions required to upload sounds.")
        if not req.files:
            raise HTTPException(status_code=400, detail="Select at least one audio file to upload.")

        os.makedirs(SOUNDS_DIR, exist_ok=True)
        saved_files: List[str] = []

        for item in req.files[:30]:
            safe_name = _sanitize_filename(item.filename)
            b64_data = (item.data_base64 or "").strip()
            if "," in b64_data and b64_data.startswith("data:"):
                b64_data = b64_data.split(",", 1)[1]
            try:
                raw_bytes = base64.b64decode(b64_data)
            except Exception:
                raise HTTPException(status_code=400, detail=f"Invalid base64 audio payload for {safe_name}.")

            if len(raw_bytes) < 64:
                raise HTTPException(status_code=400, detail=f"File '{safe_name}' is empty or too small.")
            if len(raw_bytes) > MAX_SOUND_BYTES:
                raise HTTPException(status_code=400, detail=f"File '{safe_name}' exceeds 8 MB limit.")

            dest_path = os.path.join(SOUNDS_DIR, safe_name)
            with open(dest_path, "wb") as f:
                f.write(raw_bytes)
            saved_files.append(safe_name)

        return {
            "status": "uploaded",
            "uploaded": saved_files,
            "repository": _list_repository_files(),
        }

    @router.get("/api/sounds/file/{filename}")
    async def serve_custom_sound(filename: str, sess: Dict = Depends(require_session)):
        if not SAFE_NAME_RE.match(filename):
            raise HTTPException(status_code=400, detail="Invalid sound filename.")
        ext = os.path.splitext(filename)[1].lower()
        if ext not in ALLOWED_EXTS:
            raise HTTPException(status_code=400, detail="Invalid audio file type.")

        full_path = os.path.realpath(os.path.join(SOUNDS_DIR, filename))
        base_real = os.path.realpath(SOUNDS_DIR)
        if not full_path.startswith(base_real + os.sep) or not os.path.isfile(full_path):
            raise HTTPException(status_code=404, detail="Sound file not found.")

        mime, _ = mimetypes.guess_type(full_path)
        return FileResponse(full_path, media_type=mime or "audio/mpeg")

    @router.delete("/api/sounds/file/{filename}")
    async def delete_custom_sound(filename: str, sess: Dict = Depends(require_session)):
        if sess.get("role") not in ("full", "mid"):
            raise HTTPException(status_code=403, detail="Full or Mid admin permissions required to delete sounds.")
        if not SAFE_NAME_RE.match(filename):
            raise HTTPException(status_code=400, detail="Invalid sound filename.")

        full_path = os.path.realpath(os.path.join(SOUNDS_DIR, filename))
        base_real = os.path.realpath(SOUNDS_DIR)
        if not full_path.startswith(base_real + os.sep) or not os.path.isfile(full_path):
            raise HTTPException(status_code=404, detail="Sound file not found.")

        os.remove(full_path)

        cfg = _load_config()
        target_ref = f"custom:{filename}"
        changed = False
        for key, ev in cfg["events"].items():
            if ev.get("sound") == target_ref:
                ev["sound"] = DEFAULT_EVENTS[key]["sound"]
                changed = True
        if changed:
            conn = get_db()
            try:
                conn.execute(
                    "UPDATE sound_effects_config SET events_json=?, updated_at=? WHERE id=1",
                    (json.dumps(cfg["events"]), int(time.time())),
                )
                conn.commit()
            finally:
                conn.close()

        return {"status": "deleted", "repository": _list_repository_files(), "events": cfg["events"]}

    @router.get("/api/sounds/poll-state")
    async def get_sound_poll_state(sess: Dict = Depends(require_session)):
        """Returns lightweight max rowids for tickets, incoming WhatsApp, Live Chat, and website outages."""
        conn = get_db()
        try:
            tables = {
                r["name"]
                for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            }

            def _cols(tbl: str) -> set:
                return {r["name"] for r in conn.execute(f"PRAGMA table_info({tbl})").fetchall()}

            # 1. New Ticket watermark
            ticket_max = 0
            ticket_label = ""
            if "tickets" in tables:
                t_cols = _cols("tickets")
                sel_lbl = "subject" if "subject" in t_cols else ("title" if "title" in t_cols else "''")
                row = conn.execute(f"SELECT rowid AS rid, {sel_lbl} AS lbl FROM tickets ORDER BY rowid DESC LIMIT 1").fetchone()
                if row:
                    ticket_max = int(row["rid"] or 0)
                    ticket_label = str(row["lbl"] or f"Ticket #{ticket_max}")[:80]

            # 2. Incoming WhatsApp message watermark
            wa_max = 0
            wa_label = ""
            wa_tbl = next((t for t in ("whatsapp_messages", "wa_messages") if t in tables), None)
            if wa_tbl:
                w_cols = _cols(wa_tbl)
                where_wa = ""
                if "direction" in w_cols:
                    where_wa = "WHERE direction='in'"
                elif "from_me" in w_cols:
                    where_wa = "WHERE from_me=0"
                sel_sender = "sender_name" if "sender_name" in w_cols else ("chat_id" if "chat_id" in w_cols else "''")
                row = conn.execute(f"SELECT rowid AS rid, {sel_sender} AS lbl FROM {wa_tbl} {where_wa} ORDER BY rowid DESC LIMIT 1").fetchone()
                if row:
                    wa_max = int(row["rid"] or 0)
                    wa_label = str(row["lbl"] or "WhatsApp")[:80]

            # 3. New Live Chat session started watermark
            lc_sess_max = 0
            lc_sess_label = ""
            if "livechat_sessions" in tables:
                s_cols = _cols("livechat_sessions")
                sel_v = "device_name" if "device_name" in s_cols else ("visitor_name" if "visitor_name" in s_cols else "''")
                row = conn.execute(f"SELECT rowid AS rid, {sel_v} AS lbl FROM livechat_sessions ORDER BY rowid DESC LIMIT 1").fetchone()
                if row:
                    lc_sess_max = int(row["rid"] or 0)
                    lc_sess_label = str(row["lbl"] or "New Live Chat")[:80]

            # 4. New Live Chat visitor reply watermark
            lc_msg_max = 0
            lc_msg_label = ""
            if "livechat_messages" in tables:
                m_cols = _cols("livechat_messages")
                where_lc = "WHERE direction='in'" if "direction" in m_cols else ""
                sel_m = "sender_name" if "sender_name" in m_cols else "''"
                row = conn.execute(f"SELECT rowid AS rid, {sel_m} AS lbl FROM livechat_messages {where_lc} ORDER BY rowid DESC LIMIT 1").fetchone()
                if row:
                    lc_msg_max = int(row["rid"] or 0)
                    lc_msg_label = str(row["lbl"] or "Live Chat Reply")[:80]

            # 5. Website Down incident watermark
            site_down_max = 0
            site_down_label = ""
            if "uptime_incidents" in tables:
                row = conn.execute(
                    "SELECT id AS rid, monitor_name AS lbl FROM uptime_incidents ORDER BY id DESC LIMIT 1"
                ).fetchone()
                if row:
                    site_down_max = int(row["rid"] or 0)
                    site_down_label = str(row["lbl"] or "Website Down")[:80]

            down_sites = []
            if "uptime_monitors" in tables:
                now_ts = int(time.time())
                m_cols = _cols("uptime_monitors")
                sil_col = "COALESCE(silenced_until, 0)" if "silenced_until" in m_cols else "0"
                drows = conn.execute(
                    f"""SELECT id, name, url, last_error, last_down_ts, {sil_col} AS silenced_until
                        FROM uptime_monitors
                        WHERE enabled=1 AND current_status='down'
                        ORDER BY last_down_ts DESC"""
                ).fetchall()
                for dr in drows:
                    su = int(dr["silenced_until"] or 0)
                    is_sil = (su == -1) or (su > now_ts)
                    down_sites.append({
                        "id": int(dr["id"]),
                        "name": str(dr["name"] or dr["url"] or "Website"),
                        "url": str(dr["url"] or ""),
                        "reason": str(dr["last_error"] or ""),
                        "down_ts": int(dr["last_down_ts"] or 0),
                        "silenced": is_sil,
                        "silenced_until": su,
                    })

            return {
                "ticket_new": {"id": ticket_max, "label": ticket_label},
                "whatsapp_msg": {"id": wa_max, "label": wa_label},
                "livechat_new": {"id": lc_sess_max, "label": lc_sess_label},
                "livechat_reply": {"id": lc_msg_max, "label": lc_msg_label},
                "website_down": {"id": site_down_max, "label": site_down_label},
                "down_sites": down_sites,
            }
        finally:
            conn.close()

    app.include_router(router)
