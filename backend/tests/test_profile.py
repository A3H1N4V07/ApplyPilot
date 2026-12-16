import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from session_fixture import authorized_client
from app.main import app

class ProfileTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.env=patch.dict(os.environ,{"PROFILE_SQLITE_PATH":str(Path(self.temp.name)/"profile.sqlite3"),"DEMO_MODE":"false"})
        self.env.start()
        self.client=authorized_client(app)
        self.headers={"Origin":"http://localhost:5173","X-ApplyPilot-Local":"1"}
    def tearDown(self):
        self.client.close();self.env.stop();self.temp.cleanup()
    def test_profile_templates_persist_and_render_exactly(self):
        self.assertEqual(self.client.post("/v1/profile",json={"name":"Demo User","email":"me@example.com"}).status_code,403)
        saved=self.client.post("/v1/profile",headers=self.headers,json={"name":"Demo User","email":"me@example.com"})
        self.assertEqual(saved.status_code,200)
        payload={"name":"My AI template","subject":"{{role}} at {{company}}","body":"Hello {{company}},\nI am {{name}}. Contact: {{email}}."}
        created=self.client.post("/v1/profile/templates",headers=self.headers,json=payload)
        self.assertEqual(created.status_code,200,created.text)
        template=created.json()
        result=self.client.post("/v1/profile/draft",headers=self.headers,json={"template_id":template["id"],"recipient":"hr@example.com","company":"Example","role":"AI Engineer"})
        self.assertEqual(result.status_code,200,result.text)
        self.assertEqual(result.json()["subject"],"AI Engineer at Example")
        self.assertEqual(result.json()["body"],"Hello Example,\nI am Demo User. Contact: me@example.com.")
        self.assertEqual(self.client.get("/v1/profile").json()["email"],"me@example.com")
        self.assertTrue(any(x["id"]==template["id"] for x in self.client.get("/v1/profile/templates").json()))
        self.assertEqual(self.client.post(f'/v1/profile/templates/{template["id"]}/delete',headers=self.headers).status_code,200)
        self.assertEqual(self.client.post("/v1/profile/draft",headers=self.headers,json={"template_id":template["id"],"recipient":"hr@example.com","company":"Example","role":"AI Engineer"}).status_code,404)
    def test_rejects_unknown_placeholders_and_header_injection(self):
        for body in ("Hello {{unknown}}","Hello {{NAME}}"):
            response=self.client.post("/v1/profile/templates",headers=self.headers,json={"name":"Test","subject":"Hello","body":body})
            self.assertEqual(response.status_code,422)
        response=self.client.post("/v1/profile",headers=self.headers,json={"name":"A\nBcc: x","email":"me@example.com"})
        self.assertEqual(response.status_code,422)
    def test_no_profile_requires_save(self):
        template=self.client.get("/v1/profile/templates").json()[0]
        response=self.client.post("/v1/profile/draft",headers=self.headers,json={"template_id":template["id"],"recipient":"hr@example.com","company":"Example","role":"AI"})
        self.assertEqual(response.status_code,409)

if __name__=="__main__": unittest.main()
