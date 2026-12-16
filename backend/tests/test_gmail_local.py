import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from session_fixture import authorized_client
from app.main import app


class FakeResponse:
    def raise_for_status(self):
        pass

    def json(self):
        return {"refresh_token": "synthetic-refresh-token", "access_token":"synthetic", "scope":"https://www.googleapis.com/auth/gmail.send"}


class FakeClient:
    def __init__(self, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def get(self, url, **kwargs):
        class Identity:
            status_code = 200
            def raise_for_status(self): pass
            def json(self): return {"sub":"test-owner", "name":"Sender", "email": "sender@example.com", "email_verified": True}
        return Identity()

    async def post(self, url, data):
        assert url == "https://oauth2.googleapis.com/token"
        assert data["code_verifier"]
        return FakeResponse()


class GmailTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = str(Path(self.temp.name) / "gmail.sqlite3")
        env = {
            "ENABLE_LOCAL_GMAIL": "true",
            "GOOGLE_CLIENT_ID": "fake-client",
            "GOOGLE_CLIENT_SECRET": "fake-secret",
            "GMAIL_FERNET_KEY": Fernet.generate_key().decode(),
            "GMAIL_SQLITE_PATH": self.path,
            "PROFILE_SQLITE_PATH": str(Path(self.temp.name) / "profile.sqlite3"),
            "GOOGLE_REDIRECT_URI": "http://127.0.0.1:8000/v1/gmail/callback",
        }
        self.env = patch.dict(os.environ, env)
        self.env.start()
        self.client = authorized_client(app, email="sender@example.com")
        self.headers = {"Origin": "http://localhost:5173", "X-ApplyPilot-Local": "1"}
        assert self.client.post("/v1/profile", headers=self.headers, json={"name":"Sender", "email":"sender@example.com"}).status_code == 200

    def tearDown(self):
        self.client.close()
        self.env.stop()
        self.temp.cleanup()

    def test_connect_callback_and_disconnect(self):
        self.assertEqual(self.client.post("/v1/gmail/connect").status_code, 403)
        result = self.client.post("/v1/account/login", headers=self.headers)
        self.assertEqual(result.status_code, 200)
        query = parse_qs(urlsplit(result.json()["authorization_url"]).query)
        self.assertEqual(query["code_challenge_method"], ["S256"])
        state = query["state"][0]
        with patch("app.gmail.httpx.AsyncClient", FakeClient):
            self.assertEqual(
                self.client.get(
                    "/v1/gmail/callback", params={"state": state, "code": "fake"}
                ).status_code,
                200,
            )
        completed = self.client.post("/v1/account/complete", headers=self.headers, json={"ticket":result.json()["ticket"]}).json()
        self.client.headers["Authorization"] = "Bearer " + completed["token"]
        self.assertNotIn(b"synthetic-refresh-token", Path(self.path).read_bytes())
        self.assertTrue(self.client.get("/v1/gmail/status").json()["connected"])
        self.assertEqual(
            self.client.get(
                "/v1/gmail/callback", params={"state": state, "code": "fake"}
            ).status_code,
            400,
        )
        self.assertFalse(
            self.client.post("/v1/gmail/disconnect", headers=self.headers).json()[
                "connected"
            ]
        )

    def test_configured_hosted_origin_can_initiate_local_oauth(self):
        with patch.dict(os.environ, {"ALLOWED_ORIGINS": "https://applypilot.example"}):
            allowed = {
                "Origin": "https://applypilot.example",
                "X-ApplyPilot-Local": "1",
            }
            denied = {"Origin": "https://other.example", "X-ApplyPilot-Local": "1"}
            self.assertEqual(
                self.client.post("/v1/gmail/connect", headers=allowed).status_code, 200
            )
            self.assertEqual(
                self.client.post("/v1/gmail/connect", headers=denied).status_code, 403
            )

    def test_send_requires_single_use_exact_approval_and_rejects_duplicate(self):
        import base64
        from app.gmail import db

        cipher = Fernet(os.environ["GMAIL_FERNET_KEY"].encode())
        with db() as connection:
            connection.execute(
                "INSERT INTO gmail_token VALUES (1, ?)", (cipher.encrypt(b"refresh"),)
            )
        payload = {
            "recipient": "hr@example.com",
            "subject": "Application",
            "body": "Hello",
            "filename": "resume.pdf",
            "file_base64": base64.b64encode(b"%PDF-1.4 synthetic").decode(),
        }
        prepared = self.client.post(
            "/v1/gmail/prepare-send", headers=self.headers, json=payload
        )
        self.assertEqual(prepared.status_code, 200, prepared.text)
        approval = {k: prepared.json()[k] for k in ("approval_id", "digest")}
        self.assertEqual(
            self.client.post(
                "/v1/gmail/send-approved",
                headers=self.headers,
                json={**approval, "digest": "0" * 64},
            ).status_code,
            409,
        )

        class SendResponse:
            status_code = 200

            def raise_for_status(self):
                pass

            def json(self):
                return {"access_token": "access", "id": "gmail-id"}

        class SendClient(FakeClient):
            async def post(self, url, **kwargs):
                return SendResponse()

        with patch("app.gmail.httpx.AsyncClient", SendClient):
            sent = self.client.post(
                "/v1/gmail/send-approved", headers=self.headers, json=approval
            )
            self.assertEqual(sent.status_code, 200, sent.text)
            self.assertEqual(
                self.client.post(
                    "/v1/gmail/send-approved", headers=self.headers, json=approval
                ).status_code,
                409,
            )
            again = self.client.post(
                "/v1/gmail/prepare-send", headers=self.headers, json=payload
            ).json()
            self.assertEqual(
                self.client.post(
                    "/v1/gmail/send-approved",
                    headers=self.headers,
                    json={k: again[k] for k in ("approval_id", "digest")},
                ).status_code,
                409,
            )

    def test_verify_refreshes_token_and_checks_scope_without_sending(self):
        from app.gmail import db, SCOPE
        cipher=Fernet(os.environ["GMAIL_FERNET_KEY"].encode())
        with db() as connection: connection.execute("INSERT INTO gmail_token VALUES (1, ?)",(cipher.encrypt(b"refresh"),))
        calls=[]
        class Response:
            status_code=200
            def json(self): return {"access_token":"synthetic", "scope":SCOPE}
        class Client(FakeClient):
            async def post(self,url,**kwargs): calls.append(url); return Response()
        with patch("app.gmail.httpx.AsyncClient",Client):
            result=self.client.post("/v1/gmail/verify",headers=self.headers)
        self.assertEqual(result.status_code,200)
        self.assertTrue(result.json()["scope_confirmed"])
        self.assertEqual(calls,["https://oauth2.googleapis.com/token"])
        self.assertEqual(result.json()["email"], "sender@example.com")

    def test_daily_cap_blocks_an_additional_message(self):
        import base64
        from app.gmail import db

        cipher = Fernet(os.environ["GMAIL_FERNET_KEY"].encode())
        with db() as connection:
            connection.execute(
                "INSERT INTO gmail_token VALUES (1, ?)", (cipher.encrypt(b"refresh"),)
            )
        payload = {
            "recipient": "hr@example.com",
            "subject": "One",
            "body": "Hello",
            "filename": "resume.pdf",
            "file_base64": base64.b64encode(b"%PDF-1.4 synthetic").decode(),
        }

        class Response:
            status_code = 200

            def raise_for_status(self):
                pass

            def json(self):
                return {"access_token": "access", "id": "sent"}

        class Client(FakeClient):
            async def post(self, url, **kwargs):
                return Response()

        with (
            patch.dict(os.environ, {"SEND_DAILY_CAP": "1"}),
            patch("app.gmail.httpx.AsyncClient", Client),
        ):
            first = self.client.post(
                "/v1/gmail/prepare-send", headers=self.headers, json=payload
            ).json()
            self.assertEqual(
                self.client.post(
                    "/v1/gmail/send-approved",
                    headers=self.headers,
                    json={k: first[k] for k in ("approval_id", "digest")},
                ).status_code,
                200,
            )
            second = self.client.post(
                "/v1/gmail/prepare-send",
                headers=self.headers,
                json={**payload, "subject": "Two"},
            ).json()
            self.assertEqual(
                self.client.post(
                    "/v1/gmail/send-approved",
                    headers=self.headers,
                    json={k: second[k] for k in ("approval_id", "digest")},
                ).status_code,
                429,
            )

    def test_docx_attachment_is_reviewed_and_sent_as_docx(self):
        import base64
        from email import message_from_bytes
        from app.gmail import db
        from test_resume_parser import docx

        cipher = Fernet(os.environ["GMAIL_FERNET_KEY"].encode())
        with db() as connection:
            connection.execute(
                "INSERT INTO gmail_token VALUES (1, ?)", (cipher.encrypt(b"refresh"),)
            )
        data = docx()
        payload = {
            "recipient": "hr@example.com",
            "subject": "Application",
            "body": "Hello",
            "filename": "resume.docx",
            "file_base64": base64.b64encode(data).decode(),
        }
        review = self.client.post(
            "/v1/gmail/prepare-send", headers=self.headers, json=payload
        )
        self.assertEqual(review.status_code, 200, review.text)
        self.assertEqual(review.json()["attachment"]["name"], "resume.docx")
        sent = []

        class SendResponse:
            status_code = 200

            def raise_for_status(self):
                pass

            def json(self):
                return {"access_token": "access", "id": "gmail-id"}

        class SendClient(FakeClient):
            async def post(self, url, **kwargs):
                if "gmail.googleapis.com" in url:
                    sent.append(kwargs["json"]["raw"])
                return SendResponse()

        with patch("app.gmail.httpx.AsyncClient", SendClient):
            result = self.client.post(
                "/v1/gmail/send-approved",
                headers=self.headers,
                json={k: review.json()[k] for k in ("approval_id", "digest")},
            )
        self.assertEqual(result.status_code, 200, result.text)
        message = message_from_bytes(base64.urlsafe_b64decode(sent[0]))
        attachments = [part for part in message.walk() if part.get_filename()]
        self.assertEqual(
            attachments[0].get_content_type(),
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )
        self.assertEqual(attachments[0].get_payload(decode=True), data)

    def test_send_timeout_is_uncertain_and_cannot_be_retried(self):
        import base64
        import httpx
        from app.gmail import db

        cipher = Fernet(os.environ["GMAIL_FERNET_KEY"].encode())
        with db() as connection:
            connection.execute(
                "INSERT INTO gmail_token VALUES (1, ?)", (cipher.encrypt(b"refresh"),)
            )
        payload = {
            "recipient": "hr@example.com",
            "subject": "Application",
            "body": "Hello",
            "filename": "resume.pdf",
            "file_base64": base64.b64encode(b"%PDF-1.4 synthetic").decode(),
        }
        review = self.client.post(
            "/v1/gmail/prepare-send", headers=self.headers, json=payload
        ).json()
        approval = {k: review[k] for k in ("approval_id", "digest")}

        class RefreshResponse:
            status_code = 200
            def json(self): return {"access_token":"access"}
        class TimeoutClient(FakeClient):
            async def post(self, url, **kwargs):
                if "oauth2.googleapis.com" in url: return RefreshResponse()
                raise httpx.ReadTimeout("simulated")

        with patch("app.gmail.httpx.AsyncClient", TimeoutClient):
            result = self.client.post(
                "/v1/gmail/send-approved", headers=self.headers, json=approval
            )
            self.assertEqual(result.status_code, 502)
            self.assertEqual(result.json()["detail"]["code"], "send_uncertain")
            self.assertEqual(
                self.client.post(
                    "/v1/gmail/send-approved", headers=self.headers, json=approval
                ).status_code,
                409,
            )

    def test_optional_attachment_and_definite_google_rejection(self):
        from app.gmail import db
        cipher=Fernet(os.environ["GMAIL_FERNET_KEY"].encode())
        with db() as connection: connection.execute("INSERT INTO gmail_token VALUES (1, ?)",(cipher.encrypt(b"refresh"),))
        payload={"recipient":"hr@example.com","subject":"Application","body":"Hello"}
        review=self.client.post("/v1/gmail/prepare-send",headers=self.headers,json=payload)
        self.assertEqual(review.status_code,200,review.text)
        self.assertIsNone(review.json()["attachment"])
        class Response:
            def __init__(self,status): self.status_code=status
            def json(self): return {"access_token":"access"}
        class Client(FakeClient):
            async def post(self,url,**kwargs): return Response(200 if "oauth2.googleapis.com" in url else 403)
        approval={k:review.json()[k] for k in ("approval_id","digest")}
        with patch("app.gmail.httpx.AsyncClient",Client):
            result=self.client.post("/v1/gmail/send-approved",headers=self.headers,json=approval)
        self.assertEqual(result.status_code,502)
        self.assertIn("HTTP 403",result.json()["detail"])
        with db() as connection:
            self.assertEqual(connection.execute("SELECT status FROM gmail_approvals WHERE id=?",(approval["approval_id"],)).fetchone()[0],"not_sent")

    def test_sender_mismatch_is_not_sent(self):
        from app.gmail import db
        cipher = Fernet(os.environ["GMAIL_FERNET_KEY"].encode())
        with db() as connection:
            connection.execute("INSERT INTO gmail_token VALUES (1, ?)", (cipher.encrypt(b"refresh"),))
        review = self.client.post("/v1/gmail/prepare-send", headers=self.headers, json={"recipient":"hr@example.com", "subject":"Application", "body":"Hello"}).json()
        calls = []
        class Response:
            status_code = 200
            def json(self): return {"access_token":"access"}
        class DifferentAccount(FakeClient):
            async def post(self, url, **kwargs):
                calls.append(url)
                return Response()
            async def get(self, url, **kwargs):
                class Identity:
                    status_code = 200
                    def json(self): return {"email":"different@example.com", "email_verified":True}
                return Identity()
        with patch("app.gmail.httpx.AsyncClient", DifferentAccount):
            result = self.client.post("/v1/gmail/send-approved", headers=self.headers, json={k:review[k] for k in ("approval_id","digest")})
        self.assertEqual(result.status_code, 409)
        self.assertIn("differs", result.json()["detail"])
        self.assertEqual(calls, ["https://oauth2.googleapis.com/token"])

    def test_uncertain_override_requires_explicit_confirmation(self):
        from app.gmail import db
        with db() as connection:
            connection.execute("INSERT INTO gmail_approvals (id,digest,payload,expires,status) VALUES (?,?,?,?,?)",("a"*30,"d"*64,b"",9999999999,"uncertain"))
        payload={"digest":"d"*64,"confirmed_not_sent":False}
        self.assertEqual(self.client.post("/v1/gmail/resolve-uncertain",headers=self.headers,json=payload).status_code,400)
        self.assertEqual(self.client.post("/v1/gmail/resolve-uncertain",headers=self.headers,json={**payload,"confirmed_not_sent":True}).status_code,200)
        self.assertEqual(self.client.post("/v1/gmail/resolve-uncertain",headers=self.headers,json={**payload,"confirmed_not_sent":True}).status_code,404)


if __name__ == "__main__":
    unittest.main()
