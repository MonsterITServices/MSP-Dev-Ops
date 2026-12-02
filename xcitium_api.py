import time
import asyncio
import httpx
from typing import Dict, Any, List, Optional
from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel

router = APIRouter()


class XcitiumConfigPayload(BaseModel):
    api_token: Optional[str] = ""
    api_host: str = "cmdm"
    portal_url: Optional[str] = "https://one.comodo.com"


class XcitiumDevicesActionPayload(BaseModel):
    device_ids: List[int]
    action: int = 2


class XcitiumGroupActionPayload(BaseModel):
    group_id: int
    action: int = 2


class XcitiumRebootPayload(BaseModel):
    device_ids: List[int]
    reboot_type: int = 2
    timeout: int = 300
    message: str = "Your device will reboot in 5 minutes because it is required by your administrator."


class XcitiumRunProcedurePayload(BaseModel):
    procedure_id: int
    device_ids: List[int]
    procedure_type: int = 1


class XcitiumInstallPatchesPayload(BaseModel):
    patch_ids: List[str]
    force: bool = True


class XcitiumInstall3rdPartyPayload(BaseModel):
    software_ids: List[str]


def _unwrap_i(payload: Any) -> Any:
    if isinstance(payload, dict) and "$I" in payload:
        return payload["$I"]
    return payload


def _extract_rows(unwrapped: Any) -> List[Dict[str, Any]]:
    if isinstance(unwrapped, dict):
        for k in ("data", "items", "devices", "list", "rows"):
            if isinstance(unwrapped.get(k), list):
                return unwrapped[k]
    if isinstance(unwrapped, list):
        return unwrapped
    return []


def register_xcitium(app, get_db, require_session):
    overview_cache: Dict[str, Any] = {"ts": 0.0, "data": None}
    OVERVIEW_TTL = 45.0

    def _ensure_table():
        conn = get_db()
        try:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS xcitium_config (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    api_token TEXT DEFAULT '',
                    api_host TEXT DEFAULT 'cmdm',
                    portal_url TEXT DEFAULT 'https://one.comodo.com'
                )
            """)
            conn.execute("INSERT OR IGNORE INTO xcitium_config (id) VALUES (1)")
            conn.commit()
        finally:
            conn.close()

    _ensure_table()

    def _get_cfg() -> Dict[str, str]:
        conn = get_db()
        try:
            row = conn.execute("SELECT * FROM xcitium_config WHERE id=1").fetchone()
            return dict(row) if row else {"api_token": "", "api_host": "cmdm", "portal_url": "https://one.comodo.com"}
        finally:
            conn.close()

    def _headers(token: str) -> Dict[str, str]:
        return {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Authorization": f"CONESSO {token}",
            "X-Requested-With": "XMLHttpRequest",
        }

    def _base_url(api_host: str) -> str:
        host = (api_host or "cmdm").strip()
        return f"https://api-gw.{host}.comodo.com/api/v2/itsm"

    async def _post_search(client: httpx.AsyncClient, url: str, headers: Dict[str, str], body: Dict[str, Any]) -> List[Dict[str, Any]]:
        try:
            r = await client.post(url, headers=headers, json=body)
            if r.status_code == 200:
                return _extract_rows(_unwrap_i(r.json()))
        except Exception:
            pass
        return []

    async def _post_search_all(
        client: httpx.AsyncClient,
        url: str,
        headers: Dict[str, str],
        columns: Optional[List[str]] = None,
        page_size: int = 50,
        max_pages: int = 10
    ) -> List[Dict[str, Any]]:
        all_rows: List[Dict[str, Any]] = []
        for page in range(max_pages):
            body: Dict[str, Any] = {"$S": {"pagination": {"limit": page_size, "offset": page * page_size}}}
            if columns:
                body["$O"] = {"columns": columns}
            rows = await _post_search(client, url, headers, body)
            if not rows:
                break
            all_rows.extend(rows)
            if len(rows) < page_size:
                break
        return all_rows

    @router.get("/api/xcitium/config")
    async def get_xcitium_config(sess: Dict = Depends(require_session)):
        cfg = _get_cfg()
        return {
            "configured": bool((cfg.get("api_token") or "").strip()),
            "api_host": cfg.get("api_host") or "cmdm",
            "portal_url": cfg.get("portal_url") or "https://one.comodo.com"
        }

    @router.post("/api/xcitium/config")
    async def save_xcitium_config(req: XcitiumConfigPayload, sess: Dict = Depends(require_session)):
        cfg = _get_cfg()
        new_tok = req.api_token.strip() if req.api_token and req.api_token.strip() else (cfg.get("api_token") or "")
        if not new_tok:
            raise HTTPException(status_code=400, detail="Xcitium API Token cannot be empty.")
        conn = get_db()
        try:
            conn.execute(
                "UPDATE xcitium_config SET api_token=?, api_host=?, portal_url=? WHERE id=1",
                (new_tok, (req.api_host or "cmdm").strip(), (req.portal_url or "https://one.comodo.com").strip())
            )
            conn.commit()
        finally:
            conn.close()
        overview_cache["ts"] = 0.0
        overview_cache["data"] = None
        return {"status": "saved", "configured": True}

    @router.get("/api/xcitium/overview")
    async def get_xcitium_overview(refresh: int = 0, sess: Dict = Depends(require_session)):
        now = time.time()
        if not refresh and overview_cache["data"] is not None and (now - overview_cache["ts"]) < OVERVIEW_TTL:
            return overview_cache["data"]

        cfg = _get_cfg()
        token = (cfg.get("api_token") or "").strip()
        if not token:
            return {
                "configured": False,
                "portal_url": cfg.get("portal_url") or "https://one.comodo.com",
                "summary": {},
                "devices": [],
                "groups": [],
                "procedures": [],
                "error": None
            }

        base = _base_url(cfg.get("api_host") or "cmdm")
        headers = _headers(token)
        summary: Dict[str, Any] = {}
        error_msg: Optional[str] = None

        async with httpx.AsyncClient(timeout=25.0) as client:
            try:
                r_sum = await client.get(f"{base}/statistics/device/summary", headers=headers)
                if r_sum.status_code in (401, 403):
                    return {
                        "configured": True,
                        "portal_url": cfg.get("portal_url") or "https://one.comodo.com",
                        "summary": {},
                        "devices": [],
                        "groups": [],
                        "procedures": [],
                        "error": f"Xcitium API Token rejected (HTTP {r_sum.status_code}). Check token & EU/US host."
                    }
                if r_sum.status_code == 200:
                    unwrapped = _unwrap_i(r_sum.json())
                    if isinstance(unwrapped, dict):
                        summary = unwrapped.get("data") if isinstance(unwrapped.get("data"), dict) else unwrapped
                else:
                    error_msg = f"Summary HTTP {r_sum.status_code}: {r_sum.text[:180]}"
            except Exception as e:
                error_msg = f"Failed to reach Xcitium API: {str(e)}"

            if error_msg:
                return {
                    "configured": True,
                    "portal_url": cfg.get("portal_url") or "https://one.comodo.com",
                    "summary": {},
                    "devices": [],
                    "groups": [],
                    "procedures": [],
                    "error": error_msg
                }

            devices, groups, procedures = await asyncio.gather(
                _post_search_all(client, f"{base}/devices/search", headers, columns=None, page_size=50, max_pages=10),
                _post_search_all(
                    client, f"{base}/devices-groups/search", headers,
                    columns=["id", "name", "owner_id", "company_id", "type"], page_size=50, max_pages=5
                ),
                _post_search_all(
                    client, f"{base}/procedures/search", headers,
                    columns=["id", "name", "procedure_type", "status", "description"], page_size=50, max_pages=3
                ),
            )

        company_groups: Dict[str, List[str]] = {}
        for g in groups:
            cid = g.get("company_id")
            gname = g.get("name")
            if cid is not None and gname:
                company_groups.setdefault(str(cid), []).append(str(gname))

        for d in devices:
            comp = d.get("company")
            comp_id = None
            if isinstance(comp, dict):
                comp_name = (comp.get("name") or "").strip()
                comp_id = comp.get("id")
                if comp_name:
                    d["companyName"] = comp_name
            if not d.get("companyName"):
                d["companyName"] = "Default Customer"

            own = d.get("owner")
            if isinstance(own, dict):
                d["ownerName"] = own.get("username") or own.get("email") or f"Owner #{own.get('id', '')}"
            elif not d.get("ownerName"):
                oid = d.get("ownerId") or d.get("id_owner")
                d["ownerName"] = f"Owner #{oid}" if oid is not None else "Unassigned"

            if comp_id is not None and str(comp_id) in company_groups:
                d["resolvedGroups"] = company_groups[str(comp_id)]
            else:
                d["resolvedGroups"] = [d["companyName"]]

            if "is_online" in d:
                d["online"] = bool(d["is_online"])

        result = {
            "configured": True,
            "portal_url": cfg.get("portal_url") or "https://one.comodo.com",
            "summary": summary if isinstance(summary, dict) else {},
            "devices": devices,
            "groups": groups,
            "procedures": procedures,
            "error": None
        }
        overview_cache["ts"] = time.time()
        overview_cache["data"] = result
        return result

    @router.get("/api/xcitium/fleet-logs")
    async def get_xcitium_fleet_logs(sess: Dict = Depends(require_session)):
        cfg = _get_cfg()
        token = (cfg.get("api_token") or "").strip()
        if not token:
            raise HTTPException(status_code=400, detail="Xcitium API Token not configured.")
        base = _base_url(cfg.get("api_host") or "cmdm")
        headers = _headers(token)

        async with httpx.AsyncClient(timeout=20.0) as client:
            alerts, monitors = await asyncio.gather(
                _post_search(client, f"{base}/alerts/search", headers, {
                    "$O": {"columns": ["id", "name", "created_by_username", "created", "modified"]},
                    "$S": {"pagination": {"limit": 50, "offset": 0}}
                }),
                _post_search(client, f"{base}/monitors/search", headers, {
                    "$O": {"columns": ["id", "name", "type", "profile_count", "created_by", "modified"]},
                    "$S": {"pagination": {"limit": 50, "offset": 0}}
                }),
            )
        return {"alerts": alerts, "monitors": monitors}

    @router.get("/api/xcitium/devices/{device_id}/full")
    async def get_xcitium_device_full(device_id: int, sess: Dict = Depends(require_session)):
        cfg = _get_cfg()
        token = (cfg.get("api_token") or "").strip()
        if not token:
            raise HTTPException(status_code=400, detail="Xcitium API Token not configured.")

        base = _base_url(cfg.get("api_host") or "cmdm")
        headers = _headers(token)
        did = int(device_id)

        async def _get_dev_summary(client: httpx.AsyncClient) -> Dict[str, Any]:
            try:
                rs = await client.get(f"{base}/devices/{did}/summary", headers=headers)
                if rs.status_code == 200:
                    unw = _unwrap_i(rs.json())
                    if isinstance(unw, dict):
                        return unw.get("data") if isinstance(unw.get("data"), dict) else unw
            except Exception:
                pass
            return {}

        async with httpx.AsyncClient(timeout=25.0) as client:
            (
                dev_summary,
                os_patches,
                third_party,
                profiles,
                alert_logs,
                monitor_logs,
                script_logs,
                patch_logs,
                app_logs,
                discovery_logs,
            ) = await asyncio.gather(
                _get_dev_summary(client),
                _post_search(client, f"{base}/patches/patches-for-device/{did}", headers, {
                    "$O": {"columns": ["id", "title", "kb", "severity", "reboot", "classification", "cve"]},
                    "$S": {"pagination": {"limit": 50, "offset": 0}}
                }),
                _post_search(client, f"{base}/patches/third-party/software-inventory-results/{did}", headers, {
                    "$O": {"columns": ["id", "softwareId", "name", "vendor", "latestVersion", "latestVersionSeverity", "upgradable"]},
                    "$S": {"pagination": {"limit": 50, "offset": 0}}
                }),
                _post_search(client, f"{base}/profiles/association/devices/{did}/associated", headers, {
                    "$O": {"columns": ["id", "name"]},
                    "$S": {"pagination": {"limit": 30, "offset": 0}}
                }),
                _post_search(client, f"{base}/alerts/logs-by-device/{did}", headers, {
                    "$O": {"columns": ["alertId", "status", "origin", "hitCounters"]},
                    "$S": {"pagination": {"limit": 30, "offset": 0}}
                }),
                _post_search(client, f"{base}/monitors/logs-by-device/{did}", headers, {
                    "$O": {"columns": ["monitoring", "status", "hitCounters", "lastHitTime", "lastUpdateTime"]},
                    "$S": {"pagination": {"limit": 30, "offset": 0}}
                }),
                _post_search(client, f"{base}/procedures/logs-by-device/{did}", headers, {
                    "$O": {"columns": ["procedure", "startedAt", "finishedAt", "status", "launchType", "executionId"]},
                    "$S": {"pagination": {"limit": 25, "offset": 0}}
                }),
                _post_search(client, f"{base}/patches/logs-by-device/{did}", headers, {
                    "$O": {"columns": ["executionId", "status", "lastUpdate", "procedure", "totalPatchCount", "successPatchCount", "failPatchCount"]},
                    "$S": {"pagination": {"limit": 25, "offset": 0}}
                }),
                _post_search(client, f"{base}/applications/log/installations-by-device/{did}", headers, {
                    "$O": {"columns": ["procedure", "startedTime", "user", "status", "executionId"]},
                    "$S": {"pagination": {"limit": 20, "offset": 0}}
                }),
                _post_search(client, f"{base}/network-management/discovery/logs-by-device/{did}", headers, {
                    "$O": {"columns": ["id", "discovery", "discoveryStatus", "startedAt", "finishedAt", "discoveryType"]},
                    "$S": {"pagination": {"limit": 15, "offset": 0}}
                }),
            )

        return {
            "device_id": did,
            "summary": dev_summary,
            "os_patches": os_patches,
            "third_party": third_party,
            "profiles": profiles,
            "alert_logs": alert_logs,
            "monitor_logs": monitor_logs,
            "script_logs": script_logs,
            "patch_logs": patch_logs,
            "app_logs": app_logs,
            "discovery_logs": discovery_logs
        }

    @router.post("/api/xcitium/scan")
    async def trigger_xcitium_scan(req: XcitiumDevicesActionPayload, sess: Dict = Depends(require_session)):
        cfg = _get_cfg()
        token = (cfg.get("api_token") or "").strip()
        if not token:
            raise HTTPException(status_code=400, detail="Xcitium API Token not configured.")
        base = _base_url(cfg.get("api_host") or "cmdm")
        async with httpx.AsyncClient(timeout=20.0) as client:
            r = await client.post(
                f"{base}/security/manage/scan-actions-devices",
                headers=_headers(token),
                json={"$R": {"devices": req.device_ids, "action": req.action}}
            )
            if r.status_code not in (200, 201, 202, 204):
                raise HTTPException(status_code=r.status_code, detail=f"Scan failed ({r.status_code}): {r.text[:200]}")
        return {"status": "ok", "message": f"Security scan sent to {len(req.device_ids)} device(s)."}

    @router.post("/api/xcitium/scan-group")
    async def trigger_xcitium_group_scan(req: XcitiumGroupActionPayload, sess: Dict = Depends(require_session)):
        cfg = _get_cfg()
        token = (cfg.get("api_token") or "").strip()
        if not token:
            raise HTTPException(status_code=400, detail="Xcitium API Token not configured.")
        base = _base_url(cfg.get("api_host") or "cmdm")
        async with httpx.AsyncClient(timeout=20.0) as client:
            r = await client.post(
                f"{base}/security/manage/scan-actions-group-device",
                headers=_headers(token),
                json={"$R": {"device_group": int(req.group_id), "action": req.action}}
            )
            if r.status_code not in (200, 201, 202, 204):
                raise HTTPException(status_code=r.status_code, detail=f"Group scan failed ({r.status_code}): {r.text[:200]}")
        return {"status": "ok", "message": f"Group scan triggered for group #{req.group_id}."}

    @router.post("/api/xcitium/malware-action")
    async def trigger_xcitium_malware_action(req: XcitiumDevicesActionPayload, sess: Dict = Depends(require_session)):
        cfg = _get_cfg()
        token = (cfg.get("api_token") or "").strip()
        if not token:
            raise HTTPException(status_code=400, detail="Xcitium API Token not configured.")
        base = _base_url(cfg.get("api_host") or "cmdm")
        async with httpx.AsyncClient(timeout=20.0) as client:
            r = await client.post(
                f"{base}/security/manage/malware-actions-devices",
                headers=_headers(token),
                json={"$R": {"devices": req.device_ids, "action": req.action}}
            )
            if r.status_code not in (200, 201, 202, 204):
                raise HTTPException(status_code=r.status_code, detail=f"Malware action failed ({r.status_code}): {r.text[:200]}")
        return {"status": "ok", "message": f"Malware cleanup sent to {len(req.device_ids)} device(s)."}

    @router.post("/api/xcitium/update-av")
    async def trigger_xcitium_update_av(req: XcitiumDevicesActionPayload, sess: Dict = Depends(require_session)):
        cfg = _get_cfg()
        token = (cfg.get("api_token") or "").strip()
        if not token:
            raise HTTPException(status_code=400, detail="Xcitium API Token not configured.")
        base = _base_url(cfg.get("api_host") or "cmdm")
        async with httpx.AsyncClient(timeout=20.0) as client:
            r = await client.post(
                f"{base}/devices/update-devices-av-db",
                headers=_headers(token),
                json={"$R": {"devices": req.device_ids}}
            )
            if r.status_code not in (200, 201, 202, 204):
                raise HTTPException(status_code=r.status_code, detail=f"AV DB update failed ({r.status_code}): {r.text[:200]}")
        return {"status": "ok", "message": f"AV database update triggered on {len(req.device_ids)} device(s)."}

    @router.post("/api/xcitium/reboot")
    async def trigger_xcitium_reboot(req: XcitiumRebootPayload, sess: Dict = Depends(require_session)):
        cfg = _get_cfg()
        token = (cfg.get("api_token") or "").strip()
        if not token:
            raise HTTPException(status_code=400, detail="Xcitium API Token not configured.")
        base = _base_url(cfg.get("api_host") or "cmdm")
        payload = {
            "$R": {
                "deviceIds": req.device_ids,
                "reboot": {"type": req.reboot_type, "timeout": req.timeout, "message": req.message}
            }
        }
        async with httpx.AsyncClient(timeout=20.0) as client:
            r = await client.post(f"{base}/devices/reboot", headers=_headers(token), json=payload)
            if r.status_code not in (200, 201, 202, 204):
                raise HTTPException(status_code=r.status_code, detail=f"Reboot failed ({r.status_code}): {r.text[:200]}")
        return {"status": "ok", "message": f"Reboot command sent to {len(req.device_ids)} device(s)."}

    @router.post("/api/xcitium/procedures/run")
    async def run_xcitium_procedure(req: XcitiumRunProcedurePayload, sess: Dict = Depends(require_session)):
        cfg = _get_cfg()
        token = (cfg.get("api_token") or "").strip()
        if not token:
            raise HTTPException(status_code=400, detail="Xcitium API Token not configured.")
        base = _base_url(cfg.get("api_host") or "cmdm")
        payload = {
            "$R": {
                "target": 2,
                "deviceIds": req.device_ids,
                "userType": 1,
                "procedureType": req.procedure_type,
                "parameters": []
            }
        }
        async with httpx.AsyncClient(timeout=20.0) as client:
            r = await client.put(f"{base}/procedures/run/{int(req.procedure_id)}", headers=_headers(token), json=payload)
            if r.status_code not in (200, 201, 202, 204):
                raise HTTPException(status_code=r.status_code, detail=f"Procedure run failed ({r.status_code}): {r.text[:200]}")
        return {"status": "ok", "message": f"Procedure #{req.procedure_id} queued on {len(req.device_ids)} device(s)."}

    @router.post("/api/xcitium/devices/{device_id}/install-patches")
    async def install_xcitium_os_patches(device_id: int, req: XcitiumInstallPatchesPayload, sess: Dict = Depends(require_session)):
        cfg = _get_cfg()
        token = (cfg.get("api_token") or "").strip()
        if not token:
            raise HTTPException(status_code=400, detail="Xcitium API Token not configured.")
        base = _base_url(cfg.get("api_host") or "cmdm")
        async with httpx.AsyncClient(timeout=20.0) as client:
            r = await client.post(
                f"{base}/patches/install-patches/{int(device_id)}",
                headers=_headers(token),
                json={"$R": {"patchIds": req.patch_ids, "force": req.force}}
            )
            if r.status_code not in (200, 201, 202, 204):
                raise HTTPException(status_code=r.status_code, detail=f"Patch install failed ({r.status_code}): {r.text[:200]}")
        return {"status": "ok", "message": f"Queued {len(req.patch_ids)} OS patch(es) for installation."}

    @router.post("/api/xcitium/devices/{device_id}/install-3rd-party")
    async def install_xcitium_3rd_party(device_id: int, req: XcitiumInstall3rdPartyPayload, sess: Dict = Depends(require_session)):
        cfg = _get_cfg()
        token = (cfg.get("api_token") or "").strip()
        if not token:
            raise HTTPException(status_code=400, detail="Xcitium API Token not configured.")
        base = _base_url(cfg.get("api_host") or "cmdm")
        async with httpx.AsyncClient(timeout=20.0) as client:
            r = await client.post(
                f"{base}/patches/third-party/device-install-latest-version/{int(device_id)}",
                headers=_headers(token),
                json={"$R": {"softwareIds": req.software_ids}}
            )
            if r.status_code not in (200, 201, 202, 204):
                raise HTTPException(status_code=r.status_code, detail=f"3rd-party update failed ({r.status_code}): {r.text[:200]}")
        return {"status": "ok", "message": f"Queued {len(req.software_ids)} 3rd-party app update(s)."}

    app.include_router(router)
