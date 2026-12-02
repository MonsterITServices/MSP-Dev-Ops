import os
import json
import time
import base64
import hashlib
import asyncio
from datetime import datetime, timezone
from urllib.parse import quote
from typing import Dict, Any
from fastapi.staticfiles import StaticFiles

import httpx
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from google import genai
from google.genai import types
from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel

router = APIRouter()

class AIChatRequest(BaseModel):
    message: str

class Import20iSiteRequest(BaseModel):
    name: str
    package_id: str

def register_integrations(app, get_db, get_settings_dict, require_session, cache_ref: Dict[str, Any]):

    def mint_meshcentral_login_token(login_key_hex: str, mesh_user: str) -> str:
        key_bytes = bytes.fromhex(login_key_hex.strip())
        if len(key_bytes) < 32:
            key_bytes = hashlib.sha256(login_key_hex.strip().encode("utf-8")).digest()
        else:
            key_bytes = key_bytes[:32]
        iv = os.urandom(12)
        payload = json.dumps({"u": mesh_user.strip(), "t": int(time.time())}).encode("utf-8")
        ct_and_tag = AESGCM(key_bytes).encrypt(iv, payload, None)
        return base64.b64encode(iv + ct_and_tag).decode("ascii").replace("+", "@").replace("/", "$")

    @router.get("/api/20i/sso/{package_id}")
    async def get_20i_sso_link(package_id: str, sess: Dict = Depends(require_session)):
        cfg = get_settings_dict()
        api_key = (cfg.get("api_20i_key") or "").strip()
        if not api_key:
            raise HTTPException(status_code=400, detail="20i API Key not configured in Settings.")

        bearer = base64.b64encode(api_key.encode("utf-8")).decode("ascii")
        headers = {"Authorization": f"Bearer {bearer}", "Accept": "application/json"}

        async with httpx.AsyncClient(timeout=15.0) as client:
            r_pkg = await client.get(f"https://api.20i.com/package/{package_id}", headers=headers)
            if r_pkg.status_code == 404:
                raise HTTPException(
                    status_code=404,
                    detail="This item is a domain-only service (no web hosting StackCP package). Manage it in My20i under Domains."
                )
            if r_pkg.status_code != 200:
                raise HTTPException(
                    status_code=r_pkg.status_code,
                    detail=f"20i Package lookup failed ({r_pkg.status_code})"
                )

        return {"url": f"https://my.20i.com/services/{quote(str(package_id), safe='')}/service-overview"}

    @router.post("/api/20i/import-wp")
    async def import_20i_site_to_wp(req: Import20iSiteRequest, sess: Dict = Depends(require_session)):
        domain = req.name.strip().lower().replace("https://", "").replace("http://", "").rstrip("/")
        if not domain:
            raise HTTPException(status_code=400, detail="Invalid domain name.")

        site_url = f"https://{domain}"
        conn = get_db()
        existing = conn.execute(
            "SELECT id FROM wp_sites WHERE LOWER(url)=? OR LOWER(name)=?",
            (site_url, domain)
        ).fetchone()

        if existing:
            conn.close()
            return {"status": "exists", "message": f"{domain} is already in your WordPress Fleet."}

        conn.execute(
            """INSERT INTO wp_sites (name, url, status_token, bridge_token, whmcs_client_url, hosting_provider)
               VALUES (?, ?, '', '', '', '20i')""",
            (domain, site_url)
        )
        conn.commit()
        conn.close()
        return {"status": "imported", "message": f"Imported {domain} into WordPress monitoring."}

    @router.get("/api/mesh/launch")
    async def get_meshcentral_launch_url(target_url: str, viewmode: int = 11, sess: Dict = Depends(require_session)):
        cfg = get_settings_dict()
        login_key = (cfg.get("meshcentral_login_key") or "").strip()
        mesh_user = (cfg.get("meshcentral_user") or "user//admin").strip()
        if not login_key:
            return {"url": target_url}
        token = mint_meshcentral_login_token(login_key, mesh_user)
        sep = "&" if "?" in target_url else "?"
        return {"url": f"{target_url}{sep}login={token}&viewmode={viewmode}"}

    @router.get("/api/ai/history")
    async def get_ai_history(sess: Dict = Depends(require_session)):
        conn = get_db()
        rows = conn.execute(
            "SELECT id, role, content, created_at FROM ai_messages WHERE username=? ORDER BY id DESC LIMIT 30",
            (sess["username"],)
        ).fetchall()
        conn.close()
        return [dict(r) for r in reversed(rows)]

    @router.delete("/api/ai/history")
    async def clear_ai_history(sess: Dict = Depends(require_session)):
        conn = get_db()
        conn.execute("DELETE FROM ai_messages WHERE username=?", (sess["username"],))
        conn.commit()
        conn.close()
        return {"status": "cleared"}

    @router.post("/api/ai/chat")
    async def chat_with_gemini(req: AIChatRequest, sess: Dict = Depends(require_session)):
        cfg = get_settings_dict()
        api_key = (cfg.get("gemini_api_key") or "").strip()
        if not api_key:
            raise HTTPException(status_code=400, detail="Gemini API Key is not configured yet. Add it in ⚙ Settings.")

        model_name = (cfg.get("gemini_model") or "gemini-2.5-flash").strip()

        srv_summary = [
            {
                "name": s.get("name"),
                "ip": s.get("hostname_ip"),
                "os": s.get("os_type"),
                "provider": s.get("provider"),
                "online": s.get("online"),
                "cpu_pct": s.get("cpu_pct"),
                "cpu_cores": s.get("cpu_cores"),
                "ram": f"{s.get('ram_used_gb')}/{s.get('ram_total_gb')}GB ({s.get('mem_pct')}%)" if s.get("ram_total_gb") else None,
                "disk_pct": s.get("disk_pct"),
                "raid": s.get("raid_type"),
                "disk_health": s.get("disk_health"),
                "plesk_version": s.get("plesk_version"),
                "plesk_services": s.get("plesk_services"),
                "backup_status": s.get("backup_status"),
                "backup_last_run": s.get("backup_last_run"),
            }
            for s in cache_ref["servers"].values()
        ]
        site_summary = [
            {
                "name": w.get("name"),
                "url": w.get("url"),
                "provider": w.get("hosting_provider"),
                "online": w.get("online"),
                "http": w.get("http_code"),
                "ssl_days_left": w.get("ssl_days"),
                "plugin_updates": w.get("plugin_updates"),
                "core_updates": w.get("core_updates"),
                "wordfence_issues": w.get("wordfence_issues"),
                "pending_plugins": [p.get("slug") for p in w.get("pending_plugins", [])]
            }
            for w in cache_ref["sites"].values()
        ]

        sys_instruction = (
            f"You are the Monster IT Services technical operations assistant embedded inside the staff portal. "
            f"Current staff member: {sess['username']}. "
            f"You assist Monster IT engineers with Linux, Windows Server, Plesk Obsidian, WordPress/WooCommerce, 20i hosting, IONOS servers, "
            f"Acronis/ZeroByte backups, MeshCentral, RustDesk, Xcitium EDR, and WHMCS troubleshooting. "
            f"Give concise, accurate, step-by-step technical answers with runnable CLI/PowerShell/PHP commands when helpful.\n\n"
            f"LIVE INFRASTRUCTURE TELEMETRY SNAPSHOT:\n"
            f"WHMCS Stats: {json.dumps(cache_ref['whmcs'])}\n"
            f"Servers: {json.dumps(srv_summary)}\n"
            f"WordPress Sites: {json.dumps(site_summary)}"
        )

        conn = get_db()
        recent = conn.execute(
            "SELECT role, content FROM ai_messages WHERE username=? ORDER BY id DESC LIMIT 10",
            (sess["username"],)
        ).fetchall()
        now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
        conn.execute(
            "INSERT INTO ai_messages (username, role, content, created_at) VALUES (?, 'user', ?, ?)",
            (sess["username"], req.message.strip(), now_str)
        )
        conn.commit()
        conn.close()

        contents = []
        for r in reversed(recent):
            role_map = "user" if r["role"] == "user" else "model"
            contents.append(types.Content(role=role_map, parts=[types.Part.from_text(text=r["content"])]))
        contents.append(types.Content(role="user", parts=[types.Part.from_text(text=req.message.strip())]))

        def _call_gemini():
            client = genai.Client(api_key=api_key)
            resp = client.models.generate_content(
                model=model_name,
                contents=contents,
                config=types.GenerateContentConfig(
                    system_instruction=sys_instruction,
                    temperature=0.3
                )
            )
            return resp.text or "No response returned."

        try:
            reply_text = await asyncio.to_thread(_call_gemini)
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Gemini API Error: {str(e)}")

        conn = get_db()
        conn.execute(
            "INSERT INTO ai_messages (username, role, content, created_at) VALUES (?, 'assistant', ?, ?)",
            (sess["username"], reply_text, datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"))
        )
        conn.commit()
        conn.close()

        return {"reply": reply_text}

    app.include_router(router)

    from rustdesk_api import register_rustdesk
    register_rustdesk(app, get_settings_dict, require_session)

    from whmcs_api import register_whmcs
    register_whmcs(app, get_db, require_session)

    from unifi_api import register_unifi
    register_unifi(app, get_db, require_session)

    from email_api import register_email
    register_email(app, get_db, require_session)

<<<<<<< HEAD
    from xcitium_api import register_xcitium
    register_xcitium(app, get_db, require_session)

    from service_status_api import register_service_status
    register_service_status(app, get_db, require_session)

    from whatsapp_api import register_whatsapp
    register_whatsapp(app, get_db, require_session)

    from livechat_api import register_livechat
    register_livechat(app, get_db, require_session)

    if os.path.isdir("/app/static"):
        app.mount("/static", StaticFiles(directory="/app/static"), name="static")

    if os.path.isdir("/app/img"):
        app.mount("/img", StaticFiles(directory="/app/img"), name="img")
    elif os.path.isdir("/app/static/img"):
        app.mount("/img", StaticFiles(directory="/app/static/img"), name="img")
=======
    if os.path.isdir("/app/static"):
        app.mount("/static", StaticFiles(directory="/app/static"), name="static")
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
