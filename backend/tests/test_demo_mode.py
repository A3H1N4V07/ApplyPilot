import os
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from session_fixture import authorized_client
from app.main import app, SYNTHETIC_RESUME


class DemoTests(unittest.TestCase):
    def setUp(self):
        self.client = authorized_client(app)

    def test_public_demo_forces_no_key_mode_and_blocks_private_actions(self):
        env = {
            "DEMO_MODE": "true",
            "LLM_MODE": "openai_compatible",
            "LLM_BASE_URL": "https://example.test/v1",
            "LLM_API_KEY": "fake",
            "LLM_MODEL": "fake",
            "ENABLE_LOCAL_GMAIL": "true",
            "ENABLE_LOCAL_WORKFLOWS": "true",
        }
        with (
            patch.dict(os.environ, env),
            patch(
                "app.main.httpx.AsyncClient",
                side_effect=AssertionError("provider must not be called"),
            ),
        ):
            config = self.client.get("/v1/config").json()
            self.assertTrue(config["demo"])
            self.assertEqual(config["synthetic_resume"], SYNTHETIC_RESUME)
            answer = self.client.post(
                "/v1/answers",
                json={
                    "resume": "User supplied text that should not be sent to a model.",
                    "questions": ["Describe your backend project."],
                    "consent_to_cloud": True,
                },
            )
            self.assertEqual(answer.status_code, 200)
            self.assertEqual(answer.json()["mode"], "demo")
            self.assertEqual(
                answer.json()["answers"][0]["evidence"],
                ["Built a Python FastAPI service with PostgreSQL and pytest."],
            )
            self.assertNotIn(
                "User supplied text", answer.json()["answers"][0]["answer"]
            )
            match = self.client.post(
                "/v1/jobs/match",
                json={
                    "resume": "Synthetic resume description here.",
                    "job_description": "Synthetic job description here.",
                    "consent_to_cloud": True,
                },
            )
            self.assertEqual(match.json()["mode"], "demo")
            for path in (
                "/v1/resume/extract",
                "/v1/jobs/import",
                "/v1/gmail/connect",
                "/v1/local-workflows",
                "/v1/email/draft",
            ):
                with self.subTest(path=path):
                    self.assertEqual(self.client.post(path, json={}).status_code, 403)

    def test_local_mode_config(self):
        with patch.dict(os.environ, {"DEMO_MODE": "false"}):
            self.assertFalse(self.client.get("/v1/config").json()["demo"])


if __name__ == "__main__":
    unittest.main()
