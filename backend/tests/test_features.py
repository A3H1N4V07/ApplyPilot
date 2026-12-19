import base64
import email
import email.policy
import json
import os
import unittest
from unittest import mock

from fastapi import HTTPException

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

    def test_ai_status_shows_settings_and_counters_but_no_key(self):
        client = signed_in_client()
        with mock.patch.dict(os.environ, {"LLM_API_KEY": "secret-key-123", "LLM_MODEL": "m1", "LLM_FAST_MODEL": "m0"}):
            body = client.get("/v1/auth/ai-status").json()
        self.assertEqual((body["model"], body["fast_model"]), ("m1", "m0"))
        self.assertIn("calls", body["usage"])
        self.assertNotIn("secret-key-123", json.dumps(body))

    def test_private_routes_need_a_session(self):
        fresh_workspace()
        client = TestClient(app, headers={"Origin": ORIGIN})
        for path in ("/v1/auth/me", "/v1/auth/ai-status", "/v1/resume", "/v1/templates", "/v1/email/gmail"):
            self.assertEqual(client.get(path).status_code, 401, path)
        client.headers["Authorization"] = "Bearer forged.token"
        self.assertEqual(client.get("/v1/auth/me").status_code, 401)

    def test_local_sign_in_rejects_other_origins_and_google_mode(self):
        fresh_workspace()
        self.assertEqual(TestClient(app, headers={"Origin": "https://evil.example"}).post("/v1/auth/local").status_code, 403)
        with mock.patch.dict(os.environ, {"AUTH_MODE": "google", "SESSION_SECRET": "x" * 40}):
            self.assertEqual(TestClient(app, headers={"Origin": ORIGIN}).post("/v1/auth/local").status_code, 404)
            self.assertEqual(TestClient(app).get("/v1/auth/config").json()["mode"], "google")


class AuthModeTests(unittest.TestCase):
    def test_auto_mode_uses_google_when_client_id_is_set(self):
        fresh_workspace()
        with mock.patch.dict(os.environ, {"GOOGLE_CLIENT_ID": "client-id"}):
            os.environ.pop("AUTH_MODE", None)
            config = TestClient(app).get("/v1/auth/config").json()
            self.assertEqual((config["mode"], config["google_client_id"]), ("google", "client-id"))
            self.assertEqual(TestClient(app, headers={"Origin": ORIGIN}).post("/v1/auth/local").status_code, 404)
        with mock.patch.dict(os.environ):
            os.environ.pop("AUTH_MODE", None)
            os.environ.pop("GOOGLE_CLIENT_ID", None)
            self.assertEqual(TestClient(app).get("/v1/auth/config").json()["mode"], "local")

    def test_secrets_are_generated_locally_but_required_when_hosted(self):
        from app import config

        fresh_workspace()
        with mock.patch.dict(os.environ, {"AUTH_MODE": "google"}):
            first = config.session_secret()
            self.assertEqual(first, config.session_secret())  # persisted, stable across calls
            self.assertTrue(config.fernet())
            with mock.patch.dict(os.environ, {"RENDER": "true"}):
                with self.assertRaises(RuntimeError):
                    config.session_secret()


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
    def test_every_user_gets_one_template_per_role(self):
        client = signed_in_client()
        listed = client.get("/v1/templates").json()
        self.assertEqual([t["role"] for t in listed["templates"]], ["ai_ml", "backend", "frontend", "full_stack"])
        self.assertEqual([t["name"] for t in listed["templates"]], ["AI / ML Engineer", "Backend Developer", "Frontend Developer", "Full Stack Engineer"])
        self.assertEqual(listed["defaults"]["backend"]["subject"], listed["templates"][1]["subject"])

    def test_save_and_reset_a_role_template(self):
        client = signed_in_client()
        saved = client.put("/v1/templates/backend", json={"subject": "Hi {{company}}", "body": "I want the {{role}} job at {{company}}.\n{{phone}}"}).json()
        self.assertEqual(saved["subject"], "Hi {{company}}")
        again = {t["role"]: t for t in client.get("/v1/templates").json()["templates"]}
        self.assertEqual(again["backend"]["body"], "I want the {{role}} job at {{company}}.\n{{phone}}")
        self.assertEqual(len(again), 4)  # still one per role
        reset = client.post("/v1/templates/backend/reset").json()
        self.assertTrue(reset["body"].startswith("Dear Hiring Team"))
        self.assertEqual(client.put("/v1/templates/other", json={"subject": "x", "body": "y"}).status_code, 404)

    def test_rejects_unknown_or_broken_placeholders(self):
        client = signed_in_client()
        for subject, body in [("Hi {{salary}}", "x"), ("ok", "Hello {{name"), ("ok", "{{company}} }}")]:
            self.assertEqual(client.put("/v1/templates/ai_ml", json={"subject": subject, "body": body}).status_code, 422, (subject, body))

    def test_templates_are_private_per_user(self):
        first = signed_in_client()
        first.put("/v1/templates/backend", json={"subject": "Mine {{company}}", "body": "Private text"})
        second = client_for_new_user("google:someone-else")
        self.assertEqual(second.get("/v1/resume").json(), {"has_resume": False})
        theirs = {t["role"]: t for t in second.get("/v1/templates").json()["templates"]}
        self.assertTrue(theirs["backend"]["body"].startswith("Dear Hiring Team"))
        mine = {t["role"]: t for t in first.get("/v1/templates").json()["templates"]}
        self.assertEqual(mine["backend"]["body"], "Private text")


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

    def preview(self, role, **extra):
        return self.client.post("/v1/email/preview", json={"recipient": "hr@acme.com", "company": "Acme", "role": role, **extra}).json()

    def test_preview_picks_template_by_role(self):
        ai = self.preview("Machine Learning Engineer")
        self.assertEqual((ai["template"]["role"], ai["matched"]), ("ai_ml", True))
        self.assertEqual(ai["subject"], "Application for Machine Learning Engineer at Acme - Maya Rao")
        self.assertIn("+91 98765 43210", ai["body"])
        self.assertEqual(self.preview("Full-Stack Developer")["template"]["role"], "full_stack")
        self.assertEqual(self.preview("React Frontend Developer")["template"]["role"], "frontend")
        self.assertEqual(self.preview("Backend Developer")["template"]["role"], "backend")

    def test_preview_uses_your_saved_template_with_dynamic_company_and_role(self):
        self.client.put("/v1/templates/backend", json={"subject": "{{name}} for {{role}} @ {{company}}", "body": "Hello {{company}} team,\nI would love the {{role}} role."})
        mail = self.preview("Python Backend Engineer")
        self.assertEqual(mail["subject"], "Maya Rao for Python Backend Engineer @ Acme")
        self.assertEqual(mail["body"], "Hello Acme team,\nI would love the Python Backend Engineer role.")
        other = self.client.post("/v1/email/preview", json={"recipient": "x@globex.com", "company": "Globex", "role": "Python Backend Engineer"}).json()
        self.assertEqual(other["subject"], "Maya Rao for Python Backend Engineer @ Globex")

    def test_unmatched_role_falls_back_and_manual_choice_wins(self):
        unknown = self.preview("Product Designer")
        self.assertEqual((unknown["template"]["role"], unknown["matched"]), ("full_stack", False))
        chosen = self.preview("Product Designer", template_role="frontend")
        self.assertEqual((chosen["template"]["role"], chosen["matched"]), ("frontend", True))
        bad = self.client.post("/v1/email/preview", json={"recipient": "hr@acme.com", "company": "A", "role": "B", "template_role": "nope"})
        self.assertEqual(bad.status_code, 422)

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
        flags = {a["id"]: a.get("sensitive", False) for a in result["answers"]}
        self.assertTrue(flags["f8"] and flags["f9"])   # salary and gender are flagged for the person
        self.assertFalse(flags["f6"] or flags["f10"])
        self.assertEqual(values["f11"], ("", "confirm"))
        sent_ids = [field["id"] for field in json.loads(call.call_args.args[1].split("<fields>\n")[1].split("\n</fields>")[0])]
        self.assertEqual(sent_ids, ["f6", "f7", "f10"])  # only fields with no profile fact

    def test_autofill_splits_big_pages_into_batches_and_keeps_answers_when_one_fails(self):
        fields = [{"id": f"q{i}", "question": f"Tell us about topic number {i}", "type": "paragraph"} for i in range(13)]

        async def reply(system, user, **kw):
            ids = [f["id"] for f in json.loads(user.split("<fields>\n")[1].split("\n</fields>")[0])]
            if "q6" in ids:   # the second batch times out
                raise HTTPException(504, "The AI provider took too long to respond. Try again.")
            return {"answers": [{"id": i, "value": f"answer {i}"} for i in ids]}

        with mock.patch("app.llm.chat_json", side_effect=reply) as call:
            result = self.client.post("/v1/autofill/plan", json={"fields": fields}).json()
        self.assertEqual(call.call_count, 3)   # 13 questions, 6 per call
        done = {a["id"] for a in result["answers"] if a["status"] == "ai"}
        self.assertEqual(done, {f"q{i}" for i in [0, 1, 2, 3, 4, 5, 12]})
        self.assertIn("6 of 13 AI answers are missing", result["ai_error"])

    def test_autofill_generic_upload_label_is_the_resume_and_options_match_loosely(self):
        fields = [
            {"id": "u1", "question": "Attach", "type": "file"},
            {"id": "u2", "question": "Attach", "type": "file"},   # a second generic upload (cover letter) is left alone
            {"id": "z", "question": "Time zone you work in", "type": "dropdown", "options": ["(GMT-05:00) Eastern", "(GMT+05:30) India Standard Time"]},
        ]
        reply = {"answers": [{"id": "z", "value": "India Standard Time"}]}
        with mock.patch("app.llm.chat_json", return_value=reply):
            result = self.client.post("/v1/autofill/plan", json={"fields": fields}).json()
        values = {a["id"]: (a["value"], a["status"]) for a in result["answers"]}
        self.assertEqual(values["u1"], ("__resume__", "resume"))
        self.assertEqual(values["u2"], ("", "needs_you"))
        self.assertEqual(values["z"], ("(GMT+05:30) India Standard Time", "ai"))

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
