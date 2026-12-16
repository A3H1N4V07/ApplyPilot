"""Best-effort, read-only extraction of visible Google Forms questions."""

import re
from urllib.parse import urlsplit
from playwright.async_api import async_playwright

FORM_PATH = re.compile(r"^/forms/(?:u/\d+/)?d/(?:e/)?[A-Za-z0-9_-]+/viewform/?$")


def validate_url(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme == "https" and parts.hostname == "forms.gle" and re.fullmatch(r"/[A-Za-z0-9_-]+/?", parts.path) and not parts.username and not parts.password and parts.port in (None,443):
        return url
    if (
        parts.scheme != "https"
        or parts.hostname != "docs.google.com"
        or parts.port not in (None, 443)
        or parts.username
        or parts.password
        or not FORM_PATH.fullmatch(parts.path)
    ):
        raise ValueError(
            "Use a direct https://docs.google.com/forms/.../viewform link."
        )
    return url


QUESTION_SCRIPT = r"""items => items.filter(e => e.getClientRects().length).map(item => {
  const heading = item.querySelector('[role="heading"], legend, label');
  const question = (heading?.innerText || '').trim().replace(/\s*\*\s*$/, '');
  const visible = el => !!el.getClientRects().length;
  const text = [...item.querySelectorAll('input[type="text"], input[type="email"], input[type="url"], input[type="tel"], input:not([type]), textarea')].filter(e => visible(e) && e.getAttribute('role') !== 'combobox');
  const radios = [...item.querySelectorAll('[role="radio"]')].filter(visible);
  const boxes = [...item.querySelectorAll('[role="checkbox"]')].filter(visible);
  const lists = [...item.querySelectorAll('[role="listbox"]')].filter(visible);
  if (!question || !(text.length || radios.length || boxes.length || lists.length)) return null;
  let type = 'unsupported', options = [];
  if (text.length === 1 && !radios.length && !boxes.length && !lists.length) type = 'text';
  else if (radios.length && !boxes.length && !lists.length && item.querySelectorAll('[role="radiogroup"]').length <= 1) { type='radio'; options=radios.map(e => (e.getAttribute('aria-label') || '').trim()); }
  else if (boxes.length && !radios.length && !lists.length && item.querySelectorAll('[role="group"]').length <= 1) { type='checkbox'; options=boxes.map(e => (e.getAttribute('aria-label') || '').trim()); }
  if ((type === 'radio' || type === 'checkbox') && (options.length > 30 || options.some(x => !x || x.length > 200) || new Set(options).size !== options.length)) { type='unsupported'; options=[]; }
  return {question, type, options};
}).filter(Boolean)"""


async def extract_questions(page):
    return await page.locator('[role="listitem"]').evaluate_all(QUESTION_SCRIPT)


async def inspect_form(url: str):
    url = validate_url(url)
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        try:
            page = await browser.new_page()

            async def guard(route):
                request = route.request
                parts = urlsplit(request.url)
                host = parts.hostname or ""
                permitted = host == "docs.google.com" or any(
                    host == d or host.endswith("." + d)
                    for d in ("gstatic.com", "googleusercontent.com", "googleapis.com")
                )
                if parts.scheme != "https" or not permitted or request.method != "GET":
                    await route.abort()
                else:
                    await route.continue_()

            await page.route("**/*", guard)
            await page.goto(url, wait_until="domcontentloaded", timeout=30000)
            if urlsplit(page.url).hostname != "docs.google.com":
                raise ValueError("The short link did not resolve to Google Forms.")
            validate_url(page.url)
            await page.wait_for_timeout(1500)
            return await extract_questions(page)
        finally:
            await browser.close()
