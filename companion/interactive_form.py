"""One temporary, visible browser session. Credentials are never read by the app."""

import json
import secrets
import sys
from urllib.parse import urlsplit

from playwright.sync_api import Error as PlaywrightError, TimeoutError as PlaywrightTimeoutError, sync_playwright
from google_forms import validate_url, QUESTION_SCRIPT


def fill_reviewed(page, requested):
    """Validate the full snapshot before touching text, radio, or checkbox controls."""
    items = page.locator('[role="listitem"]')
    snapshot = items.evaluate_all(QUESTION_SCRIPT)
    names = [entry["question"] for entry in snapshot]
    visible_items = []
    for item in items.all():
        if not item.is_visible():
            continue
        heading = item.locator('[role="heading"], legend, label').first
        if heading.count() == 0:
            continue
        import re

        question = re.sub(r"\s*\*\s*$", "", heading.inner_text().strip())
        if question:
            visible_items.append((question, item))
    prepared = []
    for entry in requested:
        question, kind = entry["question"], entry["kind"]
        if (
            names.count(question) != 1
            or sum(name == question for name, _ in visible_items) != 1
        ):
            raise ValueError("A question is missing or ambiguous. Scan again.")
        info = next(info for info in snapshot if info["question"] == question)
        item = next(item for name, item in visible_items if name == question)
        if info["type"] != kind:
            raise ValueError("Question type changed. Scan again.")
        if kind == "text":
            controls = item.locator(
                'input[type="text"], input[type="email"], input[type="url"], input[type="tel"], input:not([type]), textarea'
            )
            editable = [
                control
                for control in controls.all()
                if control.is_visible()
                and control.is_editable()
                and control.get_attribute("role") != "combobox"
            ]
            if len(editable) != 1:
                raise ValueError("Text field is ambiguous.")
            prepared.append(("text", editable[0], entry["answer"]))
        elif kind in {"radio", "checkbox"}:
            selected = entry["options"]
            if not selected or any(
                option not in info["options"] for option in selected
            ):
                raise ValueError("Option changed.")
            if any(
                option.strip().casefold() in {"other", "other:", "other..."}
                for option in selected
            ):
                raise ValueError("Fill custom options manually.")
            if kind == "radio" and len(selected) != 1:
                raise ValueError("Select exactly one option.")
            choices = []
            for control in item.locator(f'[role="{kind}"]').all():
                if not control.is_visible():
                    continue
                label = control.get_attribute("aria-label") or ""
                if label not in info["options"] or control.get_attribute(
                    "aria-checked"
                ) not in {"true", "false"}:
                    raise ValueError("Option state changed.")
                choices.append((control, label in selected))
            if len(choices) != len(info["options"]):
                raise ValueError("Option changed.")
            prepared.append((kind, choices, None))
        else:
            raise ValueError("Unsupported field.")
    for kind, target, value in prepared:
        if kind == "text":
            target.fill(value, timeout=5000)
        else:
            for control, should_check in target:
                state = control.get_attribute("aria-checked")
                if state not in {"true", "false"}:
                    raise ValueError("Choice state is unavailable.")
                checked = state == "true"
                if kind == "radio":
                    if should_check and not checked:
                        control.click(timeout=5000)
                elif checked != should_check:
                    control.click(timeout=5000)
    return len(prepared)


def submit_reviewed(page, original_url):
    """Click one visible Submit control and confirm Google shows a response receipt."""
    if page.url != original_url:
        raise ValueError("The form changed. Review it before submitting.")
    controls = page.get_by_role("button", name="Submit", exact=True)
    visible = [control for control in controls.all() if control.is_visible() and control.is_enabled()]
    if len(visible) != 1:
        raise ValueError("The Submit button is missing or ambiguous. Submit manually in the browser.")
    visible[0].click(timeout=10000)
    try:
        page.get_by_text("Your response has been recorded", exact=False).wait_for(timeout=12000)
        return "submitted"
    except Exception:
        return "uncertain"


def send(data):
    print(json.dumps(data), flush=True)


def opened_page_state(url):
    parts = urlsplit(url)
    if parts.scheme != "https":
        raise ValueError("The link redirected outside Google Forms. Check the responder link.")
    if parts.hostname == "accounts.google.com":
        if parts.path.startswith("/v3/signin/rejected"):
            return "sign_in_blocked"
        return "sign_in"
    try:
        validate_url(url)
    except ValueError as exc:
        raise ValueError("The link redirected outside Google Forms. Check the responder link.") from exc
    return "form"


def main():
    first = json.loads(sys.stdin.readline())
    url = validate_url(first["url"])
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(headless=False)
        except PlaywrightError as exc:
            raise RuntimeError("Chromium could not start. Run 'python -m playwright install chromium' in the companion environment, then restart ApplyPilot.") from exc
        context = browser.new_context()
        page = context.new_page()
        try:
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=30000)
            except PlaywrightTimeoutError as exc:
                raise RuntimeError("Google Form did not load within 30 seconds. Check the opened browser, network, and form link, then try again.") from exc
            except PlaywrightError as exc:
                raise RuntimeError("The browser could not load the Google Form. Check the form link and network, then try again.") from exc
            state = opened_page_state(page.url)
            send({"status": "opened", "needs_sign_in": state == "sign_in", "sign_in_blocked": state == "sign_in_blocked"})
            last_scan_url = None
            last_scan_token = None
            last_questions = []
            submit_token = None
            filled_url = None
            for line in sys.stdin:
                request = json.loads(line)
                command = request.get("command")
                if command == "close":
                    send({"status": "closed"})
                    break
                if command not in {"inspect", "fill", "submit"}:
                    send({"error": "Unknown command"})
                    continue
                if page.is_closed():
                    send({"error": "Browser window is closed."})
                    break
                if command == "submit":
                    if not submit_token or request.get("submit_token") != submit_token or not filled_url:
                        send({"error":"Fill and review this form before submitting."})
                        continue
                    submit_token = None
                    try:
                        status = submit_reviewed(page, filled_url)
                        send({"status":status, "message":"Google confirmed the response." if status == "submitted" else "Submission status is uncertain. Check the browser and Google Form response before trying again."})
                    except ValueError as exc:
                        send({"error":str(exc)})
                    continue
                try:
                    validate_url(page.url)
                except ValueError:
                    current = urlsplit(page.url)
                    blocked = current.hostname == "accounts.google.com" and current.path.startswith("/v3/signin/rejected")
                    send(
                        {
                            "error": "Google blocked sign-in in this automated browser. Use a form that permits responses without Google sign-in."
                            if blocked
                            else "The browser is not on a supported Google Form. Finish signing in and open the form."
                        }
                    )
                    continue
                if command == "inspect":
                    submit_token = None
                    filled_url = None
                    questions = page.locator('[role="listitem"]').evaluate_all(
                        QUESTION_SCRIPT
                    )
                    last_scan_url = page.url
                    last_scan_token = secrets.token_urlsafe(24)
                    last_questions = questions
                    send(
                        {
                            "questions": questions,
                            "form_url": last_scan_url,
                            "scan_token": last_scan_token,
                        }
                    )
                else:
                    try:
                        if (
                            not last_scan_token
                            or request.get("scan_token") != last_scan_token
                            or page.url != last_scan_url
                        ):
                            raise ValueError("Form changed; scan again.")
                        current = page.locator('[role="listitem"]').evaluate_all(
                            QUESTION_SCRIPT
                        )
                        for entry in request["answers"]:
                            before = [
                                q
                                for q in last_questions
                                if q["question"] == entry["question"]
                            ]
                            now = [
                                q for q in current if q["question"] == entry["question"]
                            ]
                            if len(before) != 1 or len(now) != 1 or before[0] != now[0]:
                                raise ValueError(
                                    "Questions or options changed; scan again."
                                )
                        last_scan_token = None
                        count = fill_reviewed(page, request["answers"])
                        filled_url = page.url
                        submit_token = secrets.token_urlsafe(24)
                        send({"status": "filled", "count": count, "submit_token": submit_token})
                    except Exception:
                        send(
                            {
                                "error": "Could not fill all fields. The form may have changed; review the browser and scan again. Some fields may already be filled."
                            }
                        )
        finally:
            context.close()
            browser.close()


if __name__ == "__main__":
    try:
        main()
    except (ValueError, RuntimeError, PlaywrightError) as exc:
        send({"error": str(exc) if not isinstance(exc, PlaywrightError) else "The browser session failed. Restart ApplyPilot and try again."})
