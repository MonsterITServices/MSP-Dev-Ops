<<<<<<< HEAD
import time
import asyncio
import httpx
from typing import Dict, Any, List, Optional, Tuple
=======
import asyncio
import httpx
from typing import Dict, Any, List, Optional
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel

UNIFI_BASE = "https://api.ui.com"
<<<<<<< HEAD
DEFAULT_OMADA_BASE = "https://euw1-omada-northbound.tplinkcloud.com"
DEFAULT_OMADA_PORTAL = "https://omada.tplinkcloud.com"

=======
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
router = APIRouter()


class UnifiConfigPayload(BaseModel):
    api_key: str


<<<<<<< HEAD
class OmadaControllerPayload(BaseModel):
    label: str
    controller_mode: str = "cloud_account"  # 'cloud_account' | 'organization'
    base_url: str = DEFAULT_OMADA_BASE
    omadac_id: Optional[str] = ""
    client_id: Optional[str] = ""
    client_secret: Optional[str] = ""
    api_key: Optional[str] = ""
    portal_url: Optional[str] = DEFAULT_OMADA_PORTAL
    verify_ssl: bool = True


def register_unifi(app, get_db, require_session):
    omada_token_cache: Dict[int, Dict[str, Any]] = {}
    overview_cache: Dict[str, Any] = {"ts": 0.0, "data": None}
    metrics_cache: Dict[str, Any] = {"ts": 0.0, "data": None}
    CACHE_TTL = 45.0

    def _invalidate_caches():
        overview_cache["ts"] = 0.0
        overview_cache["data"] = None
        metrics_cache["ts"] = 0.0
        metrics_cache["data"] = None

    def _ensure_tables():
        conn = get_db()
        try:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS unifi_config (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    api_key TEXT DEFAULT ''
                )
            """)
            conn.execute("INSERT OR IGNORE INTO unifi_config (id) VALUES (1)")

            conn.execute("""
                CREATE TABLE IF NOT EXISTS omada_controllers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    label TEXT NOT NULL,
                    controller_mode TEXT DEFAULT 'organization',
                    base_url TEXT NOT NULL,
                    omadac_id TEXT DEFAULT '',
                    client_id TEXT DEFAULT '',
                    client_secret TEXT DEFAULT '',
                    api_key TEXT DEFAULT '',
                    portal_url TEXT DEFAULT 'https://omada.tplinkcloud.com',
                    verify_ssl INTEGER DEFAULT 1
                )
            """)
            cols = [r["name"] for r in conn.execute("PRAGMA table_info(omada_controllers)").fetchall()]
            if "controller_mode" not in cols:
                conn.execute("ALTER TABLE omada_controllers ADD COLUMN controller_mode TEXT DEFAULT 'organization'")
            conn.commit()
        finally:
            conn.close()

    _ensure_tables()

    def _get_unifi_api_key() -> str:
        conn = get_db()
        try:
            row = conn.execute("SELECT api_key FROM unifi_config WHERE id=1").fetchone()
            return (row["api_key"] or "").strip() if row else ""
        finally:
            conn.close()

    def _get_omada_controllers() -> List[Dict[str, Any]]:
        conn = get_db()
        try:
            rows = conn.execute("SELECT * FROM omada_controllers ORDER BY label ASC, id ASC").fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    # --- UBIQUITI UNIFI HELPERS ---
    async def _fetch_unifi_pages(client: httpx.AsyncClient, path: str, api_key: str) -> List[Dict[str, Any]]:
=======
def register_unifi(app, get_db, require_session):
    def _ensure_table():
        conn = get_db()
        conn.execute("""
            CREATE TABLE IF NOT EXISTS unifi_config (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                api_key TEXT DEFAULT ''
            )
        """)
        conn.execute("INSERT OR IGNORE INTO unifi_config (id) VALUES (1)")
        conn.commit()
        conn.close()

    _ensure_table()

    def _get_api_key() -> str:
        conn = get_db()
        row = conn.execute("SELECT api_key FROM unifi_config WHERE id=1").fetchone()
        conn.close()
        return (row["api_key"] or "").strip() if row else ""

    async def _fetch_all_pages(client: httpx.AsyncClient, path: str, api_key: str) -> List[Dict[str, Any]]:
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
        headers = {"X-API-KEY": api_key, "Accept": "application/json"}
        items: List[Dict[str, Any]] = []
        next_token: Optional[str] = None

        for _ in range(10):
            params: Dict[str, Any] = {"pageSize": 200}
            if next_token:
                params["nextToken"] = next_token

            r = await client.get(f"{UNIFI_BASE}{path}", headers=headers, params=params)
            if r.status_code in (401, 403):
                raise HTTPException(status_code=r.status_code, detail="UniFi API Key rejected (401/403). Verify your Site Manager API key.")
            if r.status_code != 200:
                raise HTTPException(status_code=r.status_code, detail=f"UniFi API error on {path}: HTTP {r.status_code}")

            payload = r.json()
            data = payload.get("data") or []
            if isinstance(data, list):
                items.extend(data)

            next_token = payload.get("nextToken")
            if not next_token:
                break

        return items

<<<<<<< HEAD
    async def _collect_unifi_data(api_key: str) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]], int]:
        async with httpx.AsyncClient(timeout=20.0) as client:
            raw_hosts, raw_sites, raw_dev_groups = await asyncio.gather(
                _fetch_unifi_pages(client, "/v1/hosts", api_key),
                _fetch_unifi_pages(client, "/v1/sites", api_key),
                _fetch_unifi_pages(client, "/v1/devices", api_key)
            )

        hosts: List[Dict[str, Any]] = []
        host_name_map: Dict[str, str] = {}

        for h in raw_hosts:
            hid = str(h.get("id") or "")
            reported = h.get("reportedState") or {}
            hw = reported.get("hardware") or {}
            name = reported.get("name") or h.get("type") or hid
            host_name_map[hid] = name
            state = str(reported.get("state") or "").lower()
            online = state in ("connected", "online", "ready") or bool(reported.get("ip"))

            hosts.append({
                "id": hid,
                "vendor": "unifi",
                "name": name,
                "model": hw.get("shortname") or hw.get("name") or h.get("type") or "Console",
                "ip": reported.get("ip") or h.get("ipAddress") or "-",
                "firmware": reported.get("version") or hw.get("firmwareVersion") or "-",
                "state": reported.get("state") or ("connected" if online else "offline"),
                "online": online,
                "owner": bool(h.get("owner")),
                "console_url": f"https://unifi.ui.com/consoles/{hid}" if hid else "https://unifi.ui.com"
            })

        sites: List[Dict[str, Any]] = []
        for s in raw_sites:
            meta = s.get("meta") or {}
            stats = s.get("statistics") or {}
            counts = stats.get("counts") or {}
            isp = stats.get("ispInfo") or {}
            hid = str(s.get("hostId") or "")
            sites.append({
                "id": str(s.get("siteId") or ""),
                "vendor": "unifi",
                "host_id": hid,
                "host_name": host_name_map.get(hid, hid),
                "name": meta.get("desc") or meta.get("name") or "Default",
                "isp": isp.get("name") or "-",
                "total_devices": counts.get("totalDevice", 0),
                "offline_devices": counts.get("offlineDevice", 0),
                "wifi_clients": counts.get("wifiClient", 0),
                "wired_clients": counts.get("wiredClient", 0),
                "critical_alerts": counts.get("criticalNotification", 0),
                "console_url": f"https://unifi.ui.com/consoles/{hid}" if hid else "https://unifi.ui.com"
            })

        devices: List[Dict[str, Any]] = []
        updates_available = 0
        for grp in raw_dev_groups:
            hid = str(grp.get("hostId") or "")
            hname = grp.get("hostName") or host_name_map.get(hid, hid)
            for d in (grp.get("devices") or []):
                fw_status = str(d.get("firmwareStatus") or "")
                has_update = fw_status.lower() == "updateavailable"
                if has_update:
                    updates_available += 1
                st = str(d.get("status") or "").lower()
                devices.append({
                    "id": str(d.get("id") or d.get("mac") or ""),
                    "vendor": "unifi",
                    "host_id": hid,
                    "host_name": hname,
                    "site_name": "",
                    "name": d.get("name") or d.get("model") or d.get("mac") or "Device",
                    "model": d.get("shortname") or d.get("model") or "-",
                    "product_line": d.get("productLine") or "network",
                    "ip": d.get("ip") or "-",
                    "mac": d.get("mac") or "-",
                    "version": d.get("version") or "-",
                    "firmware_status": fw_status,
                    "has_update": has_update,
                    "online": st == "online",
                    "status": d.get("status") or "unknown"
                })

        return hosts, sites, devices, updates_available

    # --- TP-LINK OMADA OPEN API HELPERS ---
    async def _get_omada_auth_header(client: httpx.AsyncClient, ctrl: Dict[str, Any], force_refresh: bool = False) -> Dict[str, str]:
        api_key = (ctrl.get("api_key") or "").strip()
        if api_key:
            return {"Authorization": f"Bearer {api_key}", "Accept": "application/json"}

        cid = int(ctrl["id"])
        now = time.time()
        cached = omada_token_cache.get(cid)
        if not force_refresh and cached and cached.get("exp", 0) > (now + 60):
            return {"Authorization": f"AccessToken={cached['token']}", "Accept": "application/json"}

        base = (ctrl.get("base_url") or DEFAULT_OMADA_BASE).strip().rstrip("/")
        mode = (ctrl.get("controller_mode") or "organization").strip()
        omadac_id = (ctrl.get("omadac_id") or "").strip()
        client_id = (ctrl.get("client_id") or "").strip()
        client_secret = (ctrl.get("client_secret") or "").strip()

        if not client_id or not client_secret:
            raise ValueError("Missing Client ID or Client Secret (or use a Static API Key).")

        token_payload: Dict[str, Any] = {
            "client_id": client_id,
            "client_secret": client_secret,
        }
        if mode != "cloud_account":
            if not omadac_id:
                raise ValueError("Missing Omada ID for Single Controller mode.")
            token_payload["omadacId"] = omadac_id

        r = await client.post(
            f"{base}/openapi/authorize/token",
            params={"grant_type": "client_credentials"},
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            json=token_payload
        )
        if r.status_code != 200:
            raise ValueError(f"Token HTTP {r.status_code}: {r.text[:160]}")

        body = r.json()
        err_code = body.get("errorCode", -1)
        if err_code != 0:
            msg = body.get("msg") or "Unauthorized"
            if err_code == -7131:
                raise ValueError("-7131: Controller ID not on Cloud (use Cloud Account API Key or reachable on-prem URL)")
            raise ValueError(f"Omada Auth Error {err_code}: {msg}")

        res_obj = body.get("result") or {}
        token = str(res_obj.get("accessToken") or "").strip()
        expires_in = int(res_obj.get("expiresIn") or 7200)
        if not token:
            raise ValueError("Omada did not return an accessToken.")

        omada_token_cache[cid] = {"token": token, "exp": now + expires_in}
        return {"Authorization": f"AccessToken={token}", "Accept": "application/json"}

    async def _fetch_omada_url_pages(client: httpx.AsyncClient, ctrl: Dict[str, Any], full_url: str) -> List[Dict[str, Any]]:
        headers = await _get_omada_auth_header(client, ctrl, force_refresh=False)
        items: List[Dict[str, Any]] = []

        for page in range(1, 11):
            r = await client.get(full_url, headers=headers, params={"page": page, "pageSize": 100})
            if r.status_code == 401 and not (ctrl.get("api_key") or "").strip():
                headers = await _get_omada_auth_header(client, ctrl, force_refresh=True)
                r = await client.get(full_url, headers=headers, params={"page": page, "pageSize": 100})
            if r.status_code != 200:
                raise ValueError(f"HTTP {r.status_code} on {full_url}")

            payload = r.json()
            err_code = payload.get("errorCode", 0)
            if err_code in (-44112, -44113) and not (ctrl.get("api_key") or "").strip():
                headers = await _get_omada_auth_header(client, ctrl, force_refresh=True)
                r = await client.get(full_url, headers=headers, params={"page": page, "pageSize": 100})
                payload = r.json()
                err_code = payload.get("errorCode", 0)

            if err_code != 0:
                raise ValueError(f"Omada error {err_code}: {payload.get('msg') or ''}")

            result = payload.get("result") or {}
            if isinstance(result, list):
                items.extend(result)
                break

            page_data = result.get("data") or []
            if isinstance(page_data, list):
                items.extend(page_data)

            total_rows = int(result.get("totalRows") or len(items))
            if len(items) >= total_rows or len(page_data) < 100:
                break

        return items

    async def _collect_omada_org_sites_and_devices(
        client: httpx.AsyncClient,
        ctrl: Dict[str, Any],
        api_prefix: str,
        host_id: str,
        label: str,
        model_label: str,
        portal_url: str
    ) -> Tuple[Dict[str, Any], List[Dict[str, Any]], List[Dict[str, Any]], int]:
        sites_out: List[Dict[str, Any]] = []
        devices_out: List[Dict[str, Any]] = []
        updates_available = 0

        raw_sites = await _fetch_omada_url_pages(client, ctrl, f"{api_prefix}/sites")

        async def _load_site_devs(s_obj: Dict[str, Any]):
            sid = str(s_obj.get("siteId") or s_obj.get("id") or "")
            if not sid:
                return s_obj, []
            try:
                devs = await _fetch_omada_url_pages(client, ctrl, f"{api_prefix}/sites/{sid}/devices")
                return s_obj, devs
            except Exception:
                return s_obj, []

        site_results = await asyncio.gather(*[_load_site_devs(s) for s in raw_sites])

        first_gw_ip = "-"
        for s_obj, raw_devs in site_results:
            sid = str(s_obj.get("siteId") or s_obj.get("id") or "")
            sname = str(s_obj.get("name") or "Default").strip()
            offline_cnt = 0
            wifi_clients = 0
            wired_clients = 0
            site_wan_ip = "-"

            for d in raw_devs:
                if not isinstance(d, dict):
                    continue
                status_cat = d.get("statusCategory")
                status_num = d.get("status")
                online = (
                    status_cat == 1
                    or status_num == 14
                    or str(status_num or "").lower() in ("connected", "online")
                )
                if not online:
                    offline_cnt += 1

                has_update = bool(d.get("needUpgrade"))
                if has_update:
                    updates_available += 1

                dtype = str(d.get("type") or "network").lower()
                c_num = int(d.get("clientNum") or 0)
                if dtype == "ap":
                    wifi_clients += c_num
                else:
                    wired_clients += c_num

                dev_ip = str(d.get("ip") or d.get("publicIp") or "-").strip() or "-"
                if dtype == "gateway" and dev_ip != "-":
                    site_wan_ip = str(d.get("publicIp") or dev_ip)
                    if first_gw_ip == "-":
                        first_gw_ip = site_wan_ip

                devices_out.append({
                    "id": f"{host_id}_{d.get('mac') or d.get('deviceId') or ''}",
                    "vendor": "omada",
                    "host_id": host_id,
                    "host_name": label,
                    "site_name": sname,
                    "name": str(d.get("name") or d.get("model") or d.get("mac") or "Omada Device"),
                    "model": str(d.get("showModel") or d.get("model") or "-"),
                    "product_line": dtype,
                    "ip": dev_ip,
                    "mac": str(d.get("mac") or "-"),
                    "version": str(d.get("firmwareVersion") or d.get("version") or "-"),
                    "firmware_status": "updateAvailable" if has_update else "upToDate",
                    "has_update": has_update,
                    "online": online,
                    "status": "online" if online else "offline"
                })

            sites_out.append({
                "id": f"{host_id}_{sid}",
                "vendor": "omada",
                "host_id": host_id,
                "host_name": label,
                "name": sname,
                "isp": f"WAN: {site_wan_ip}" if site_wan_ip != "-" else (str(s_obj.get("region") or "Omada Site")),
                "total_devices": len(raw_devs),
                "offline_devices": offline_cnt,
                "wifi_clients": wifi_clients,
                "wired_clients": wired_clients,
                "critical_alerts": offline_cnt,
                "console_url": portal_url
            })

        host_entry = {
            "id": host_id,
            "vendor": "omada",
            "name": label,
            "model": model_label,
            "ip": first_gw_ip,
            "firmware": f"{len(sites_out)} site{'s' if len(sites_out) != 1 else ''}",
            "state": "connected",
            "online": True,
            "owner": True,
            "console_url": portal_url,
            "site_count": len(sites_out),
            "device_count": len(devices_out),
            "online_devices": sum(1 for d in devices_out if d["online"])
        }
        return host_entry, sites_out, devices_out, updates_available

    async def _collect_omada_entry(ctrl: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]], int]:
        cid = int(ctrl["id"])
        label = (ctrl.get("label") or f"Omada #{cid}").strip()
        mode = (ctrl.get("controller_mode") or "organization").strip()
        base = (ctrl.get("base_url") or DEFAULT_OMADA_BASE).strip().rstrip("/")
        portal_url = (ctrl.get("portal_url") or DEFAULT_OMADA_PORTAL).strip() or DEFAULT_OMADA_PORTAL
        verify_ssl = bool(ctrl.get("verify_ssl", 1))

        try:
            async with httpx.AsyncClient(timeout=20.0, verify=verify_ssl) as client:
                if mode == "cloud_account":
                    orgs = await _fetch_omada_url_pages(client, ctrl, f"{base}/v1/organizations")
                    if not orgs:
                        return [{
                            "id": f"omada_acct_{cid}",
                            "vendor": "omada",
                            "name": label,
                            "model": "Omada Cloud",
                            "ip": "-",
                            "firmware": "0 organizations",
                            "state": "connected (no orgs assigned to key)",
                            "online": True,
                            "owner": True,
                            "console_url": portal_url,
                            "site_count": 0,
                            "device_count": 0,
                            "online_devices": 0
                        }], [], [], 0

                    all_hosts: List[Dict[str, Any]] = []
                    all_sites: List[Dict[str, Any]] = []
                    all_devs: List[Dict[str, Any]] = []
                    total_upd = 0

                    async def _process_org(org: Dict[str, Any]):
                        org_name = str(org.get("name") or org.get("orgName") or org.get("omadacId") or "Omada Org").strip()
                        omadac_id = str(org.get("omadacId") or "").strip()
                        dev_id = str(org.get("deviceId") or "").strip()
                        srv_host = str(org.get("serverHost") or base).strip().rstrip("/")
                        if srv_host and not srv_host.startswith("http"):
                            srv_host = f"https://{srv_host}"
                        is_online = org.get("online", True)
                        org_host_id = f"omada_{cid}_{omadac_id or dev_id}"
                        model_lbl = "Omada On-Prem" if dev_id else "Omada Cloud"

                        if not is_online:
                            return {
                                "id": org_host_id,
                                "vendor": "omada",
                                "name": org_name,
                                "model": model_lbl,
                                "ip": "-",
                                "firmware": "Offline",
                                "state": "offline",
                                "online": False,
                                "owner": True,
                                "console_url": portal_url,
                                "site_count": 0,
                                "device_count": 0,
                                "online_devices": 0
                            }, [], [], 0

                        if dev_id:
                            prefix = f"{srv_host}/v1/cloudaccess/{dev_id}/openapi/v1/{omadac_id}"
                        else:
                            prefix = f"{srv_host}/openapi/v1/{omadac_id}"

                        try:
                            return await _collect_omada_org_sites_and_devices(
                                client, ctrl, prefix, org_host_id, org_name, model_lbl, portal_url
                            )
                        except Exception as oe:
                            return {
                                "id": org_host_id,
                                "vendor": "omada",
                                "name": org_name,
                                "model": model_lbl,
                                "ip": "-",
                                "firmware": "API Error",
                                "state": f"error: {str(oe)[:80]}",
                                "online": False,
                                "owner": True,
                                "console_url": portal_url,
                                "site_count": 0,
                                "device_count": 0,
                                "online_devices": 0
                            }, [], [], 0

                    org_results = await asyncio.gather(*[_process_org(o) for o in orgs])
                    for h_ent, s_list, d_list, u_cnt in org_results:
                        all_hosts.append(h_ent)
                        all_sites.extend(s_list)
                        all_devs.extend(d_list)
                        total_upd += u_cnt
                    return all_hosts, all_sites, all_devs, total_upd

                # Single controller / Organization mode
                omadac_id = (ctrl.get("omadac_id") or "").strip()
                prefix = f"{base}/openapi/v1/{omadac_id}"
                h_ent, s_list, d_list, u_cnt = await _collect_omada_org_sites_and_devices(
                    client, ctrl, prefix, f"omada_{cid}", label, "TP-Link Omada", portal_url
                )
                return [h_ent], s_list, d_list, u_cnt

        except Exception as e:
            return [{
                "id": f"omada_{cid}",
                "vendor": "omada",
                "name": label,
                "model": "TP-Link Omada",
                "ip": "-",
                "firmware": "API Error",
                "state": f"error: {str(e)[:90]}",
                "online": False,
                "owner": True,
                "console_url": portal_url,
                "site_count": 0,
                "device_count": 0,
                "online_devices": 0
            }], [], [], 0

    # --- UNIFI CONFIG ROUTES ---
    @router.get("/api/unifi/config")
    async def get_unifi_config(sess: Dict = Depends(require_session)):
        return {"configured": bool(_get_unifi_api_key())}
=======
    @router.get("/api/unifi/config")
    async def get_unifi_config(sess: Dict = Depends(require_session)):
        return {"configured": bool(_get_api_key())}
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a

    @router.post("/api/unifi/config")
    async def save_unifi_config(req: UnifiConfigPayload, sess: Dict = Depends(require_session)):
        key = req.api_key.strip()
        if not key:
            raise HTTPException(status_code=400, detail="API key cannot be empty.")
        conn = get_db()
<<<<<<< HEAD
        try:
            conn.execute("UPDATE unifi_config SET api_key=? WHERE id=1", (key,))
            conn.commit()
        finally:
            conn.close()
        _invalidate_caches()
        return {"status": "saved", "configured": True}

    # --- OMADA CONTROLLERS CRUD ROUTES ---
    @router.get("/api/omada/controllers")
    async def list_omada_controllers(sess: Dict = Depends(require_session)):
        rows = _get_omada_controllers()
        return {
            "controllers": [
                {
                    "id": r["id"],
                    "label": r["label"],
                    "controller_mode": r.get("controller_mode") or "organization",
                    "base_url": r["base_url"],
                    "omadac_id": r.get("omadac_id") or "",
                    "auth_mode": "api_key" if (r.get("api_key") or "").strip() else "oauth",
                    "client_id": r.get("client_id") or "",
                    "portal_url": r.get("portal_url") or DEFAULT_OMADA_PORTAL,
                    "verify_ssl": bool(r.get("verify_ssl", 1)),
                }
                for r in rows
            ]
        }

    @router.post("/api/omada/controllers")
    async def add_omada_controller(req: OmadaControllerPayload, sess: Dict = Depends(require_session)):
        label = (req.label or "").strip()
        mode = (req.controller_mode or "cloud_account").strip()
        if mode not in ("cloud_account", "organization"):
            mode = "cloud_account"
        base_url = (req.base_url or DEFAULT_OMADA_BASE).strip().rstrip("/")
        omadac_id = (req.omadac_id or "").strip()
        client_id = (req.client_id or "").strip()
        client_secret = (req.client_secret or "").strip()
        api_key = (req.api_key or "").strip()
        portal_url = (req.portal_url or DEFAULT_OMADA_PORTAL).strip() or DEFAULT_OMADA_PORTAL

        if not label:
            raise HTTPException(status_code=400, detail="Label is required.")
        if mode == "organization" and not omadac_id:
            raise HTTPException(status_code=400, detail="Omada ID is required for Single Controller mode.")
        if not api_key and (not client_id or not client_secret):
            raise HTTPException(status_code=400, detail="Provide either a Static API Key (AK-...) or Client ID + Client Secret.")

        conn = get_db()
        try:
            cur = conn.execute(
                """INSERT INTO omada_controllers
                   (label, controller_mode, base_url, omadac_id, client_id, client_secret, api_key, portal_url, verify_ssl)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (label, mode, base_url, omadac_id, client_id, client_secret, api_key, portal_url, 1 if req.verify_ssl else 0)
            )
            new_id = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        _invalidate_caches()
        return {"status": "saved", "id": new_id}

    @router.delete("/api/omada/controllers/{ctrl_id}")
    async def delete_omada_controller(ctrl_id: int, sess: Dict = Depends(require_session)):
        conn = get_db()
        try:
            conn.execute("DELETE FROM omada_controllers WHERE id=?", (ctrl_id,))
            conn.commit()
        finally:
            conn.close()
        omada_token_cache.pop(ctrl_id, None)
        _invalidate_caches()
        return {"status": "deleted"}

    # --- UNIFIED METRICS & OVERVIEW ---
    @router.get("/api/unifi/metrics")
    async def get_unifi_isp_metrics(refresh: int = 0, sess: Dict = Depends(require_session)):
        now = time.time()
        if not refresh and metrics_cache["data"] is not None and (now - metrics_cache["ts"]) < CACHE_TTL:
            return metrics_cache["data"]

        api_key = _get_unifi_api_key()
=======
        conn.execute("UPDATE unifi_config SET api_key=? WHERE id=1", (key,))
        conn.commit()
        conn.close()
        return {"status": "saved", "configured": True}

    @router.get("/api/unifi/metrics")
    async def get_unifi_isp_metrics(sess: Dict = Depends(require_session)):
        api_key = _get_api_key()
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
        if not api_key:
            return {"available": False, "by_host": {}, "by_site": {}}

        headers = {"X-API-KEY": api_key, "Accept": "application/json"}
        by_host: Dict[str, List[Dict[str, Any]]] = {}
        by_site: Dict[str, List[Dict[str, Any]]] = {}

        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                r = await client.get(
                    f"{UNIFI_BASE}/v1/isp-metrics/5m",
                    headers=headers,
                    params={"duration": "24h"}
                )
                if r.status_code != 200:
                    return {"available": False, "by_host": {}, "by_site": {}}

                raw_list = r.json().get("data") or []
                for entry in raw_list:
                    hid = str(entry.get("hostId") or "")
                    sid = str(entry.get("siteId") or "")
                    periods = entry.get("periods") or []
                    points: List[Dict[str, Any]] = []

<<<<<<< HEAD
=======
                    # Last 48 intervals = last 4 hours at 5-minute resolution
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
                    for p in periods[-48:]:
                        wan = (p.get("data") or {}).get("wan") or {}
                        avg_lat = wan.get("avgLatency")
                        max_lat = wan.get("maxLatency")
                        downtime = wan.get("downtime") or 0
                        uptime = wan.get("uptime")
                        pkt_loss = wan.get("packetLoss") or 0
                        dl_kbps = wan.get("download_kbps")
                        ul_kbps = wan.get("upload_kbps")

                        points.append({
                            "t": p.get("metricTime") or "",
                            "lat": round(float(avg_lat), 1) if avg_lat is not None else None,
                            "max_lat": round(float(max_lat), 1) if max_lat is not None else None,
                            "loss": round(float(pkt_loss), 1),
                            "down": int(downtime) > 0 or (uptime is not None and float(uptime) < 100),
                            "dl_mbps": round(float(dl_kbps) / 1000.0, 2) if dl_kbps is not None else 0.0,
                            "ul_mbps": round(float(ul_kbps) / 1000.0, 2) if ul_kbps is not None else 0.0,
                            "isp": wan.get("ispName") or ""
                        })

                    if points:
                        if hid:
                            by_host[hid] = points
                        if sid:
                            by_site[sid] = points
        except Exception:
            return {"available": False, "by_host": {}, "by_site": {}}

<<<<<<< HEAD
        result = {"available": True, "by_host": by_host, "by_site": by_site}
        metrics_cache["ts"] = time.time()
        metrics_cache["data"] = result
        return result

    @router.get("/api/unifi/overview")
    async def get_unifi_overview(refresh: int = 0, sess: Dict = Depends(require_session)):
        now = time.time()
        if not refresh and overview_cache["data"] is not None and (now - overview_cache["ts"]) < CACHE_TTL:
            return overview_cache["data"]

        unifi_key = _get_unifi_api_key()
        omada_ctrls = _get_omada_controllers()

        unifi_configured = bool(unifi_key)
        omada_configured = len(omada_ctrls) > 0

        if not unifi_configured and not omada_configured:
            return {
                "configured": False,
                "unifi_configured": False,
                "omada_configured": False,
=======
        return {"available": True, "by_host": by_host, "by_site": by_site}

    @router.get("/api/unifi/overview")
    async def get_unifi_overview(sess: Dict = Depends(require_session)):
        api_key = _get_api_key()
        if not api_key:
            return {
                "configured": False,
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
                "hosts": [],
                "sites": [],
                "devices": [],
                "stats": {
                    "total_hosts": 0,
                    "online_hosts": 0,
                    "total_sites": 0,
                    "total_devices": 0,
                    "online_devices": 0,
                    "updates_available": 0
                }
            }

<<<<<<< HEAD
        hosts: List[Dict[str, Any]] = []
        sites: List[Dict[str, Any]] = []
        devices: List[Dict[str, Any]] = []
        updates_available = 0

        tasks = []
        if unifi_configured:
            tasks.append(("unifi", _collect_unifi_data(unifi_key)))
        for ctrl in omada_ctrls:
            tasks.append(("omada", _collect_omada_entry(ctrl)))

        results = await asyncio.gather(*[t[1] for t in tasks], return_exceptions=True)

        for idx, res in enumerate(results):
            kind = tasks[idx][0]
            if isinstance(res, Exception):
                if kind == "unifi":
                    hosts.append({
                        "id": "unifi_error",
                        "vendor": "unifi",
                        "name": "Ubiquiti UniFi API",
                        "model": "Site Manager",
                        "ip": "-",
                        "firmware": "Error",
                        "state": str(res)[:80],
                        "online": False,
                        "owner": True,
                        "console_url": "https://unifi.ui.com"
                    })
                continue

            h_list, s_list, d_list, u_cnt = res
            hosts.extend(h_list)
            sites.extend(s_list)
            devices.extend(d_list)
            updates_available += u_cnt

        hosts.sort(key=lambda x: (not x["online"], x["name"].lower()))
        sites.sort(key=lambda x: (x["offline_devices"] == 0, x["host_name"].lower(), x["name"].lower()))
        devices.sort(key=lambda x: (not x["online"], x["host_name"].lower(), x["name"].lower()))

        result = {
            "configured": True,
            "unifi_configured": unifi_configured,
            "omada_configured": omada_configured,
=======
        async with httpx.AsyncClient(timeout=20.0) as client:
            raw_hosts, raw_sites, raw_dev_groups = await asyncio.gather(
                _fetch_all_pages(client, "/v1/hosts", api_key),
                _fetch_all_pages(client, "/v1/sites", api_key),
                _fetch_all_pages(client, "/v1/devices", api_key)
            )

        hosts: List[Dict[str, Any]] = []
        host_name_map: Dict[str, str] = {}

        for h in raw_hosts:
            hid = str(h.get("id") or "")
            reported = h.get("reportedState") or {}
            hw = reported.get("hardware") or {}
            name = reported.get("name") or h.get("type") or hid
            host_name_map[hid] = name
            state = str(reported.get("state") or "").lower()
            online = state in ("connected", "online", "ready") or bool(reported.get("ip"))

            hosts.append({
                "id": hid,
                "name": name,
                "model": hw.get("shortname") or hw.get("name") or h.get("type") or "Console",
                "ip": reported.get("ip") or h.get("ipAddress") or "-",
                "firmware": reported.get("version") or hw.get("firmwareVersion") or "-",
                "state": reported.get("state") or ("connected" if online else "offline"),
                "online": online,
                "owner": bool(h.get("owner")),
                "console_url": f"https://unifi.ui.com/consoles/{hid}" if hid else "https://unifi.ui.com"
            })

        sites: List[Dict[str, Any]] = []
        for s in raw_sites:
            meta = s.get("meta") or {}
            stats = s.get("statistics") or {}
            counts = stats.get("counts") or {}
            isp = stats.get("ispInfo") or {}
            hid = str(s.get("hostId") or "")
            sites.append({
                "id": str(s.get("siteId") or ""),
                "host_id": hid,
                "host_name": host_name_map.get(hid, hid),
                "name": meta.get("desc") or meta.get("name") or "Default",
                "isp": isp.get("name") or "-",
                "total_devices": counts.get("totalDevice", 0),
                "offline_devices": counts.get("offlineDevice", 0),
                "wifi_clients": counts.get("wifiClient", 0),
                "wired_clients": counts.get("wiredClient", 0),
                "critical_alerts": counts.get("criticalNotification", 0),
                "console_url": f"https://unifi.ui.com/consoles/{hid}" if hid else "https://unifi.ui.com"
            })

        devices: List[Dict[str, Any]] = []
        updates_available = 0
        for grp in raw_dev_groups:
            hid = str(grp.get("hostId") or "")
            hname = grp.get("hostName") or host_name_map.get(hid, hid)
            for d in (grp.get("devices") or []):
                fw_status = str(d.get("firmwareStatus") or "")
                has_update = fw_status.lower() == "updateavailable"
                if has_update:
                    updates_available += 1
                st = str(d.get("status") or "").lower()
                devices.append({
                    "id": str(d.get("id") or d.get("mac") or ""),
                    "host_id": hid,
                    "host_name": hname,
                    "name": d.get("name") or d.get("model") or d.get("mac") or "Device",
                    "model": d.get("shortname") or d.get("model") or "-",
                    "product_line": d.get("productLine") or "network",
                    "ip": d.get("ip") or "-",
                    "mac": d.get("mac") or "-",
                    "version": d.get("version") or "-",
                    "firmware_status": fw_status,
                    "has_update": has_update,
                    "online": st == "online",
                    "status": d.get("status") or "unknown"
                })

        devices.sort(key=lambda x: (not x["online"], x["host_name"].lower(), x["name"].lower()))

        return {
            "configured": True,
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
            "hosts": hosts,
            "sites": sites,
            "devices": devices,
            "stats": {
                "total_hosts": len(hosts),
                "online_hosts": sum(1 for h in hosts if h["online"]),
                "total_sites": len(sites),
                "total_devices": len(devices),
                "online_devices": sum(1 for d in devices if d["online"]),
                "updates_available": updates_available
            }
        }
<<<<<<< HEAD
        overview_cache["ts"] = time.time()
        overview_cache["data"] = result
        return result
=======
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a

    app.include_router(router)
