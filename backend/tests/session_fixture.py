"""Authorized synthetic clients for feature unit tests; auth itself has separate tests."""
import hashlib
import secrets
import time
from fastapi.testclient import TestClient
from app.account import _sessions

def authorized_client(app, email="me@example.com"):
    token = secrets.token_urlsafe(40)
    _sessions[hashlib.sha256(token.encode()).hexdigest()] = {"user":{"name":"Test", "email":email, "sub":"test-owner"},"expires":time.monotonic()+3600}
    return TestClient(app, headers={"Authorization":"Bearer "+token})
