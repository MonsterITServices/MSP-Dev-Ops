import os
import re
import time
import base64
import shutil
import secrets
from typing import Dict, Any, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

router = APIRouter()

BRANDING_DIR = "/app/data/branding"
LIVECHAT_ICON_PATH = "/app/data/LogoIcon.png"
FALLBACK_LOGO_PATH = "/app/img/logo.gif"
FALLBACK_ICON_PATH = "/app/img/frame1.png"
MAX_IMAGE_BYTES = 5 * 1024 * 1024

HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
EMBED_DOMAIN_RE = re.compile(r"^https?://[a-zA-Z0-9.*:-]+$")

ALLOWED_MIMES = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/gif": ".gif",
    "image/webp": ".webp",
}

DEFAULT_BRANDING: Dict[str, Any] = {
    "app_name": "Monster IT Operations Portal",
    "short_name": "Monster IT Ops",
    "support_name": "Monster IT Live Support",
    "tagline": "Infrastructure, Ticketing & Live Support",
    "whmcs_admin_url": "",
    "accent_color": "#5CA898",
    "accent_hover": "#5CE9CB",
    "widget_position": "left",
    "widget_label": "Live Support",
    "embed_domains": "https://*.monster-it.co.uk https://monster-it.co.uk",
    "logo_file": "",
    "icon_file": "",
    "updated_at": 0,
}


class BrandingUpdatePayload(BaseModel):
    app_name: Optional[str] = None
    short_name: Optional[str] = None
    support_name: Optional[str] = None
    tagline: Optional[str] = None
    whmcs_admin_url: Optional[str] = None
    accent_color: Optional[str] = None
    accent_hover: Optional[str] = None
    widget_position: Optional[str] = None
    widget_label: Optional[str] = None
    embed_domains: Optional[str] = None
    logo_data: Optional[str] = None
    logo_mime: Optional[str] = None
    clear_logo: bool = False
    icon_data: Optional[str] = None
    icon_mime: Optional[str] = None
    clear_icon: bool = False


def contrast_text_color(hex_color: str) -> str:
    """Return dark or white text color based on background luminance."""
    c = (hex_color or "#5CA898").lstrip("#")
    if len(c) != 6:
        return "#052e16"
    try:
        r, g, b = int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
        lum = (0.299 * r + 0.587 * g + 0.114 * b) / 255.0
        return "#052e16" if lum > 0.52 else "#ffffff"
    except Exception:
        return "#052e16"


def get_branding_dict(conn) -> Dict[str, Any]:
    """Safe reader callable from any module (app.py, livechat_api.py, etc.)."""
    out = dict(DEFAULT_BRANDING)
    try:
        row = conn.execute("SELECT * FROM branding_settings WHERE id=1").fetchone()
        if row:
            d = dict(row)
            for k in out:
                if k in d and d[k] is not None and (d[k] != "" or k in ("tagline", "whmcs_admin_url", "logo_file", "icon_file")):
                    out[k] = d[k]
    except Exception:
        pass
    out["accent_text"] = contrast_text_color(out["accent_color"])
    return out


def _sanitize_embed_domains(raw: str) -> str:
    tokens = re.split(r"[\s,]+", (raw or "").strip())
    clean = []
    for t in tokens:
        t = t.strip().rstrip("/")
        if not t:
            continue
        if EMBED_DOMAIN_RE.match(t) and t not in clean:
            clean.append(t)
    return " ".join(clean[:20])


def _save_brand_image(prefix: str, data_b64: str, mime_hint: str) -> tuple[str, str, bytes]:
    raw_str = (data_b64 or "").strip()
    detected_mime = (mime_hint or "").split(";")[0].strip().lower()
    if raw_str.startswith("data:") and "," in raw_str:
        header, b64_part = raw_str.split(",", 1)
        if not detected_mime:
            detected_mime = header[5:].split(";")[0].strip().lower()
    else:
        b64_part = raw_str

    if detected_mime not in ALLOWED_MIMES:
        raise HTTPException(
            status_code=400,
            detail="Unsupported image format. Upload PNG, JPG, GIF, or WebP (SVG is not permitted)."
        )

    try:
        raw_bytes = base64.b64decode(b64_part.strip())
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid base64 image data.")

    if not raw_bytes or len(raw_bytes) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=400, detail="Image must be under 5 MB.")

    ext = ALLOWED_MIMES[detected_mime]
    filename = f"{prefix}_{int(time.time())}_{secrets.token_hex(4)}{ext}"
    os.makedirs(BRANDING_DIR, exist_ok=True)
    with open(os.path.join(BRANDING_DIR, filename), "wb") as f:
        f.write(raw_bytes)

    return filename, detected_mime, raw_bytes


def register_branding(app, get_db, require_session):
    os.makedirs(BRANDING_DIR, exist_ok=True)

    def _ensure_table():
        conn = get_db()
        try:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS branding_settings (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    app_name TEXT DEFAULT 'Monster IT Operations Portal',
                    short_name TEXT DEFAULT 'Monster IT Ops',
                    support_name TEXT DEFAULT 'Monster IT Live Support',
                    tagline TEXT DEFAULT 'Infrastructure, Ticketing & Live Support',
                    whmcs_admin_url TEXT DEFAULT '',
                    accent_color TEXT DEFAULT '#5CA898',
                    accent_hover TEXT DEFAULT '#5CE9CB',
                    widget_position TEXT DEFAULT 'left',
                    widget_label TEXT DEFAULT 'Live Support',
                    embed_domains TEXT DEFAULT 'https://*.monster-it.co.uk https://monster-it.co.uk',
                    logo_file TEXT DEFAULT '',
                    icon_file TEXT DEFAULT '',
                    updated_at INTEGER DEFAULT 0
                )
            """)
            existing = {r["name"] for r in conn.execute("PRAGMA table_info(branding_settings)").fetchall()}
            migrations = (
                ("support_name", "support_name TEXT DEFAULT 'Monster IT Live Support'"),
                ("accent_color", "accent_color TEXT DEFAULT '#5CA898'"),
                ("accent_hover", "accent_hover TEXT DEFAULT '#5CE9CB'"),
                ("widget_position", "widget_position TEXT DEFAULT 'left'"),
                ("widget_label", "widget_label TEXT DEFAULT 'Live Support'"),
                ("embed_domains", "embed_domains TEXT DEFAULT 'https://*.monster-it.co.uk https://monster-it.co.uk'"),
            )
            for col_name, col_def in migrations:
                if col_name not in existing:
                    conn.execute(f"ALTER TABLE branding_settings ADD COLUMN {col_def}")

            conn.execute(
                "INSERT OR IGNORE INTO branding_settings (id, updated_at) VALUES (1, ?)",
                (int(time.time()),)
            )
            conn.commit()
        finally:
            conn.close()

    _ensure_table()

    def _remove_file_if_exists(fname: str):
        if not fname:
            return
        fpath = os.path.join(BRANDING_DIR, os.path.basename(fname))
        if os.path.isfile(fpath):
            try:
                os.remove(fpath)
            except OSError:
                pass

    @router.get("/api/branding/public")
    async def get_public_branding():
        conn = get_db()
        try:
            b = get_branding_dict(conn)
        finally:
            conn.close()

        has_custom_logo = bool(b["logo_file"] and os.path.isfile(os.path.join(BRANDING_DIR, os.path.basename(b["logo_file"]))))
        has_custom_icon = bool(b["icon_file"] and os.path.isfile(os.path.join(BRANDING_DIR, os.path.basename(b["icon_file"]))))
        ver = int(b.get("updated_at") or 0)
        return {
            "app_name": b["app_name"],
            "short_name": b["short_name"],
            "support_name": b["support_name"],
            "tagline": b["tagline"],
            "whmcs_admin_url": b["whmcs_admin_url"],
            "accent_color": b["accent_color"],
            "accent_hover": b["accent_hover"],
            "accent_text": b["accent_text"],
            "widget_position": b["widget_position"],
            "widget_label": b["widget_label"],
            "embed_domains": b["embed_domains"],
            "has_custom_logo": has_custom_logo,
            "has_custom_icon": has_custom_icon,
            "logo_url": f"/api/branding/logo?v={ver}" if has_custom_logo else "",
            "icon_url": f"/api/branding/icon?v={ver}" if has_custom_icon else "",
            "updated_at": ver,
        }

    @router.get("/api/branding/logo")
    async def serve_branding_logo():
        conn = get_db()
        try:
            b = get_branding_dict(conn)
        finally:
            conn.close()
        if b.get("logo_file"):
            fpath = os.path.join(BRANDING_DIR, os.path.basename(b["logo_file"]))
            if os.path.isfile(fpath):
                return FileResponse(fpath, headers={"Cache-Control": "public, max-age=3600"})
        if os.path.isfile(FALLBACK_LOGO_PATH):
            return FileResponse(FALLBACK_LOGO_PATH, headers={"Cache-Control": "public, max-age=3600"})
        raise HTTPException(status_code=404, detail="No logo configured")

    @router.get("/api/branding/icon")
    async def serve_branding_icon():
        conn = get_db()
        try:
            b = get_branding_dict(conn)
        finally:
            conn.close()
        if b.get("icon_file"):
            fpath = os.path.join(BRANDING_DIR, os.path.basename(b["icon_file"]))
            if os.path.isfile(fpath):
                return FileResponse(fpath, headers={"Cache-Control": "public, max-age=3600"})
        if os.path.isfile(LIVECHAT_ICON_PATH):
            return FileResponse(LIVECHAT_ICON_PATH, headers={"Cache-Control": "public, max-age=3600"})
        if os.path.isfile(FALLBACK_ICON_PATH):
            return FileResponse(FALLBACK_ICON_PATH, headers={"Cache-Control": "public, max-age=3600"})
        raise HTTPException(status_code=404, detail="No icon configured")

    @router.post("/api/branding/config")
    async def save_branding_config(req: BrandingUpdatePayload, sess: Dict = Depends(require_session)):
        if sess.get("role") != "full":
            raise HTTPException(status_code=403, detail="Full admin permissions required to change branding.")

        conn = get_db()
        try:
            cur = get_branding_dict(conn)
        finally:
            conn.close()

        app_name = (req.app_name if req.app_name is not None else cur["app_name"]).strip()[:100] or "Unified Operations Portal"
        short_name = (req.short_name if req.short_name is not None else cur["short_name"]).strip()[:40] or app_name[:40]
        support_name = (req.support_name if req.support_name is not None else cur["support_name"]).strip()[:80] or f"{short_name} Support"
        tagline = (req.tagline if req.tagline is not None else cur["tagline"]).strip()[:140]
        whmcs_admin_url = (req.whmcs_admin_url if req.whmcs_admin_url is not None else cur["whmcs_admin_url"]).strip().rstrip("/")[:250]

        if whmcs_admin_url and not (whmcs_admin_url.startswith("https://") or whmcs_admin_url.startswith("http://")):
            raise HTTPException(status_code=400, detail="WHMCS Admin URL must start with https:// or http://")

        accent_color = (req.accent_color if req.accent_color is not None else cur["accent_color"]).strip()
        accent_hover = (req.accent_hover if req.accent_hover is not None else cur["accent_hover"]).strip()
        if not HEX_COLOR_RE.match(accent_color) or not HEX_COLOR_RE.match(accent_hover):
            raise HTTPException(status_code=400, detail="Colors must be valid 6-digit hex codes (e.g. #5CA898).")

        widget_position = (req.widget_position if req.widget_position is not None else cur["widget_position"]).strip().lower()
        if widget_position not in ("left", "right"):
            widget_position = "left"

        widget_label = (req.widget_label if req.widget_label is not None else cur["widget_label"]).strip()[:40] or "Live Support"
        embed_domains = _sanitize_embed_domains(req.embed_domains if req.embed_domains is not None else cur["embed_domains"])

        logo_file = cur.get("logo_file") or ""
        icon_file = cur.get("icon_file") or ""

        if req.clear_logo:
            _remove_file_if_exists(logo_file)
            logo_file = ""
        elif req.logo_data:
            new_logo, _, _ = _save_brand_image("logo", req.logo_data, req.logo_mime or "")
            _remove_file_if_exists(logo_file)
            logo_file = new_logo

        if req.clear_icon:
            _remove_file_if_exists(icon_file)
            icon_file = ""
        elif req.icon_data:
            new_icon, icon_mime, _ = _save_brand_image("icon", req.icon_data, req.icon_mime or "")
            _remove_file_if_exists(icon_file)
            icon_file = new_icon
            if icon_mime == "image/png":
                try:
                    shutil.copy2(os.path.join(BRANDING_DIR, new_icon), LIVECHAT_ICON_PATH)
                except OSError:
                    pass

        now_ts = int(time.time())
        conn = get_db()
        try:
            conn.execute(
                """UPDATE branding_settings
                   SET app_name=?, short_name=?, support_name=?, tagline=?, whmcs_admin_url=?,
                       accent_color=?, accent_hover=?, widget_position=?, widget_label=?,
                       embed_domains=?, logo_file=?, icon_file=?, updated_at=?
                   WHERE id=1""",
                (
                    app_name, short_name, support_name, tagline, whmcs_admin_url,
                    accent_color, accent_hover, widget_position, widget_label,
                    embed_domains, logo_file, icon_file, now_ts
                )
            )
            conn.commit()
        finally:
            conn.close()

        return {"status": "saved", "updated_at": now_ts}

    app.include_router(router)
