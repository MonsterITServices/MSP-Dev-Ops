import os
import json
import time
import sqlite3
import asyncio
from datetime import datetime, timezone
from typing import Dict, Any, List

from fastapi import APIRouter, Depends

RUSTDESK_DB_PATH = "/app/rustdesk.sqlite3"
router = APIRouter()


def _parse_ts(val: Any) -> float:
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
            dt = datetime.strptime(s.rstrip("Z"), fmt).replace(tzinfo=timezone.utc)
            return dt.timestamp()
        except ValueError:
            continue
    return 0.0


def _blob_key(val: Any) -> bytes:
    if val is None:
        return b""
    if isinstance(val, (bytes, bytearray)):
        return bytes(val)
    if isinstance(val, memoryview):
        return val.tobytes()
    return str(val).encode("utf-8")


def _read_rustdesk_inventory() -> Dict[str, Any]:
    if not os.path.exists(RUSTDESK_DB_PATH):
        return {"available": False, "groups": [], "devices": [], "total": 0, "online_count": 0}

    groups_by_guid: Dict[bytes, str] = {}
    users_by_guid: Dict[bytes, str] = {}
    ab_by_guid: Dict[bytes, str] = {}
    peer_ab_group: Dict[bytes, str] = {}
    peer_id_ab_group: Dict[str, str] = {}
    group_names: List[str] = []
    devices: List[Dict[str, Any]] = []

    try:
        conn = sqlite3.connect(f"file:{RUSTDESK_DB_PATH}?mode=ro", uri=True, timeout=3.0)
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()

        tables = {
            r[0].lower(): r[0]
            for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }

        # 1. Load Device Groups from `grp` (guid BLOB -> name)
        if "grp" in tables:
            for row in cur.execute('SELECT guid, name FROM "grp"').fetchall():
                gkey = _blob_key(row["guid"])
                gname = str(row["name"] or "").strip()
                if gkey and gname:
                    groups_by_guid[gkey] = gname

        # 2. Load Users from `user` (guid BLOB -> display_name or name)
        if "user" in tables:
            for row in cur.execute('SELECT guid, name, display_name FROM "user"').fetchall():
                ukey = _blob_key(row["guid"])
                uname = str(row["display_name"] or row["name"] or "").strip()
                if ukey and uname:
                    users_by_guid[ukey] = uname

        # 3. Load Address Books (`ab` + `ab_peer`) as fallback grouping if a peer has no `grp`
        if "ab" in tables and "ab_peer" in tables:
            for row in cur.execute('SELECT guid, name FROM "ab"').fetchall():
                akey = _blob_key(row["guid"])
                aname = str(row["name"] or "").strip()
                if akey and aname:
                    ab_by_guid[akey] = aname
            for row in cur.execute('SELECT ab, peer, id FROM "ab_peer" WHERE deleted_at IS NULL').fetchall():
                aname = ab_by_guid.get(_blob_key(row["ab"]), "")
                if aname:
                    pkey = _blob_key(row["peer"])
                    if pkey and pkey not in peer_ab_group:
                        peer_ab_group[pkey] = aname
                    pid = str(row["id"] or "").strip()
                    if pid and pid not in peer_id_ab_group:
                        peer_id_ab_group[pid] = aname

        # 4. Load Peers from `peer`
        if "peer" in tables:
            now = time.time()
            for row in cur.execute(
                'SELECT guid, id, "user", status, note, info, last_online, grp FROM "peer"'
            ).fetchall():
                peer_id = str(row["id"] or "").strip()
                if not peer_id:
                    continue

                info = {}
                raw_info = row["info"]
                if isinstance(raw_info, (bytes, bytearray)):
                    raw_info = raw_info.decode("utf-8", errors="ignore")
                if isinstance(raw_info, str) and raw_info.strip().startswith("{"):
                    try:
                        info = json.loads(raw_info)
                    except Exception:
                        info = {}

                device_name = str(
                    info.get("device_name")
                    or info.get("hostname")
                    or row["note"]
                    or peer_id
                ).strip()

                username = str(
                    info.get("username")
                    or users_by_guid.get(_blob_key(row["user"]), "")
                    or ""
                ).strip()

                os_name = str(info.get("os") or "").strip()

                # Resolve group: peer.grp -> ab_peer -> Ungrouped
                p_guid = _blob_key(row["guid"])
                group_name = (
                    groups_by_guid.get(_blob_key(row["grp"]), "")
                    or peer_ab_group.get(p_guid, "")
                    or peer_id_ab_group.get(peer_id, "")
                    or "Ungrouped"
                )
                if group_name not in group_names:
                    group_names.append(group_name)

                ts = _parse_ts(row["last_online"])
                online = (now - ts) < 600 if ts > 0 else False

                devices.append({
                    "id": peer_id,
                    "name": device_name,
                    "username": username,
                    "os": os_name,
                    "group": group_name,
                    "online": online
                })

        conn.close()
    except Exception:
        return {"available": False, "groups": [], "devices": [], "total": 0, "online_count": 0}

    devices.sort(key=lambda d: (not d["online"], d["group"].lower(), d["name"].lower()))
    group_names.sort(key=lambda g: (g == "Ungrouped", g.lower()))

    return {
        "available": True,
        "groups": group_names,
        "devices": devices,
        "total": len(devices),
        "online_count": sum(1 for d in devices if d["online"])
    }


def register_rustdesk(app, get_settings_dict, require_session):
    @router.get("/api/rustdesk/devices")
    async def get_rustdesk_devices(sess: Dict = Depends(require_session)):
        data = await asyncio.to_thread(_read_rustdesk_inventory)
        cfg = get_settings_dict()
        data["web_client_url"] = (cfg.get("rustdesk_web_url") or "").strip().rstrip("/")
        return data

    app.include_router(router)
