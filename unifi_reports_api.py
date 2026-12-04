import re
import hmac
import html
import json
import time
import asyncio
from datetime import datetime, timezone, timedelta
from typing import Dict, Any, List, Optional, Tuple

try:
    from zoneinfo import ZoneInfo
except Exception:
    ZoneInfo = None

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from branding_api import get_branding_dict

router = APIRouter()

UNIFI_BASE = "https://api.ui.com"
DAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
HOURLY_POLL_INTERVAL_SEC = 1800

DPI_CATEGORIES: Dict[int, str] = {
    0: "Instant Messaging",
    1: "P2P / File Sharing",
    3: "File Transfer",
    4: "Streaming Media",
    5: "Mail & Collaboration",
    6: "Voice over IP",
    7: "Database",
    8: "Gaming",
    9: "Network Management",
    10: "Remote Access",
    11: "VPN / Proxies & Tunnels",
    12: "Finance / Stock Market",
    13: "Web Browsing",
    14: "Security / OS Updates",
    15: "Web Messaging",
    17: "Business Apps",
    18: "Network Protocols",
    19: "Network Protocols",
    20: "Network Protocols",
    23: "Private Protocol",
    24: "Social Media",
    255: "Unidentified / Other",
}

DPI_APPS_FALLBACK: Dict[Tuple[int, int], str] = {
    (0, 1): "WhatsApp",
    (0, 6): "Telegram",
    (0, 20): "Apple iMessage / Push",
    (0, 29): "Snapchat",
    (0, 146): "Discord",
    (3, 1): "Web File Transfer",
    (4, 1): "YouTube",
    (4, 3): "Netflix",
    (4, 7): "Spotify",
    (4, 15): "iTunes / App Store",
    (4, 19): "YouTube",
    (4, 24): "Twitch",
    (4, 48): "Amazon Prime Video",
    (4, 65): "BBC iPlayer",
    (4, 96): "TikTok",
    (5, 1): "Microsoft 365 / Outlook",
    (5, 3): "Gmail",
    (5, 22): "Microsoft Teams",
    (5, 39): "Slack",
    (5, 57): "Zoom",
    (6, 1): "Apple FaceTime",
    (6, 13): "WhatsApp Voice/Video",
    (11, 1): "OpenVPN / VPN",
    (11, 14): "iCloud Private Relay / VPN",
    (13, 1): "HTTP",
    (13, 4): "SSL/TLS",
    (13, 47): "Google Services",
    (13, 118): "Apple / iCloud",
    (13, 142): "Cloudflare",
    (13, 242): "Microsoft.com / Azure",
    (13, 246): "Amazon / AWS",
    (14, 1): "Windows Update",
    (24, 1): "Facebook",
    (24, 4): "X (Twitter)",
    (24, 7): "LinkedIn",
    (24, 12): "Instagram",
    (24, 17): "Pinterest",
    (24, 20): "Reddit",
    (24, 49): "TikTok",
    (255, 65535): "Unidentified Traffic",
}

PS_COLLECTOR_TEMPLATE = r'''# Run in an Elevated Administrator PowerShell Window on an on-site Windows server (e.g. Hyper-V host)
# Collects hourly UniFi v2 Traffic Identification (application active times & download/upload per device)
# Prerequisite: Create a local "View Only" admin account on the UniFi gateway first.

$GatewayUrl    = "__GW_URL__"          # <-- Set to your local UniFi gateway IP/URL
$UniFiUser     = "__UF_USER__"         # <-- Local View-Only UniFi username
$UniFiPass     = "CHANGE_ME_PASSWORD"  # <-- Local View-Only UniFi password
$SiteRef       = "__SITE_REF__"
$PortalUrl     = "__PORTAL_URL__"
$AgentToken    = "__AGENT_TOKEN__"
$ReportId      = __REPORT_ID__
$InitialHours  = __BACKFILL_HOURS__

New-Item -ItemType Directory -Force -Path "C:\Scripts" | Out-Null

$ScriptBody = @'
param([int]$BackfillHours = 3)
$ErrorActionPreference = "Stop"

$GatewayUrl = "__GW_URL__"
$UniFiUser  = "__UF_USER__"
$UniFiPass  = "__UF_PASS__"
$SiteRef    = "__SITE_REF__"
$PortalUrl  = "__PORTAL_URL__"
$AgentToken = "__AGENT_TOKEN__"
$ReportId   = __REPORT_ID__

[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
if ($PSVersionTable.PSVersion.Major -lt 7) {
    if (-not ("TrustAllCertsPolicy" -as [type])) {
        add-type @"
using System.Net;
using System.Security.Cryptography.X509Certificates;
public class TrustAllCertsPolicy : ICertificatePolicy {
    public bool CheckValidationResult(ServicePoint sp, X509Certificate cert, WebRequest req, int problem) { return true; }
}
"@
    }
    [System.Net.ServicePointManager]::CertificatePolicy = New-Object TrustAllCertsPolicy
}

$IwrExtra = @{}
if ($PSVersionTable.PSVersion.Major -ge 7) { $IwrExtra["SkipCertificateCheck"] = $true }

function Connect-UniFiLocal {
    $LoginBody = @{ username = $UniFiUser; password = $UniFiPass; rememberMe = $true } | ConvertTo-Json
    $sess = $null
    $null = Invoke-RestMethod -Uri "$GatewayUrl/api/auth/login" -Method Post -Body $LoginBody -ContentType "application/json" -SessionVariable sess @IwrExtra
    return $sess
}

Write-Host "Logging into $GatewayUrl as $UniFiUser..."
$UfSess = Connect-UniFiLocal

# 1. Fetch active + known clients
$ClientsMap = @{}
try {
    $Known = Invoke-RestMethod -Uri "$GatewayUrl/proxy/network/api/s/$SiteRef/rest/user" -WebSession $UfSess @IwrExtra
    foreach ($u in @($Known.data)) {
        if ($u.mac) {
            $m = "$($u.mac)".ToLower()
            $uName = if ($u.name) { "$($u.name)" } elseif ($u.hostname) { "$($u.hostname)" } else { $m }
            $ClientsMap[$m] = @{
                mac = $m
                name = $uName
                hostname = "$($u.hostname)"
                oui = "$($u.oui)"
                ip = "$($u.fixed_ip)"
                essid = ""
                online = $false
                last_seen = [int64]($u.last_seen)
            }
        }
    }
} catch { Write-Warning "Known clients fetch warning: $($_.Exception.Message)" }

try {
    $Active = Invoke-RestMethod -Uri "$GatewayUrl/proxy/network/v2/api/site/$SiteRef/clients/active?includeTrafficUsage=true" -WebSession $UfSess @IwrExtra
    foreach ($c in @($Active)) {
        if ($c.mac) {
            $m = "$($c.mac)".ToLower()
            $cName = if ($c.display_name) { "$($c.display_name)" } elseif ($c.name) { "$($c.name)" } elseif ($c.hostname) { "$($c.hostname)" } else { $m }
            $cEssid = if ($c.essid) { "$($c.essid)" } elseif ($c.is_wired) { "Wired" } else { "" }
            $ClientsMap[$m] = @{
                mac = $m
                name = $cName
                hostname = "$($c.hostname)"
                oui = "$($c.oui)"
                ip = "$($c.ip)"
                essid = $cEssid
                online = $true
                last_seen = [int64][DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
            }
        }
    }
} catch { Write-Warning "Active clients fetch warning: $($_.Exception.Message)" }

Write-Host "Discovered $($ClientsMap.Count) client(s). Pulling $BackfillHours hour(s) of UniFi v2 traffic..."

# 2. Pull hourly UniFi v2 Traffic Identification slices and push every 6 hours
$NowSec = [int64][DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
$CurHour = [int64]([Math]::Floor($NowSec / 3600) * 3600)
$ClientsArr = @($ClientsMap.Values)
$ClientsSent = $false
$PushHeaders = @{ "X-Agent-Token" = $AgentToken; "Content-Type" = "application/json; charset=utf-8" }
$Batch = New-Object System.Collections.ArrayList
$OkHours = 0
$EmptyHours = 0
$ErrHours = 0
$TotalRowsPushed = 0

function Send-BatchNow([bool]$ForceClients) {
    $bArr = $Batch.ToArray()
    if ($bArr.Count -eq 0 -and -not $ForceClients) { return }
    $cSend = if (-not $script:ClientsSent) { $ClientsArr } else { @() }
    $Payload = @{
        report_id = $ReportId
        clients   = $cSend
        buckets   = $bArr
    } | ConvertTo-Json -Depth 7 -Compress
    $res = Invoke-RestMethod -Uri $PortalUrl -Method Post -Headers $PushHeaders -Body ([System.Text.Encoding]::UTF8.GetBytes($Payload))
    $script:ClientsSent = $true
    $script:TotalRowsPushed += [int]($res.traffic_rows_saved)
    $Batch.Clear()
    Write-Host "  Pushed batch -> $($res.traffic_rows_saved) app rows, $($res.clients_saved) clients (running total: $script:TotalRowsPushed rows)"
}

for ($i = 0; $i -lt $BackfillHours; $i++) {
    $hStart = $CurHour - ($i * 3600)
    $hEnd   = $hStart + 3600
    $url = "$GatewayUrl/proxy/network/v2/api/site/$SiteRef/traffic?start=$($hStart * 1000)&end=$($hEnd * 1000)&includeTrafficUsage=true&includeUnidentified=true"
    $resp = $null
    try {
        $resp = Invoke-RestMethod -Uri $url -WebSession $UfSess @IwrExtra
    } catch {
        # Re-authenticate once in case session expired mid-backfill
        try {
            $UfSess = Connect-UniFiLocal
            $resp = Invoke-RestMethod -Uri $url -WebSession $UfSess @IwrExtra
        } catch {
            $ErrHours++
            if ($ErrHours -le 5) { Write-Warning "Hour -$i failed: $($_.Exception.Message)" }
            continue
        }
    }

    $entries = New-Object System.Collections.ArrayList
    foreach ($cu in @($resp.client_usage_by_app)) {
        $mac = if ($cu.client -and $cu.client.mac) { "$($cu.client.mac)".ToLower() } elseif ($cu.mac) { "$($cu.mac)".ToLower() } else { "" }
        if (-not $mac) { continue }
        $cname = if ($cu.client -and $cu.client.display_name) { "$($cu.client.display_name)" } elseif ($cu.client -and $cu.client.name) { "$($cu.client.name)" } else { "" }
        foreach ($u in @($cu.usage_by_app)) {
            $rx = [int64]($u.bytes_received)
            $tx = [int64]($u.bytes_transmitted)
            $tot = if ($null -ne $u.total_bytes) { [int64]$u.total_bytes } else { $rx + $tx }
            $act = [int64]($u.activity_seconds)
            if ($tot -le 0 -and $act -le 0) { continue }
            [void]$entries.Add(@{
                mac = $mac
                client_name = $cname
                cat_id = [int]($u.category)
                app_id = [int]($u.application)
                rx_bytes = $rx
                tx_bytes = $tx
                total_bytes = $tot
                activity_seconds = $act
            })
        }
    }

    if ($entries.Count -gt 0) {
        $OkHours++
        [void]$Batch.Add(@{ bucket_ts = $hStart; entries = $entries.ToArray() })
    } else {
        $EmptyHours++
    }

    if ($Batch.Count -ge 6) {
        Send-BatchNow $false
    }
}

Send-BatchNow (-not $ClientsSent)
Write-Host "Done! Hours with data: $OkHours | Empty hours: $EmptyHours | Errors: $ErrHours | Total app rows pushed: $TotalRowsPushed"
'@

$ScriptBody = $ScriptBody.Replace("__GW_URL__", $GatewayUrl).Replace("__UF_USER__", $UniFiUser).Replace("__UF_PASS__", $UniFiPass).Replace("__SITE_REF__", $SiteRef).Replace("__PORTAL_URL__", $PortalUrl).Replace("__AGENT_TOKEN__", $AgentToken).Replace("__REPORT_ID__", "$ReportId")
$ScriptPath = "C:\Scripts\UniFiCollector_Report___REPORT_ID__.ps1"
[System.IO.File]::WriteAllText($ScriptPath, $ScriptBody)

# Schedule hourly sync & run full backfill immediately
schtasks /Create /SC HOURLY /MO 1 /TN "MonsterOps_UniFiReport___REPORT_ID__" /TR "powershell.exe -NoProfile -ExecutionPolicy Bypass -File $ScriptPath -BackfillHours 3" /RU SYSTEM /RL HIGHEST /F
powershell.exe -NoProfile -ExecutionPolicy Bypass -File $ScriptPath -BackfillHours $InitialHours
'''

BASH_COLLECTOR_TEMPLATE = r'''# Run as root on an on-site Linux machine that can reach the local UniFi gateway
# Report #__REPORT_ID__: __REP_NAME__
cat << 'PYEOF' | sudo tee /usr/local/bin/unifi-collector-report-__REPORT_ID__.py >/dev/null
#!/usr/bin/env python3
import json, sys, time, ssl, urllib.request, http.cookiejar

GATEWAY_URL = "__GW_URL__"          # <-- Local UniFi gateway URL
UNIFI_USER  = "__UF_USER__"         # <-- Local View-Only UniFi username
UNIFI_PASS  = "CHANGE_ME_PASSWORD"  # <-- Local View-Only UniFi password
SITE_REF    = "__SITE_REF__"
PORTAL_URL  = "__PORTAL_URL__"
AGENT_TOKEN = "__AGENT_TOKEN__"
REPORT_ID   = __REPORT_ID__
BACKFILL_H  = int(sys.argv[1]) if len(sys.argv) > 1 else 3

ctx = ssl._create_unverified_context()
cj = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ctx), urllib.request.HTTPCookieProcessor(cj))

def uf_req(path, data=None):
    req = urllib.request.Request(
        f"{GATEWAY_URL}{path}",
        data=json.dumps(data).encode() if data is not None else None,
        headers={"Accept": "application/json", "Content-Type": "application/json"}
    )
    with opener.open(req, timeout=20) as r:
        raw = r.read().decode("utf-8", errors="replace")
        return json.loads(raw) if raw.strip() else {}

def login():
    uf_req("/api/auth/login", {"username": UNIFI_USER, "password": UNIFI_PASS, "rememberMe": True})

login()

clients = {}
try:
    for u in uf_req(f"/proxy/network/api/s/{SITE_REF}/rest/user").get("data", []):
        m = (u.get("mac") or "").lower()
        if m:
            clients[m] = {"mac": m, "name": u.get("name") or u.get("hostname") or m, "hostname": u.get("hostname") or "", "oui": u.get("oui") or "", "ip": u.get("fixed_ip") or "", "online": False, "last_seen": int(u.get("last_seen") or 0)}
except Exception as e:
    print("Known clients warning:", e)
try:
    for c in uf_req(f"/proxy/network/v2/api/site/{SITE_REF}/clients/active?includeTrafficUsage=true"):
        m = (c.get("mac") or "").lower()
        if m:
            clients[m] = {"mac": m, "name": c.get("display_name") or c.get("name") or c.get("hostname") or m, "hostname": c.get("hostname") or "", "oui": c.get("oui") or "", "ip": c.get("ip") or "", "essid": c.get("essid") or ("Wired" if c.get("is_wired") else ""), "online": True, "last_seen": int(time.time())}
except Exception as e:
    print("Active clients warning:", e)

def push_batch(cl_list, b_list):
    req = urllib.request.Request(
        PORTAL_URL,
        data=json.dumps({"report_id": REPORT_ID, "clients": cl_list, "buckets": b_list}).encode("utf-8"),
        headers={"X-Agent-Token": AGENT_TOKEN, "Content-Type": "application/json; charset=utf-8"}
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        print("  Pushed batch ->", r.read().decode())

cur_hour = (int(time.time()) // 3600) * 3600
batch = []
clients_sent = False
ok_h = empty_h = err_h = 0

for i in range(BACKFILL_H):
    hs = cur_hour - (i * 3600)
    he = hs + 3600
    path = f"/proxy/network/v2/api/site/{SITE_REF}/traffic?start={hs*1000}&end={he*1000}&includeTrafficUsage=true&includeUnidentified=true"
    try:
        resp = uf_req(path)
    except Exception:
        try:
            login()
            resp = uf_req(path)
        except Exception as e:
            err_h += 1
            if err_h <= 5:
                print(f"Hour -{i} error:", e)
            continue

    entries = []
    for cu in resp.get("client_usage_by_app") or []:
        cl = cu.get("client") or {}
        mac = (cl.get("mac") or cu.get("mac") or "").lower()
        if not mac:
            continue
        cname = cl.get("display_name") or cl.get("name") or ""
        for u in cu.get("usage_by_app") or []:
            rx = int(u.get("bytes_received") or 0)
            tx = int(u.get("bytes_transmitted") or 0)
            tot = int(u.get("total_bytes") if u.get("total_bytes") is not None else (rx + tx))
            act = int(u.get("activity_seconds") or 0)
            if tot <= 0 and act <= 0:
                continue
            entries.append({"mac": mac, "client_name": cname, "cat_id": int(u.get("category") or 255), "app_id": int(u.get("application") or 0), "rx_bytes": rx, "tx_bytes": tx, "total_bytes": tot, "activity_seconds": act})
    if entries:
        ok_h += 1
        batch.append({"bucket_ts": hs, "entries": entries})
    else:
        empty_h += 1

    if len(batch) >= 6:
        push_batch(list(clients.values()) if not clients_sent else [], batch)
        clients_sent = True
        batch = []

if batch or not clients_sent:
    push_batch(list(clients.values()) if not clients_sent else [], batch)
print(f"Done! Hours with data: {ok_h} | Empty hours: {empty_h} | Errors: {err_h}")
PYEOF
sudo chmod 700 /usr/local/bin/unifi-collector-report-__REPORT_ID__.py
echo "5 * * * * root /usr/bin/python3 /usr/local/bin/unifi-collector-report-__REPORT_ID__.py 3 >> /var/log/unifi-collector-__REPORT_ID__.log 2>&1" | sudo tee /etc/cron.d/unifi-collector-__REPORT_ID__
# After editing GATEWAY_URL, UNIFI_USER, and UNIFI_PASS above, run full backfill once:
sudo python3 /usr/local/bin/unifi-collector-report-__REPORT_ID__.py __BACKFILL_HOURS__
'''


class TrackedDeviceItem(BaseModel):
    mac: str
    label: Optional[str] = ""


class UnifiReportPayload(BaseModel):
    name: str
    connection_mode: str = "push_agent"  # push_agent | direct | cloud
    host_id: Optional[str] = ""
    host_name: Optional[str] = ""
    site_ref: Optional[str] = "default"
    local_url: Optional[str] = ""
    local_user: Optional[str] = ""
    local_pass: Optional[str] = ""
    clear_local_pass: bool = False
    verify_ssl: bool = False
    custom_api_key: Optional[str] = ""
    clear_custom_key: bool = False
    recipients: str
    devices: List[TrackedDeviceItem] = []
    enabled: bool = True
    schedule_day: int = 0
    schedule_time: str = "08:00"
    lookback_days: int = 7
    include_dpi: bool = True


class DiscoverClientsPayload(BaseModel):
    connection_mode: str = "push_agent"
    host_id: Optional[str] = ""
    site_ref: Optional[str] = "default"
    report_id: Optional[int] = None
    custom_api_key: Optional[str] = ""
    local_url: Optional[str] = ""
    local_user: Optional[str] = ""
    local_pass: Optional[str] = ""
    verify_ssl: bool = False


class CollectorPushPayload(BaseModel):
    report_id: int
    gateway_name: Optional[str] = ""
    clients: List[Dict[str, Any]] = []
    buckets: List[Dict[str, Any]] = []


def _normalize_mac(raw: Any) -> str:
    hex_only = re.sub(r"[^0-9a-f]", "", str(raw or "").lower())
    if len(hex_only) != 12:
        return ""
    return ":".join(hex_only[i:i + 2] for i in range(0, 12, 2))


def _last_sunday(year: int, month: int) -> int:
    d = datetime(year, month, 31, tzinfo=timezone.utc)
    return 31 - ((d.weekday() + 1) % 7)


def _get_uk_now() -> datetime:
    if ZoneInfo is not None:
        try:
            return datetime.now(ZoneInfo("Europe/London"))
        except Exception:
            pass
    now_utc = datetime.now(timezone.utc)
    bst_start = datetime(now_utc.year, 3, _last_sunday(now_utc.year, 3), 1, 0, tzinfo=timezone.utc)
    bst_end = datetime(now_utc.year, 10, _last_sunday(now_utc.year, 10), 1, 0, tzinfo=timezone.utc)
    offset = timedelta(hours=1) if (bst_start <= now_utc < bst_end) else timedelta(0)
    return now_utc.astimezone(timezone(offset))


def _ts_to_uk(ts: int) -> datetime:
    if ZoneInfo is not None:
        try:
            return datetime.fromtimestamp(ts, tz=ZoneInfo("Europe/London"))
        except Exception:
            pass
    dt_utc = datetime.fromtimestamp(ts, tz=timezone.utc)
    bst_start = datetime(dt_utc.year, 3, _last_sunday(dt_utc.year, 3), 1, 0, tzinfo=timezone.utc)
    bst_end = datetime(dt_utc.year, 10, _last_sunday(dt_utc.year, 10), 1, 0, tzinfo=timezone.utc)
    offset = timedelta(hours=1) if (bst_start <= dt_utc < bst_end) else timedelta(0)
    return dt_utc.astimezone(timezone(offset))


def _parse_hhmm(val: str, default_min: int = 480) -> int:
    try:
        h, m = str(val or "").strip().split(":", 1)
        hi, mi = int(h), int(m)
        if 0 <= hi <= 23 and 0 <= mi <= 59:
            return hi * 60 + mi
    except Exception:
        pass
    return default_min


def _fmt_bytes(num: int) -> str:
    b = float(max(0, num))
    if b < 1024:
        return f"{int(b)} B"
    if b < 1024 ** 2:
        return f"{b / 1024:.1f} KB"
    if b < 1024 ** 3:
        return f"{b / (1024 ** 2):.1f} MB"
    return f"{b / (1024 ** 3):.2f} GB"


def _fmt_duration(sec: int) -> str:
    s = max(0, int(sec))
    h = s // 3600
    m = (s % 3600) // 60
    rem = s % 60
    if h > 0:
        return f"{h}h {m:02d}m"
    if m > 0:
        return f"{m}m {rem:02d}s" if m < 5 and rem > 0 else f"{m}m"
    return f"{s}s" if s > 0 else "0m"


def _require_report_role(sess: Dict[str, Any]):
    if sess.get("role") not in ("full", "mid"):
        raise HTTPException(status_code=403, detail="Full or Mid admin permissions required for UniFi activity reports.")


def _parse_v2_traffic_entries(payload: Any) -> List[Dict[str, Any]]:
    """Extract normalized per-client, per-app usage rows from UniFi v2 /traffic responses."""
    if not isinstance(payload, dict):
        return []
    raw_clients = payload.get("client_usage_by_app")
    if not isinstance(raw_clients, list):
        return []

    rows: List[Dict[str, Any]] = []
    for item in raw_clients:
        if not isinstance(item, dict):
            continue
        client_obj = item.get("client") if isinstance(item.get("client"), dict) else {}
        mac = _normalize_mac(client_obj.get("mac") or item.get("mac") or item.get("client_mac"))
        if not mac:
            continue
        cname = str(
            client_obj.get("display_name")
            or client_obj.get("name")
            or client_obj.get("hostname")
            or item.get("client_name")
            or ""
        ).strip()
        usage_list = item.get("usage_by_app") or item.get("by_app") or []
        if not isinstance(usage_list, list):
            continue
        for u in usage_list:
            if not isinstance(u, dict):
                continue
            cat_id = int(u.get("category") if u.get("category") is not None else (u.get("cat") if u.get("cat") is not None else 255))
            app_id = int(u.get("application") if u.get("application") is not None else (u.get("app") if u.get("app") is not None else 0))
            rx = int(u.get("bytes_received") if u.get("bytes_received") is not None else (u.get("rx_bytes") or 0))
            tx = int(u.get("bytes_transmitted") if u.get("bytes_transmitted") is not None else (u.get("tx_bytes") or 0))
            tot = int(u.get("total_bytes") if u.get("total_bytes") is not None else (rx + tx))
            act = int(u.get("activity_seconds") if u.get("activity_seconds") is not None else (u.get("activity_time") or u.get("duration") or 0))
            if tot <= 0 and act <= 0:
                continue
            rows.append({
                "mac": mac,
                "client_name": cname,
                "cat_id": cat_id,
                "app_id": app_id,
                "app_name": str(u.get("app_name") or u.get("application_name") or "").strip(),
                "rx_bytes": max(0, rx),
                "tx_bytes": max(0, tx),
                "total_bytes": max(0, tot),
                "activity_seconds": max(0, act),
            })
    return rows


def register_unifi_reports(app, get_db, require_session):
    scheduler_task: Optional[asyncio.Task] = None
    dpi_cache: Dict[int, str] = {}
    dpi_cat_cache: Dict[int, str] = {}
    dpi_last_sync: Dict[str, float] = {"ts": 0.0}

    def _ensure_tables():
        conn = get_db()
        try:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS unifi_activity_reports (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    connection_mode TEXT DEFAULT 'push_agent',
                    host_id TEXT DEFAULT '',
                    host_name TEXT DEFAULT '',
                    site_ref TEXT DEFAULT 'default',
                    local_url TEXT DEFAULT '',
                    local_user TEXT DEFAULT '',
                    local_pass TEXT DEFAULT '',
                    verify_ssl INTEGER DEFAULT 0,
                    custom_api_key TEXT DEFAULT '',
                    recipients TEXT NOT NULL,
                    devices_json TEXT DEFAULT '[]',
                    enabled INTEGER DEFAULT 1,
                    schedule_day INTEGER DEFAULT 0,
                    schedule_time TEXT DEFAULT '08:00',
                    lookback_days INTEGER DEFAULT 7,
                    include_dpi INTEGER DEFAULT 1,
                    last_sent_ts INTEGER DEFAULT 0,
                    last_push_ts INTEGER DEFAULT 0,
                    last_status TEXT DEFAULT '',
                    last_error TEXT DEFAULT '',
                    created_at INTEGER NOT NULL
                )
            """)
            existing_cols = {r["name"] for r in conn.execute("PRAGMA table_info(unifi_activity_reports)").fetchall()}
            migrations = (
                ("connection_mode", "connection_mode TEXT DEFAULT 'cloud'"),
                ("local_url", "local_url TEXT DEFAULT ''"),
                ("local_user", "local_user TEXT DEFAULT ''"),
                ("local_pass", "local_pass TEXT DEFAULT ''"),
                ("verify_ssl", "verify_ssl INTEGER DEFAULT 0"),
                ("last_push_ts", "last_push_ts INTEGER DEFAULT 0"),
            )
            for col_name, col_def in migrations:
                if col_name not in existing_cols:
                    conn.execute(f"ALTER TABLE unifi_activity_reports ADD COLUMN {col_def}")

            conn.execute("""
                CREATE TABLE IF NOT EXISTS unifi_app_traffic_hourly (
                    report_id INTEGER NOT NULL,
                    bucket_ts INTEGER NOT NULL,
                    mac TEXT NOT NULL,
                    client_name TEXT DEFAULT '',
                    cat_id INTEGER NOT NULL,
                    app_id INTEGER NOT NULL,
                    app_name TEXT DEFAULT '',
                    rx_bytes INTEGER DEFAULT 0,
                    tx_bytes INTEGER DEFAULT 0,
                    total_bytes INTEGER DEFAULT 0,
                    activity_seconds INTEGER DEFAULT 0,
                    PRIMARY KEY (report_id, bucket_ts, mac, cat_id, app_id)
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_uath_rep_ts ON unifi_app_traffic_hourly(report_id, bucket_ts)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_uath_rep_mac ON unifi_app_traffic_hourly(report_id, mac, bucket_ts)")

            conn.execute("""
                CREATE TABLE IF NOT EXISTS unifi_polled_hours (
                    report_id INTEGER NOT NULL,
                    bucket_ts INTEGER NOT NULL,
                    PRIMARY KEY (report_id, bucket_ts)
                )
            """)

            conn.execute("""
                CREATE TABLE IF NOT EXISTS unifi_discovered_clients (
                    report_id INTEGER NOT NULL,
                    mac TEXT NOT NULL,
                    name TEXT DEFAULT '',
                    hostname TEXT DEFAULT '',
                    oui TEXT DEFAULT '',
                    ip TEXT DEFAULT '',
                    essid TEXT DEFAULT '',
                    online INTEGER DEFAULT 0,
                    last_seen INTEGER DEFAULT 0,
                    PRIMARY KEY (report_id, mac)
                )
            """)

            conn.execute("""
                CREATE TABLE IF NOT EXISTS unifi_dpi_app_names (
                    dpi_id INTEGER PRIMARY KEY,
                    name TEXT NOT NULL
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS unifi_dpi_cat_names (
                    cat_id INTEGER PRIMARY KEY,
                    name TEXT NOT NULL
                )
            """)
            conn.commit()
        finally:
            conn.close()

    _ensure_tables()

    def _load_dpi_caches_from_db():
        conn = get_db()
        try:
            for r in conn.execute("SELECT dpi_id, name FROM unifi_dpi_app_names").fetchall():
                dpi_cache[int(r["dpi_id"])] = str(r["name"])
            for r in conn.execute("SELECT cat_id, name FROM unifi_dpi_cat_names").fetchall():
                dpi_cat_cache[int(r["cat_id"])] = str(r["name"])
        finally:
            conn.close()

    _load_dpi_caches_from_db()

    def _get_global_unifi_key() -> str:
        conn = get_db()
        try:
            row = conn.execute("SELECT api_key FROM unifi_config WHERE id=1").fetchone()
            return (row["api_key"] or "").strip() if row else ""
        except Exception:
            return ""
        finally:
            conn.close()

    def _get_agent_token() -> str:
        conn = get_db()
        try:
            row = conn.execute("SELECT value FROM settings WHERE key='agent_push_token'").fetchone()
            return (row["value"] or "").strip() if row else ""
        except Exception:
            return ""
        finally:
            conn.close()

    def _resolve_api_key(custom_key: str = "") -> str:
        k = (custom_key or "").strip()
        return k if k else _get_global_unifi_key()

    def _resolve_dpi_labels(cat_id: int, app_id: int, explicit_name: str = "") -> Tuple[str, str]:
        cat_name = dpi_cat_cache.get(cat_id) or DPI_CATEGORIES.get(cat_id) or f"Category {cat_id}"
        if explicit_name and explicit_name.strip():
            return cat_name, explicit_name.strip()
        composite = (cat_id << 16) | app_id
        app_name = (
            dpi_cache.get(composite)
            or dpi_cache.get(app_id)
            or DPI_APPS_FALLBACK.get((cat_id, app_id))
        )
        if not app_name:
            if cat_id == 255 and app_id in (0, 65535):
                app_name = "Unidentified Traffic"
            else:
                app_name = f"{cat_name} (App #{app_id})" if app_id > 0 else cat_name
        return cat_name, app_name

    async def _sync_dpi_catalog_if_needed(force: bool = False):
        now = time.time()
        if not force and len(dpi_cache) > 50 and (now - dpi_last_sync["ts"]) < 86400:
            return
        api_key = _get_global_unifi_key()
        if not api_key:
            return
        headers = {"X-API-KEY": api_key, "Accept": "application/json"}
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                r_hosts = await client.get(f"{UNIFI_BASE}/v1/hosts", headers=headers)
                if r_hosts.status_code != 200:
                    return
                hosts = r_hosts.json().get("data") or []
                hosts_sorted = sorted(
                    [h for h in hosts if isinstance(h, dict) and h.get("id")],
                    key=lambda h: not bool(h.get("owner"))
                )
                apps_found: Dict[int, str] = {}
                cats_found: Dict[int, str] = {}
                for h in hosts_sorted:
                    hid = str(h["id"])
                    test = await client.get(
                        f"{UNIFI_BASE}/v1/connector/consoles/{hid}/proxy/network/integration/v1/dpi/applications",
                        headers=headers,
                        params={"offset": 0, "limit": 200}
                    )
                    if test.status_code != 200:
                        continue
                    body = test.json()
                    for item in body.get("data") or []:
                        if isinstance(item, dict) and item.get("id") is not None and item.get("name"):
                            apps_found[int(item["id"])] = str(item["name"]).strip()
                    total = int(body.get("totalCount") or len(apps_found))
                    offset = len(body.get("data") or [])
                    for _ in range(15):
                        if offset >= total or offset == 0:
                            break
                        rp = await client.get(
                            f"{UNIFI_BASE}/v1/connector/consoles/{hid}/proxy/network/integration/v1/dpi/applications",
                            headers=headers,
                            params={"offset": offset, "limit": 200}
                        )
                        if rp.status_code != 200:
                            break
                        batch = rp.json().get("data") or []
                        if not batch:
                            break
                        for item in batch:
                            if isinstance(item, dict) and item.get("id") is not None and item.get("name"):
                                apps_found[int(item["id"])] = str(item["name"]).strip()
                        offset += len(batch)

                    rc = await client.get(
                        f"{UNIFI_BASE}/v1/connector/consoles/{hid}/proxy/network/integration/v1/dpi/categories",
                        headers=headers,
                        params={"offset": 0, "limit": 200}
                    )
                    if rc.status_code == 200:
                        for item in rc.json().get("data") or []:
                            if isinstance(item, dict) and item.get("id") is not None and item.get("name"):
                                cats_found[int(item["id"])] = str(item["name"]).strip()
                    break

                if apps_found or cats_found:
                    conn = get_db()
                    try:
                        if apps_found:
                            conn.executemany(
                                "INSERT OR REPLACE INTO unifi_dpi_app_names (dpi_id, name) VALUES (?, ?)",
                                list(apps_found.items())
                            )
                            dpi_cache.update(apps_found)
                        if cats_found:
                            conn.executemany(
                                "INSERT OR REPLACE INTO unifi_dpi_cat_names (cat_id, name) VALUES (?, ?)",
                                list(cats_found.items())
                            )
                            dpi_cat_cache.update(cats_found)
                        conn.commit()
                    finally:
                        conn.close()
                    dpi_last_sync["ts"] = now
        except Exception:
            pass

    def _parse_devices_list(raw_json: str) -> List[Dict[str, str]]:
        try:
            parsed = json.loads(raw_json or "[]")
        except Exception:
            return []
        out = []
        seen = set()
        for item in parsed if isinstance(parsed, list) else []:
            if not isinstance(item, dict):
                continue
            mac = _normalize_mac(item.get("mac"))
            if not mac or mac in seen:
                continue
            seen.add(mac)
            out.append({"mac": mac, "label": str(item.get("label") or "").strip()[:80]})
        return out

    async def _login_direct_gateway(local_url: str, local_user: str, local_pass: str, verify_ssl: bool) -> httpx.AsyncClient:
        base = (local_url or "").strip().rstrip("/")
        if not base or not local_user or not local_pass:
            raise HTTPException(status_code=400, detail="Direct Gateway mode requires Gateway URL, Local Username, and Password.")
        client = httpx.AsyncClient(base_url=base, verify=verify_ssl, timeout=20.0, follow_redirects=True)
        try:
            r = await client.post(
                "/api/auth/login",
                json={"username": local_user, "password": local_pass, "rememberMe": True},
                headers={"Accept": "application/json", "Content-Type": "application/json"}
            )
            if r.status_code not in (200, 204):
                await client.aclose()
                raise HTTPException(status_code=r.status_code, detail=f"Local UniFi login failed (HTTP {r.status_code}). Check local View-Only credentials.")
            return client
        except HTTPException:
            raise
        except Exception as e:
            await client.aclose()
            raise HTTPException(status_code=502, detail=f"Cannot reach local gateway at {base}: {str(e)[:140]}")

    async def _fetch_v2_traffic_window_direct(
        client: httpx.AsyncClient,
        site_ref: str,
        start_ts: int,
        end_ts: int
    ) -> Tuple[int, List[Dict[str, Any]]]:
        r = await client.get(
            f"/proxy/network/v2/api/site/{site_ref}/traffic",
            params={
                "start": start_ts * 1000,
                "end": end_ts * 1000,
                "includeTrafficUsage": "true",
                "includeUnidentified": "true",
            },
            headers={"Accept": "application/json"}
        )
        if r.status_code != 200:
            return r.status_code, []
        try:
            return 200, _parse_v2_traffic_entries(r.json())
        except Exception:
            return 502, []

    async def _fetch_v2_traffic_window_cloud(
        client: httpx.AsyncClient,
        host_id: str,
        site_ref: str,
        api_key: str,
        start_ts: int,
        end_ts: int
    ) -> Tuple[int, List[Dict[str, Any]]]:
        r = await client.get(
            f"{UNIFI_BASE}/v1/connector/consoles/{host_id}/proxy/network/v2/api/site/{site_ref}/traffic",
            params={
                "start": start_ts * 1000,
                "end": end_ts * 1000,
                "includeTrafficUsage": "true",
                "includeUnidentified": "true",
            },
            headers={"X-API-KEY": api_key, "Accept": "application/json"}
        )
        if r.status_code != 200:
            return r.status_code, []
        try:
            return 200, _parse_v2_traffic_entries(r.json())
        except Exception:
            return 502, []

    def _upsert_hourly_rows(report_id: int, bucket_ts: int, rows: List[Dict[str, Any]], filter_macs: Optional[set] = None) -> int:
        if not rows:
            return 0
        hour_ts = (int(bucket_ts) // 3600) * 3600
        tuples = []
        for r in rows:
            mac = _normalize_mac(r.get("mac"))
            if not mac:
                continue
            if filter_macs is not None and mac not in filter_macs:
                continue
            cat_id = int(r.get("cat_id") if r.get("cat_id") is not None else 255)
            app_id = int(r.get("app_id") if r.get("app_id") is not None else 0)
            rx = max(0, int(r.get("rx_bytes") or 0))
            tx = max(0, int(r.get("tx_bytes") or 0))
            tot = max(0, int(r.get("total_bytes") if r.get("total_bytes") is not None else (rx + tx)))
            act = max(0, int(r.get("activity_seconds") or 0))
            if tot <= 0 and act <= 0:
                continue
            tuples.append((
                report_id, hour_ts, mac,
                str(r.get("client_name") or "").strip()[:120],
                cat_id, app_id,
                str(r.get("app_name") or "").strip()[:120],
                rx, tx, tot, act
            ))
        if not tuples:
            return 0
        conn = get_db()
        try:
            conn.executemany(
                """INSERT OR REPLACE INTO unifi_app_traffic_hourly
                   (report_id, bucket_ts, mac, client_name, cat_id, app_id, app_name,
                    rx_bytes, tx_bytes, total_bytes, activity_seconds)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                tuples
            )
            cutoff = int(time.time()) - (35 * 86400)
            conn.execute("DELETE FROM unifi_app_traffic_hourly WHERE bucket_ts < ?", (cutoff,))
            conn.commit()
        finally:
            conn.close()
        return len(tuples)

    async def _poll_direct_or_cloud_hours(
        report: Dict[str, Any],
        hours_back: int = 3,
        missing_only: bool = True
    ) -> Dict[str, int]:
        mode = (report.get("connection_mode") or "cloud").strip()
        if mode == "push_agent":
            return {"hours_fetched": 0, "rows_saved": 0}

        report_id = int(report["id"])
        site_ref = (report.get("site_ref") or "default").strip() or "default"
        cur_hour = (int(time.time()) // 3600) * 3600
        target_hours = [cur_hour - (i * 3600) for i in range(max(1, min(744, hours_back)))]

        if missing_only:
            conn = get_db()
            try:
                polled_set = {
                    int(r["bucket_ts"])
                    for r in conn.execute(
                        "SELECT bucket_ts FROM unifi_polled_hours WHERE report_id=? AND bucket_ts >= ?",
                        (report_id, target_hours[-1])
                    ).fetchall()
                }
            finally:
                conn.close()
            # Always refresh the latest 2 hours (in-progress + just-completed) plus any unpolled hours
            buckets = [h for h in target_hours if h >= (cur_hour - 3600) or h not in polled_set]
        else:
            buckets = target_hours

        if not buckets:
            return {"hours_fetched": 0, "rows_saved": 0}

        sem = asyncio.Semaphore(6)
        rows_saved = 0
        hours_ok = 0
        completed_hours: List[int] = []

        if mode == "direct":
            client = await _login_direct_gateway(
                report.get("local_url") or "",
                report.get("local_user") or "",
                report.get("local_pass") or "",
                bool(report.get("verify_ssl", 0))
            )
            try:
                async def _fetch_one(b_ts: int):
                    async with sem:
                        st, rows = await _fetch_v2_traffic_window_direct(client, site_ref, b_ts, b_ts + 3600)
                        return b_ts, st, rows

                results = await asyncio.gather(*[_fetch_one(b) for b in buckets], return_exceptions=True)
                for res in results:
                    if isinstance(res, Exception):
                        continue
                    b_ts, st, rows = res
                    if st == 200:
                        hours_ok += 1
                        if rows:
                            rows_saved += _upsert_hourly_rows(report_id, b_ts, rows, filter_macs=None)
                        if b_ts < cur_hour:
                            completed_hours.append(b_ts)
            finally:
                await client.aclose()
        else:
            api_key = _resolve_api_key(report.get("custom_api_key") or "")
            host_id = (report.get("host_id") or "").strip()
            if not api_key or not host_id:
                return {"hours_fetched": 0, "rows_saved": 0}
            async with httpx.AsyncClient(timeout=20.0) as client:
                # Probe latest hour first so 401/403 fails fast instead of firing 168 requests
                st0, rows0 = await _fetch_v2_traffic_window_cloud(client, host_id, site_ref, api_key, buckets[0], buckets[0] + 3600)
                if st0 in (401, 403):
                    return {"hours_fetched": 0, "rows_saved": 0}
                if st0 == 200:
                    hours_ok += 1
                    if rows0:
                        rows_saved += _upsert_hourly_rows(report_id, buckets[0], rows0, filter_macs=None)
                    if buckets[0] < cur_hour:
                        completed_hours.append(buckets[0])

                rest = buckets[1:]
                if rest:
                    async def _fetch_cloud(b_ts: int):
                        async with sem:
                            st, rows = await _fetch_v2_traffic_window_cloud(client, host_id, site_ref, api_key, b_ts, b_ts + 3600)
                            return b_ts, st, rows

                    results = await asyncio.gather(*[_fetch_cloud(b) for b in rest], return_exceptions=True)
                    for res in results:
                        if isinstance(res, Exception):
                            continue
                        b_ts, st, rows = res
                        if st == 200:
                            hours_ok += 1
                            if rows:
                                rows_saved += _upsert_hourly_rows(report_id, b_ts, rows, filter_macs=None)
                            if b_ts < cur_hour:
                                completed_hours.append(b_ts)

        if completed_hours:
            conn = get_db()
            try:
                conn.executemany(
                    "INSERT OR IGNORE INTO unifi_polled_hours (report_id, bucket_ts) VALUES (?, ?)",
                    [(report_id, h) for h in completed_hours]
                )
                conn.execute("DELETE FROM unifi_polled_hours WHERE bucket_ts < ?", (int(time.time()) - 35 * 86400,))
                conn.commit()
            finally:
                conn.close()

        return {"hours_fetched": hours_ok, "rows_saved": rows_saved}

    async def _build_report_content(report: Dict[str, Any]) -> Dict[str, Any]:
        await _sync_dpi_catalog_if_needed(force=False)

        report_id = int(report["id"])
        mode = (report.get("connection_mode") or "cloud").strip()
        host_name = (report.get("host_name") or report.get("local_url") or report.get("host_id") or "UniFi Gateway").strip()
        tracked = _parse_devices_list(report.get("devices_json") or "[]")
        if not tracked:
            raise HTTPException(status_code=400, detail="Select at least one device/phone to include in this report.")

        tracked_map = {d["mac"]: d["label"] for d in tracked}
        mac_list = list(tracked_map.keys())
        lookback_days = max(1, min(31, int(report.get("lookback_days") or 7)))
        now_ts = int(time.time())
        start_ts = now_ts - (lookback_days * 86400)

        # Smart gap backfill for Direct/Cloud modes across the FULL requested lookback window
        if mode in ("direct", "cloud"):
            try:
                await _poll_direct_or_cloud_hours(
                    report,
                    hours_back=min(744, lookback_days * 24),
                    missing_only=True
                )
            except HTTPException:
                conn_chk = get_db()
                try:
                    existing_cnt = conn_chk.execute(
                        "SELECT COUNT(*) AS c FROM unifi_app_traffic_hourly WHERE report_id=? AND bucket_ts >= ?",
                        (report_id, start_ts)
                    ).fetchone()["c"]
                finally:
                    conn_chk.close()
                if existing_cnt == 0:
                    raise
            except Exception:
                pass

        placeholders = ",".join("?" for _ in mac_list)
        conn = get_db()
        try:
            raw_rows = [
                dict(r)
                for r in conn.execute(
                    f"""SELECT bucket_ts, mac, client_name, cat_id, app_id, app_name,
                               rx_bytes, tx_bytes, total_bytes, activity_seconds
                        FROM unifi_app_traffic_hourly
                        WHERE report_id=? AND bucket_ts >= ? AND mac IN ({placeholders})
                        ORDER BY bucket_ts ASC""",
                    [report_id, start_ts, *mac_list]
                ).fetchall()
            ]
            cov_row = conn.execute(
                """SELECT COUNT(DISTINCT bucket_ts) AS hrs, MIN(bucket_ts) AS min_ts, MAX(bucket_ts) AS max_ts
                   FROM unifi_app_traffic_hourly
                   WHERE report_id=? AND bucket_ts >= ?""",
                (report_id, start_ts)
            ).fetchone()
            disc_rows = {
                r["mac"]: dict(r)
                for r in conn.execute(
                    f"SELECT * FROM unifi_discovered_clients WHERE report_id=? AND mac IN ({placeholders})",
                    [report_id, *mac_list]
                ).fetchall()
            }
            brand = get_branding_dict(conn)
        finally:
            conn.close()

        stored_hours = int(cov_row["hrs"] or 0) if cov_row else 0
        min_cov_ts = int(cov_row["min_ts"] or 0) if cov_row and cov_row["min_ts"] else 0
        max_cov_ts = int(cov_row["max_ts"] or 0) if cov_row and cov_row["max_ts"] else 0

        per_mac: Dict[str, Dict[str, Any]] = {}
        for mac in mac_list:
            dc = disc_rows.get(mac, {})
            friendly = tracked_map.get(mac) or dc.get("name") or dc.get("hostname") or mac
            per_mac[mac] = {
                "mac": mac,
                "label": friendly,
                "hardware": dc.get("oui") or dc.get("hostname") or "",
                "online_now": bool(dc.get("online")),
                "total_rx": 0,
                "total_tx": 0,
                "total_bytes": 0,
                "total_activity_sec": 0,
                "active_hours": set(),
                "active_days": set(),
                "apps": {},
                "hours": {},
            }

        for r in raw_rows:
            mac = r["mac"]
            if mac not in per_mac:
                continue
            d = per_mac[mac]
            b_ts = int(r["bucket_ts"])
            cat_id = int(r["cat_id"])
            app_id = int(r["app_id"])
            rx = int(r["rx_bytes"] or 0)
            tx = int(r["tx_bytes"] or 0)
            tot = int(r["total_bytes"] or (rx + tx))
            act = int(r["activity_seconds"] or 0)
            cat_name, app_name = _resolve_dpi_labels(cat_id, app_id, r.get("app_name") or "")

            d["total_rx"] += rx
            d["total_tx"] += tx
            d["total_bytes"] += tot
            d["total_activity_sec"] += act
            d["active_hours"].add(b_ts)
            d["active_days"].add(_ts_to_uk(b_ts).strftime("%Y-%m-%d"))

            ak = (cat_id, app_id)
            a_stat = d["apps"].setdefault(ak, {
                "app": app_name,
                "category": cat_name,
                "rx": 0,
                "tx": 0,
                "tot": 0,
                "act": 0,
                "hours": set(),
                "peak_ts": b_ts,
                "peak_bytes": -1,
            })
            a_stat["rx"] += rx
            a_stat["tx"] += tx
            a_stat["tot"] += tot
            a_stat["act"] += act
            a_stat["hours"].add(b_ts)
            if tot > a_stat["peak_bytes"]:
                a_stat["peak_bytes"] = tot
                a_stat["peak_ts"] = b_ts

            h_stat = d["hours"].setdefault(b_ts, {
                "rx": 0,
                "tx": 0,
                "tot": 0,
                "act": 0,
                "apps": {},
            })
            h_stat["rx"] += rx
            h_stat["tx"] += tx
            h_stat["tot"] += tot
            h_stat["act"] = max(h_stat["act"], act)
            p_act, p_tot = h_stat["apps"].get(app_name, (0, 0))
            h_stat["apps"][app_name] = (p_act + act, p_tot + tot)

        uk_start = _ts_to_uk(start_ts)
        uk_end = _ts_to_uk(now_ts)
        period_str = f"{uk_start.strftime('%d %b %Y')} – {uk_end.strftime('%d %b %Y')} ({lookback_days}d)"
        subject = f"[{brand['short_name']}] Weekly App & Activity Report: {report['name']} ({uk_end.strftime('%d %b %Y')})"

        cov_banner_html = ""
        if min_cov_ts and max_cov_ts:
            cov_span_str = f"{_ts_to_uk(min_cov_ts).strftime('%a %d %b %H:%M')} – {_ts_to_uk(max_cov_ts + 3600).strftime('%a %d %b %H:%M')} ({stored_hours} hourly bucket(s))"
            expected_hours = lookback_days * 24
            if stored_hours < int(expected_hours * 0.5) and lookback_days > 1:
                hint_txt = (
                    "Re-run the On-Site Collector with <code>-BackfillHours 168</code> on your client's server to backfill the full 7 days."
                    if mode == "push_agent"
                    else "Click 'Backfill' on the report card to pull any remaining historical hours from the gateway."
                )
                cov_banner_html = f"""
                  <div style="margin-bottom:14px;padding:9px 12px;border-radius:6px;background:#fffbeb;border:1px solid #f59e0b;color:#92400e;font-size:12px;">
                    <strong>Partial Data Coverage:</strong> Stored data covers <strong>{html.escape(cov_span_str)}</strong> out of the requested {lookback_days}-day window. {hint_txt}
                  </div>
                """
        else:
            cov_span_str = "No hourly data stored yet"

        summary_rows_html = []
        detail_sections_html = []
        text_lines = [
            f"{report['name']} — {host_name}",
            f"Period: {period_str}",
            f"Stored Data Coverage: {cov_span_str}",
            "=" * 60,
            "",
        ]

        for mac in mac_list:
            d = per_mac[mac]
            apps_sorted = sorted(d["apps"].values(), key=lambda x: (x["act"], x["tot"]), reverse=True)
            top_app_str = f"{apps_sorted[0]['app']} ({_fmt_duration(apps_sorted[0]['act'])})" if apps_sorted else "—"

            summary_rows_html.append(f"""
              <tr>
                <td style="padding:8px 10px;border-bottom:1px solid #e2e8f0;font-weight:600;color:#0f172a;">
                  {html.escape(d['label'])}
                  <div style="font-size:11px;font-weight:400;color:#64748b;font-family:monospace;">{html.escape(mac)}</div>
                </td>
                <td style="padding:8px 10px;border-bottom:1px solid #e2e8f0;text-align:center;">{len(d['active_days'])} / {lookback_days}</td>
                <td style="padding:8px 10px;border-bottom:1px solid #e2e8f0;text-align:center;font-weight:700;color:#0f766e;">{_fmt_duration(d['total_activity_sec'])}</td>
                <td style="padding:8px 10px;border-bottom:1px solid #e2e8f0;text-align:right;font-family:monospace;color:#0369a1;">{_fmt_bytes(d['total_rx'])}</td>
                <td style="padding:8px 10px;border-bottom:1px solid #e2e8f0;text-align:right;font-family:monospace;color:#7e22ce;">{_fmt_bytes(d['total_tx'])}</td>
                <td style="padding:8px 10px;border-bottom:1px solid #e2e8f0;text-align:right;font-family:monospace;font-weight:700;">{_fmt_bytes(d['total_bytes'])}</td>
                <td style="padding:8px 10px;border-bottom:1px solid #e2e8f0;font-size:12px;">{html.escape(top_app_str)}</td>
              </tr>
            """)

            text_lines.append(
                f"{d['label']} ({mac}) | Days: {len(d['active_days'])}/{lookback_days} | "
                f"App Time: {_fmt_duration(d['total_activity_sec'])} | Down: {_fmt_bytes(d['total_rx'])} | Up: {_fmt_bytes(d['total_tx'])}"
            )

            if apps_sorted:
                app_trs = []
                for a in apps_sorted[:15]:
                    pct = (a["tot"] / d["total_bytes"] * 100.0) if d["total_bytes"] > 0 else 0.0
                    pk_dt = _ts_to_uk(a["peak_ts"])
                    pk_end = _ts_to_uk(a["peak_ts"] + 3600)
                    peak_win = f"{pk_dt.strftime('%a %d %b, %H:%M')}–{pk_end.strftime('%H:%M')}"
                    app_trs.append(f"""
                      <tr>
                        <td style="padding:6px 8px;border-bottom:1px solid #f1f5f9;font-weight:600;color:#0f172a;">
                          {html.escape(a['app'])}
                          <span style="font-size:10px;color:#64748b;font-weight:400;"> ({html.escape(a['category'])})</span>
                        </td>
                        <td style="padding:6px 8px;border-bottom:1px solid #f1f5f9;font-weight:700;color:#0f766e;text-align:center;">{_fmt_duration(a['act'])}</td>
                        <td style="padding:6px 8px;border-bottom:1px solid #f1f5f9;text-align:right;font-family:monospace;">{_fmt_bytes(a['tot'])} <span style="color:#64748b;font-size:10px;">({pct:.1f}%)</span></td>
                        <td style="padding:6px 8px;border-bottom:1px solid #f1f5f9;text-align:right;font-family:monospace;color:#0369a1;">{_fmt_bytes(a['rx'])}</td>
                        <td style="padding:6px 8px;border-bottom:1px solid #f1f5f9;text-align:right;font-family:monospace;color:#7e22ce;">{_fmt_bytes(a['tx'])}</td>
                        <td style="padding:6px 8px;border-bottom:1px solid #f1f5f9;font-size:11px;color:#475569;">{html.escape(peak_win)}</td>
                      </tr>
                    """)
                    text_lines.append(
                        f"  App: {a['app']} | Time: {_fmt_duration(a['act'])} | Total: {_fmt_bytes(a['tot'])} "
                        f"(Down {_fmt_bytes(a['rx'])} / Up {_fmt_bytes(a['tx'])}) | Peak: {peak_win}"
                    )

                apps_table_html = f"""
                  <table style="width:100%;border-collapse:collapse;font-size:12px;margin-top:8px;">
                    <thead>
                      <tr style="background:#f8fafc;color:#475569;text-align:left;">
                        <th style="padding:6px 8px;border-bottom:1px solid #cbd5e1;">Application</th>
                        <th style="padding:6px 8px;border-bottom:1px solid #cbd5e1;text-align:center;">Active Time</th>
                        <th style="padding:6px 8px;border-bottom:1px solid #cbd5e1;text-align:right;">Total Traffic</th>
                        <th style="padding:6px 8px;border-bottom:1px solid #cbd5e1;text-align:right;">Download</th>
                        <th style="padding:6px 8px;border-bottom:1px solid #cbd5e1;text-align:right;">Upload</th>
                        <th style="padding:6px 8px;border-bottom:1px solid #cbd5e1;">Peak Window</th>
                      </tr>
                    </thead>
                    <tbody>{''.join(app_trs)}</tbody>
                  </table>
                """
            else:
                apps_table_html = (
                    '<div style="font-size:12px;color:#64748b;margin-top:8px;">'
                    'No hourly application traffic recorded yet for this device in this period.'
                    '</div>'
                )

            hourly_items = sorted(d["hours"].items(), key=lambda kv: kv[0], reverse=True)
            active_slots = [(ts, hv) for ts, hv in hourly_items if hv["tot"] >= 102400 or hv["act"] >= 60][:30]
            if active_slots:
                slot_trs = []
                for b_ts, hv in active_slots:
                    dt_s = _ts_to_uk(b_ts)
                    dt_e = _ts_to_uk(b_ts + 3600)
                    slot_lbl = f"{dt_s.strftime('%a %d %b, %H:%M')}–{dt_e.strftime('%H:%M')}"
                    top_slot_apps = sorted(hv["apps"].items(), key=lambda x: (x[1][0], x[1][1]), reverse=True)[:4]
                    apps_str = ", ".join(
                        f"{nm} ({_fmt_duration(a_sec)}, {_fmt_bytes(a_tot)})"
                        for nm, (a_sec, a_tot) in top_slot_apps
                    )
                    slot_trs.append(f"""
                      <tr>
                        <td style="padding:5px 8px;border-bottom:1px solid #f1f5f9;font-family:monospace;white-space:nowrap;">{html.escape(slot_lbl)}</td>
                        <td style="padding:5px 8px;border-bottom:1px solid #f1f5f9;text-align:right;font-family:monospace;white-space:nowrap;">{_fmt_bytes(hv['tot'])}</td>
                        <td style="padding:5px 8px;border-bottom:1px solid #f1f5f9;font-size:11px;color:#334155;">{html.escape(apps_str)}</td>
                      </tr>
                    """)
                timeline_html = f"""
                  <div style="margin-top:12px;">
                    <div style="font-size:11px;font-weight:700;color:#475569;text-transform:uppercase;letter-spacing:0.04em;margin-bottom:4px;">Hourly Application Timeline (Most Recent Active Windows)</div>
                    <table style="width:100%;border-collapse:collapse;font-size:11px;">
                      <thead>
                        <tr style="background:#f8fafc;color:#475569;text-align:left;">
                          <th style="padding:5px 8px;border-bottom:1px solid #cbd5e1;">Date / Time</th>
                          <th style="padding:5px 8px;border-bottom:1px solid #cbd5e1;text-align:right;">Total</th>
                          <th style="padding:5px 8px;border-bottom:1px solid #cbd5e1;">Most Active Applications (Time, Data)</th>
                        </tr>
                      </thead>
                      <tbody>{''.join(slot_trs)}</tbody>
                    </table>
                  </div>
                """
            else:
                timeline_html = ""

            detail_sections_html.append(f"""
              <div style="margin-top:18px;padding:12px 14px;border:1px solid #cbd5e1;border-radius:8px;background:#ffffff;">
                <div style="display:flex;justify-content:space-between;align-items:baseline;flex-wrap:wrap;gap:6px;">
                  <div style="font-size:15px;font-weight:700;color:#0f172a;">{html.escape(d['label'])}</div>
                  <div style="font-size:11px;color:#64748b;font-family:monospace;">MAC: {html.escape(mac)} • {len(d['active_hours'])} active hour(s) across {len(d['active_days'])} day(s)</div>
                </div>
                {apps_table_html}
                {timeline_html}
              </div>
            """)

        html_body = f"""<!DOCTYPE html>
<html>
<body style="margin:0;padding:20px;background:#f1f5f9;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Arial,sans-serif;color:#1e293b;">
  <div style="max-width:820px;margin:0 auto;background:#ffffff;border:1px solid #cbd5e1;border-radius:10px;overflow:hidden;">
    <div style="background:#0f172a;color:#ffffff;padding:18px 22px;border-bottom:4px solid {html.escape(brand['accent_color'])};">
      <div style="font-size:12px;text-transform:uppercase;letter-spacing:0.06em;color:#94a3b8;">{html.escape(brand['app_name'])}</div>
      <h1 style="margin:4px 0 0;font-size:20px;color:#ffffff;">{html.escape(report['name'])}</h1>
      <div style="font-size:12px;color:#cbd5e1;margin-top:4px;">Gateway: <strong>{html.escape(host_name)}</strong> • Period: <strong>{html.escape(period_str)}</strong></div>
      <div style="font-size:11px;color:#94a3b8;margin-top:2px;">Stored Coverage: {html.escape(cov_span_str)}</div>
    </div>

    <div style="padding:18px 22px;">
      {cov_banner_html}
      <h2 style="margin:0 0 10px;font-size:14px;text-transform:uppercase;letter-spacing:0.05em;color:#475569;">Device Summary</h2>
      <table style="width:100%;border-collapse:collapse;font-size:12px;border:1px solid #e2e8f0;">
        <thead>
          <tr style="background:#f8fafc;color:#475569;text-align:left;">
            <th style="padding:8px 10px;border-bottom:1px solid #cbd5e1;">Staff / Device</th>
            <th style="padding:8px 10px;border-bottom:1px solid #cbd5e1;text-align:center;">Days</th>
            <th style="padding:8px 10px;border-bottom:1px solid #cbd5e1;text-align:center;">App Active Time</th>
            <th style="padding:8px 10px;border-bottom:1px solid #cbd5e1;text-align:right;">Download</th>
            <th style="padding:8px 10px;border-bottom:1px solid #cbd5e1;text-align:right;">Upload</th>
            <th style="padding:8px 10px;border-bottom:1px solid #cbd5e1;text-align:right;">Total</th>
            <th style="padding:8px 10px;border-bottom:1px solid #cbd5e1;">Top App</th>
          </tr>
        </thead>
        <tbody>{''.join(summary_rows_html)}</tbody>
      </table>

      <h2 style="margin:22px 0 4px;font-size:14px;text-transform:uppercase;letter-spacing:0.05em;color:#475569;">Application Times &amp; Traffic per Device</h2>
      {''.join(detail_sections_html)}

      <div style="margin-top:18px;padding:10px 12px;border-radius:6px;background:#f8fafc;border:1px solid #e2e8f0;font-size:11px;color:#64748b;line-height:1.5;">
        <strong>Notes:</strong> Metrics reflect UniFi Traffic Identification (DPI) for devices connected to site Wi-Fi/LAN.
        Background push/sync traffic on locked smartphones can register active time and bytes even without active screen use; mobile 4G/5G traffic and randomized MAC addresses are outside gateway visibility.
      </div>
    </div>
  </div>
</body>
</html>"""

        return {
            "subject": subject,
            "html": html_body,
            "text": "\n".join(text_lines),
            "period": period_str,
            "stored_hours": stored_hours,
            "rows_count": len(raw_rows),
        }

    async def _send_report_by_id(report_id: int) -> Dict[str, Any]:
        conn = get_db()
        try:
            row = conn.execute("SELECT * FROM unifi_activity_reports WHERE id=?", (report_id,)).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Activity report not found.")
            report = dict(row)
        finally:
            conn.close()

        send_fn = getattr(app.state, "send_alert_email", None)
        if not send_fn:
            raise HTTPException(status_code=500, detail="Email module is not initialized.")

        now_ts = int(time.time())
        try:
            built = await _build_report_content(report)
            await send_fn(
                subject=built["subject"],
                body=built["text"],
                to_override=report["recipients"],
                html_body=built["html"],
            )
            conn = get_db()
            try:
                conn.execute(
                    "UPDATE unifi_activity_reports SET last_sent_ts=?, last_status='sent', last_error='' WHERE id=?",
                    (now_ts, report_id)
                )
                conn.commit()
            finally:
                conn.close()
            return {"status": "sent", "subject": built["subject"], "recipients": report["recipients"]}
        except Exception as e:
            err_txt = str(e.detail if isinstance(e, HTTPException) else e)[:300]
            conn = get_db()
            try:
                conn.execute(
                    "UPDATE unifi_activity_reports SET last_status='error', last_error=? WHERE id=?",
                    (err_txt, report_id)
                )
                conn.commit()
            finally:
                conn.close()
            if isinstance(e, HTTPException):
                raise
            raise HTTPException(status_code=500, detail=f"Failed to send report: {err_txt}")

    def _is_report_due(r: Dict[str, Any], uk_now: datetime) -> bool:
        if not r.get("enabled"):
            return False
        if uk_now.weekday() != int(r.get("schedule_day") or 0):
            return False
        sched_min = _parse_hhmm(r.get("schedule_time") or "08:00", 480)
        cur_min = uk_now.hour * 60 + uk_now.minute
        if not (sched_min <= cur_min < sched_min + 15):
            return False
        last_ts = int(r.get("last_sent_ts") or 0)
        if last_ts > 0 and _ts_to_uk(last_ts).date() == uk_now.date():
            return False
        return True

    async def _scheduler_loop():
        await asyncio.sleep(15)
        last_poll_ts = 0.0
        while True:
            try:
                await _sync_dpi_catalog_if_needed(force=False)
                uk_now = _get_uk_now()
                now_f = time.time()
                conn = get_db()
                try:
                    reports = [dict(r) for r in conn.execute("SELECT * FROM unifi_activity_reports WHERE enabled=1").fetchall()]
                finally:
                    conn.close()

                if reports and (now_f - last_poll_ts) >= HOURLY_POLL_INTERVAL_SEC:
                    last_poll_ts = now_f
                    for rep in reports:
                        if rep.get("connection_mode") in ("direct", "cloud"):
                            try:
                                await _poll_direct_or_cloud_hours(rep, hours_back=3, missing_only=True)
                            except Exception:
                                pass

                for rep in reports:
                    if _is_report_due(rep, uk_now):
                        try:
                            await _send_report_by_id(rep["id"])
                        except Exception as ex:
                            print(f"[unifi-reports] Scheduled report {rep['id']} failed: {ex}")
            except Exception as ex:
                print(f"[unifi-reports] Scheduler loop error: {ex}")
            await asyncio.sleep(60)

    @app.on_event("startup")
    async def _start_unifi_report_scheduler():
        nonlocal scheduler_task
        if scheduler_task is None or scheduler_task.done():
            scheduler_task = asyncio.create_task(_scheduler_loop())

    @app.on_event("shutdown")
    async def _stop_unifi_report_scheduler():
        if scheduler_task is not None and not scheduler_task.done():
            scheduler_task.cancel()

    @router.post("/api/unifi/reports/push")
    async def receive_unifi_collector_push(payload: CollectorPushPayload, request: Request):
        token = (request.headers.get("x-agent-token") or "").strip()
        expected = _get_agent_token()
        if not expected or not hmac.compare_digest(token, expected):
            raise HTTPException(status_code=403, detail="Invalid X-Agent-Token")

        rep_id = int(payload.report_id)
        conn = get_db()
        try:
            row = conn.execute("SELECT id, host_name FROM unifi_activity_reports WHERE id=?", (rep_id,)).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail=f"UniFi report ID #{rep_id} not found")
        finally:
            conn.close()

        now_ts = int(time.time())
        clients_saved = 0
        if payload.clients:
            c_tuples = []
            for c in payload.clients:
                if not isinstance(c, dict):
                    continue
                mac = _normalize_mac(c.get("mac") or c.get("macAddress"))
                if not mac:
                    continue
                name = str(c.get("name") or c.get("display_name") or c.get("hostname") or mac).strip()[:120]
                c_tuples.append((
                    rep_id, mac, name,
                    str(c.get("hostname") or "").strip()[:120],
                    str(c.get("oui") or c.get("type") or "").strip()[:80],
                    str(c.get("ip") or c.get("ipAddress") or "").strip()[:64],
                    str(c.get("essid") or "").strip()[:80],
                    1 if c.get("online") else 0,
                    int(c.get("last_seen") or now_ts),
                ))
            if c_tuples:
                conn = get_db()
                try:
                    conn.executemany(
                        """INSERT OR REPLACE INTO unifi_discovered_clients
                           (report_id, mac, name, hostname, oui, ip, essid, online, last_seen)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        c_tuples
                    )
                    conn.commit()
                    clients_saved = len(c_tuples)
                finally:
                    conn.close()

        rows_saved = 0
        for b in payload.buckets:
            if not isinstance(b, dict):
                continue
            b_ts = int(b.get("bucket_ts") or 0)
            if b_ts <= 0:
                continue
            if b_ts > 10_000_000_000:
                b_ts //= 1000
            entries = b.get("entries")
            if isinstance(entries, list):
                rows_saved += _upsert_hourly_rows(rep_id, b_ts, entries, filter_macs=None)
            elif isinstance(b.get("raw"), dict):
                parsed = _parse_v2_traffic_entries(b["raw"])
                rows_saved += _upsert_hourly_rows(rep_id, b_ts, parsed, filter_macs=None)

        conn = get_db()
        try:
            if payload.gateway_name and payload.gateway_name.strip():
                conn.execute(
                    "UPDATE unifi_activity_reports SET last_push_ts=?, host_name=CASE WHEN host_name='' THEN ? ELSE host_name END WHERE id=?",
                    (now_ts, payload.gateway_name.strip()[:120], rep_id)
                )
            else:
                conn.execute("UPDATE unifi_activity_reports SET last_push_ts=? WHERE id=?", (now_ts, rep_id))
            conn.commit()
        finally:
            conn.close()

        return {"status": "ok", "clients_saved": clients_saved, "traffic_rows_saved": rows_saved}

    @router.get("/api/unifi/reports")
    async def list_unifi_reports(sess: Dict = Depends(require_session)):
        _require_report_role(sess)
        conn = get_db()
        try:
            rows = [dict(r) for r in conn.execute("SELECT * FROM unifi_activity_reports ORDER BY id ASC").fetchall()]
            stats_map = {
                int(r["report_id"]): dict(r)
                for r in conn.execute(
                    """SELECT report_id, COUNT(*) AS c, COUNT(DISTINCT bucket_ts) AS hrs,
                              MIN(bucket_ts) AS min_ts, MAX(bucket_ts) AS max_ts
                       FROM unifi_app_traffic_hourly
                       GROUP BY report_id"""
                ).fetchall()
            }
            c_counts = {
                int(r["report_id"]): int(r["c"])
                for r in conn.execute("SELECT report_id, COUNT(*) AS c FROM unifi_discovered_clients GROUP BY report_id").fetchall()
            }
        finally:
            conn.close()

        out = []
        for r in rows:
            rid = int(r["id"])
            st = stats_map.get(rid, {})
            hrs = int(st.get("hrs") or 0)
            mn = int(st.get("min_ts") or 0)
            mx = int(st.get("max_ts") or 0)
            cov_label = (
                f"{hrs}h ({_ts_to_uk(mn).strftime('%d %b %H:%M')} – {_ts_to_uk(mx + 3600).strftime('%d %b %H:%M')})"
                if hrs > 0 and mn and mx
                else "0h stored"
            )
            out.append({
                "id": rid,
                "name": r["name"],
                "connection_mode": r.get("connection_mode") or "cloud",
                "host_id": r["host_id"] or "",
                "host_name": r["host_name"] or "",
                "site_ref": r["site_ref"] or "default",
                "local_url": r.get("local_url") or "",
                "local_user": r.get("local_user") or "",
                "has_local_pass": bool((r.get("local_pass") or "").strip()),
                "verify_ssl": bool(r.get("verify_ssl", 0)),
                "has_custom_key": bool((r.get("custom_api_key") or "").strip()),
                "recipients": r["recipients"],
                "devices": _parse_devices_list(r.get("devices_json") or "[]"),
                "enabled": bool(r["enabled"]),
                "schedule_day": int(r["schedule_day"] or 0),
                "schedule_day_name": DAY_NAMES[max(0, min(6, int(r["schedule_day"] or 0)))],
                "schedule_time": r["schedule_time"] or "08:00",
                "lookback_days": int(r["lookback_days"] or 7),
                "include_dpi": bool(r["include_dpi"]),
                "last_sent_ts": int(r["last_sent_ts"] or 0),
                "last_push_ts": int(r.get("last_push_ts") or 0),
                "traffic_rows": int(st.get("c") or 0),
                "hours_stored": hrs,
                "coverage_label": cov_label,
                "discovered_clients": c_counts.get(rid, 0),
                "last_status": r["last_status"] or "",
                "last_error": r["last_error"] or "",
            })

        return {
            "server_time_uk": _get_uk_now().strftime("%a %d %b %H:%M UK"),
            "dpi_catalog_count": len(dpi_cache),
            "reports": out,
        }

    @router.post("/api/unifi/reports/{report_id}/backfill")
    async def backfill_unifi_report(report_id: int, sess: Dict = Depends(require_session)):
        _require_report_role(sess)
        conn = get_db()
        try:
            row = conn.execute("SELECT * FROM unifi_activity_reports WHERE id=?", (report_id,)).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Activity report not found.")
            report = dict(row)
        finally:
            conn.close()

        if (report.get("connection_mode") or "cloud") == "push_agent":
            hrs = max(24, min(744, int(report.get("lookback_days") or 7) * 24))
            raise HTTPException(
                status_code=400,
                detail=f"This report uses On-Site Push Collector. Run C:\\Scripts\\UniFiCollector_Report_{report_id}.ps1 -BackfillHours {hrs} on your on-site Windows server to pull {report.get('lookback_days', 7)} days."
            )

        hrs = max(24, min(744, int(report.get("lookback_days") or 7) * 24))
        res = await _poll_direct_or_cloud_hours(report, hours_back=hrs, missing_only=False)
        return {"status": "ok", "requested_hours": hrs, **res}

    @router.get("/api/unifi/reports/{report_id}/collector-script")
    async def get_collector_script(report_id: int, request: Request, sess: Dict = Depends(require_session)):
        if sess.get("role") != "full":
            raise HTTPException(status_code=403, detail="Full admin permissions required to generate collector scripts.")
        conn = get_db()
        try:
            row = conn.execute("SELECT * FROM unifi_activity_reports WHERE id=?", (report_id,)).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Report not found.")
            rep = dict(row)
        finally:
            conn.close()

        host = request.headers.get("x-forwarded-host") or request.headers.get("host") or "status.monster-it.co.uk"
        proto = request.headers.get("x-forwarded-proto") or "https"
        push_url = f"{proto}://{host}/api/unifi/reports/push"
        agent_token = _get_agent_token()
        site_ref = (rep.get("site_ref") or "default").strip() or "default"
        gw_url = (rep.get("local_url") or "https://192.168.1.1").strip().rstrip("/")
        gw_user = (rep.get("local_user") or "unifi-readonly").strip()
        rep_name = (rep.get("name") or f"Report {report_id}").replace('"', "'")
        backfill_hours = str(max(24, min(744, int(rep.get("lookback_days") or 7) * 24)))

        replacements = {
            "__GW_URL__": gw_url,
            "__UF_USER__": gw_user,
            "__SITE_REF__": site_ref,
            "__PORTAL_URL__": push_url,
            "__AGENT_TOKEN__": agent_token,
            "__REPORT_ID__": str(report_id),
            "__REP_NAME__": rep_name,
            "__BACKFILL_HOURS__": backfill_hours,
        }
        ps_script = PS_COLLECTOR_TEMPLATE
        bash_script = BASH_COLLECTOR_TEMPLATE
        for k, v in replacements.items():
            ps_script = ps_script.replace(k, v)
            bash_script = bash_script.replace(k, v)

        return {"powershell": ps_script, "bash": bash_script, "report_id": report_id, "backfill_hours": int(backfill_hours)}

    @router.post("/api/unifi/reports/discover-clients")
    async def discover_unifi_clients(req: DiscoverClientsPayload, sess: Dict = Depends(require_session)):
        _require_report_role(sess)
        mode = (req.connection_mode or "push_agent").strip()
        site_ref = (req.site_ref or "default").strip() or "default"

        if mode == "push_agent":
            if not req.report_id:
                raise HTTPException(
                    status_code=400,
                    detail="Save this Push Collector report first, run the 1-Click Collector script once on an on-site machine (e.g. Hyper-V), then click Load Devices."
                )
            conn = get_db()
            try:
                rows = [
                    dict(r)
                    for r in conn.execute(
                        "SELECT * FROM unifi_discovered_clients WHERE report_id=? ORDER BY online DESC, last_seen DESC, name ASC",
                        (int(req.report_id),)
                    ).fetchall()
                ]
            finally:
                conn.close()
            if not rows:
                raise HTTPException(
                    status_code=400,
                    detail="No devices pushed yet for this report. Click '📋 1-Click Collector' on the report card and run the script once on your client's on-site server."
                )
            for r in rows:
                r["online"] = bool(r["online"])
            return {"clients": rows, "count": len(rows), "sources": ["on_site_push"]}

        if mode == "direct":
            local_url = (req.local_url or "").strip()
            local_user = (req.local_user or "").strip()
            local_pass = (req.local_pass or "").strip()
            verify_ssl = bool(req.verify_ssl)
            if req.report_id and (not local_pass or not local_url):
                conn = get_db()
                try:
                    ex = conn.execute("SELECT local_url, local_user, local_pass, verify_ssl FROM unifi_activity_reports WHERE id=?", (int(req.report_id),)).fetchone()
                    if ex:
                        local_url = local_url or (ex["local_url"] or "")
                        local_user = local_user or (ex["local_user"] or "")
                        local_pass = local_pass or (ex["local_pass"] or "")
                        verify_ssl = bool(ex["verify_ssl"])
                finally:
                    conn.close()

            client = await _login_direct_gateway(local_url, local_user, local_pass, verify_ssl)
            merged: Dict[str, Dict[str, Any]] = {}
            try:
                try:
                    ru = await client.get(f"/proxy/network/api/s/{site_ref}/rest/user", headers={"Accept": "application/json"})
                    if ru.status_code == 200:
                        for u in ru.json().get("data") or []:
                            mac = _normalize_mac(u.get("mac"))
                            if mac:
                                merged[mac] = {
                                    "mac": mac,
                                    "name": str(u.get("name") or u.get("hostname") or u.get("oui") or mac).strip(),
                                    "hostname": str(u.get("hostname") or "").strip(),
                                    "oui": str(u.get("oui") or "").strip(),
                                    "ip": str(u.get("fixed_ip") or "").strip(),
                                    "essid": "",
                                    "online": False,
                                    "last_seen": int(u.get("last_seen") or 0),
                                }
                except Exception:
                    pass
                try:
                    ra = await client.get(f"/proxy/network/v2/api/site/{site_ref}/clients/active?includeTrafficUsage=true", headers={"Accept": "application/json"})
                    if ra.status_code == 200 and isinstance(ra.json(), list):
                        for c in ra.json():
                            mac = _normalize_mac(c.get("mac"))
                            if mac:
                                prev = merged.get(mac, {})
                                merged[mac] = {
                                    "mac": mac,
                                    "name": str(c.get("display_name") or c.get("name") or prev.get("name") or c.get("hostname") or mac).strip(),
                                    "hostname": str(c.get("hostname") or prev.get("hostname") or "").strip(),
                                    "oui": str(c.get("oui") or prev.get("oui") or "").strip(),
                                    "ip": str(c.get("ip") or prev.get("ip") or "").strip(),
                                    "essid": str(c.get("essid") or ("Wired" if c.get("is_wired") else "")).strip(),
                                    "online": True,
                                    "last_seen": int(time.time()),
                                }
                except Exception:
                    pass
            finally:
                await client.aclose()

            clients_list = sorted(merged.values(), key=lambda x: (not x["online"], -(x["last_seen"] or 0), x["name"].lower()))
            return {"clients": clients_list, "count": len(clients_list), "sources": ["direct_gateway"]}

        host_id = (req.host_id or "").strip()
        if not host_id:
            raise HTTPException(status_code=400, detail="Select a UniFi console first.")

        override_key = (req.custom_api_key or "").strip()
        if not override_key and req.report_id:
            conn = get_db()
            try:
                r = conn.execute("SELECT custom_api_key FROM unifi_activity_reports WHERE id=?", (int(req.report_id),)).fetchone()
                if r and r["custom_api_key"]:
                    override_key = str(r["custom_api_key"]).strip()
            finally:
                conn.close()

        api_key = _resolve_api_key(override_key)
        if not api_key:
            raise HTTPException(status_code=400, detail="No UniFi API key configured.")

        headers = {"X-API-KEY": api_key, "Accept": "application/json"}
        merged = {}
        sources = []
        async with httpx.AsyncClient(timeout=20.0) as client:
            rs = await client.get(f"{UNIFI_BASE}/v1/connector/consoles/{host_id}/proxy/network/integration/v1/sites", headers=headers)
            if rs.status_code == 403:
                raise HTTPException(
                    status_code=403,
                    detail="HTTP 403 from Cloud Connector. For client consoles like Asterix-Firewall, switch Connection Mode to 'On-Site Push Collector' (runs on Hyper-V with zero open ports)."
                )
            if rs.status_code == 200:
                sites = rs.json().get("data") or []
                for s in sites[:3]:
                    sid = s.get("id")
                    if not sid:
                        continue
                    rc = await client.get(
                        f"{UNIFI_BASE}/v1/connector/consoles/{host_id}/proxy/network/integration/v1/sites/{sid}/clients",
                        headers=headers,
                        params={"limit": 200}
                    )
                    if rc.status_code == 200:
                        sources.append("integration_v1")
                        for c in rc.json().get("data") or []:
                            mac = _normalize_mac(c.get("macAddress"))
                            if mac:
                                merged[mac] = {
                                    "mac": mac,
                                    "name": str(c.get("name") or mac).strip(),
                                    "hostname": "",
                                    "oui": str(c.get("type") or "").strip(),
                                    "ip": str(c.get("ipAddress") or "").strip(),
                                    "essid": str(c.get("type") or "").strip(),
                                    "online": True,
                                    "last_seen": int(time.time()),
                                }

        clients_list = sorted(merged.values(), key=lambda x: (not x["online"], x["name"].lower()))
        return {"clients": clients_list, "count": len(clients_list), "sources": list(set(sources))}

    @router.post("/api/unifi/reports")
    async def create_unifi_report(req: UnifiReportPayload, sess: Dict = Depends(require_session)):
        _require_report_role(sess)
        name = (req.name or "").strip()[:120]
        mode = req.connection_mode if req.connection_mode in ("push_agent", "direct", "cloud") else "push_agent"
        recipients = (req.recipients or "").strip()
        if not name or not recipients:
            raise HTTPException(status_code=400, detail="Report name and recipient email(s) are required.")
        if mode == "cloud" and not (req.host_id or "").strip():
            raise HTTPException(status_code=400, detail="Select a UniFi console for Cloud Connector mode.")
        if mode == "direct" and not (req.local_url or "").strip():
            raise HTTPException(status_code=400, detail="Enter a Gateway URL for Direct Gateway mode.")

        clean_devs = []
        seen = set()
        for d in req.devices:
            m = _normalize_mac(d.mac)
            if m and m not in seen:
                seen.add(m)
                clean_devs.append({"mac": m, "label": (d.label or "").strip()[:80]})
        if mode != "push_agent" and not clean_devs:
            raise HTTPException(status_code=400, detail="Select or add at least one device MAC address.")

        is_full = sess.get("role") == "full"
        custom_key = (req.custom_api_key or "").strip() if is_full else ""
        local_pass = (req.local_pass or "").strip() if is_full else ""
        sched_day = max(0, min(6, int(req.schedule_day)))
        sched_time = req.schedule_time.strip() if len(req.schedule_time.strip()) == 5 else "08:00"
        lookback = max(1, min(31, int(req.lookback_days or 7)))

        conn = get_db()
        try:
            cur = conn.execute(
                """INSERT INTO unifi_activity_reports
                   (name, connection_mode, host_id, host_name, site_ref, local_url, local_user, local_pass,
                    verify_ssl, custom_api_key, recipients, devices_json, enabled, schedule_day,
                    schedule_time, lookback_days, include_dpi, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    name, mode, (req.host_id or "").strip(),
                    (req.host_name or req.local_url or req.host_id or name).strip()[:120],
                    (req.site_ref or "default").strip() or "default",
                    (req.local_url or "").strip().rstrip("/"),
                    (req.local_user or "").strip(),
                    local_pass,
                    1 if req.verify_ssl else 0,
                    custom_key, recipients, json.dumps(clean_devs),
                    1 if req.enabled else 0, sched_day, sched_time, lookback,
                    1 if req.include_dpi else 0, int(time.time())
                )
            )
            conn.commit()
            return {"status": "created", "id": cur.lastrowid}
        finally:
            conn.close()

    @router.put("/api/unifi/reports/{report_id}")
    async def update_unifi_report(report_id: int, req: UnifiReportPayload, sess: Dict = Depends(require_session)):
        _require_report_role(sess)
        conn = get_db()
        try:
            existing = conn.execute("SELECT * FROM unifi_activity_reports WHERE id=?", (report_id,)).fetchone()
            if not existing:
                raise HTTPException(status_code=404, detail="Activity report not found.")
            ex_key = existing["custom_api_key"] or ""
            ex_pass = existing["local_pass"] or ""
        finally:
            conn.close()

        name = (req.name or "").strip()[:120]
        mode = req.connection_mode if req.connection_mode in ("push_agent", "direct", "cloud") else "push_agent"
        recipients = (req.recipients or "").strip()
        if not name or not recipients:
            raise HTTPException(status_code=400, detail="Report name and recipient email(s) are required.")

        clean_devs = []
        seen = set()
        for d in req.devices:
            m = _normalize_mac(d.mac)
            if m and m not in seen:
                seen.add(m)
                clean_devs.append({"mac": m, "label": (d.label or "").strip()[:80]})

        is_full = sess.get("role") == "full"
        if is_full:
            new_key = "" if req.clear_custom_key else ((req.custom_api_key or "").strip() or ex_key)
            new_pass = "" if req.clear_local_pass else ((req.local_pass or "").strip() or ex_pass)
        else:
            new_key = ex_key
            new_pass = ex_pass

        sched_day = max(0, min(6, int(req.schedule_day)))
        sched_time = req.schedule_time.strip() if len(req.schedule_time.strip()) == 5 else "08:00"
        lookback = max(1, min(31, int(req.lookback_days or 7)))

        conn = get_db()
        try:
            conn.execute(
                """UPDATE unifi_activity_reports
                   SET name=?, connection_mode=?, host_id=?, host_name=?, site_ref=?, local_url=?, local_user=?,
                       local_pass=?, verify_ssl=?, custom_api_key=?, recipients=?, devices_json=?, enabled=?,
                       schedule_day=?, schedule_time=?, lookback_days=?, include_dpi=?
                   WHERE id=?""",
                (
                    name, mode, (req.host_id or "").strip(),
                    (req.host_name or req.local_url or req.host_id or name).strip()[:120],
                    (req.site_ref or "default").strip() or "default",
                    (req.local_url or "").strip().rstrip("/"),
                    (req.local_user or "").strip(),
                    new_pass,
                    1 if req.verify_ssl else 0,
                    new_key, recipients, json.dumps(clean_devs),
                    1 if req.enabled else 0, sched_day, sched_time, lookback,
                    1 if req.include_dpi else 0, report_id
                )
            )
            conn.commit()
        finally:
            conn.close()
        return {"status": "updated"}

    @router.delete("/api/unifi/reports/{report_id}")
    async def delete_unifi_report(report_id: int, sess: Dict = Depends(require_session)):
        _require_report_role(sess)
        conn = get_db()
        try:
            conn.execute("DELETE FROM unifi_app_traffic_hourly WHERE report_id=?", (report_id,))
            conn.execute("DELETE FROM unifi_polled_hours WHERE report_id=?", (report_id,))
            conn.execute("DELETE FROM unifi_discovered_clients WHERE report_id=?", (report_id,))
            conn.execute("DELETE FROM unifi_activity_reports WHERE id=?", (report_id,))
            conn.commit()
        finally:
            conn.close()
        return {"status": "deleted"}

    @router.post("/api/unifi/reports/{report_id}/preview")
    async def preview_unifi_report(report_id: int, sess: Dict = Depends(require_session)):
        _require_report_role(sess)
        conn = get_db()
        try:
            row = conn.execute("SELECT * FROM unifi_activity_reports WHERE id=?", (report_id,)).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Activity report not found.")
            report = dict(row)
        finally:
            conn.close()
        return await _build_report_content(report)

    @router.post("/api/unifi/reports/{report_id}/send")
    async def send_unifi_report_now(report_id: int, sess: Dict = Depends(require_session)):
        _require_report_role(sess)
        return await _send_report_by_id(report_id)

    app.include_router(router)
