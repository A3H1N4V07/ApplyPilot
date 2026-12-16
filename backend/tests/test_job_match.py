import json
import os
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from session_fixture import authorized_client
from app.main import app


class FakeResponse:
    def raise_for_status(self):
        pass

    def json(self):
        return {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "requirements": [
                                    {
                                        "requirement": "Experience with Python",
                                        "status": "supported",
                                        "evidence": "Built Python APIs",
                                        "explanation": "Relevant project",
                                    },
                                    {
                                        "requirement": "Experience with Kubernetes",
                                        "status": "supported",
                                        "evidence": "Invented evidence",
                                        "explanation": "Unsupported",
                                    },
                                    {
                                        "requirement": "Invented requirement",
                                        "status": "supported",
                                        "evidence": "Built Python APIs",
                                        "explanation": "Invalid requirement",
                                    },
                                ]
                            }
                        )
                    }
                }
            ]
        }


class FakeClient:
    def __init__(self, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def post(self, url, **kwargs):
        return FakeResponse()


class MatchTests(unittest.TestCase):
    def setUp(self):
        self.client = authorized_client(app)
        self.data = {
            "resume": "Built Python APIs for a sample project.",
            "job_description": "Experience with Python. Experience with Kubernetes.",
            "consent_to_cloud": True,
        }

    def test_invalid_evidence_is_downgraded_and_invalid_requirements_removed(self):
        env = {
            "LLM_MODE": "openai_compatible",
            "LLM_BASE_URL": "https://example.test/v1",
            "LLM_API_KEY": "fake",
            "LLM_MODEL": "fake",
        }
        with (
            patch.dict(os.environ, env),
            patch("app.job_match.httpx.AsyncClient", FakeClient),
        ):
            result = self.client.post("/v1/jobs/match", json=self.data)
        self.assertEqual(result.status_code, 200)
        items = result.json()["requirements"]
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["status"], "supported")
        self.assertEqual(items[1]["status"], "needs_review")
        self.assertEqual(items[1]["evidence"], "")

    def test_demo_does_not_invent_assessment(self):
        with patch.dict(os.environ, {"LLM_MODE": "demo"}):
            result = self.client.post("/v1/jobs/match", json=self.data)
        self.assertEqual(result.json()["requirements"], [])

    def test_cloud_requires_consent(self):
        with patch.dict(os.environ, {"LLM_MODE": "openai_compatible"}):
            result = self.client.post(
                "/v1/jobs/match", json={**self.data, "consent_to_cloud": False}
            )
        self.assertEqual(result.status_code, 400)


if __name__ == "__main__":
    unittest.main()
