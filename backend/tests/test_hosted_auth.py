import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app


class HostedAuthTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {
            "HOSTED_MODE": "true", "DEMO_MODE": "false", "GOOGLE_CLIENT_ID": "test-client",
            "HOSTED_SESSION_SECRET": "s" * 48,
        })
        self.env.start()
        self.addCleanup(self.env.stop)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def test_verified_google_id_token_creates_bounded_session(self):
        identity = {"sub": "google-sub-1", "email": "test@example.com", "email_verified": True, "name": "Test User"}
        with patch("google.oauth2.id_token.verify_oauth2_token", return_value=identity) as verify:
            response = self.client.post("/v1/hosted/session", json={"credential": "x" * 150})
        self.assertEqual(response.status_code, 200, response.text)
        verify.assert_called_once()
        session = response.json()["token"]
        me = self.client.get("/v1/account/me", headers={"Authorization": "Bearer " + session})
        self.assertEqual(me.status_code, 200, me.text)
        self.assertEqual(me.json()["sub"], "google-sub-1")
        self.assertEqual(self.client.get("/v1/account/me", headers={"Authorization": "Bearer " + session + "tamper"}).status_code, 401)

    def test_unverified_identity_is_rejected(self):
        identity = {"sub": "google-sub-2", "email": "other@example.com", "email_verified": False}
        with patch("google.oauth2.id_token.verify_oauth2_token", return_value=identity):
            response = self.client.post("/v1/hosted/session", json={"credential": "x" * 150})
        self.assertEqual(response.status_code, 401, response.text)
