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


class GlobalSoundConfigPayload(BaseModel):
    master_enabled: bool = True
    master_volume: float = 0.85
    global_override: bool = False
    events: Dict[str, EventSoundSetting]


def _session_username(sess: Dict[str, Any]) -> str:
    for key in ("username", "user", "sub", "login"):
        val = str(sess.get(key) or "").strip()
        if val:
            return val
    return "default"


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


def _merge_events(raw_events: Any, fallback_events: Dict[str, Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    saved = raw_events if isinstance(raw_events, dict) else {}
    merged: Dict[str, Dict[str, Any]] = {}
    for key, default_cfg in DEFAULT_EVENTS.items():
        base_cfg = fallback_events.get(key, default_cfg)
        cur = saved.get(key) if isinstance(saved.get(key), dict) else {}
        snd = str(cur.get("sound") or base_cfg["sound"]).strip()
        if snd.startswith("custom:"):
            fname = snd.split(":", 1)[1]
            if not SAFE_NAME_RE.match(fname) or not os.path.isfile(os.path.join(SOUNDS_DIR, fname)):
                snd = base_cfg["sound"]
        merged[key] = {
            "label": default_cfg["label"],
            "enabled": bool(cur.get("enabled", base_cfg["enabled"])),
            "sound": snd,
            "volume": max(0.0, min(1.0, float(cur.get("volume", base_cfg["volume"])))),
        }
    return merged


def _sanitize_incoming_events(
    incoming_map: Dict[str, EventSoundSetting],
    baseline_events: Dict[str, Dict[str, Any]],
) -> Dict[str, Dict[str, Any]]:
    updated: Dict[str, Dict[str, Any]] = {}
    for key, default_cfg in DEFAULT_EVENTS.items():
        incoming = incoming_map.get(key)
        if incoming is not None:
            snd = (incoming.sound or default_cfg["sound"]).strip()
            if snd.startswith("custom:"):
                fname = snd.split(":", 1)[1]
                if not SAFE_NAME_RE.match(fname) or not os.path.isfile(os.path.join(SOUNDS_DIR, fname)):
                    snd = default_cfg["sound"]
            updated[key] = {
                "label": default_cfg["label"],
                "enabled": bool(incoming.enabled),
                "sound": snd,
                "volume": max(0.0, min(1.0, float(incoming.volume))),
            }
        else:
            updated[key] = baseline_events[key]
    return updated


def register_sounds(app, get_db, require_session):
    os.makedirs(SOUNDS_DIR, exist_ok=True)

    def _ensure_tables():
        conn = get_db()
        try:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS sound_effects_config (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    master_enabled INTEGER DEFAULT 1,
                    master_volume REAL DEFAULT 0.85,
                    global_override INTEGER DEFAULT 0,
                    events_json TEXT NOT NULL,
                    updated_at INTEGER NOT NULL
                )
            """)
            try:
                conn.execute("ALTER TABLE sound_effects_config ADD COLUMN global_override INTEGER DEFAULT 0")
            except Exception:
                pass

            conn.execute("""
                CREATE TABLE IF NOT EXISTS user_sound_preferences (
                    username TEXT PRIMARY KEY,
                    master_enabled INTEGER DEFAULT 1,
                    master_volume REAL DEFAULT 0.85,
                    events_json TEXT NOT NULL,
                    updated_at INTEGER NOT NULL
                )
            """)

            row = conn.execute("SELECT id FROM sound_effects_config WHERE id=1").fetchone()
            if not row:
                conn.execute(
                    """INSERT INTO sound_effects_config
                       (id, master_enabled, master_volume, global_override, events_json, updated_at)
                       VALUES (1, 1, 0.85, 0, ?, ?)""",
                    (json.dumps(DEFAULT_EVENTS), int(time.time())),
                )
            conn.commit()
        finally:
            conn.close()

    _ensure_tables()

    def _load_global_config(conn) -> Dict[str, Any]:
        row = conn.execute("SELECT * FROM sound_effects_config WHERE id=1").fetchone()
        master_enabled = bool(row["master_enabled"]) if row else True
        master_volume = float(row["master_volume"]) if row and row["master_volume"] is not None else 0.85
        global_override = bool(row["global_override"]) if row and "global_override" in row.keys() else False
        saved_events: Dict[str, Any] = {}
        if row and row["events_json"]:
            try:
                parsed = json.loads(row["events_json"])
                if isinstance(parsed, dict):
                    saved_events = parsed
            except Exception:
                pass
        return {
            "master_enabled": master_enabled,
            "master_volume": max(0.0, min(1.0, master_volume)),
            "global_override": global_override,
            "events": _merge_events(saved_events, DEFAULT_EVENTS),
        }

    def _build_user_response(sess: Dict[str, Any]) -> Dict[str, Any]:
        username = _session_username(sess)
        can_manage_global = sess.get("role") in ("full", "mid")
        conn = get_db()
        try:
            g_cfg = _load_global_config(conn)
            u_row = conn.execute(
                "SELECT * FROM user_sound_preferences WHERE username=?",
                (username,),
            ).fetchone()
        finally:
            conn.close()

        has_personal = u_row is not None
        if u_row:
            u_saved = {}
            if u_row["events_json"]:
                try:
                    parsed = json.loads(u_row["events_json"])
                    if isinstance(parsed, dict):
                        u_saved = parsed
                except Exception:
                    pass
            p_cfg = {
                "master_enabled": bool(u_row["master_enabled"]),
                "master_volume": max(0.0, min(1.0, float(u_row["master_volume"] if u_row["master_volume"] is not None else g_cfg["master_volume"]))),
                "events": _merge_events(u_saved, g_cfg["events"]),
                "has_custom": True,
            }
        else:
            p_cfg = {
                "master_enabled": g_cfg["master_enabled"],
                "master_volume": g_cfg["master_volume"],
                "events": _merge_events({}, g_cfg["events"]),
                "has_custom": False,
            }

        effective = g_cfg if g_cfg["global_override"] else p_cfg
        return {
            "username": username,
            "master_enabled": effective["master_enabled"],
            "master_volume": effective["master_volume"],
            "events": effective["events"],
            "global_override": g_cfg["global_override"],
            "global_config": g_cfg,
            "personal_config": p_cfg,
            "repository": _list_repository_files(),
            "can_manage_global": can_manage_global,
        }

    @router.get("/api/sounds/config")
    async def get_sound_config(sess: Dict = Depends(require_session)):
        return _build_user_response(sess)

    @router.put("/api/sounds/config")
    async def update_personal_sound_config(req: SoundConfigPayload, sess: Dict = Depends(require_session)):
        """Any authenticated user (full, mid, or staff) can save their personal sound & volume settings."""
        username = _session_username(sess)
        conn = get_db()
        try:
            g_cfg = _load_global_config(conn)
            u_row = conn.execute("SELECT events_json FROM user_sound_preferences WHERE username=?", (username,)).fetchone()
            base_events = g_cfg["events"]
            if u_row and u_row["events_json"]:
                try:
                    base_events = _merge_events(json.loads(u_row["events_json"]), g_cfg["events"])
                except Exception:
                    pass

            updated_events = _sanitize_incoming_events(req.events, base_events)
            conn.execute(
                """INSERT INTO user_sound_preferences (username, master_enabled, master_volume, events_json, updated_at)
                   VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(username) DO UPDATE SET
                     master_enabled=excluded.master_enabled,
                     master_volume=excluded.master_volume,
                     events_json=excluded.events_json,
                     updated_at=excluded.updated_at""",
                (
                    username,
                    1 if req.master_enabled else 0,
                    max(0.0, min(1.0, float(req.master_volume))),
                    json.dumps(updated_events),
                    int(time.time()),
                ),
            )
            conn.commit()
        finally:
            conn.close()

        return {"status": "saved", **_build_user_response(sess)}

    @router.put("/api/sounds/global-config")
    async def update_global_sound_config(req: GlobalSoundConfigPayload, sess: Dict = Depends(require_session)):
        """Admins (full/mid) set global default sounds and toggle the Global Admin Override."""
        if sess.get("role") not in ("full", "mid"):
            raise HTTPException(status_code=403, detail="Full or Mid admin permissions required to update global sound override.")

        conn = get_db()
        try:
            g_cfg = _load_global_config(conn)
            updated_events = _sanitize_incoming_events(req.events, g_cfg["events"])
            conn.execute(
                """UPDATE sound_effects_config
                   SET master_enabled=?, master_volume=?, global_override=?, events_json=?, updated_at=?
                   WHERE id=1""",
                (
                    1 if req.master_enabled else 0,
                    max(0.0, min(1.0, float(req.master_volume))),
                    1 if req.global_override else 0,
                    json.dumps(updated_events),
                    int(time.time()),
                ),
            )
            conn.commit()
        finally:
            conn.close()

        return {"status": "saved", **_build_user_response(sess)}

    @router.post("/api/sounds/reset-all-users")
    async def reset_all_users_to_global(sess: Dict = Depends(require_session)):
        """Clears per-user sound overrides so all staff inherit the admin global sound settings."""
        if sess.get("role") not in ("full", "mid"):
            raise HTTPException(status_code=403, detail="Full or Mid admin permissions required.")

        conn = get_db()
        try:
            cur = conn.execute("DELETE FROM user_sound_preferences")
            cleared = cur.rowcount
            conn.commit()
        finally:
            conn.close()

        return {"status": "reset", "cleared_users": cleared, **_build_user_response(sess)}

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
        """All authenticated users can stream and play any sound from the shared repository."""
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

        target_ref = f"custom:{filename}"
        conn = get_db()
        try:
            g_cfg = _load_global_config(conn)
            g_changed = False
            for key, ev in g_cfg["events"].items():
                if ev.get("sound") == target_ref:
                    ev["sound"] = DEFAULT_EVENTS[key]["sound"]
                    g_changed = True
            if g_changed:
                conn.execute(
                    "UPDATE sound_effects_config SET events_json=?, updated_at=? WHERE id=1",
                    (json.dumps(g_cfg["events"]), int(time.time())),
                )

            u_rows = conn.execute("SELECT username, events_json FROM user_sound_preferences").fetchall()
            for ur in u_rows:
                try:
                    u_ev = _merge_events(json.loads(ur["events_json"] or "{}"), g_cfg["events"])
                except Exception:
                    continue
                u_changed = False
                for key, ev in u_ev.items():
                    if ev.get("sound") == target_ref:
                        ev["sound"] = DEFAULT_EVENTS[key]["sound"]
                        u_changed = True
                if u_changed:
                    conn.execute(
                        "UPDATE user_sound_preferences SET events_json=?, updated_at=? WHERE username=?",
                        (json.dumps(u_ev), int(time.time()), ur["username"]),
                    )
            conn.commit()
        finally:
            conn.close()

        return {"status": "deleted", **_build_user_response(sess)}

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

            ticket_max = 0
            ticket_label = ""
            if "tickets" in tables:
                t_cols = _cols("tickets")
                sel_lbl = "subject" if "subject" in t_cols else ("title" if "title" in t_cols else "''")
                row = conn.execute(f"SELECT rowid AS rid, {sel_lbl} AS lbl FROM tickets ORDER BY rowid DESC LIMIT 1").fetchone()
                if row:
                    ticket_max = int(row["rid"] or 0)
                    ticket_label = str(row["lbl"] or f"Ticket #{ticket_max}")[:80]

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

            lc_sess_max = 0
            lc_sess_label = ""
            if "livechat_sessions" in tables:
                s_cols = _cols("livechat_sessions")
                sel_v = "device_name" if "device_name" in s_cols else ("visitor_name" if "visitor_name" in s_cols else "''")
                row = conn.execute(f"SELECT rowid AS rid, {sel_v} AS lbl FROM livechat_sessions ORDER BY rowid DESC LIMIT 1").fetchone()
                if row:
                    lc_sess_max = int(row["rid"] or 0)
                    lc_sess_label = str(row["lbl"] or "New Live Chat")[:80]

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
