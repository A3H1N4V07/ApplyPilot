import json
import os
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from session_fixture import authorized_client
from app.main import app


class Response:
    def raise_for_status(self):
        pass

    def json(self):
        return {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "answers": [
                                    {
                                        "question": "ignored",
                                        "answer": "I built an API.",
                                        "evidence": ["Built an API"],
                                        "needs_input": False,
                                        "follow_up": "",
                                    }
                                ]
                            }
                        )
                    }
                }
            ]
        }


class Client:
    prompt = ""

    def __init__(self, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def post(self, url, **kwargs):
        Client.prompt = kwargs["json"]["messages"][0]["content"]
        return Response()


class AnswerTests(unittest.TestCase):
    def setUp(self):
        self.client = authorized_client(app)

    def test_sensitive_question_never_goes_to_model_and_order_is_kept(self):
        env = {
            "LLM_MODE": "openai_compatible",
            "LLM_BASE_URL": "https://example.test/v1",
            "LLM_API_KEY": "fake",
            "LLM_MODEL": "fake",
        }
        with patch.dict(os.environ, env), patch("app.main.httpx.AsyncClient", Client):
            response = self.client.post(
                "/v1/answers",
                json={
                    "resume": "I worked on engineering projects.",
                    "additional_context": "Built an API",
                    "questions": [
                        "What is your salary expectation?",
                        "Describe a project",
                    ],
                    "consent_to_cloud": True,
                },
            )
        self.assertEqual(response.status_code, 200)
        first, second = response.json()["answers"]
        self.assertTrue(first["needs_input"])
        self.assertEqual(first["answer"], "")
        self.assertNotIn("salary expectation", Client.prompt)
        self.assertEqual(second["evidence"], ["Built an API"])

    def test_unverified_evidence_is_removed_but_draft_remains_editable(self):
        env = {
            "LLM_MODE": "openai_compatible",
            "LLM_BASE_URL": "https://example.test/v1",
            "LLM_API_KEY": "fake",
            "LLM_MODEL": "fake",
        }
        with patch.dict(os.environ, env), patch("app.main.httpx.AsyncClient", Client):
            response = self.client.post(
                "/v1/answers",
                json={
                    "resume": "I worked on engineering projects.",
                    "questions": ["Describe a project"],
                    "consent_to_cloud": True,
                },
            )
        item = response.json()["answers"][0]
        self.assertEqual(item["answer"], "I built an API.")
        self.assertEqual(item["evidence"], [])

    def test_quota_error_is_reported_without_retry(self):
        import httpx

        class QuotaResponse:
            def raise_for_status(self):
                request = httpx.Request(
                    "POST", "https://example.test/v1/chat/completions"
                )
                raise httpx.HTTPStatusError(
                    "quota",
                    request=request,
                    response=httpx.Response(429, request=request),
                )

        class QuotaClient(Client):
            calls = 0

            async def post(self, url, **kwargs):
                QuotaClient.calls += 1
                return QuotaResponse()

        env = {
            "LLM_MODE": "openai_compatible",
            "LLM_BASE_URL": "https://example.test/v1",
            "LLM_API_KEY": "fake",
            "LLM_MODEL": "fake",
        }
        with (
            patch.dict(os.environ, env),
            patch("app.main.httpx.AsyncClient", QuotaClient),
        ):
            response = self.client.post(
                "/v1/answers",
                json={
                    "resume": "I worked on engineering projects.",
                    "questions": ["Describe a project"],
                    "consent_to_cloud": True,
                },
            )
        self.assertEqual(response.status_code, 429)
        self.assertEqual(QuotaClient.calls, 1)

    def test_model_can_omit_question_and_optional_follow_up(self):
        class ResponseWithoutOptionalFields:
            def raise_for_status(self): pass
            def json(self):
                return {"choices":[{"message":{"content":'```json\n{"answers":[{"answer":"I built an API.","evidence":["Built an API"],"needs_input":false}]}\n```'}}]}
        class CompatibleClient(Client):
            async def post(self, url, **kwargs): return ResponseWithoutOptionalFields()
        env = {"LLM_MODE":"openai_compatible", "LLM_BASE_URL":"https://example.test/v1", "LLM_API_KEY":"fake", "LLM_MODEL":"fake"}
        with patch.dict(os.environ, env), patch("app.main.httpx.AsyncClient", CompatibleClient):
            response = self.client.post("/v1/answers", json={"resume":"Built an API for a sample project.", "questions":["Describe a project"], "consent_to_cloud":True})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["answers"][0]["question"], "Describe a project")
        self.assertEqual(response.json()["answers"][0]["evidence"], ["Built an API"])

    def test_single_answer_object_is_accepted_with_evidence_check(self):
        class SingleResponse:
            def raise_for_status(self): pass
            def json(self): return {"choices":[{"finish_reason":"stop", "message":{"content":json.dumps({"answers":{"answer":"I built an API.","evidence":["Built an API"],"needs_input":False}})}}]}
        class SingleClient(Client):
            async def post(self, url, **kwargs): return SingleResponse()
        env = {"LLM_MODE":"openai_compatible", "LLM_BASE_URL":"https://example.test/v1", "LLM_API_KEY":"fake", "LLM_MODEL":"fake"}
        with patch.dict(os.environ, env), patch("app.main.httpx.AsyncClient", SingleClient):
            result = self.client.post("/v1/answers", json={"resume":"Built an API for a sample project.", "questions":["Describe a project"], "consent_to_cloud":True})
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()["answers"][0]["evidence"], ["Built an API"])

    def test_timeout_has_distinct_error(self):
        import httpx
        class TimeoutClient(Client):
            async def post(self, url, **kwargs): raise httpx.ReadTimeout("synthetic")
        env = {"LLM_MODE":"openai_compatible", "LLM_BASE_URL":"https://example.test/v1", "LLM_API_KEY":"fake", "LLM_MODEL":"fake"}
        with patch.dict(os.environ, env), patch("app.main.httpx.AsyncClient", TimeoutClient):
            response = self.client.post("/v1/answers", json={"resume":"I worked on engineering projects.", "questions":["Describe a project"], "consent_to_cloud":True})
        self.assertEqual(response.status_code, 504)
        self.assertIn("too long", response.json()["detail"])

    def test_invalid_json_has_safe_diagnostic(self):
        class BadResponse:
            def raise_for_status(self): pass
            def json(self): return {"choices":[{"finish_reason":"stop", "message":{"content":"private malformed text"}}]}
        class BadClient(Client):
            async def post(self, url, **kwargs): return BadResponse()
        env = {"LLM_MODE":"openai_compatible", "LLM_BASE_URL":"https://example.test/v1", "LLM_API_KEY":"fake", "LLM_MODEL":"fake"}
        with patch.dict(os.environ, env), patch("app.main.httpx.AsyncClient", BadClient):
            response = self.client.post("/v1/answers", json={"resume":"I worked on engineering projects.", "questions":["Describe a project"], "consent_to_cloud":True})
        self.assertEqual(response.status_code, 502)
        self.assertIn("JSON decoding", response.json()["detail"])
        self.assertNotIn("private malformed text", response.text)

    def test_cloud_requires_consent(self):
        with patch.dict(os.environ, {"LLM_MODE": "openai_compatible"}):
            r = self.client.post(
                "/v1/answers",
                json={
                    "resume": "I worked on engineering projects.",
                    "questions": ["Describe a project"],
                },
            )
        self.assertEqual(r.status_code, 400)


if __name__ == "__main__":
    unittest.main()
