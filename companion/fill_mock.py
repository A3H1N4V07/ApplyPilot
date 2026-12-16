"""Fill the fixed local mock portal in a visible browser after UI approval."""

import json
import sys
from playwright.sync_api import sync_playwright


def fill_fields(page, answers):
    for name, value in answers.items():
        field = page.locator(f'[name="{name}"]')
        if name == "role":
            field.select_option(label=value)
        else:
            field.fill(value)


def main():
    answers = json.loads(sys.stdin.readline())
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=False)
        page = browser.new_page()
        page.goto("http://127.0.0.1:8000/mock-portal", wait_until="domcontentloaded")
        if page.url != "http://127.0.0.1:8000/mock-portal":
            raise ValueError("Unexpected redirect")
        fill_fields(page, answers)
        print("READY", flush=True)
        try:
            while not page.is_closed():
                page.wait_for_timeout(1000)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
