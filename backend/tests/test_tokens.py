import os
import unittest
from unittest import mock

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import ApiToken, engine
from helpers import ORIGIN, app, client_for_new_user, signed_in_client
from test_features import upload_resume


def as_token(token: str) -> TestClient:
    return TestClient(app, headers={"Origin": ORIGIN, "Authorization": "Bearer " + token})


class ApiTokenTests(unittest.TestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ, {"LLM_API_KEY": "key", "LLM_MODEL": "m"})
        env.start()
        self.addCleanup(env.stop)
        self.client = signed_in_client()
        self.client.put("/v1/auth/me", json={"name": "Maya Rao", "email": "maya@example.com"})
        with mock.patch("app.llm.chat_json", return_value={}):
            upload_resume(self.client)

    def make(self, name="Claude Desktop"):
        response = self.client.post("/v1/tokens", json={"name": name})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_a_token_is_shown_once_and_only_its_hash_is_stored(self):
        made = self.make()
        self.assertTrue(made["token"].startswith("apmcp_"))
        listed = self.client.get("/v1/tokens").json()
        self.assertEqual([t["name"] for t in listed], ["Claude Desktop"])
        self.assertNotIn("token", listed[0])
        with Session(engine()) as session:
            row = session.scalar(select(ApiToken))
            self.assertNotIn(made["token"], (row.token_hash, row.name))
            self.assertEqual(len(row.token_hash), 64)

    def test_a_token_can_prepare_work_for_its_owner(self):
        token = as_token(self.make()["token"])
        self.assertEqual(token.get("/v1/auth/me").json()["name"], "Maya Rao")
        self.assertTrue(token.get("/v1/resume").json()["has_resume"])
        self.assertIn("roles", token.get("/v1/templates").json())
        draft = token.post("/v1/email/preview", json={"recipient": "hr@acme.com", "company": "Acme", "role": "Backend Engineer"})
        self.assertEqual(draft.status_code, 200, draft.text)
        self.assertIsNotNone(self.client.get("/v1/tokens").json()[0]["last_used_at"])

    def test_a_token_cannot_send_save_delete_or_mint_more_tokens(self):
        token = as_token(self.make()["token"])
        for method, path, body in [
            ("POST", "/v1/email/send", None), ("POST", "/v1/memory", {"items": [{"question": "q", "answer": "a long enough answer to be kept"}]}),
            ("DELETE", "/v1/memory", None), ("PUT", "/v1/templates/backend", {"name": "x", "subject": "s", "body": "b"}),
            ("DELETE", "/v1/resume", None), ("POST", "/v1/tokens", {"name": "more"}), ("GET", "/v1/tokens", None),
            ("POST", "/v1/autofill/plan", {"fields": []}), ("DELETE", "/v1/email/gmail", None), ("PUT", "/v1/auth/me", {"name": "x", "email": "x@example.com"}),
        ]:
            response = token.request(method, path, json=body)
            self.assertEqual(response.status_code, 403, f"{method} {path} -> {response.status_code}")
        self.assertEqual(self.client.get("/v1/email/history").json(), [])
        self.assertEqual(self.client.get("/v1/auth/me").json()["name"], "Maya Rao")

    def test_a_revoked_or_unknown_token_stops_working(self):
        made = self.make()
        token = as_token(made["token"])
        self.assertEqual(token.get("/v1/auth/me").status_code, 200)
        self.assertEqual(self.client.delete(f"/v1/tokens/{made['id']}").json(), {"revoked": True})
        self.assertEqual(token.get("/v1/auth/me").status_code, 401)
        self.assertEqual(as_token("apmcp_" + "x" * 40).get("/v1/auth/me").status_code, 401)

    def test_tokens_belong_to_one_user(self):
        made = self.make()
        other = client_for_new_user("someone-else")
        self.assertEqual(other.get("/v1/tokens").json(), [])
        self.assertEqual(other.delete(f"/v1/tokens/{made['id']}").status_code, 404)
        self.assertEqual(as_token(made["token"]).get("/v1/auth/me").json()["name"], "Maya Rao")

    def test_the_number_of_tokens_is_capped(self):
        for i in range(5):
            self.make(f"t{i}")
        self.assertEqual(self.client.post("/v1/tokens", json={"name": "one too many"}).status_code, 400)

    def test_tokens_need_a_signed_in_session_to_manage(self):
        self.assertEqual(TestClient(app, headers={"Origin": ORIGIN}).post("/v1/tokens", json={"name": "x"}).status_code, 401)


if __name__ == "__main__":
    unittest.main()
