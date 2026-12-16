"""Email agent: pick the role template, fill it in, attach the résumé, send through Gmail."""

import base64
import hashlib
import logging
import re
import secrets
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import config
from app.auth import current_user
from app.db import EmailLog, GmailAccount, OAuthState, Resume, Template, User, get_session, now
from app.resume_parser import MAX_FILE_BYTES
from app.routers.templates import render, seed_starters
from app.validation import email_address, single_line

router = APIRouter(prefix="/v1/email", tags=["email"])
log = logging.getLogger("applypilot.email")
SCOPES = "https://www.googleapis.com/auth/gmail.send openid email"
TOKEN_URL = "https://oauth2.googleapis.com/token"
USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
SEND_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"

ROLE_HINTS = [
    ("full_stack", r"full[\s-]?stack"),
    ("ai_ml", r"\b(ai|ml|machine learning|deep learning|llm|data scien\w*|nlp|computer vision|genai|gen ai)\b"),
    ("frontend", r"front[\s-]?end|\b(react|ui|angular|vue)\b"),
    ("backend", r"back[\s-]?end|\b(api|server|platform|django|node|java|golang|python developer)\b"),
]


def aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def guess_role(title: str) -> str:
    return next((role for role, pattern in ROLE_HINTS if re.search(pattern, title, re.I)), "other")


# ---------- Gmail connection ----------

def _require_gmail_config():
    if not config.gmail_configured():
        raise HTTPException(503, "Gmail is not configured. Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET on the backend.")


@router.get("/gmail")
def gmail_status(user: User = Depends(current_user), session: Session = Depends(get_session)):
    account = session.get(GmailAccount, user.id)
    return {"configured": config.gmail_configured(), "connected": account is not None, "email": account.email if account else ""}


@router.post("/gmail/connect")
def gmail_connect(user: User = Depends(current_user), session: Session = Depends(get_session)):
    _require_gmail_config()
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    session.query(OAuthState).filter(OAuthState.user_id == user.id).delete()
    session.add(OAuthState(state=state, user_id=user.id, verifier=verifier, expires_at=now() + timedelta(minutes=10)))
    session.commit()
    query = urlencode({
        "client_id": config.google_client_id(),
        "redirect_uri": config.google_redirect_uri(),
        "response_type": "code",
        "scope": SCOPES,
        "access_type": "offline",
        "prompt": "consent",
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    })
    return {"authorization_url": "https://accounts.google.com/o/oauth2/v2/auth?" + query}


def _back_to_app(result: str) -> RedirectResponse:
    return RedirectResponse(f"{config.frontend_url()}/#/email?gmail={result}", status_code=303)


@router.get("/gmail/callback")
async def gmail_callback(state: str = "", code: str = "", error: str = "", session: Session = Depends(get_session)):
    """Google redirects here after consent. Identified by the one-time state, not a session header."""
    _require_gmail_config()
    saved = session.get(OAuthState, state) if state else None
    if saved is None or aware(saved.expires_at) < now():
        return _back_to_app("expired")
    session.delete(saved)
    session.commit()
    if error or not code:
        return _back_to_app("cancelled")
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            token = await client.post(TOKEN_URL, data={
                "client_id": config.google_client_id(),
                "client_secret": config.google_client_secret(),
                "code": code,
                "code_verifier": saved.verifier,
                "grant_type": "authorization_code",
                "redirect_uri": config.google_redirect_uri(),
            })
            token.raise_for_status()
            tokens = token.json()
            if "gmail.send" not in tokens.get("scope", "") or not tokens.get("refresh_token"):
                return _back_to_app("missing_permission")
            identity = await client.get(USERINFO_URL, headers={"Authorization": "Bearer " + tokens["access_token"]})
            identity.raise_for_status()
            info = identity.json()
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        log.warning("Gmail connection failed: %s", type(exc).__name__)
        return _back_to_app("failed")
    if not info.get("email") or info.get("email_verified") is not True:
        return _back_to_app("failed")
    account = session.get(GmailAccount, saved.user_id) or GmailAccount(user_id=saved.user_id)
    account.email = info["email"]
    account.refresh_token = config.fernet().encrypt(tokens["refresh_token"].encode())
    account.connected_at = now()
    session.add(account)
    session.commit()
    return _back_to_app("connected")


@router.delete("/gmail")
def gmail_disconnect(user: User = Depends(current_user), session: Session = Depends(get_session)):
    account = session.get(GmailAccount, user.id)
    if account:
        session.delete(account)
        session.commit()
    return {"connected": False, "note": "Removed from ApplyPilot. You can also revoke access in your Google account settings."}


# ---------- Compose ----------

class PreviewInput(BaseModel):
    recipient: str = Field(min_length=3, max_length=254)
    company: str = Field(min_length=1, max_length=120)
    role: str = Field(min_length=1, max_length=120)
    template_id: str = Field(default="", max_length=40)

    @field_validator("recipient")
    @classmethod
    def _recipient(cls, value):
        return email_address(value)

    @field_validator("company", "role")
    @classmethod
    def _line(cls, value):
        return single_line(value)


@router.post("/preview")
def preview(data: PreviewInput, user: User = Depends(current_user), session: Session = Depends(get_session)):
    seed_starters(session, user)
    templates = list(session.scalars(select(Template).where(Template.user_id == user.id)))
    template = next((t for t in templates if t.id == data.template_id), None)
    if data.template_id and template is None:
        raise HTTPException(404, "Template not found.")
    if template is None:
        role = guess_role(data.role)
        template = next((t for t in templates if t.role == role), None) or (templates[0] if templates else None)
    if template is None:
        raise HTTPException(409, "Create a template on the Profile page first.")
    resume = session.get(Resume, user.id)
    profile = resume.profile if resume else {}
    account = session.get(GmailAccount, user.id)
    values = {
        "name": user.name or profile.get("name", ""),
        "email": user.email or profile.get("email", "") or (account.email if account else ""),
        "phone": profile.get("phone", ""),
        "linkedin": profile.get("linkedin", ""),
        "github": profile.get("github", ""),
        "company": data.company,
        "role": data.role,
    }
    return {
        "recipient": data.recipient,
        "subject": render(template.subject, values)[:200],
        "body": render(template.body, values),
        "template": {"id": template.id, "name": template.name, "role": template.role},
        "resume": {"filename": resume.filename} if resume else None,
        "sender": account.email if account else "",
    }


async def _access_token(client: httpx.AsyncClient, account: GmailAccount) -> str:
    refresh = config.fernet().decrypt(account.refresh_token).decode()
    response = await client.post(TOKEN_URL, data={
        "client_id": config.google_client_id(),
        "client_secret": config.google_client_secret(),
        "refresh_token": refresh,
        "grant_type": "refresh_token",
    })
    if response.status_code in {400, 401}:
        raise HTTPException(401, "Gmail access expired. Reconnect Gmail and try again. No email was sent.")
    if response.status_code >= 400:
        raise HTTPException(502, f"Google could not refresh Gmail access (HTTP {response.status_code}). No email was sent.")
    return response.json()["access_token"]


@router.post("/send")
async def send(
    recipient: str = Form(..., max_length=254),
    subject: str = Form(..., min_length=1, max_length=200),
    body: str = Form(..., min_length=1, max_length=20000),
    attachment: str = Form("saved", pattern="^(saved|upload|none)$"),
    file: UploadFile | None = File(None),
    user: User = Depends(current_user),
    session: Session = Depends(get_session),
):
    try:
        recipient = email_address(recipient)
        subject = single_line(subject)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    _require_gmail_config()
    account = session.get(GmailAccount, user.id)
    if account is None:
        raise HTTPException(409, "Connect Gmail first.")

    start_of_day = now().replace(hour=0, minute=0, second=0, microsecond=0)
    sent_today = session.scalar(select(func.count()).select_from(EmailLog).where(
        EmailLog.user_id == user.id, EmailLog.created_at >= start_of_day, EmailLog.status.in_(["sent", "uncertain"])))
    if sent_today >= config.daily_send_cap():
        raise HTTPException(429, f"Daily limit of {config.daily_send_cap()} emails reached. It resets at midnight UTC.")
    recent = session.scalar(select(EmailLog).where(
        EmailLog.user_id == user.id, EmailLog.recipient == recipient, EmailLog.subject == subject,
        EmailLog.status.in_(["sent", "uncertain"]), EmailLog.created_at >= now() - timedelta(minutes=10)))
    if recent:
        raise HTTPException(409, "You sent this exact email to this recipient a few minutes ago. Check Gmail Sent before sending again.")

    message = EmailMessage()
    message["From"] = account.email
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(body)
    if attachment == "saved":
        resume = session.get(Resume, user.id)
        if resume is None:
            raise HTTPException(409, "No saved résumé to attach. Upload one on the Profile page.")
        maintype, subtype = resume.content_type.split("/", 1)
        message.add_attachment(resume.data, maintype=maintype, subtype=subtype, filename=resume.filename)
    elif attachment == "upload":
        if file is None:
            raise HTTPException(400, "Choose a file to attach.")
        data = await file.read(MAX_FILE_BYTES + 1)
        name = (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1][:150]
        if len(data) > MAX_FILE_BYTES or not name.lower().endswith((".pdf", ".docx")):
            raise HTTPException(400, "Attach a PDF or DOCX under 2 MB.")
        subtype = "pdf" if name.lower().endswith(".pdf") else "vnd.openxmlformats-officedocument.wordprocessingml.document"
        message.add_attachment(data, maintype="application", subtype=subtype, filename=name)

    entry = EmailLog(user_id=user.id, recipient=recipient, subject=subject, status="sending")
    session.add(entry)
    session.commit()
    raw = base64.urlsafe_b64encode(message.as_bytes()).decode()
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            access = await _access_token(client, account)
            try:
                response = await client.post(SEND_URL, headers={"Authorization": "Bearer " + access}, json={"raw": raw})
            except httpx.TimeoutException:
                entry.status = "uncertain"
                raise HTTPException(504, "Gmail did not answer in time. Check your Sent folder before sending again.")
        if response.status_code >= 400:
            entry.status = "failed"
            detail = "Gmail sending limit reached. Try later." if response.status_code == 429 else f"Gmail rejected the email (HTTP {response.status_code}). No email was sent."
            raise HTTPException(502, detail)
        entry.status = "sent"
        entry.gmail_id = str(response.json().get("id", ""))[:100]
        return {"status": "sent", "from": account.email, "to": recipient}
    except httpx.HTTPError as exc:
        entry.status = "failed"
        raise HTTPException(503, "Could not reach Gmail. No email was sent.") from exc
    finally:
        if entry.status == "sending":
            entry.status = "failed"
        session.commit()


@router.get("/history")
def history(user: User = Depends(current_user), session: Session = Depends(get_session)):
    rows = session.scalars(select(EmailLog).where(EmailLog.user_id == user.id).order_by(EmailLog.created_at.desc()).limit(50))
    return [{"to": r.recipient, "subject": r.subject, "status": r.status, "at": aware(r.created_at).isoformat()} for r in rows]
