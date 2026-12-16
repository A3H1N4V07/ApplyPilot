import base64
import hashlib
import unittest
from playwright.sync_api import sync_playwright
from interactive_job import fields_on_page, fill_reviewed, validate_job_url


class JobTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = sync_playwright().start()
        cls.browser = cls.p.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.p.stop()

    def setUp(self):
        self.page = self.browser.new_page()
        self.page.set_content(
            '<form id="application-form"><label for="first_name">First Name*</label><input id="first_name"><label for="experience">Project</label><textarea id="experience"></textarea><input id="resume" type="file"><button type="submit">Submit</button></form>'
        )

    def tearDown(self):
        self.page.close()

    def test_inspection_and_fill_with_attachment(self):
        fields = fields_on_page(self.page)
        self.assertEqual(
            [f["id"] for f in fields], ["first_name", "experience", "resume"]
        )
        data = b"%PDF-1.4 synthetic"
        attachment = {
            "name": "resume.pdf",
            "base64": base64.b64encode(data).decode(),
            "sha256": hashlib.sha256(data).hexdigest(),
        }
        count, attached = fill_reviewed(
            self.page,
            [{"id": "first_name", "label": "First Name", "value": "Demo"}],
            attachment,
        )
        self.assertEqual(count, 1)
        self.assertTrue(attached)
        self.assertEqual(self.page.locator("#first_name").input_value(), "Demo")
        self.assertEqual(
            self.page.locator("#resume").evaluate("e => e.files[0].name"), "resume.pdf"
        )

    def test_rejects_changed_field_before_filling(self):
        with self.assertRaises(ValueError):
            fill_reviewed(
                self.page, [{"id": "first_name", "label": "Changed", "value": "Demo"}]
            )
        self.assertEqual(self.page.locator("#first_name").input_value(), "")

    def test_rejects_attachment_hash_before_filling(self):
        with self.assertRaises(ValueError):
            fill_reviewed(
                self.page,
                [{"id": "first_name", "label": "First Name", "value": "Demo"}],
                {
                    "name": "resume.pdf",
                    "base64": base64.b64encode(b"%PDF-test").decode(),
                    "sha256": "0" * 64,
                },
            )
        self.assertEqual(self.page.locator("#first_name").input_value(), "")

    def test_url_restriction(self):
        self.assertTrue(
            validate_job_url("https://job-boards.greenhouse.io/example/jobs/123")
        )
        for value in (
            "https://linkedin.com/jobs/1",
            "https://job-boards.greenhouse.io.evil.test/example/jobs/123",
            "http://boards.greenhouse.io/example/jobs/123",
        ):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    validate_job_url(value)


if __name__ == "__main__":
    unittest.main()
