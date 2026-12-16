import base64
import email
import email.policy
import json
import os
import unittest
from unittest import mock

import httpx
from fastapi.testclient import TestClient

from helpers import ORIGIN, app, client_for_new_user, fresh_workspace, signed_in_client
from test_resume_parser import docx

RESUME_XML = (
    '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
    + "".join(
        f"<w:p><w:r><w:t>{line}</w:t></w:r></w:p>"
        for line in [
            "Maya Rao",
            "maya.rao@example.com | +91 98765 43210 | linkedin.com/in/mayarao | github.com/mayarao",
            "Built a Python FastAPI service with PostgreSQL and pytest.",
            "BSc Computer Science, Example University, expected 2027. CGPA: 8.7/10",
        ]
    )
    + "</w:body></w:document>"
).encode()


def upload_resume(client):
    response = client.post("/v1/resume", files={"file": ("maya.docx", docx(RESUME_XML), "application/octet-stream")})
    assert response.status_code == 200, response.text
    return response.json()


class AuthTests(unittest.TestCase):
    def test_local_sign_in_and_profile(self):
        client = signed_in_client()
        self.assertEqual(client.get("/v1/auth/me").json()["name"], "")
        updated = client.put("/v1/auth/me", json={"name": "Maya Rao", "email": "maya@example.com"}).json()
        self.assertEqual(updated, {"name": "Maya Rao", "email": "maya@example.com", "editable_email": True})

    def test_private_routes_need_a_session(self):
        fresh_workspace()
        client = TestClient(app, headers={"Origin": ORIGIN})
        for path in ("/v1/auth/me", "/v1/resume", "/v1/templates", "/v1/email/gmail"):
            self.assertEqual(client.get(path).status_code, 401, path)
        client.headers["Authorization"] = "Bearer forged.token"
        self.assertEqual(client.get("/v1/auth/me").status_code, 401)

    def test_local_sign_in_rejects_other_origins_and_google_mode(self):
        fresh_workspace()
        self.assertEqual(TestClient(app, headers={"Origin": "https://evil.example"}).post("/v1/auth/local").status_code, 403)
        with mock.patch.dict(os.environ, {"AUTH_MODE": "google", "SESSION_SECRET": "x" * 40}):
            self.assertEqual(TestClient(app, headers={"Origin": ORIGIN}).post("/v1/auth/local").status_code, 404)
            self.assertEqual(TestClient(app).get("/v1/auth/config").json()["mode"], "google")


class ResumeProfileTests(unittest.TestCase):
    def test_upload_extracts_facts_and_fills_profile(self):
        client = signed_in_client()
        profile = upload_resume(client)["profile"]
        self.assertEqual(profile["email"], "maya.rao@example.com")
        self.assertEqual(profile["phone"], "+91 98765 43210")
        self.assertEqual(profile["linkedin"], "https://linkedin.com/in/mayarao")
        self.assertEqual(profile["github"], "https://github.com/mayarao")
        self.assertEqual(profile["gpa"], "8.7/10")
        self.assertEqual(profile["graduation_year"], "2027")
        self.assertEqual(client.get("/v1/auth/me").json()["name"], "Maya Rao")
        self.assertEqual(client.get("/v1/resume/file-base64").json()["name"], "maya.docx")


class TemplateTests(unittest.TestCase):
    def test_starters_include_four_roles_and_validate_placeholders(self):
        client = signed_in_client()
        listed = client.get("/v1/templates").json()
        self.assertEqual(sorted(t["role"] for t in listed["templates"]), ["ai_ml", "backend", "frontend", "full_stack"])
        bad = client.post("/v1/templates", json={"role": "backend", "name": "X", "subject": "Hi {{salary}}", "body": "x"})
        self.assertEqual(bad.status_code, 422)
        made = client.post("/v1/templates", json={"role": "other", "name": "DevOps", "subject": "{{role}} at {{company}}", "body": "Hi"}).json()
        self.assertEqual(client.put(f"/v1/templates/{made['id']}", json={**made, "name": "SRE"}).json()["name"], "SRE")
        self.assertTrue(client.delete(f"/v1/templates/{made['id']}").json()["deleted"])

    def test_templates_are_private_per_user(self):
        first = signed_in_client()
        template_id = first.get("/v1/templates").json()["templates"][0]["id"]
        second = client_for_new_user("google:someone-else")
        self.assertEqual(second.delete(f"/v1/templates/{template_id}").status_code, 404)
        self.assertEqual(second.get("/v1/resume").json(), {"has_resume": False})
        self.assertEqual(len(second.get("/v1/templates").json()["templates"]), 4)  # their own starters
        self.assertEqual(len(first.get("/v1/templates").json()["templates"]), 4)


class FakeGoogle:
    """Mock transport for Google's token, userinfo and Gmail send endpoints."""

    def __init__(self, send_status=200):
        self.sent = []
        self.send_status = send_status

    def __call__(self, request: httpx.Request):
        url = str(request.url)
        if url.startswith("https://oauth2.googleapis.com/token"):
            return httpx.Response(200, json={"access_token": "access", "refresh_token": "refresh",
                                             "scope": "openid https://www.googleapis.com/auth/gmail.send email"})
        if url.startswith("https://openidconnect.googleapis.com"):
            return httpx.Response(200, json={"email": "maya.rao@gmail.com", "email_verified": True})
        if url.startswith("https://gmail.googleapis.com"):
            self.sent.append(json.loads(request.content)["raw"])
            return httpx.Response(self.send_status, json={"id": "msg-1"})
        return httpx.Response(404)


def patched_httpx(fake):
    real = httpx.AsyncClient

    def factory(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(fake)
        return real(*args, **kwargs)

    return mock.patch("app.routers.email.httpx.AsyncClient", side_effect=factory)


class EmailAgentTests(unittest.TestCase):
    def setUp(self):
        self.env = mock.patch.dict(os.environ, {"GOOGLE_CLIENT_ID": "id", "GOOGLE_CLIENT_SECRET": "secret"})
        self.env.start()
        self.client = signed_in_client()
        upload_resume(self.client)

    def tearDown(self):
        self.env.stop()

    def connect(self, fake):
        url = self.client.post("/v1/email/gmail/connect").json()["authorization_url"]
        state = httpx.URL(url).params["state"]
        with patched_httpx(fake):
            response = self.client.get(f"/v1/email/gmail/callback?state={state}&code=abc", follow_redirects=False)
        self.assertIn("gmail=connected", response.headers["location"])

    def test_preview_picks_template_by_role(self):
        preview = self.client.post("/v1/email/preview", json={"recipient": "hr@acme.com", "company": "Acme", "role": "Machine Learning Engineer"}).json()
        self.assertEqual(preview["template"]["role"], "ai_ml")
        self.assertEqual(preview["subject"], "Application for Machine Learning Engineer at Acme - Maya Rao")
        self.assertIn("+91 98765 43210", preview["body"])
        full_stack = self.client.post("/v1/email/preview", json={"recipient": "hr@acme.com", "company": "Acme", "role": "Full-Stack Developer"}).json()
        self.assertEqual(full_stack["template"]["role"], "full_stack")

    def test_send_attaches_resume_and_blocks_duplicates(self):
        fake = FakeGoogle()
        self.connect(fake)
        self.assertEqual(self.client.get("/v1/email/gmail").json()["email"], "maya.rao@gmail.com")
        form = {"recipient": "hr@acme.com", "subject": "Application", "body": "Hello", "attachment": "saved"}
        with patched_httpx(fake):
            self.assertEqual(self.client.post("/v1/email/send", data=form).json()["status"], "sent")
            self.assertEqual(self.client.post("/v1/email/send", data=form).status_code, 409)
        message = email.message_from_bytes(base64.urlsafe_b64decode(fake.sent[0]), policy=email.policy.default)
        self.assertEqual(message["From"], "maya.rao@gmail.com")
        self.assertEqual([part.get_filename() for part in message.iter_attachments()], ["maya.docx"])
        self.assertEqual(self.client.get("/v1/email/history").json()[0]["status"], "sent")

    def test_rejected_send_is_reported(self):
        fake = FakeGoogle(send_status=403)
        self.connect(fake)
        with patched_httpx(fake):
            response = self.client.post("/v1/email/send", data={"recipient": "hr@acme.com", "subject": "S", "body": "B", "attachment": "none"})
        self.assertEqual(response.status_code, 502)
        self.assertEqual(self.client.get("/v1/email/history").json()[0]["status"], "failed")

    def test_expired_state_is_refused(self):
        response = self.client.get("/v1/email/gmail/callback?state=unknown&code=abc", follow_redirects=False)
        self.assertIn("gmail=expired", response.headers["location"])


class AiTests(unittest.TestCase):
    def setUp(self):
        self.env = mock.patch.dict(os.environ, {"LLM_API_KEY": "key", "LLM_MODEL": "test-model"})
        self.env.start()
        self.client = signed_in_client()
        with mock.patch("app.llm.chat_json", return_value={}):
            upload_resume(self.client)

    def tearDown(self):
        self.env.stop()

    def test_answers_are_returned_in_question_order(self):
        reply = {"answers": [{"question": "a", "answer": "I built a FastAPI service."}, {"question": "b", "answer": "Because..."}]}
        with mock.patch("app.llm.chat_json", return_value=reply) as call:
            result = self.client.post("/v1/answers", json={"questions": ["Describe a project", "Why us?"]}).json()
        self.assertEqual([a["question"] for a in result["answers"]], ["Describe a project", "Why us?"])
        self.assertEqual(result["answers"][0]["answer"], "I built a FastAPI service.")
        self.assertIn("Built a Python FastAPI service", call.call_args.args[1])

    def test_autofill_uses_profile_facts_ai_and_leaves_sensitive_fields(self):
        fields = [
            {"id": "f1", "question": "First Name", "type": "text", "required": True},
            {"id": "f2", "question": "Last Name", "type": "text"},
            {"id": "f3", "question": "Email", "type": "email"},
            {"id": "f4", "question": "Phone", "type": "tel"},
            {"id": "f5", "question": "Resume/CV", "type": "file"},
            {"id": "f6", "question": "Why do you want to join?", "type": "paragraph"},
            {"id": "f7", "question": "Preferred stack", "type": "dropdown", "options": ["Python", "Java"]},
            {"id": "f8", "question": "What are your salary expectations?", "type": "text"},
            {"id": "f9", "question": "Gender", "type": "radio", "options": ["Female", "Male", "Decline"]},
            {"id": "f10", "question": "Name of your university", "type": "text"},
            {"id": "f11", "question": "I confirm the information is accurate", "type": "declaration", "options": ["I agree"]},
        ]
        reply = {"answers": [{"id": "f6", "value": "I enjoy building APIs."}, {"id": "f7", "value": "python"}, {"id": "f10", "value": "Example University"}]}
        with mock.patch("app.llm.chat_json", return_value=reply) as call:
            result = self.client.post("/v1/autofill/plan", json={"fields": fields, "page_text": "Backend role"}).json()
        values = {a["id"]: (a["value"], a["status"]) for a in result["answers"]}
        self.assertEqual(values["f1"], ("Maya", "profile"))
        self.assertEqual(values["f2"], ("Rao", "profile"))
        self.assertEqual(values["f3"], ("maya.rao@example.com", "profile"))
        self.assertEqual(values["f4"], ("+91 98765 43210", "profile"))
        self.assertEqual(values["f5"], ("__resume__", "resume"))
        self.assertEqual(values["f6"], ("I enjoy building APIs.", "ai"))
        self.assertEqual(values["f7"], ("Python", "ai"))
        self.assertEqual(values["f8"], ("", "needs_you"))
        self.assertEqual(values["f9"], ("", "needs_you"))
        self.assertEqual(values["f11"], ("", "confirm"))
        sent_ids = [field["id"] for field in json.loads(call.call_args.args[1].split("<fields>\n")[1].split("\n</fields>")[0])]
        self.assertEqual(sent_ids, ["f6", "f7", "f10"])  # only fields with no profile fact

    def test_autofill_without_ai_still_fills_facts(self):
        with mock.patch.dict(os.environ, {"LLM_API_KEY": ""}):
            result = self.client.post("/v1/autofill/plan", json={"fields": [
                {"id": "a", "question": "Full name", "type": "text"},
                {"id": "b", "question": "Tell us about yourself", "type": "paragraph"}]}).json()
        self.assertEqual(result["answers"][0]["value"], "Maya Rao")
        self.assertEqual(result["answers"][1]["status"], "needs_you")
        self.assertIn("not configured", result["ai_error"])

    def test_features_need_a_resume(self):
        client = signed_in_client()
        self.assertEqual(client.post("/v1/answers", json={"questions": ["Why?"]}).status_code, 409)


if __name__ == "__main__":
    unittest.main()
