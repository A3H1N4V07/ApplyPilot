"""Google sign-in for the single-user local application. Sessions expire on restart."""
import hashlib
import json
import secrets
import threading
import time
from urllib.parse import parse_qs, urlsplit

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from app.local_access import require_local

router = APIRouter(prefix="/v1/account", tags=["account"])
_lock = threading.RLock()
_tickets = {}
_sessions = {}


def authenticated_account(request: Request):
    from app.hosted_auth import enabled, hosted_account
    if enabled():
        return hosted_account(request)
    token = request.headers.get("authorization", "").removeprefix("Bearer ")
    with _lock:
        session = _sessions.get(hashlib.sha256(token.encode()).hexdigest())
        if not session or session["expires"] < time.monotonic():
            raise HTTPException(401, "Please log in to ApplyPilot.")
        return session["user"]


@router.post("/login")
def login(request: Request):
    from app.gmail import connect
    require_local(request)
    result = connect(request)
    state = parse_qs(urlsplit(result["authorization_url"]).query)["state"][0]
    ticket = secrets.token_urlsafe(40)
    with _lock:
        _tickets.clear()
        _tickets[ticket] = {"state": state, "origin": request.headers.get("origin"), "expires": time.monotonic()+600}
    return {**result, "ticket": ticket}


def finish_login(state, info, refresh, cipher):
    from app.gmail import db
    from app.profile import profile_db
    if not isinstance(info, dict) or not isinstance(info.get("sub"), str) or not info["sub"] or info.get("email_verified") is not True:
        raise HTTPException(403, "Google did not provide a verified account. Please try signing in again.")
    from app.profile import ProfileInput
    user = ProfileInput(name=info.get("name") or info.get("email", ""), email=info.get("email", "")).model_dump()
    user["sub"] = info["sub"]
    with _lock:
        entry = next((x for x in _tickets.values() if x["state"] == state), None)
        if not entry or entry["expires"] < time.monotonic():
            raise HTTPException(400, "Sign-in expired. Start again from the login page.")
        with db() as connection:
            connection.execute("CREATE TABLE IF NOT EXISTS google_account (id INTEGER PRIMARY KEY CHECK(id=1), identity BLOB NOT NULL)")
            saved = connection.execute("SELECT identity FROM google_account WHERE id=1").fetchone()
            if saved and json.loads(cipher.decrypt(saved[0]))["sub"] != user["sub"]:
                raise HTTPException(409, "This local workspace belongs to another Google account. Sign in with its original account.")
            connection.execute("INSERT INTO google_account VALUES(1,?) ON CONFLICT(id) DO UPDATE SET identity=excluded.identity", (cipher.encrypt(json.dumps(user).encode()),))
            connection.execute("INSERT INTO gmail_token VALUES(1,?) ON CONFLICT(id) DO UPDATE SET ciphertext=excluded.ciphertext", (cipher.encrypt(refresh.encode()),))
            connection.execute("DELETE FROM gmail_approvals WHERE status='ready'")
        with profile_db() as connection:
            connection.execute("INSERT INTO profile VALUES(1,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name,email=excluded.email", (user["name"], user["email"]))
        token = secrets.token_urlsafe(40)
        _sessions.clear()
        _sessions[hashlib.sha256(token.encode()).hexdigest()] = {"user": user, "expires": time.monotonic()+8*3600}
        entry.update({"token": token, "user": user})


class Ticket(BaseModel):
    ticket: str = Field(min_length=30, max_length=100)


@router.post("/complete")
def complete(data: Ticket, request: Request):
    require_local(request)
    with _lock:
        entry = _tickets.get(data.ticket)
        if not entry or entry["expires"] < time.monotonic() or entry["origin"] != request.headers.get("origin"):
            raise HTTPException(400, "Sign-in expired. Start again.")
        if "token" not in entry:
            return {"pending": True}
        _tickets.pop(data.ticket)
        return {"pending": False, "token": entry["token"], "user": entry["user"]}


@router.get("/me")
def me(request: Request):
    from app.hosted_auth import enabled
    if not enabled():
        require_local(request)
    return authenticated_account(request)


@router.post("/logout")
def logout(request: Request):
    from app.gmail import db, _pending, _lock as gmail_lock
    require_local(request)
    authenticated_account(request)
    with _lock:
        _sessions.clear()
        _tickets.clear()
    with gmail_lock:
        _pending.clear()
    with db() as connection:
        connection.execute("DELETE FROM gmail_token")
        connection.execute("DELETE FROM gmail_approvals WHERE status='ready'")
    return {"logged_out": True}
