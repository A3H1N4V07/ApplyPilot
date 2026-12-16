import unittest
from playwright.sync_api import sync_playwright
from interactive_form import fill_reviewed, submit_reviewed


class FormFillTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()

    def setUp(self):
        self.page = self.browser.new_page()
        self.page.set_content(
            """<div role=listitem><div role=heading>Project *</div><textarea></textarea></div><div role=listitem><div role=heading>Choice</div><input type=radio></div><button id=submit>Submit</button>"""
        )

    def tearDown(self):
        self.page.close()

    def test_fills_only_text_without_submitting(self):
        self.assertEqual(
            fill_reviewed(
                self.page,
                [{"question": "Project", "kind": "text", "answer": "Built an API"}],
            ),
            1,
        )
        self.assertEqual(self.page.locator("textarea").input_value(), "Built an API")

    def test_rejects_unsupported_before_filling_any_field(self):
        with self.assertRaises(ValueError):
            fill_reviewed(
                self.page,
                [
                    {"question": "Project", "kind": "text", "answer": "Example"},
                    {"question": "Choice", "kind": "text", "answer": "Yes"},
                ],
            )
        self.assertEqual(self.page.locator("textarea").input_value(), "")

    def test_radio_and_checkbox_selections(self):
        self.page.set_content(
            """<div role=listitem><div role=heading>Location</div><div role=radiogroup><div role=radio aria-label=Remote aria-checked=false>Remote</div><div role=radio aria-label=Office aria-checked=true>Office</div></div></div><div role=listitem><div role=heading>Skills</div><div role=checkbox aria-label=Python aria-checked=false>Python</div><div role=checkbox aria-label=SQL aria-checked=true>SQL</div></div><script>document.querySelectorAll('[role=radio]').forEach(e=>e.addEventListener('click',()=>{document.querySelectorAll('[role=radio]').forEach(x=>x.setAttribute('aria-checked','false'));e.setAttribute('aria-checked','true')}));document.querySelectorAll('[role=checkbox]').forEach(e=>e.addEventListener('click',()=>e.setAttribute('aria-checked',e.getAttribute('aria-checked')==='true'?'false':'true')))</script>"""
        )
        result = fill_reviewed(
            self.page,
            [
                {"question": "Location", "kind": "radio", "options": ["Remote"]},
                {"question": "Skills", "kind": "checkbox", "options": ["Python"]},
            ],
        )
        self.assertEqual(result, 2)
        self.assertEqual(
            self.page.locator('[aria-label="Remote"]').get_attribute("aria-checked"),
            "true",
        )
        self.assertEqual(
            self.page.locator('[aria-label="SQL"]').get_attribute("aria-checked"),
            "false",
        )

    def test_choice_must_be_in_the_form(self):
        self.page.set_content(
            "<div role=listitem><div role=heading>Location</div><div role=radiogroup><div role=radio aria-label=Remote aria-checked=false>Remote</div></div></div>"
        )
        with self.assertRaises(ValueError):
            fill_reviewed(
                self.page,
                [{"question": "Location", "kind": "radio", "options": ["Invented"]}],
            )

    def test_submit_only_after_explicit_call_and_receipt(self):
        self.page.set_content("<button type=button>Submit</button><div id=done></div><script>document.querySelector('button').onclick=()=>document.querySelector('#done').textContent='Your response has been recorded'</script>")
        self.assertEqual(submit_reviewed(self.page, self.page.url), "submitted")

    def test_changed_form_cannot_submit(self):
        with self.assertRaises(ValueError):
            submit_reviewed(self.page, "https://docs.google.com/forms/d/e/other/viewform")

    def test_rejects_ambiguous_questions(self):
        self.page.set_content(
            "<div role=listitem><div role=heading>Same</div><input></div><div role=listitem><div role=heading>Same</div><input></div>"
        )
        with self.assertRaises(ValueError):
            fill_reviewed(
                self.page, [{"question": "Same", "kind": "text", "answer": "x"}]
            )


if __name__ == "__main__":
    unittest.main()
