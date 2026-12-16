"""Google ID token login for hosted Forms users; no Google password or cookie storage."""

import base64
import binascii
import hashlib
import hmac
import json
import os
import time

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

router = APIRouter(prefix="/v1/hosted", tags=["hosted"])


def enabled():
    return os.getenv("HOSTED_MODE", "false").lower() == "true"


def _secret():
    secret = os.getenv("HOSTED_SESSION_SECRET", "")
    if len(secret) < 32:
        raise HTTPException(503, "Hosted session secret is not configured.")
    return secret.encode()


def _encode(data):
    body = base64.urlsafe_b64encode(json.dumps(data, separators=(",", ":")).encode()).rstrip(b"=").decode()
    signature = hmac.new(_secret(), body.encode(), hashlib.sha256).hexdigest()
    return body + "." + signature


def _decode(value):
    try:
        body, signature = value.split(".", 1)
        expected = hmac.new(_secret(), body.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            raise ValueError()
        payload = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        if payload["exp"] < time.time() or not all(payload.get(key) for key in ("sub", "email", "name")):
            raise ValueError()
        return payload
    except (ValueError, KeyError, TypeError, binascii.Error, json.JSONDecodeError) as exc:
        raise HTTPException(401, "Please sign in to ApplyPilot again.") from exc


def hosted_account(request: Request):
    token = request.headers.get("authorization", "").removeprefix("Bearer ")
    return _decode(token)


class GoogleCredential(BaseModel):
    credential: str = Field(min_length=100, max_length=12000)


@router.post("/session")
def create_session(data: GoogleCredential):
    if not enabled():
        raise HTTPException(404, "Hosted sign-in is not enabled.")
    client_id = os.getenv("GOOGLE_CLIENT_ID", "")
    if not client_id:
        raise HTTPException(503, "Google client ID is not configured.")
    try:
        from google.auth.transport.requests import Request as GoogleRequest
        from google.oauth2 import id_token

        identity = id_token.verify_oauth2_token(data.credential, GoogleRequest(), client_id)
    except Exception as exc:
        raise HTTPException(401, "Google sign-in could not be verified.") from exc
    if identity.get("email_verified") not in (True, "true") or not identity.get("sub") or not identity.get("email"):
        raise HTTPException(401, "Google did not provide a verified email.")
    user = {"sub": identity["sub"], "email": identity["email"], "name": identity.get("name") or identity["email"]}
    return {"token": _encode({**user, "exp": int(time.time()) + 8 * 3600}), "user": user}
