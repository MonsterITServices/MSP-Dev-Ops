import time
import asyncio
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional

import httpx
from fastapi import APIRouter, HTTPException, Depends

router = APIRouter()

SERVICES_CATALOG: List[Dict[str, Any]] = [
    {
        "slug": "bt",
        "name": "BT",
        "category": "UK Broadband",
        "probe_urls": ["https://www.bt.com", "https://my.bt.com"],
        "downdetector_url": "https://downdetector.co.uk/status/bt-british-telecom/",
        "official_url": "https://www.bt.com/help/service-status",
        "warn_ms": 1800,
    },
    {
        "slug": "virgin-media",
        "name": "Virgin Media",
        "category": "UK Broadband",
        "probe_urls": ["https://www.virginmedia.com"],
        "downdetector_url": "https://downdetector.co.uk/status/virgin-media/",
        "official_url": "https://www.virginmedia.com/help/service-status",
        "warn_ms": 1800,
    },
    {
        "slug": "virgin-business",
        "name": "Virgin Business",
        "category": "UK Business ISP",
        "probe_urls": ["https://www.virginmediabusiness.co.uk"],
        "downdetector_url": "https://downdetector.co.uk/status/virgin-media/",
        "official_url": "https://www.virginmediabusiness.co.uk/help-and-support/",
        "warn_ms": 1800,
    },
    {
        "slug": "talktalk",
        "name": "TalkTalk",
        "category": "UK Broadband",
        "probe_urls": ["https://www.talktalk.co.uk", "https://community.talktalk.co.uk"],
        "downdetector_url": "https://downdetector.co.uk/status/talktalk/",
        "official_url": "https://community.talktalk.co.uk/t5/Service-Status/bd-p/servicestatus",
        "warn_ms": 1800,
    },
    {
        "slug": "office365",
        "name": "Office 365",
        "category": "Cloud Suite",
        "probe_urls": ["https://login.microsoftonline.com", "https://portal.office.com"],
        "downdetector_url": "https://downdetector.co.uk/status/microsoft-365/",
        "official_url": "https://status.cloud.microsoft",
        "warn_ms": 1500,
    },
    {
        "slug": "google",
        "name": "Google",
        "category": "Search & Core",
        "probe_urls": ["https://www.google.co.uk", "https://accounts.google.com"],
        "downdetector_url": "https://downdetector.co.uk/status/google/",
        "official_url": "https://status.search.google.com/",
        "warn_ms": 1200,
    },
    {
        "slug": "google-workspace",
        "name": "Google Workspace",
        "category": "Cloud Suite",
        "probe_urls": ["https://mail.google.com", "https://drive.google.com"],
        "workspace_incidents_url": "https://www.google.com/appsstatus/dashboard/incidents.json",
        "downdetector_url": "https://downdetector.co.uk/status/gmail/",
        "official_url": "https://www.google.com/appsstatus/dashboard/",
        "warn_ms": 1500,
    },
    {
        "slug": "vodafone",
        "name": "Vodafone",
        "category": "UK Mobile & ISP",
        "probe_urls": ["https://www.vodafone.co.uk"],
        "downdetector_url": "https://downdetector.co.uk/status/vodafone/",
        "official_url": "https://www.vodafone.co.uk/network/status-checker",
        "warn_ms": 1800,
    },
    {
        "slug": "ee",
        "name": "EE",
        "category": "UK Mobile & ISP",
        "probe_urls": ["https://ee.co.uk"],
        "downdetector_url": "https://downdetector.co.uk/status/ee/",
        "official_url": "https://coverage.ee.co.uk/coverage/ee",
        "warn_ms": 1800,
    },
    {
        "slug": "o2",
        "name": "O2",
        "category": "UK Mobile",
        "probe_urls": ["https://www.o2.co.uk"],
        "downdetector_url": "https://downdetector.co.uk/status/o2/",
        "official_url": "https://status.o2.co.uk/",
        "warn_ms": 1800,
    },
]

CATALOG_MAP = {s["slug"]: s for s in SERVICES_CATALOG}

PROBE_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-GB,en;q=0.9",
}


def register_service_status(app, get_db, require_session):
    def _ensure_table():
        conn = get_db()
        try:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS service_status_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    slug TEXT NOT NULL,
                    ts INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    latency_ms INTEGER NOT NULL,
                    http_code INTEGER DEFAULT 0,
                    note TEXT DEFAULT ''
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_svc_status_slug_ts ON service_status_history(slug, ts)")
            conn.commit()
        finally:
            conn.close()

    _ensure_table()

    async def _check_workspace_incidents(client: httpx.AsyncClient, url: str) -> Optional[str]:
        try:
            r = await client.get(url, timeout=8.0)
            if r.status_code == 200:
                incidents = r.json()
                if isinstance(incidents, list):
                    active = [
                        inc for inc in incidents
                        if isinstance(inc, dict) and not inc.get("end")
                    ]
                    if active:
                        title = active[0].get("external_desc") or active[0].get("service_name") or "Active Workspace Incident"
                        return str(title)[:140]
        except Exception:
            pass
        return None

    async def _probe_one_service(client: httpx.AsyncClient, svc: Dict[str, Any]) -> Dict[str, Any]:
        slug = svc["slug"]
        urls = svc.get("probe_urls", [])
        best_latency = 0
        best_code = 0
        any_ok = False
        last_err = ""

        for u in urls:
            t0 = time.monotonic()
            try:
                r = await client.get(u, headers=PROBE_HEADERS, timeout=10.0)
                ms = max(1, int((time.monotonic() - t0) * 1000))
                # Any valid HTTP response < 500 (including 401/403 bot walls) proves edge reachability
                if r.status_code < 500:
                    any_ok = True
                    best_latency = ms if best_latency == 0 else min(best_latency, ms)
                    best_code = r.status_code
                    break
                else:
                    best_latency = ms
                    best_code = r.status_code
                    last_err = f"HTTP {r.status_code}"
            except Exception as e:
                best_latency = int((time.monotonic() - t0) * 1000)
                last_err = type(e).__name__

        incident_note = ""
        if svc.get("workspace_incidents_url"):
            inc = await _check_workspace_incidents(client, svc["workspace_incidents_url"])
            if inc:
                incident_note = inc

        if not any_ok:
            status = "outage"
            note = last_err or "Unreachable / Timeout"
        elif incident_note:
            status = "degraded"
            note = incident_note
        elif best_latency > int(svc.get("warn_ms", 1800)):
            status = "degraded"
            note = f"High latency ({best_latency} ms)"
        else:
            status = "operational"
            note = f"HTTP {best_code} ({best_latency} ms)"

        return {
            "slug": slug,
            "ts": int(time.time()),
            "status": status,
            "latency_ms": best_latency,
            "http_code": best_code,
            "note": note,
        }

    async def poll_services(slugs: Optional[List[str]] = None):
        targets = [s for s in SERVICES_CATALOG if not slugs or s["slug"] in slugs]
        if not targets:
            return

        async with httpx.AsyncClient(follow_redirects=True, verify=False) as client:
            results = await asyncio.gather(*(_probe_one_service(client, s) for s in targets))

        cutoff = int(time.time()) - 86400  # Keep rolling 24h
        conn = get_db()
        try:
            for res in results:
                conn.execute(
                    "INSERT INTO service_status_history (slug, ts, status, latency_ms, http_code, note) VALUES (?, ?, ?, ?, ?, ?)",
                    (res["slug"], res["ts"], res["status"], res["latency_ms"], res["http_code"], res["note"])
                )
            conn.execute("DELETE FROM service_status_history WHERE ts < ?", (cutoff,))
            conn.commit()
        finally:
            conn.close()

    async def _background_poller():
        await asyncio.sleep(5)
        while True:
            try:
                await poll_services()
            except Exception:
                pass
            await asyncio.sleep(300)  # Every 5 minutes

    app.add_event_handler("startup", lambda: asyncio.create_task(_background_poller()))

    @router.get("/api/service-status")
    async def get_service_status(sess: Dict = Depends(require_session)):
        conn = get_db()
        try:
            count_row = conn.execute("SELECT COUNT(*) as c FROM service_status_history").fetchone()
            total_rows = count_row["c"] if count_row else 0
        finally:
            conn.close()

        # If database has no samples yet, run an immediate probe so graphs appear right away
        if total_rows == 0:
            await poll_services()

        cutoff = int(time.time()) - 86400
        conn = get_db()
        try:
            rows = conn.execute(
                "SELECT slug, ts, status, latency_ms, http_code, note FROM service_status_history WHERE ts >= ? ORDER BY ts ASC",
                (cutoff,)
            ).fetchall()
        finally:
            conn.close()

        by_slug: Dict[str, List[Dict[str, Any]]] = {s["slug"]: [] for s in SERVICES_CATALOG}
        for r in rows:
            sl = r["slug"]
            if sl in by_slug:
                by_slug[sl].append(dict(r))

        services_out = []
        for svc in SERVICES_CATALOG:
            sl = svc["slug"]
            pts = by_slug.get(sl, [])
            latest = pts[-1] if pts else {"status": "unknown", "latency_ms": 0, "http_code": 0, "note": "Pending", "ts": 0}
            ok_pts = [p for p in pts if p["status"] == "operational"]
            uptime_pct = round((len(ok_pts) / len(pts)) * 100.0, 1) if pts else 100.0
            valid_lat = [p["latency_ms"] for p in pts if p["latency_ms"] > 0]
            avg_ms = int(sum(valid_lat) / len(valid_lat)) if valid_lat else 0

            # Downsample to max 48 bars for crisp visual graphs
            if len(pts) > 48:
                step = len(pts) / 48.0
                sampled = [pts[int(i * step)] for i in range(48)]
            else:
                sampled = pts

            services_out.append({
                "slug": sl,
                "name": svc["name"],
                "category": svc["category"],
                "downdetector_url": svc["downdetector_url"],
                "official_url": svc["official_url"],
                "status": latest["status"],
                "latency_ms": latest["latency_ms"],
                "http_code": latest["http_code"],
                "note": latest["note"],
                "last_ts": latest["ts"],
                "uptime_pct": uptime_pct,
                "avg_ms": avg_ms,
                "history": sampled,
            })

        return {"services": services_out}

    @router.post("/api/service-status/poll")
    async def trigger_service_status_poll(slug: Optional[str] = None, sess: Dict = Depends(require_session)):
        if slug and slug not in CATALOG_MAP:
            raise HTTPException(status_code=400, detail="Unknown service slug")
        await poll_services([slug] if slug else None)
        return {"status": "ok"}

    app.include_router(router)
