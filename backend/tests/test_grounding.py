import os
import unittest
from unittest import mock

from app import grounding
from helpers import signed_in_client
from test_features import upload_resume

RESUME = "Built a Python FastAPI service with PostgreSQL and pytest.\nBSc Computer Science, Example University, expected 2027."


class GroundingTests(unittest.TestCase):
    def setUp(self):
        self.source = grounding.source_text(RESUME, {"location": "Pune, Maharashtra, India"})

    def test_a_real_quote_is_verified_whatever_the_spacing_and_case(self):
        self.assertTrue(grounding.verified_quote("built a python  FastAPI service", self.source))
        self.assertTrue(grounding.verified_quote("Built a Python FastAPI service with PostgreSQL and pytest.", self.source))

    def test_ellipsis_joins_two_real_pieces(self):
        self.assertTrue(grounding.verified_quote("Built a Python FastAPI ... PostgreSQL and pytest", self.source))
        self.assertFalse(grounding.verified_quote("Built a Python FastAPI ... led a team of twelve", self.source))

    def test_invented_or_too_short_quotes_are_rejected(self):
        for bad in ("Led a team of twelve engineers at Google", "Python", "", None, "FastAPI service with Kubernetes"):
            self.assertEqual(grounding.verified_quote(bad, self.source), "", bad)

    def test_profile_values_count_as_a_source(self):
        self.assertTrue(grounding.verified_quote("Pune, Maharashtra, India", self.source))

    def test_rating(self):
        self.assertEqual(grounding.rate("high", "a real quote"), "high")
        self.assertEqual(grounding.rate("medium", "a real quote"), "medium")
        self.assertEqual(grounding.rate("high", ""), "low")        # sure, but nothing in the résumé backs it
        self.assertEqual(grounding.rate("low", "a real quote"), "low")
        self.assertEqual(grounding.rate(None, "a real quote"), "medium")


class ConfidenceEndpointTests(unittest.TestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ, {"LLM_API_KEY": "key", "LLM_MODEL": "m"})
        env.start()
        self.addCleanup(env.stop)
        self.client = signed_in_client()
        with mock.patch("app.llm.chat_json", return_value={}):
            upload_resume(self.client)

    def test_plan_marks_profile_facts_high_and_checks_ai_quotes(self):
        fields = [
            {"id": "f1", "question": "Email", "type": "email"},
            {"id": "f2", "question": "Tell us about a project", "type": "paragraph"},
            {"id": "f3", "question": "Why this role?", "type": "paragraph"},
            {"id": "f4", "question": "Preferred stack", "type": "dropdown", "options": ["Python", "Java"]},
        ]
        reply = {"answers": [
            {"id": "f2", "value": "I built a FastAPI service.", "evidence": "Built a Python FastAPI service with PostgreSQL", "confidence": "high"},
            {"id": "f3", "value": "I love this team.", "evidence": "Led the whole company to an IPO", "confidence": "high"},
            {"id": "f4", "value": "Python", "evidence": "", "confidence": "medium"},
        ]}
        with mock.patch("app.llm.chat_json", return_value=reply):
            answers = {a["id"]: a for a in self.client.post("/v1/autofill/plan", json={"fields": fields}).json()["answers"]}
        self.assertEqual((answers["f1"]["confidence"], answers["f1"]["source"]), ("high", "Your saved profile"))
        self.assertEqual((answers["f2"]["confidence"], answers["f2"]["source"]), ("high", "Built a Python FastAPI service with PostgreSQL"))
        self.assertEqual((answers["f3"]["confidence"], answers["f3"]["source"]), ("low", ""))   # made-up quote does not count
        self.assertEqual(answers["f4"]["confidence"], "low")

    def test_answers_report_verified_sources_and_placeholders(self):
        reply = {"answers": [
            {"question": "a", "answer": "I built a FastAPI service.", "sources": ["Built a Python FastAPI service", "Worked at NASA for ten years"], "confidence": "high"},
            {"question": "b", "answer": "My notice period is [your notice period].", "sources": [], "confidence": "high"},
        ]}
        with mock.patch("app.llm.chat_json", return_value=reply):
            items = self.client.post("/v1/answers", json={"questions": ["Project?", "Notice period?"]}).json()["answers"]
        self.assertEqual(items[0]["sources"], ["Built a Python FastAPI service"])
        self.assertEqual(items[0]["confidence"], "high")
        self.assertEqual((items[1]["confidence"], items[1]["placeholders"]), ("low", ["[your notice period]"]))


if __name__ == "__main__":
    unittest.main()
