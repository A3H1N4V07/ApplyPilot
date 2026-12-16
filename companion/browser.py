"""Visible local Playwright demo. Accepts only the built-in mock portal."""

import json
from playwright.sync_api import sync_playwright

URL = "http://127.0.0.1:8000/mock-portal"


def main():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=False)
        page = browser.new_page()
        page.goto(URL, wait_until="domcontentloaded")
        fields = page.locator("input, textarea, select")
        for field in fields.all():
            name = field.get_attribute("name")
            print(
                f"{name}: {field.evaluate('(el) => el.labels?.[0]?.innerText || el.name')}"
            )
        print(
            "\nEnter a JSON object containing mock field values, or leave blank to inspect only."
        )
        raw = input("> ").strip()
        if raw:
            answers = json.loads(raw)
            allowed = {"full_name", "email", "experience", "role"}
            if not isinstance(answers, dict) or any(
                k not in allowed or not isinstance(v, str) for k, v in answers.items()
            ):
                raise ValueError(
                    "Only mock field names and string values are supported"
                )
            print(json.dumps(answers, indent=2))
            if input("Type FILL to approve filling these fields: ").strip() == "FILL":
                for key, value in answers.items():
                    field = page.locator(f'[name="{key}"]')
                    if key == "role":
                        field.select_option(label=value)
                    else:
                        field.fill(value)
                print("Fields filled. Review and submit manually in the browser.")
        input("Press Enter to close the browser. ")
        browser.close()


if __name__ == "__main__":
    main()
