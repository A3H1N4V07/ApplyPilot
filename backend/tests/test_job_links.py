import unittest
from unittest.mock import AsyncMock, patch
from fastapi.testclient import TestClient
from session_fixture import authorized_client
from app.main import app


class JobTests(unittest.TestCase):
    def setUp(self):
        self.client = authorized_client(app)

    def test_invalid_hosts_and_unsafe_urls_rejected_before_fetch(self):
        urls = [
            "http://boards.greenhouse.io/acme/jobs/123",
            "https://boards.greenhouse.io.evil.test/acme/jobs/123",
            "https://boards.greenhouse.io@evil.test/acme/jobs/123",
            "https://127.0.0.1/acme/jobs/123",
            "https://boards.greenhouse.io/acme/jobs/123/extra",
        ]
        with patch("app.job_links.fetch_job", new_callable=AsyncMock) as fetch:
            for url in urls:
                with self.subTest(url=url):
                    self.assertEqual(
                        self.client.post(
                            "/v1/jobs/import", json={"url": url}
                        ).status_code,
                        400,
                    )
            fetch.assert_not_called()

    def test_greenhouse_fields_and_html(self):
        data = {
            "title": "Engineer",
            "content": "<p>Build APIs</p><script>ignore</script>",
            "questions": [{"label": "Describe a project", "fields": []}],
        }
        with patch(
            "app.job_links.fetch_job", new_callable=AsyncMock, return_value=data
        ) as fetch:
            r = self.client.post(
                "/v1/jobs/import",
                json={
                    "url": "https://boards.greenhouse.io/acme/jobs/123?anything=ignored"
                },
            )
        self.assertEqual(r.status_code, 200)
        self.assertIn("Build APIs", r.json()["description"])
        self.assertNotIn("ignore", r.json()["description"])
        self.assertEqual(r.json()["questions"], ["Describe a project"])
        fetch.assert_awaited_once_with(
            "https://boards-api.greenhouse.io/v1/boards/acme/jobs/123?questions=true"
        )

    def test_lever_uses_fixed_api_host(self):
        data = {"text": "Developer", "descriptionPlain": "Write software", "lists": []}
        with patch(
            "app.job_links.fetch_job", new_callable=AsyncMock, return_value=data
        ) as fetch:
            r = self.client.post(
                "/v1/jobs/import",
                json={
                    "url": "https://jobs.lever.co/acme/5ac21346-8e0c-4494-8e7a-3eb92ff77902/apply"
                },
            )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["questions"], [])
        fetch.assert_awaited_once_with(
            "https://api.lever.co/v0/postings/acme/5ac21346-8e0c-4494-8e7a-3eb92ff77902"
        )


if __name__ == "__main__":
    unittest.main()
