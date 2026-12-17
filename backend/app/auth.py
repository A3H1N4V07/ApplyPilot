"""Sign-in. Local mode: one user on this computer. Google mode: Google ID tokens.

Sessions are signed tokens sent in the Authorization header (not cookies),
because the hosted frontend and backend live on different sites.
"""

import base64
import binascii
import hashlib
import hmac
import json
import time

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import config
from app.db import ApiToken, User, get_session, now
from app.validation import email_address, single_line

router = APIRouter(prefix="/v1/auth", tags=["auth"])
SESSION_SECONDS = 7 * 24 * 3600
LOCAL_SUB = "local"


def issue_token(user: User) -> str:
    payload = {"uid": user.id, "sub": user.sub, "exp": int(time.time()) + SESSION_SECONDS}
    body = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode()).rstrip(b"=").decode()
    signature = hmac.new(config.session_secret(), body.encode(), hashlib.sha256).hexdigest()
    return f"{body}.{signature}"


def read_token(token: str) -> dict:
    try:
        body, signature = token.split(".", 1)
        expected = hmac.new(config.session_secret(), body.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            raise ValueError("bad signature")
        payload = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        if payload["exp"] < time.time():
            raise ValueError("expired")
        return payload
    except (ValueError, KeyError, TypeError, binascii.Error) as exc:
        raise HTTPException(401, "Please sign in again.") from exc


API_TOKEN_PREFIX = "apmcp_"
# What an API token (used by MCP clients) may call. It can prepare work and look things up. It can never send an
# email, save, change or delete anything, or create more tokens.
API_TOKEN_ALLOWED = {
    ("POST", "/v1/agents/run"), ("POST", "/v1/email/preview"), ("POST", "/v1/answers"), ("POST", "/v1/memory/search"),
    ("GET", "/v1/templates"), ("GET", "/v1/resume"), ("GET", "/v1/auth/me"),
}


def hash_api_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _api_token_user(request: Request, session: Session, token: str) -> User:
    row = session.scalar(select(ApiToken).where(ApiToken.token_hash == hash_api_token(token)))
    user = session.get(User, row.user_id) if row else None
    if row is None or user is None:
        raise HTTPException(401, "This token is invalid or was revoked.")
    if (request.method, request.url.path) not in API_TOKEN_ALLOWED:
        raise HTTPException(403, "This token can prepare drafts and answers, but it cannot do that. Use ApplyPilot itself for sending, saving or deleting.")
    row.last_used_at = now()
    session.commit()
    return user


def current_user(request: Request, session: Session = Depends(get_session)) -> User:
    header = request.headers.get("authorization", "")
    if not header.startswith("Bearer "):
        raise HTTPException(401, "Please sign in.")
    bearer = header.removeprefix("Bearer ")
    if bearer.startswith(API_TOKEN_PREFIX):
        return _api_token_user(request, session, bearer)
    payload = read_token(bearer)
    user = session.get(User, payload["uid"])
    if user is None or user.sub != payload["sub"]:
        raise HTTPException(401, "Please sign in again.")
    return user


def user_json(user: User) -> dict:
    return {"name": user.name, "email": user.email, "editable_email": config.auth_mode() == "local"}


@router.get("/config")
def auth_config():
    """Public: tells the frontend how to sign in and which services are set up."""
    return {
        "mode": config.auth_mode(),
        "google_client_id": config.google_client_id() if config.auth_mode() == "google" else "",
        "llm_configured": config.llm_configured(),
        "gmail_configured": config.gmail_configured(),
    }


@router.get("/ai-status")
def ai_status(user: User = Depends(current_user)):
    """The AI provider settings in effect and this server's call counters since it started (no secrets)."""
    from app import llm
    return llm.status()


def _loopback(request: Request) -> bool:
    return request.client is not None and request.client.host in {"127.0.0.1", "::1", "localhost", "testclient"}


@router.post("/local")
def local_sign_in(request: Request, session: Session = Depends(get_session)):
    """Single-user workspace. Refused unless AUTH_MODE=local and the call comes from this computer."""
    if config.auth_mode() != "local":
        raise HTTPException(404, "Local sign-in is disabled. Sign in with Google.")
    if not _loopback(request) or request.headers.get("origin", "").rstrip("/") not in config.allowed_origins():
        raise HTTPException(403, "Local sign-in only works from this computer.")
    user = session.scalar(select(User).where(User.sub == LOCAL_SUB))
    if user is None:
        user = User(sub=LOCAL_SUB, name="", email="")
        session.add(user)
        session.commit()
    return {"token": issue_token(user), "user": user_json(user)}


class GoogleCredential(BaseModel):
    credential: str = Field(min_length=100, max_length=12000)


@router.post("/google")
def google_sign_in(data: GoogleCredential, session: Session = Depends(get_session)):
    if config.auth_mode() != "google":
        raise HTTPException(404, "Google sign-in is not enabled on this server.")
    client_id = config.google_client_id()
    if not client_id:
        raise HTTPException(503, "GOOGLE_CLIENT_ID is not configured.")
    try:
        from google.auth.transport.requests import Request as GoogleRequest
        from google.oauth2 import id_token

        identity = id_token.verify_oauth2_token(data.credential, GoogleRequest(), client_id)
    except Exception as exc:
        raise HTTPException(401, "Google sign-in could not be verified.") from exc
    if identity.get("email_verified") not in (True, "true") or not identity.get("sub") or not identity.get("email"):
        raise HTTPException(401, "Google did not provide a verified email.")
    sub = "google:" + identity["sub"]
    user = session.scalar(select(User).where(User.sub == sub))
    if user is None:
        user = User(sub=sub)
        session.add(user)
    user.email = identity["email"]
    user.name = user.name or (identity.get("name") or identity["email"])[:120]
    session.commit()
    return {"token": issue_token(user), "user": user_json(user)}


@router.get("/me")
def me(user: User = Depends(current_user)):
    return user_json(user)


class ProfileUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(default="", max_length=254)

    @field_validator("name")
    @classmethod
    def _name(cls, value):
        return single_line(value)

    @field_validator("email")
    @classmethod
    def _email(cls, value):
        return email_address(value) if value.strip() else ""


@router.put("/me")
def update_me(data: ProfileUpdate, user: User = Depends(current_user), session: Session = Depends(get_session)):
    user = session.merge(user)
    user.name = data.name
    if config.auth_mode() == "local":
        user.email = data.email
    session.commit()
    return user_json(user)
