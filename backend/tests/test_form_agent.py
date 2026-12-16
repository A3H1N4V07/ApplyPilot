import os
import unittest
from unittest.mock import patch

from app.main import app, Answer, AnswerResponse
from session_fixture import authorized_client


class FormAgentTests(unittest.TestCase):
    def setUp(self):
        self.client = authorized_client(app)
        self.addCleanup(self.client.close)
        self.env = patch.dict(os.environ, {"DEMO_MODE":"false"})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.payload = {
            "resume":"Built a Python API and a React dashboard for a school project.",
            "consent_to_cloud":True,
            "questions":[
                {"question":"Full name","type":"text"},
                {"question":"Email address","type":"text"},
                {"question":"Describe a project","type":"text"},
                {"question":"Expected salary","type":"text"},
                {"question":"Preferred location","type":"radio","options":["Remote","Office"]},
            ],
        }

    def test_profile_facts_and_gemini_draft_are_reviewed_together(self):
        async def fake_answers(request):
            self.assertEqual(request.questions, ["Describe a project"])
            return AnswerResponse(mode="ai", answers=[Answer(question="Describe a project",answer="I built a Python API.",evidence=["Built a Python API"],needs_input=False)])
        with patch("app.main.prepare_answers", fake_answers):
            result = self.client.post("/v1/form-agent/prepare", json=self.payload)
        self.assertEqual(result.status_code,200,result.text)
        answers=result.json()["answers"]
        self.assertEqual(result.json()["status"],"awaiting_review")
        self.assertEqual([x["source"] for x in answers],["profile","profile","gemini","requires_user_input","requires_user_input"])
        self.assertEqual(answers[0]["answer"],"Test")
        self.assertEqual(answers[1]["answer"],"me@example.com")

    def test_no_cloud_consent_does_not_call_model(self):
        data={**self.payload,"consent_to_cloud":False,"questions":self.payload["questions"][:2]}
        with patch("app.main.prepare_answers",side_effect=AssertionError("model called")):
            result=self.client.post("/v1/form-agent/prepare",json=data)
        self.assertEqual(result.status_code,200)

    def test_duplicate_questions_blocked(self):
        data={**self.payload,"questions":[self.payload["questions"][0]]*2}
        self.assertEqual(self.client.post("/v1/form-agent/prepare",json=data).status_code,400)
