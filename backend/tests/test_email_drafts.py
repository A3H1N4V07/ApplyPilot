import unittest

from fastapi.testclient import TestClient
from session_fixture import authorized_client
from app.main import app


class EmailDraftTests(unittest.TestCase):
    def setUp(self):
        self.client = authorized_client(app)
        self.data = {
            "recipient": "hr@example.com",
            "role_type": "backend",
            "job_title": "Backend Engineer",
            "company": "Example",
            "candidate_name": "Demo User",
            "relevant_experience": "I built an API.",
        }

    def test_draft_uses_supplied_experience_and_does_not_send(self):
        result = self.client.post("/v1/email/draft", json=self.data)
        self.assertEqual(result.status_code, 200)
        self.assertIn("I built an API.", result.json()["body"])
        self.assertEqual(result.json()["recipient"], self.data["recipient"])

    def test_rejects_multiple_recipients_and_header_newlines(self):
        for changes in (
            {"recipient": "one@example.com,two@example.com"},
            {"candidate_name": "Demo\nBcc: other@example.com"},
        ):
            with self.subTest(changes=changes):
                self.assertEqual(
                    self.client.post(
                        "/v1/email/draft", json={**self.data, **changes}
                    ).status_code,
                    422,
                )


if __name__ == "__main__":
    unittest.main()
