import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi import HTTPException

from app.main import Answer, AnswerResponse, app
from session_fixture import authorized_client


class CandidateFormTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.env = patch.dict(os.environ, {"DEMO_MODE": "false", "PROFILE_SQLITE_PATH": os.path.join(self.folder.name, "profile.sqlite3")})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.client = authorized_client(app)
        self.addCleanup(self.client.close)
        self.resume = "Built a Python FastAPI service with PostgreSQL in 2024.\n\nBSc Computer Science, expected graduation 2027.\n\nGithub https://github.com/testcandidate"
        ingested = self.client.post("/v1/candidate/ingest", json={"text": self.resume})
        self.assertEqual(ingested.status_code, 200, ingested.text)

    def test_uploaded_resume_remains_available_after_page_reload(self):
        status = self.client.get("/v1/candidate/status")
        self.assertEqual(status.status_code, 200, status.text)
        self.assertTrue(status.json()["has_resume"])
        self.assertGreater(status.json()["evidence_chunks"], 0)

    def test_facts_and_sensitive_fields_stay_out_of_model(self):
        data = {"consent_to_cloud": False, "questions": [
            {"id": "0:0", "question": "Full name", "type": "text", "section_index": 0},
            {"id": "0:1", "question": "Email address", "type": "text", "section_index": 0},
            {"id": "0:2", "question": "Graduation year", "type": "text", "section_index": 0},
            {"id": "0:3", "question": "Expected salary", "type": "text", "section_index": 0},
            {"id": "0:4", "question": "I agree to the terms", "type": "declaration", "section_index": 0},
        ]}
        with patch("app.main.prepare_answers", side_effect=AssertionError("model called")):
            response = self.client.post("/v1/form-agent/resolve", json=data)
        self.assertEqual(response.status_code, 200, response.text)
        answers = response.json()["answers"]
        self.assertEqual([a["value"] for a in answers], ["Test", "me@example.com", "2027", "", ""])
        self.assertEqual([a["status"] for a in answers], ["factual", "factual", "factual", "unknown", "unknown"])

    def test_grounded_narrative_and_user_memory(self):
        async def fake_answer(request):
            return AnswerResponse(mode="ai", answers=[Answer(question=request.questions[0], answer="I built a Python FastAPI service with PostgreSQL in 2024.", evidence=["Built a Python FastAPI service with PostgreSQL in 2024."], needs_input=False)])
        question = {"id": "0:0", "question": "Describe a project", "type": "paragraph", "section_index": 0}
        with patch("app.main.prepare_answers", fake_answer):
            response = self.client.post("/v1/form-agent/resolve", json={"questions": [question], "consent_to_cloud": True})
        self.assertEqual(response.status_code, 200, response.text)
        answer = response.json()["answers"][0]
        self.assertEqual(answer["status"], "narrative")
        self.assertTrue(answer["evidence_ids"])
        saved = self.client.post("/v1/form-agent/remember", json={"consent": True, "answers": [{"question": "Describe a project", "answer": "I built a useful API."}]})
        self.assertEqual(saved.status_code, 200, saved.text)
        response = self.client.post("/v1/form-agent/resolve", json={"questions": [question], "consent_to_cloud": False})
        self.assertEqual(response.json()["answers"][0]["status"], "user_saved")

    def test_ungrounded_number_is_rejected(self):
        async def fake_answer(request):
            return AnswerResponse(mode="ai", answers=[Answer(question=request.questions[0], answer="I grew revenue by 999%.", evidence=["Built a Python FastAPI service with PostgreSQL in 2024."], needs_input=False)])
        question = {"id": "0:0", "question": "Describe a project", "type": "paragraph", "section_index": 0}
        with patch("app.main.prepare_answers", fake_answer):
            response = self.client.post("/v1/form-agent/resolve", json={"questions": [question], "consent_to_cloud": True})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["answers"][0]["status"], "unknown")

    def test_provider_error_leaves_question_for_review(self):
        async def failed_answer(_request):
            raise HTTPException(502, "Invalid provider response")

        question = {"id": "0:0", "question": "Describe a project", "type": "paragraph", "section_index": 0}
        with patch("app.main.prepare_answers", failed_answer):
            response = self.client.post("/v1/form-agent/resolve", json={"questions": [question], "consent_to_cloud": True})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["answers"][0]["status"], "unknown")
