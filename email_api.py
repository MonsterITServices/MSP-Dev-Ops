import time
import base64
import secrets
import smtplib
import asyncio
from email.message import EmailMessage
from urllib.parse import urlencode
from typing import Dict, Any, Optional

import httpx
from fastapi import APIRouter, HTTPException, Depends, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

router = APIRouter()
_OAUTH_STATES: Dict[str, Dict[str, Any]] = {}


class EmailConfigPayload(BaseModel):
    provider: str = "none"  # none, smtp, microsoft, google
    alert_to: str = ""
    from_email: str = ""
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_pass: Optional[str] = ""
    smtp_tls: bool = True
    ms_tenant_id: str = "common"
    ms_client_id: str = ""
    ms_client_secret: Optional[str] = ""
    google_client_id: str = ""
    google_client_secret: Optional[str] = ""


def _get_base_url(request: Request) -> str:
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    if not host.startswith("localhost") and not host.startswith("127.0.0.1"):
        proto = "https"
    return f"{proto}://{host}".rstrip("/")


def _parse_recipients(raw: Optional[str], fallback: Optional[str]) -> list[str]:
    source = raw if (raw is not None and str(raw).strip()) else (fallback or "")
    return [e.strip() for e in str(source).replace(";", ",").split(",") if e.strip()]


def register_email(app, get_db, require_session):
    def _ensure_table():
        conn = get_db()
        conn.execute("""
            CREATE TABLE IF NOT EXISTS email_config (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                provider TEXT DEFAULT 'none',
                alert_to TEXT DEFAULT '',
                from_email TEXT DEFAULT '',
                smtp_host TEXT DEFAULT '',
                smtp_port INTEGER DEFAULT 587,
                smtp_user TEXT DEFAULT '',
                smtp_pass TEXT DEFAULT '',
                smtp_tls INTEGER DEFAULT 1,
                ms_tenant_id TEXT DEFAULT 'common',
                ms_client_id TEXT DEFAULT '',
                ms_client_secret TEXT DEFAULT '',
                ms_refresh_token TEXT DEFAULT '',
                ms_connected_email TEXT DEFAULT '',
                google_client_id TEXT DEFAULT '',
                google_client_secret TEXT DEFAULT '',
                google_refresh_token TEXT DEFAULT '',
                google_connected_email TEXT DEFAULT ''
            )
        """)
        conn.execute("INSERT OR IGNORE INTO email_config (id) VALUES (1)")
        conn.commit()
        conn.close()

    _ensure_table()

    def _get_cfg() -> Dict[str, Any]:
        conn = get_db()
        row = conn.execute("SELECT * FROM email_config WHERE id=1").fetchone()
        conn.close()
        return dict(row) if row else {}

    def _send_via_smtp(cfg: Dict[str, Any], subject: str, body: str, to_override: Optional[str] = None, html_body: Optional[str] = None):
        host = (cfg.get("smtp_host") or "").strip()
        port = int(cfg.get("smtp_port") or 587)
        user = (cfg.get("smtp_user") or "").strip()
        pwd = cfg.get("smtp_pass") or ""
        use_tls = bool(cfg.get("smtp_tls", 1))
        sender = (cfg.get("from_email") or user).strip()
        recipients = _parse_recipients(to_override, cfg.get("alert_to"))

        if not host or not recipients:
            raise ValueError("SMTP host and recipient email are required.")

        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = sender
        msg["To"] = ", ".join(recipients)
        msg.set_content(body)
        if html_body:
            msg.add_alternative(html_body, subtype="html")

        if port == 465:
            with smtplib.SMTP_SSL(host, port, timeout=15) as server:
                if user and pwd:
                    server.login(user, pwd)
                server.send_message(msg)
        else:
            with smtplib.SMTP(host, port, timeout=15) as server:
                if use_tls:
                    server.starttls()
                if user and pwd:
                    server.login(user, pwd)
                server.send_message(msg)

    async def _send_via_microsoft(cfg: Dict[str, Any], subject: str, body: str, to_override: Optional[str] = None, html_body: Optional[str] = None):
        tenant = (cfg.get("ms_tenant_id") or "common").strip()
        client_id = (cfg.get("ms_client_id") or "").strip()
        client_secret = (cfg.get("ms_client_secret") or "").strip()
        refresh_token = (cfg.get("ms_refresh_token") or "").strip()
        recipients = _parse_recipients(to_override, cfg.get("alert_to"))

        if not (client_id and client_secret and refresh_token):
            raise ValueError("Microsoft 365 is not linked yet. Click 'Link Microsoft 365 Account' first.")
        if not recipients:
            raise ValueError("Recipient email is required.")

        async with httpx.AsyncClient(timeout=20.0) as client:
            r_tok = await client.post(
                f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token",
                data={
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "grant_type": "refresh_token",
                    "refresh_token": refresh_token,
                    "scope": "https://graph.microsoft.com/Mail.Send https://graph.microsoft.com/User.Read offline_access"
                }
            )
            if r_tok.status_code != 200:
                raise ValueError(f"Microsoft token refresh failed ({r_tok.status_code}): {r_tok.text[:200]}")

            tok_data = r_tok.json()
            access_token = tok_data["access_token"]
            if tok_data.get("refresh_token"):
                conn = get_db()
                conn.execute("UPDATE email_config SET ms_refresh_token=? WHERE id=1", (tok_data["refresh_token"],))
                conn.commit()
                conn.close()

            payload = {
                "message": {
                    "subject": subject,
                    "body": {
                        "contentType": "HTML" if html_body else "Text",
                        "content": html_body if html_body else body
                    },
                    "toRecipients": [{"emailAddress": {"address": r}} for r in recipients]
                },
                "saveToSentItems": "false"
            }
            r_send = await client.post(
                "https://graph.microsoft.com/v1.0/me/sendMail",
                headers={"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"},
                json=payload
            )
            if r_send.status_code not in (200, 202):
                raise ValueError(f"Microsoft Graph sendMail failed ({r_send.status_code}): {r_send.text[:200]}")

    async def _send_via_google(cfg: Dict[str, Any], subject: str, body: str, to_override: Optional[str] = None, html_body: Optional[str] = None):
        client_id = (cfg.get("google_client_id") or "").strip()
        client_secret = (cfg.get("google_client_secret") or "").strip()
        refresh_token = (cfg.get("google_refresh_token") or "").strip()
        recipients = _parse_recipients(to_override, cfg.get("alert_to"))

        if not (client_id and client_secret and refresh_token):
            raise ValueError("Google account is not linked yet. Click 'Link Google Account' first.")
        if not recipients:
            raise ValueError("Recipient email is required.")

        async with httpx.AsyncClient(timeout=20.0) as client:
            r_tok = await client.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "grant_type": "refresh_token",
                    "refresh_token": refresh_token
                }
            )
            if r_tok.status_code != 200:
                raise ValueError(f"Google token refresh failed ({r_tok.status_code}): {r_tok.text[:200]}")

            access_token = r_tok.json()["access_token"]

            msg = EmailMessage()
            msg["Subject"] = subject
            msg["To"] = ", ".join(recipients)
            if cfg.get("google_connected_email"):
                msg["From"] = cfg["google_connected_email"]
            msg.set_content(body)
            if html_body:
                msg.add_alternative(html_body, subtype="html")

            raw_b64 = base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")
            r_send = await client.post(
                "https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
                headers={"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"},
                json={"raw": raw_b64}
            )
            if r_send.status_code != 200:
                raise ValueError(f"Gmail API send failed ({r_send.status_code}): {r_send.text[:200]}")

    async def send_alert_email(subject: str, body: str, to_override: Optional[str] = None, html_body: Optional[str] = None):
        cfg = _get_cfg()
        provider = (cfg.get("provider") or "none").lower()
        if provider == "smtp":
            await asyncio.to_thread(_send_via_smtp, cfg, subject, body, to_override, html_body)
        elif provider == "microsoft":
            await _send_via_microsoft(cfg, subject, body, to_override, html_body)
        elif provider == "google":
            await _send_via_google(cfg, subject, body, to_override, html_body)
        else:
            raise ValueError("Email alerts are disabled (Provider is set to None in Email Alerts setup).")

    # Expose helper on app.state so other modules can trigger plain or HTML emails
    app.state.send_alert_email = send_alert_email

    @router.get("/api/email/config")
    async def get_email_config(request: Request, sess: Dict = Depends(require_session)):
        cfg = _get_cfg()
        base = _get_base_url(request)
        return {
            "provider": cfg.get("provider") or "none",
            "alert_to": cfg.get("alert_to") or "",
            "from_email": cfg.get("from_email") or "",
            "smtp_host": cfg.get("smtp_host") or "",
            "smtp_port": cfg.get("smtp_port") or 587,
            "smtp_user": cfg.get("smtp_user") or "",
            "has_smtp_pass": bool(cfg.get("smtp_pass")),
            "smtp_tls": bool(cfg.get("smtp_tls", 1)),
            "ms_tenant_id": cfg.get("ms_tenant_id") or "common",
            "ms_client_id": cfg.get("ms_client_id") or "",
            "has_ms_secret": bool(cfg.get("ms_client_secret")),
            "ms_connected": bool(cfg.get("ms_refresh_token")),
            "ms_connected_email": cfg.get("ms_connected_email") or "",
            "ms_redirect_uri": f"{base}/api/email/oauth/microsoft/callback",
            "google_client_id": cfg.get("google_client_id") or "",
            "has_google_secret": bool(cfg.get("google_client_secret")),
            "google_connected": bool(cfg.get("google_refresh_token")),
            "google_connected_email": cfg.get("google_connected_email") or "",
            "google_redirect_uri": f"{base}/api/email/oauth/google/callback",
        }

    @router.post("/api/email/config")
    async def save_email_config(req: EmailConfigPayload, sess: Dict = Depends(require_session)):
        cfg = _get_cfg()
        smtp_pass = req.smtp_pass if req.smtp_pass else (cfg.get("smtp_pass") or "")
        ms_secret = req.ms_client_secret.strip() if req.ms_client_secret and req.ms_client_secret.strip() else (cfg.get("ms_client_secret") or "")
        g_secret = req.google_client_secret.strip() if req.google_client_secret and req.google_client_secret.strip() else (cfg.get("google_client_secret") or "")

        conn = get_db()
        conn.execute("""
            UPDATE email_config SET
                provider=?, alert_to=?, from_email=?,
                smtp_host=?, smtp_port=?, smtp_user=?, smtp_pass=?, smtp_tls=?,
                ms_tenant_id=?, ms_client_id=?, ms_client_secret=?,
                google_client_id=?, google_client_secret=?
            WHERE id=1
        """, (
            req.provider.strip().lower(), req.alert_to.strip(), req.from_email.strip(),
            req.smtp_host.strip(), int(req.smtp_port or 587), req.smtp_user.strip(), smtp_pass, 1 if req.smtp_tls else 0,
            (req.ms_tenant_id or "common").strip(), req.ms_client_id.strip(), ms_secret,
            req.google_client_id.strip(), g_secret
        ))
        conn.commit()
        conn.close()
        return {"status": "saved"}

    @router.post("/api/email/disconnect/{provider}")
    async def disconnect_oauth(provider: str, sess: Dict = Depends(require_session)):
        conn = get_db()
        if provider == "microsoft":
            conn.execute("UPDATE email_config SET ms_refresh_token='', ms_connected_email='' WHERE id=1")
        elif provider == "google":
            conn.execute("UPDATE email_config SET google_refresh_token='', google_connected_email='' WHERE id=1")
        conn.commit()
        conn.close()
        return {"status": "disconnected"}

    @router.post("/api/email/test")
    async def test_email_alert(sess: Dict = Depends(require_session)):
        try:
            await send_alert_email(
                subject="[Monster IT Ops] Test Email Alert",
                body=f"Success! Your Monster IT Operations Portal email alerts are working.\nTriggered by: {sess['username']}"
            )
            return {"status": "sent", "message": "Test alert email sent successfully!"}
        except Exception as e:
            raise HTTPException(status_code=400, detail=str(e))

    # --- MICROSOFT 365 OAUTH2 INTERACTIVE FLOW ---
    @router.get("/api/email/oauth/microsoft/start")
    async def ms_oauth_start(request: Request, sess: Dict = Depends(require_session)):
        cfg = _get_cfg()
        tenant = (cfg.get("ms_tenant_id") or "common").strip()
        client_id = (cfg.get("ms_client_id") or "").strip()
        if not client_id:
            raise HTTPException(status_code=400, detail="Save your Microsoft Client ID and Client Secret first.")

        state = secrets.token_urlsafe(24)
        _OAUTH_STATES[state] = {"provider": "microsoft", "ts": time.time()}
        redirect_uri = f"{_get_base_url(request)}/api/email/oauth/microsoft/callback"

        params = urlencode({
            "client_id": client_id,
            "response_type": "code",
            "redirect_uri": redirect_uri,
            "response_mode": "query",
            "scope": "https://graph.microsoft.com/Mail.Send https://graph.microsoft.com/User.Read offline_access",
            "state": state,
            "prompt": "select_account"
        })
        return RedirectResponse(f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/authorize?{params}")

    @router.get("/api/email/oauth/microsoft/callback")
    async def ms_oauth_callback(request: Request, code: Optional[str] = None, state: Optional[str] = None, error: Optional[str] = None):
        if error or not code or not state:
            return RedirectResponse(f"/?email_error={error or 'cancelled'}")
        st = _OAUTH_STATES.pop(state, None)
        if not st or st.get("provider") != "microsoft" or (time.time() - st.get("ts", 0)) > 600:
            return RedirectResponse("/?email_error=invalid_state")

        cfg = _get_cfg()
        tenant = (cfg.get("ms_tenant_id") or "common").strip()
        redirect_uri = f"{_get_base_url(request)}/api/email/oauth/microsoft/callback"

        async with httpx.AsyncClient(timeout=20.0) as client:
            r_tok = await client.post(
                f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token",
                data={
                    "client_id": cfg.get("ms_client_id", ""),
                    "client_secret": cfg.get("ms_client_secret", ""),
                    "code": code,
                    "redirect_uri": redirect_uri,
                    "grant_type": "authorization_code",
                    "scope": "https://graph.microsoft.com/Mail.Send https://graph.microsoft.com/User.Read offline_access"
                }
            )
            if r_tok.status_code != 200:
                return RedirectResponse("/?email_error=ms_token_exchange_failed")

            tok = r_tok.json()
            refresh_token = tok.get("refresh_token") or ""
            access_token = tok.get("access_token") or ""
            connected_email = ""

            if access_token:
                r_me = await client.get(
                    "https://graph.microsoft.com/v1.0/me",
                    headers={"Authorization": f"Bearer {access_token}"}
                )
                if r_me.status_code == 200:
                    me = r_me.json()
                    connected_email = me.get("mail") or me.get("userPrincipalName") or ""

        conn = get_db()
        conn.execute(
            "UPDATE email_config SET provider='microsoft', ms_refresh_token=?, ms_connected_email=? WHERE id=1",
            (refresh_token, connected_email)
        )
        conn.commit()
        conn.close()
        return RedirectResponse("/?email_linked=microsoft")

    # --- GOOGLE / GMAIL OAUTH2 INTERACTIVE FLOW ---
    @router.get("/api/email/oauth/google/start")
    async def google_oauth_start(request: Request, sess: Dict = Depends(require_session)):
        cfg = _get_cfg()
        client_id = (cfg.get("google_client_id") or "").strip()
        if not client_id:
            raise HTTPException(status_code=400, detail="Save your Google Client ID and Client Secret first.")

        state = secrets.token_urlsafe(24)
        _OAUTH_STATES[state] = {"provider": "google", "ts": time.time()}
        redirect_uri = f"{_get_base_url(request)}/api/email/oauth/google/callback"

        params = urlencode({
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": "https://www.googleapis.com/auth/gmail.send https://www.googleapis.com/auth/userinfo.email",
            "access_type": "offline",
            "prompt": "consent select_account",
            "state": state
        })
        return RedirectResponse(f"https://accounts.google.com/o/oauth2/v2/auth?{params}")

    @router.get("/api/email/oauth/google/callback")
    async def google_oauth_callback(request: Request, code: Optional[str] = None, state: Optional[str] = None, error: Optional[str] = None):
        if error or not code or not state:
            return RedirectResponse(f"/?email_error={error or 'cancelled'}")
        st = _OAUTH_STATES.pop(state, None)
        if not st or st.get("provider") != "google" or (time.time() - st.get("ts", 0)) > 600:
            return RedirectResponse("/?email_error=invalid_state")

        cfg = _get_cfg()
        redirect_uri = f"{_get_base_url(request)}/api/email/oauth/google/callback"

        async with httpx.AsyncClient(timeout=20.0) as client:
            r_tok = await client.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "client_id": cfg.get("google_client_id", ""),
                    "client_secret": cfg.get("google_client_secret", ""),
                    "code": code,
                    "redirect_uri": redirect_uri,
                    "grant_type": "authorization_code"
                }
            )
            if r_tok.status_code != 200:
                return RedirectResponse("/?email_error=google_token_exchange_failed")

            tok = r_tok.json()
            refresh_token = tok.get("refresh_token") or ""
            access_token = tok.get("access_token") or ""
            connected_email = ""

            if access_token:
                r_me = await client.get(
                    "https://www.googleapis.com/oauth2/v2/userinfo",
                    headers={"Authorization": f"Bearer {access_token}"}
                )
                if r_me.status_code == 200:
                    connected_email = r_me.json().get("email") or ""

        conn = get_db()
        conn.execute(
            "UPDATE email_config SET provider='google', google_refresh_token=?, google_connected_email=? WHERE id=1",
            (refresh_token, connected_email)
        )
        conn.commit()
        conn.close()
        return RedirectResponse("/?email_linked=google")

    app.include_router(router)
