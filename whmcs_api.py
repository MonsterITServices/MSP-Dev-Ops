import httpx
from typing import Dict, Any, Optional, List
from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel

router = APIRouter()


class WhmcsConfigPayload(BaseModel):
    api_url: str
    identifier: Optional[str] = ""
    secret: Optional[str] = ""
    admin_user: Optional[str] = ""


class TicketReplyPayload(BaseModel):
    message: str
    status: Optional[str] = "Answered"


class TicketNotePayload(BaseModel):
    message: str


class TicketStatusPayload(BaseModel):
    status: str


class TicketUpdatePayload(BaseModel):
    status: Optional[str] = None
    priority: Optional[str] = None
    deptid: Optional[int] = None
    subject: Optional[str] = None


class TicketCreatePayload(BaseModel):
    deptid: int
    subject: str
    message: str
    priority: Optional[str] = "Medium"
    clientid: Optional[int] = None
    name: Optional[str] = ""
    email: Optional[str] = ""


<<<<<<< HEAD
class TicketMergePayload(BaseModel):
    ticketid: int
    mergeticketids: List[int]
    newsubject: Optional[str] = ""


=======
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
def _as_list(val: Any) -> List[Dict[str, Any]]:
    if isinstance(val, list):
        return val
    if isinstance(val, dict):
        return [val]
    return []


def register_whmcs(app, get_db, require_session):
    def _ensure_table():
        conn = get_db()
<<<<<<< HEAD
        try:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS whmcs_config (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    api_url TEXT DEFAULT 'https://www.monster-it.co.uk/includes/api.php',
                    identifier TEXT DEFAULT '',
                    secret TEXT DEFAULT '',
                    admin_user TEXT DEFAULT ''
                )
            """)
            conn.execute("INSERT OR IGNORE INTO whmcs_config (id) VALUES (1)")
            conn.commit()
        finally:
            conn.close()
=======
        conn.execute("""
            CREATE TABLE IF NOT EXISTS whmcs_config (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                api_url TEXT DEFAULT 'https://www.monster-it.co.uk/includes/api.php',
                identifier TEXT DEFAULT '',
                secret TEXT DEFAULT '',
                admin_user TEXT DEFAULT ''
            )
        """)
        conn.execute("INSERT OR IGNORE INTO whmcs_config (id) VALUES (1)")
        conn.commit()
        conn.close()
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a

    _ensure_table()

    def _get_cfg() -> Dict[str, str]:
        conn = get_db()
<<<<<<< HEAD
        try:
            row = conn.execute("SELECT * FROM whmcs_config WHERE id=1").fetchone()
            return dict(row) if row else {"api_url": "", "identifier": "", "secret": "", "admin_user": ""}
        finally:
            conn.close()
=======
        row = conn.execute("SELECT * FROM whmcs_config WHERE id=1").fetchone()
        conn.close()
        return dict(row) if row else {"api_url": "", "identifier": "", "secret": "", "admin_user": ""}
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a

    async def _call_whmcs(action: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        cfg = _get_cfg()
        if not cfg.get("api_url") or not cfg.get("identifier") or not cfg.get("secret"):
            raise HTTPException(
                status_code=400,
                detail="WHMCS API credentials not configured. Open the 'API Setup' tab in the WHMCS Hub to add your Identifier & Secret."
            )

        payload = {
            "action": action,
            "identifier": cfg["identifier"],
            "secret": cfg["secret"],
            "responsetype": "json",
        }
        if params:
            for k, v in params.items():
                if v is not None and v != "":
                    payload[k] = v

<<<<<<< HEAD
        async with httpx.AsyncClient(verify=True, timeout=20.0) as client:
=======
        async with httpx.AsyncClient(verify=False, timeout=20.0) as client:
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
            try:
                r = await client.post(cfg["api_url"], data=payload)
            except Exception as e:
                raise HTTPException(status_code=502, detail=f"Failed to reach WHMCS API: {str(e)}")

        if r.status_code != 200:
            raise HTTPException(status_code=r.status_code, detail=f"WHMCS HTTP {r.status_code}: {r.text[:250]}")

        try:
            data = r.json()
        except Exception:
            raise HTTPException(status_code=502, detail=f"Invalid JSON from WHMCS API: {r.text[:250]}")

        if data.get("result") != "success":
            raise HTTPException(status_code=400, detail=data.get("message", f"WHMCS {action} failed"))
        return data

    @router.get("/api/whmcs/config")
    async def get_whmcs_config(sess: Dict = Depends(require_session)):
        cfg = _get_cfg()
        return {
            "api_url": cfg.get("api_url") or "https://www.monster-it.co.uk/includes/api.php",
            "admin_user": cfg.get("admin_user") or "",
            "configured": bool(cfg.get("identifier") and cfg.get("secret"))
        }

    @router.post("/api/whmcs/config")
    async def save_whmcs_config(req: WhmcsConfigPayload, sess: Dict = Depends(require_session)):
        cfg = _get_cfg()
        new_id = req.identifier.strip() if req.identifier and req.identifier.strip() else cfg.get("identifier", "")
        new_sec = req.secret.strip() if req.secret and req.secret.strip() else cfg.get("secret", "")
        conn = get_db()
<<<<<<< HEAD
        try:
            conn.execute(
                "UPDATE whmcs_config SET api_url=?, identifier=?, secret=?, admin_user=? WHERE id=1",
                (req.api_url.strip(), new_id, new_sec, (req.admin_user or "").strip())
            )
            conn.commit()
        finally:
            conn.close()
=======
        conn.execute(
            "UPDATE whmcs_config SET api_url=?, identifier=?, secret=?, admin_user=? WHERE id=1",
            (req.api_url.strip(), new_id, new_sec, (req.admin_user or "").strip())
        )
        conn.commit()
        conn.close()
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
        return {"status": "saved", "configured": bool(new_id and new_sec)}

    @router.get("/api/whmcs/departments")
    async def get_departments(sess: Dict = Depends(require_session)):
        data = await _call_whmcs("GetSupportDepartments", {"ignore_dept_assignments": "true"})
        depts = _as_list((data.get("departments") or {}).get("department"))
        return {"departments": depts}

    @router.get("/api/whmcs/tickets")
    async def list_tickets(status: str = "All Active Tickets", search: str = "", sess: Dict = Depends(require_session)):
        params: Dict[str, Any] = {"status": status, "limitnum": 50}
        if search.strip():
            params["search"] = search.strip()
        data = await _call_whmcs("GetTickets", params)
        tickets = _as_list((data.get("tickets") or {}).get("ticket"))
        return {"tickets": tickets, "total": data.get("totalresults", len(tickets))}

<<<<<<< HEAD
    @router.post("/api/whmcs/tickets/merge")
    async def merge_tickets(req: TicketMergePayload, sess: Dict = Depends(require_session)):
        master_id = int(req.ticketid)
        merge_ids = sorted({int(i) for i in req.mergeticketids if int(i) != master_id and int(i) > 0})
        if master_id <= 0:
            raise HTTPException(status_code=400, detail="Valid master ticket ID is required.")
        if not merge_ids:
            raise HTTPException(status_code=400, detail="Select at least one other ticket to merge into the master ticket.")

        params: Dict[str, Any] = {
            "ticketid": master_id,
            "mergeticketids": ",".join(str(i) for i in merge_ids),
        }
        if req.newsubject and req.newsubject.strip():
            params["newsubject"] = req.newsubject.strip()

        data = await _call_whmcs("MergeTicket", params)
        return {
            "status": "merged",
            "ticketid": int(data.get("ticketid") or master_id),
            "merged_ids": merge_ids,
        }

=======
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
    @router.get("/api/whmcs/tickets/{ticket_id}")
    async def get_ticket_detail(ticket_id: int, sess: Dict = Depends(require_session)):
        data = await _call_whmcs("GetTicket", {"ticketid": ticket_id})
        replies = _as_list((data.get("replies") or {}).get("reply"))
        notes = _as_list((data.get("notes") or {}).get("note"))
        return {
            "id": data.get("ticketid"),
            "tid": data.get("tid"),
            "subject": data.get("subject"),
            "status": data.get("status"),
            "priority": data.get("priority"),
            "deptid": data.get("deptid"),
            "deptname": data.get("deptname"),
            "name": data.get("name"),
            "email": data.get("email"),
            "userid": data.get("userid"),
            "date": data.get("date"),
            "replies": replies,
            "notes": notes
        }

    @router.post("/api/whmcs/tickets/{ticket_id}/reply")
    async def reply_to_ticket(ticket_id: int, req: TicketReplyPayload, sess: Dict = Depends(require_session)):
        cfg = _get_cfg()
        admin_name = cfg.get("admin_user") or sess["username"]
        await _call_whmcs("AddTicketReply", {
            "ticketid": ticket_id,
            "message": req.message.strip(),
            "adminusername": admin_name,
            "status": req.status or "Answered"
        })
        return {"status": "replied"}

    @router.post("/api/whmcs/tickets/{ticket_id}/note")
    async def add_ticket_note(ticket_id: int, req: TicketNotePayload, sess: Dict = Depends(require_session)):
        await _call_whmcs("AddTicketNote", {
            "ticketid": ticket_id,
            "message": req.message.strip()
        })
        return {"status": "noted"}

    @router.post("/api/whmcs/tickets/{ticket_id}/status")
    async def update_ticket_status(ticket_id: int, req: TicketStatusPayload, sess: Dict = Depends(require_session)):
        await _call_whmcs("UpdateTicket", {"ticketid": ticket_id, "status": req.status})
        return {"status": "updated"}

    @router.put("/api/whmcs/tickets/{ticket_id}")
    async def update_ticket_details(ticket_id: int, req: TicketUpdatePayload, sess: Dict = Depends(require_session)):
        params: Dict[str, Any] = {"ticketid": ticket_id}
        if req.status:
            params["status"] = req.status
        if req.priority:
            params["priority"] = req.priority
        if req.deptid:
            params["deptid"] = req.deptid
        if req.subject and req.subject.strip():
            params["subject"] = req.subject.strip()
        await _call_whmcs("UpdateTicket", params)
        return {"status": "updated"}

    @router.delete("/api/whmcs/tickets/{ticket_id}")
    async def delete_ticket(ticket_id: int, sess: Dict = Depends(require_session)):
        await _call_whmcs("DeleteTicket", {"ticketid": ticket_id})
        return {"status": "deleted"}

    @router.post("/api/whmcs/tickets/create")
    async def create_ticket(req: TicketCreatePayload, sess: Dict = Depends(require_session)):
        params: Dict[str, Any] = {
            "deptid": req.deptid,
            "subject": req.subject.strip(),
            "message": req.message.strip(),
            "priority": req.priority or "Medium",
        }
        if req.clientid:
            params["clientid"] = req.clientid
        else:
            if not req.name or not req.email:
                raise HTTPException(status_code=400, detail="Provide either a Client ID or both Name and Email.")
            params["name"] = req.name.strip()
            params["email"] = req.email.strip()

        data = await _call_whmcs("OpenTicket", params)
        return {"status": "created", "id": data.get("id"), "tid": data.get("tid")}

    @router.get("/api/whmcs/orders")
    async def list_orders(status: str = "Pending", sess: Dict = Depends(require_session)):
        data = await _call_whmcs("GetOrders", {"status": status, "limitnum": 50})
        orders = _as_list((data.get("orders") or {}).get("order"))
        return {"orders": orders}

    @router.get("/api/whmcs/invoices")
    async def list_invoices(status: str = "Unpaid", sess: Dict = Depends(require_session)):
        data = await _call_whmcs("GetInvoices", {"status": status, "limitnum": 50})
        invoices = _as_list((data.get("invoices") or {}).get("invoice"))
        return {"invoices": invoices}

    @router.get("/api/whmcs/clients")
    async def list_clients(search: str = "", sess: Dict = Depends(require_session)):
        params: Dict[str, Any] = {"limitnum": 50}
        if search.strip():
            params["search"] = search.strip()
        data = await _call_whmcs("GetClients", params)
        clients = _as_list((data.get("clients") or {}).get("client"))
        return {"clients": clients}

    app.include_router(router)
