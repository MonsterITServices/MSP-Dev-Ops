import time
import httpx
from typing import Dict, Any, List
from fastapi import APIRouter, Depends

router = APIRouter()


def _as_list(val: Any) -> List[Dict[str, Any]]:
    if isinstance(val, list):
        return val
    if isinstance(val, dict):
        return [val]
    return []


def register_mobile(app, get_db, require_session, cache_ref):
    whmcs_ticket_cache: Dict[str, Any] = {"ts": 0.0, "data": None}
    WHMCS_CACHE_TTL = 60.0

    async def _fetch_latest_whmcs_ticket() -> Dict[str, Any]:
        now = time.time()
        if whmcs_ticket_cache["data"] is not None and (now - whmcs_ticket_cache["ts"]) < WHMCS_CACHE_TTL:
            return whmcs_ticket_cache["data"]

        fallback_open = 0
        whmcs_stat = cache_ref.get("whmcs") or {}
        if isinstance(whmcs_stat, dict):
            for k in ("open_tickets", "awaiting_reply", "tickets_open", "active_tickets"):
                if whmcs_stat.get(k) is not None:
                    try:
                        fallback_open = int(whmcs_stat[k])
                        break
                    except Exception:
                        pass

        conn = get_db()
        try:
            row = conn.execute("SELECT api_url, identifier, secret FROM whmcs_config WHERE id=1").fetchone()
            cfg = dict(row) if row else {}
        except Exception:
            cfg = {}
        finally:
            conn.close()

        result = {
            "open_count": fallback_open,
            "latest_id": 0,
            "latest_tid": "",
            "latest_subject": "",
            "latest_name": "",
            "latest_status": "",
        }

        if cfg.get("api_url") and cfg.get("identifier") and cfg.get("secret"):
            try:
                async with httpx.AsyncClient(verify=True, timeout=10.0) as client:
                    r = await client.post(
                        cfg["api_url"],
                        data={
                            "action": "GetTickets",
                            "identifier": cfg["identifier"],
                            "secret": cfg["secret"],
                            "responsetype": "json",
                            "status": "Awaiting Reply",
                            "limitnum": 10,
                        },
                    )
                    if r.status_code == 200:
                        data = r.json()
                        if data.get("result") == "success":
                            tickets = _as_list((data.get("tickets") or {}).get("ticket"))
                            result["open_count"] = int(data.get("totalresults") or len(tickets))
                            if tickets:
                                tickets.sort(key=lambda t: int(t.get("id") or 0), reverse=True)
                                top = tickets[0]
                                result["latest_id"] = int(top.get("id") or 0)
                                result["latest_tid"] = str(top.get("tid") or "")
                                result["latest_subject"] = str(top.get("subject") or "Support Ticket")[:140]
                                result["latest_name"] = str(top.get("name") or "Client")[:80]
                                result["latest_status"] = str(top.get("status") or "Open")
            except Exception:
                pass

        whmcs_ticket_cache["ts"] = now
        whmcs_ticket_cache["data"] = result
        return result

    @router.get("/api/mobile/alerts")
    async def get_mobile_alerts(sess: Dict = Depends(require_session)):
        lc_unread = 0
        lc_latest: Dict[str, Any] = {}
        wa_unread = 0
        wa_latest: Dict[str, Any] = {}

        conn = get_db()
        try:
            # 1. Live Chat summary
            try:
                row = conn.execute("SELECT COALESCE(SUM(unread_count), 0) AS c FROM livechat_sessions WHERE status != 'pending' AND EXISTS (SELECT 1 FROM livechat_messages m WHERE m.session_id = livechat_sessions.session_id)").fetchone()
                lc_unread = int(row["c"]) if row else 0
                cols = {r["name"] for r in conn.execute("PRAGMA table_info(livechat_messages)").fetchall()}
                media_col = "m.media_orig_name" if "media_orig_name" in cols else "'' AS media_orig_name"
                m = conn.execute(
                    f"""SELECT m.id, m.session_id, m.sender_name, m.body, {media_col}, m.ts,
                               s.visitor_name, s.device_name, s.source
                        FROM livechat_messages m
                        JOIN livechat_sessions s ON s.session_id = m.session_id
                        WHERE m.direction='in'
                        ORDER BY m.id DESC LIMIT 1"""
                ).fetchone()
                if m:
                    body = (m["body"] or "").strip()
                    if not body and m["media_orig_name"]:
                        body = f"📎 {m['media_orig_name']}"
                    lc_latest = {
                        "id": int(m["id"]),
                        "session_id": m["session_id"],
                        "sender": (m["sender_name"] or m["visitor_name"] or "Customer").strip(),
                        "device": (m["device_name"] or "").strip(),
                        "source": (m["source"] or "website").strip(),
                        "body": body[:180],
                        "ts": int(m["ts"] or 0),
                    }
            except Exception:
                pass

            # 2. WhatsApp summary
            try:
                row = conn.execute("SELECT COALESCE(SUM(unread_count), 0) AS c FROM whatsapp_chats").fetchone()
                wa_unread = int(row["c"]) if row else 0
                m = conn.execute(
                    """SELECT m.id, m.chat_id, m.sender_name, m.body, m.msg_type, m.ts, c.display_name
                       FROM whatsapp_messages m
                       LEFT JOIN whatsapp_chats c ON c.chat_id = m.chat_id
                       WHERE m.direction='in'
                       ORDER BY m.id DESC LIMIT 1"""
                ).fetchone()
                if m:
                    body = (m["body"] or "").strip() or f"[{m['msg_type'] or 'Media'}]"
                    wa_latest = {
                        "id": int(m["id"]),
                        "chat_id": m["chat_id"],
                        "sender": (m["display_name"] or m["sender_name"] or m["chat_id"]).strip(),
                        "body": body[:180],
                        "ts": int(m["ts"] or 0),
                    }
            except Exception:
                pass
        finally:
            conn.close()

        # 3. WHMCS Tickets summary (60s cached)
        tickets = await _fetch_latest_whmcs_ticket()

        return {
            "ts": int(time.time()),
            "livechat": {
                "unread": lc_unread,
                "latest": lc_latest,
            },
            "whatsapp": {
                "unread": wa_unread,
                "latest": wa_latest,
            },
            "tickets": tickets,
        }

    app.include_router(router)
