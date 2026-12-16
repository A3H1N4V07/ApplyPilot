import hashlib
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from fastapi.testclient import TestClient
from cryptography.fernet import Fernet
from app.main import app
from app.account import _sessions, _tickets
from test_gmail_local import FakeClient


class AccountTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = patch.dict(os.environ, {"DEMO_MODE":"false", "ENABLE_LOCAL_GMAIL":"true", "GOOGLE_CLIENT_ID":"synthetic", "GOOGLE_CLIENT_SECRET":"synthetic", "GMAIL_FERNET_KEY":Fernet.generate_key().decode(), "GMAIL_SQLITE_PATH":str(Path(self.tmp.name)/"gmail.db"), "PROFILE_SQLITE_PATH":str(Path(self.tmp.name)/"profile.db")})
        self.env.start(); self.addCleanup(self.env.stop)
        _sessions.clear(); _tickets.clear()
        self.client = TestClient(app); self.addCleanup(self.client.close)
        self.headers = {"Origin":"http://localhost:5173", "X-ApplyPilot-Local":"1"}

    def login(self, client_class=FakeClient):
        start = self.client.post("/v1/account/login", headers=self.headers).json()
        state = parse_qs(urlsplit(start["authorization_url"]).query)["state"][0]
        with patch("app.gmail.httpx.AsyncClient", client_class):
            callback = self.client.get("/v1/gmail/callback", params={"state":state,"code":"synthetic"})
        return start, callback

    def test_login_profile_scope_and_logout(self):
        self.assertEqual(self.client.get("/v1/profile").status_code,401)
        self.assertEqual(self.client.post("/v1/account/login").status_code,403)
        start, callback = self.login()
        self.assertEqual(callback.status_code,200,callback.text)
        self.assertEqual(self.client.post("/v1/account/complete", headers={**self.headers,"Origin":"https://untrusted.example"}, json={"ticket":start["ticket"]}).status_code,403)
        result=self.client.post("/v1/account/complete",headers=self.headers,json={"ticket":start["ticket"]})
        self.assertEqual(result.status_code,200)
        self.assertEqual(result.headers["cache-control"],"no-store")
        token=result.json()["token"]
        self.assertEqual(self.client.post("/v1/account/complete",headers=self.headers,json={"ticket":start["ticket"]}).status_code,400)
        headers={**self.headers,"Authorization":"Bearer "+token}
        self.assertEqual(self.client.get("/v1/profile",headers=headers).json()["email"],"sender@example.com")
        self.assertEqual(self.client.post("/v1/profile",headers=headers,json={"name":"Sender","email":"other@example.com"}).status_code,400)
        self.assertEqual(self.client.post("/v1/account/logout",headers=headers).status_code,200)
        self.assertEqual(self.client.get("/v1/account/me",headers=headers).status_code,401)

    def test_workspace_does_not_change_owner(self):
        self.login()
        class Other(FakeClient):
            async def get(self,url,**kwargs):
                class Response:
                    def raise_for_status(self): pass
                    def json(self): return {"sub":"other-person","email":"other@example.com","email_verified":True}
                return Response()
        _, response=self.login(Other)
        self.assertEqual(response.status_code,409)

    def test_expired_session_is_rejected(self):
        token="expired-synthetic-token"
        _sessions[hashlib.sha256(token.encode()).hexdigest()]={"user":{},"expires":time.monotonic()-1}
        self.assertEqual(self.client.get("/v1/profile",headers={"Authorization":"Bearer "+token}).status_code,401)
