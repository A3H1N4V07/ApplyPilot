"""Local-only, single-user Gmail OAuth and approval-controlled sending."""

import base64
from contextlib import contextmanager
import hashlib
import binascii
from email.message import EmailMessage
import os
import secrets
import sqlite3
import threading
import time
from urllib.parse import urlencode, urlsplit

import httpx
from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field, field_validator, model_validator
from app.email_drafts import DraftRequest
from app.local_access import require_local

router = APIRouter(prefix="/v1/gmail", tags=["gmail-local"])
_pending = {}
_lock = threading.Lock()
SCOPE = "https://www.googleapis.com/auth/gmail.send"


def settings():
    if os.getenv("ENABLE_LOCAL_GMAIL") != "true":
        raise HTTPException(503, "Local Gmail is disabled.")
    client_id = os.getenv("GOOGLE_CLIENT_ID", "").strip()
    secret = os.getenv("GOOGLE_CLIENT_SECRET", "").strip()
    key = os.getenv("GMAIL_FERNET_KEY", "").strip()
    uri = os.getenv(
        "GOOGLE_REDIRECT_URI", "http://127.0.0.1:8000/v1/gmail/callback"
    ).strip()
    parsed = urlsplit(uri)
    if (
        parsed.scheme != "http"
        or parsed.hostname not in {"127.0.0.1", "localhost"}
        or parsed.port != 8000
        or parsed.path != "/v1/gmail/callback"
        or parsed.query
        or parsed.fragment
        or parsed.username
        or parsed.password
    ):
        raise HTTPException(503, "Invalid local Gmail redirect URI.")
    try:
        cipher = Fernet(key.encode())
    except (ValueError, TypeError):
        raise HTTPException(503, "Set a valid GMAIL_FERNET_KEY.")
    if not client_id or not secret:
        raise HTTPException(503, "Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET.")
    return client_id, secret, uri, cipher


def local_only(request: Request):
    require_local(request)
    return settings()


@contextmanager
def db():
    connection = sqlite3.connect(
        os.getenv("GMAIL_SQLITE_PATH", "applypilot-gmail-local.sqlite3"), timeout=5
    )
    try:
        with connection:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS gmail_token (id INTEGER PRIMARY KEY CHECK (id = 1), ciphertext BLOB NOT NULL)"
            )
            connection.execute(
                "CREATE TABLE IF NOT EXISTS gmail_approvals (id TEXT PRIMARY KEY, digest TEXT NOT NULL, payload BLOB NOT NULL, expires INTEGER NOT NULL, status TEXT NOT NULL, attempted INTEGER)"
            )
            columns = {
                row[1]
                for row in connection.execute("PRAGMA table_info(gmail_approvals)")
            }
            if "attempted" not in columns:
                connection.execute(
                    "ALTER TABLE gmail_approvals ADD COLUMN attempted INTEGER"
                )
            yield connection
    finally:
        connection.close()


@router.post("/connect")
def connect(request: Request):
    client_id, _, uri, _ = local_only(request)
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        .decode()
        .rstrip("=")
    )
    with _lock:
        now = time.monotonic()
        _pending.clear()
        _pending[state] = (verifier, now + 600)
    query = urlencode(
        {
            "client_id": client_id,
            "redirect_uri": uri,
            "response_type": "code",
            "scope": f"{SCOPE} openid email profile",
            "access_type": "offline",
            "prompt": "select_account consent",
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
    )
    return {
        "authorization_url": "https://accounts.google.com/o/oauth2/v2/auth?" + query
    }


@router.get("/callback", response_class=HTMLResponse)
async def callback(request: Request, state: str = "", code: str = "", error: str = ""):
    client_id, secret, uri, cipher = local_only(request)
    with _lock:
        entry = _pending.pop(state, None)
    if entry is None or entry[1] < time.monotonic():
        raise HTTPException(400, "OAuth state is invalid or expired. Start again.")
    if error or not code:
        return HTMLResponse(
            "<p>Gmail connection was cancelled. You may close this tab.</p>",
            status_code=400,
        )
    try:
        async with httpx.AsyncClient(timeout=15.0, follow_redirects=False) as client:
            response = await client.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "client_id": client_id,
                    "client_secret": secret,
                    "code": code,
                    "code_verifier": entry[0],
                    "grant_type": "authorization_code",
                    "redirect_uri": uri,
                },
            )
            response.raise_for_status()
            data = response.json()
        refresh = data.get("refresh_token")
        access = data.get("access_token")
        if not isinstance(refresh, str) or not refresh or not isinstance(access, str) or not access:
            raise ValueError("Missing Google token")
        if SCOPE not in data.get("scope", "").split():
            raise HTTPException(403, "Allow Gmail sending permission during sign-in to use email applications.")
        async with httpx.AsyncClient(timeout=15.0, follow_redirects=False) as client:
            identity = await client.get("https://openidconnect.googleapis.com/v1/userinfo", headers={"Authorization": "Bearer " + access})
            identity.raise_for_status()
            info = identity.json()
        from app.account import finish_login
        finish_login(state, info, refresh, cipher)
    except (httpx.HTTPError, ValueError, sqlite3.Error):
        raise HTTPException(502, "Gmail connection failed. Start again.")
    return HTMLResponse(
        "<p>Signed in to ApplyPilot. Return to the app; you can close this tab.</p>",
        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
    )


@router.get("/status")
def status(request: Request):
    _, _, _, cipher = local_only(request)
    try:
        with db() as connection:
            row = connection.execute(
                "SELECT ciphertext FROM gmail_token WHERE id = 1"
            ).fetchone()
        if not row:
            return {"connected": False}
        cipher.decrypt(row[0])
        return {
            "connected": True,
            "note": "Stored locally; validity is checked when sending.",
        }
    except (sqlite3.Error, InvalidToken):
        raise HTTPException(
            503, "Could not read the stored Gmail token. Check your encryption key."
        )


@router.post("/verify")
async def verify_connection(request: Request):
    client_id, secret, _, cipher = local_only(request)
    try:
        with db() as connection:
            row = connection.execute("SELECT ciphertext FROM gmail_token WHERE id=1").fetchone()
        if not row:
            raise HTTPException(409, "Gmail is not connected. Log in with Google and complete authorization.")
        refresh = cipher.decrypt(row[0]).decode()
        async with httpx.AsyncClient(timeout=15.0, follow_redirects=False) as client:
            response = await client.post("https://oauth2.googleapis.com/token", data={"client_id": client_id, "client_secret": secret, "refresh_token": refresh, "grant_type": "refresh_token"})
        if response.status_code in {400, 401}:
            raise HTTPException(401, "Gmail authorization expired or was rejected. Log in with Google again.")
        if response.status_code >= 400:
            raise HTTPException(502, f"Google could not verify the Gmail connection (HTTP {response.status_code}).")
        payload = response.json()
        if not isinstance(payload, dict) or not payload.get("access_token"):
            raise HTTPException(502, "Google returned no access token. Log in with Google again.")
        scopes = payload.get("scope")
        async with httpx.AsyncClient(timeout=15.0, follow_redirects=False) as client:
            identity = await client.get("https://openidconnect.googleapis.com/v1/userinfo", headers={"Authorization": "Bearer " + payload["access_token"]})
        if identity.status_code != 200:
            raise HTTPException(409, "Log in with Google again and grant permission to read your account email address.")
        info = identity.json()
        if not isinstance(info, dict) or not info.get("email") or info.get("email_verified") is not True:
            raise HTTPException(409, "Could not verify the connected Gmail address. Log in with Google again.")
        if isinstance(scopes, str) and SCOPE not in scopes.split():
            raise HTTPException(403, "The Gmail sending permission was not granted. Log in with Google again and allow it.")
        return {"connected": True, "verified": True, "scope_confirmed": isinstance(scopes, str), "email": info["email"]}
    except (httpx.HTTPError, sqlite3.Error, InvalidToken, ValueError):
        raise HTTPException(502, "Could not verify Gmail. Check your connection and encryption key.")


@router.post("/disconnect")
def disconnect(request: Request):
    local_only(request)
    with db() as connection:
        connection.execute("DELETE FROM gmail_token")
    return {
        "connected": False,
        "note": "Local token deleted. Revoke access in your Google account if desired.",
    }


class SendPreparation(BaseModel):
    recipient: str = Field(min_length=3, max_length=254)
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=10000)
    filename: str | None = Field(default=None, min_length=5, max_length=150)
    file_base64: str | None = Field(default=None, min_length=8, max_length=2_666_672)

    @model_validator(mode="after")
    def attachment_pair(self):
        if (self.filename is None) != (self.file_base64 is None):
            raise ValueError("Attachment name and file must be provided together.")
        return self

    @field_validator("recipient")
    @classmethod
    def recipient_valid(cls, value):
        return DraftRequest.valid_recipient(value)

    @field_validator("subject", "filename")
    @classmethod
    def no_header_injection(cls, value):
        if value is None:
            return None
        value = value.strip()
        if not value or any(c in value for c in "\r\n\x00"):
            raise ValueError("Invalid header value.")
        return value

    @field_validator("filename")
    @classmethod
    def valid_attachment_name(cls, value):
        if value is None:
            return None
        if (
            not value.lower().endswith((".pdf", ".docx"))
            or "/" in value
            or "\\" in value
        ):
            raise ValueError("Select a PDF or DOCX filename.")
        return value


class SendApproval(BaseModel):
    approval_id: str = Field(min_length=20, max_length=100)
    digest: str = Field(pattern=r"^[a-f0-9]{64}$")


def decoded_attachment(data: SendPreparation):
    if data.filename is None and data.file_base64 is None:
        return None, None
    try:
        content = base64.b64decode(data.file_base64, validate=True)
    except (ValueError, binascii.Error):
        raise HTTPException(400, "Invalid attachment encoding.")
    if len(content) > 2_000_000:
        raise HTTPException(400, "Choose a PDF or DOCX under 2 MB.")
    if data.filename.lower().endswith(".pdf"):
        if not content.startswith(b"%PDF-"):
            raise HTTPException(400, "The attachment is not a PDF.")
        return content, "pdf"
    from app.resume_parser import ResumeError, extract_docx

    try:
        extract_docx(content)
    except ResumeError as exc:
        raise HTTPException(400, "The attachment is not a valid DOCX.") from exc
    return content, "vnd.openxmlformats-officedocument.wordprocessingml.document"


@router.post("/prepare-send")
def prepare_send(data: SendPreparation, request: Request):
    _, _, _, cipher = local_only(request)
    attachment_bytes, _ = decoded_attachment(data)
    payload = data.model_dump_json().encode("utf-8")
    digest = hashlib.sha256(payload).hexdigest()
    approval_id = secrets.token_urlsafe(32)
    with db() as connection:
        token = connection.execute(
            "SELECT ciphertext FROM gmail_token WHERE id=1"
        ).fetchone()
        if token is None:
            raise HTTPException(409, "Please log in with Google first.")
        connection.execute(
            "DELETE FROM gmail_approvals WHERE status='ready' AND expires < ?",
            (int(time.time()),),
        )
        connection.execute(
            "INSERT INTO gmail_approvals (id,digest,payload,expires,status) VALUES (?, ?, ?, ?, 'ready')",
            (approval_id, digest, cipher.encrypt(payload), int(time.time()) + 600),
        )
    return {
        "approval_id": approval_id,
        "digest": digest,
        "recipient": data.recipient,
        "subject": data.subject,
        "body": data.body,
        "attachment": {"name": data.filename, "sha256": hashlib.sha256(attachment_bytes).hexdigest()} if attachment_bytes is not None else None,
        "expires_in_seconds": 600,
    }


@router.post("/send-approved")
async def send_approved(approval: SendApproval, request: Request):
    client_id, secret, _, cipher = local_only(request)
    with db() as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            "SELECT digest, payload, expires, status FROM gmail_approvals WHERE id=?",
            (approval.approval_id,),
        ).fetchone()
        if (
            not row
            or row[0] != approval.digest
            or row[2] < int(time.time())
            or row[3] != "ready"
        ):
            raise HTTPException(409, "Approval is invalid, expired, or already used.")
        previous = connection.execute(
            "SELECT status FROM gmail_approvals WHERE digest=? AND status IN ('sending','sent','uncertain') ORDER BY CASE status WHEN 'sent' THEN 0 WHEN 'sending' THEN 1 ELSE 2 END LIMIT 1",
            (row[0],),
        ).fetchone()
        if previous:
            raise HTTPException(409, {"code": "duplicate_" + previous[0], "message": "This exact message has already been sent or attempted. Check Gmail before taking further action."})
        try:
            daily_cap = int(os.getenv("SEND_DAILY_CAP", "10"))
            if not 1 <= daily_cap <= 100:
                raise ValueError()
        except ValueError:
            raise HTTPException(503, "SEND_DAILY_CAP must be between 1 and 100.")
        today_start = int(time.time()) // 86400 * 86400
        count = connection.execute(
            "SELECT COUNT(*) FROM gmail_approvals WHERE attempted >= ? AND status IN ('sending','sent','uncertain')",
            (today_start,),
        ).fetchone()[0]
        if count >= daily_cap:
            raise HTTPException(
                429, "Daily send cap reached. Try again after the UTC day changes."
            )
        token = connection.execute(
            "SELECT ciphertext FROM gmail_token WHERE id=1"
        ).fetchone()
        if not token:
            raise HTTPException(409, "Please log in with Google first.")
        try:
            refresh = cipher.decrypt(token[0]).decode()
            payload = cipher.decrypt(row[1])
            if not secrets.compare_digest(
                hashlib.sha256(payload).hexdigest(), approval.digest
            ):
                raise ValueError("Approval mismatch")
            data = SendPreparation.model_validate_json(payload)
            attachment_bytes, subtype = decoded_attachment(data)
        except (InvalidToken, ValueError):
            raise HTTPException(409, "Could not verify the saved approval or token.")
        from app.profile import profile_db
        with profile_db() as profile_connection:
            profile_row = profile_connection.execute("SELECT email FROM profile WHERE id=1").fetchone()
        profile_email = profile_row[0] if profile_row else ""
        if not profile_email:
            raise HTTPException(409, "Save a profile email before sending.")
        connection.execute(
            "UPDATE gmail_approvals SET status='sending', attempted=? WHERE id=?",
            (int(time.time()), approval.approval_id),
        )
    # Consume approval before network calls; a crash or timeout is never retried automatically.
    message = EmailMessage()
    if profile_email:
        message["From"] = profile_email
    message["To"] = data.recipient
    message["Subject"] = data.subject
    message.set_content(data.body)
    if attachment_bytes is not None:
        message.add_attachment(
            attachment_bytes, maintype="application", subtype=subtype, filename=data.filename
        )
    encoded = base64.urlsafe_b64encode(message.as_bytes()).decode()
    result = "not_sent"
    failure_status = 503
    failure_message = "Could not contact Google to refresh Gmail authorization. No email was sent; check your connection and try again."
    try:
        async with httpx.AsyncClient(timeout=20.0, follow_redirects=False) as client:
            refreshed = await client.post(
                "https://oauth2.googleapis.com/token",
                data={"client_id":client_id, "client_secret":secret, "refresh_token":refresh, "grant_type":"refresh_token"},
            )
            if refreshed.status_code >= 400:
                if refreshed.status_code in {400, 401}:
                    failure_status = 401
                    failure_message = "Gmail authorization could not be refreshed. Log in with Google again; no email was sent."
                else:
                    failure_message = f"Google could not refresh Gmail authorization (HTTP {refreshed.status_code}). No email was sent."
                raise ValueError("Refresh failed")
            refresh_data = refreshed.json()
            access = refresh_data.get("access_token") if isinstance(refresh_data, dict) else None
            if not isinstance(access, str) or not access:
                failure_message = "Google returned no Gmail access token. Log in with Google again; no email was sent."
                raise ValueError("No access token")
            if not profile_email:
                failure_status = 409
                failure_message = "Save a profile email before sending. No email was sent."
                raise ValueError("Missing profile email")
            failure_status = 409
            failure_message = "Could not verify the connected Gmail address. Log in with Google again and allow access to your email address. No email was sent."
            identity = await client.get("https://openidconnect.googleapis.com/v1/userinfo", headers={"Authorization": "Bearer " + access})
            if identity.status_code != 200:
                raise ValueError("Identity check failed")
            info = identity.json()
            if not isinstance(info, dict) or info.get("email_verified") is not True or not isinstance(info.get("email"), str):
                raise ValueError("Missing verified identity")
            if info["email"].casefold() != profile_email.casefold():
                failure_message = "Your connected Gmail account differs from your profile email. Connect the Gmail account matching your profile or update your profile. No email was sent."
                raise ValueError("Sender mismatch")
            result = "uncertain"
            failure_status = 502
            failure_message = "Send status is uncertain. Check Gmail Sent and the recipient before retrying; no automatic retry was made."
            response = await client.post(
                "https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
                headers={"Authorization": "Bearer " + access}, json={"raw": encoded},
            )
            if 400 <= response.status_code < 500:
                result = "not_sent"
                failure_status = 429 if response.status_code == 429 else 502
                failure_message = f"Gmail rejected the send (HTTP {response.status_code}). Check that the Gmail API is enabled, the account is authorized, and quota is available. No email was sent."
                raise ValueError("Send rejected")
            response.raise_for_status()
            response_data = response.json()
            if not isinstance(response_data, dict) or not response_data.get("id"):
                raise ValueError("Missing Gmail confirmation")
            result = "sent"
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        pass
    finally:
        with db() as connection:
            connection.execute("UPDATE gmail_approvals SET status=?, payload=? WHERE id=?", (result, b"", approval.approval_id))
    if result == "uncertain":
        raise HTTPException(failure_status, {"code": "send_uncertain", "message": failure_message})
    if result != "sent":
        raise HTTPException(failure_status, failure_message)
    return {"status": "sent"}

class ResolveUncertain(BaseModel):
    digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    confirmed_not_sent: bool

@router.post("/resolve-uncertain")
def resolve_uncertain(data: ResolveUncertain, request: Request):
    local_only(request)
    if data.confirmed_not_sent is not True:
        raise HTTPException(400, "Confirm that you checked Gmail and the message was not sent.")
    with db() as connection:
        connection.execute("BEGIN IMMEDIATE")
        changed = connection.execute("UPDATE gmail_approvals SET status='resolved_not_sent' WHERE digest=? AND status='uncertain'", (data.digest,)).rowcount
    if not changed:
        raise HTTPException(404, "No uncertain attempt found for this exact message.")
    return {"resolved": True, "note": "Create a new approval before sending. Sent or in-progress messages remain blocked."}
