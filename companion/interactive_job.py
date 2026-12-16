"""Visible Greenhouse application helper; user reviews and submits manually."""

import base64
import binascii
import hashlib
import json
import re
import secrets
import sys
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright

JOB_PATH = re.compile(r"^/[A-Za-z0-9_-]{1,100}/jobs/\d{1,20}/?$")


def validate_job_url(url):
    parts = urlsplit(url)
    if (
        parts.scheme != "https"
        or parts.hostname not in {"boards.greenhouse.io", "job-boards.greenhouse.io"}
        or parts.port not in (None, 443)
        or parts.username
        or parts.password
        or not JOB_PATH.fullmatch(parts.path)
    ):
        raise ValueError("Use a direct Greenhouse job-board URL.")
    return url


def fields_on_page(page):
    form = page.locator("form#application-form")
    if form.count() != 1:
        raise ValueError(
            "The Greenhouse application form is not visible or is unsupported."
        )
    result = []
    elements = form.locator("input, textarea").all()
    seen = set()
    for field in elements:
        identifier = field.get_attribute("id") or ""
        if not identifier or identifier in seen:
            continue
        typ = (field.get_attribute("type") or "text").lower()
        if typ == "file" and identifier == "resume":
            seen.add(identifier)
            result.append(
                {"id": identifier, "label": "Resume attachment", "type": "file"}
            )
            continue
        if (
            typ not in {"text", "email", "url", "tel"}
            or not field.is_visible()
            or not field.is_editable()
            or field.get_attribute("role") in {"combobox", "listbox"}
        ):
            continue
        label = field.evaluate(
            "e => Array.from(e.labels || []).map(x=>x.innerText).join(' ').trim()"
        )
        label = re.sub(r"\s*\*\s*$", "", label).strip()
        if not label or len(label) > 500:
            continue
        seen.add(identifier)
        result.append({"id": identifier, "label": label, "type": "text"})
    return result[:50]


def fill_reviewed(page, requested, attachment=None):
    fields = fields_on_page(page)
    by_id = {field["id"]: field for field in fields}
    form = page.locator("form#application-form")
    controls = form.locator("input, textarea").all()
    prepared = []
    for entry in requested:
        identifier = entry["id"]
        field = by_id.get(identifier)
        if not field or field["type"] != "text" or field["label"] != entry["label"]:
            raise ValueError("A field changed; scan again.")
        matches = [
            control for control in controls if control.get_attribute("id") == identifier
        ]
        if (
            len(matches) != 1
            or not matches[0].is_visible()
            or not matches[0].is_editable()
        ):
            raise ValueError("A field is missing or ambiguous.")
        prepared.append((matches[0], entry["value"]))
    resume_control = None
    if attachment:
        if by_id.get("resume", {}).get("type") != "file":
            raise ValueError("The resume upload control is not available.")
        matches = [
            control
            for control in controls
            if control.get_attribute("id") == "resume"
            and control.get_attribute("type") == "file"
        ]
        if len(matches) != 1:
            raise ValueError("Resume upload is ambiguous.")
        try:
            file_bytes = base64.b64decode(attachment["base64"], validate=True)
        except (ValueError, binascii.Error):
            raise ValueError("Invalid attachment.")
        name = attachment["name"]
        if len(file_bytes) > 2_000_000 or not (
            name.lower().endswith(".pdf")
            and file_bytes.startswith(b"%PDF-")
            or name.lower().endswith(".docx")
            and file_bytes.startswith(b"PK")
        ):
            raise ValueError("Choose a PDF or DOCX of up to 2 MB.")
        if hashlib.sha256(file_bytes).hexdigest() != attachment["sha256"]:
            raise ValueError("Attachment changed; review again.")
        resume_control = (matches[0], name, file_bytes)
    for field, value in prepared:
        field.fill(value, timeout=5000)
    if resume_control:
        field, name, file_bytes = resume_control
        mime = (
            "application/pdf"
            if name.lower().endswith(".pdf")
            else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        )
        field.set_input_files(
            {"name": name, "mimeType": mime, "buffer": file_bytes}, timeout=5000
        )
    return len(prepared), bool(resume_control)


def send(data):
    print(json.dumps(data), flush=True)


def main():
    url = validate_job_url(json.loads(sys.stdin.readline())["url"])
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=False)
        context = browser.new_context()
        page = context.new_page()

        def guard_navigation(route):
            if (
                route.request.is_navigation_request()
                and route.request.frame == page.main_frame
            ):
                try:
                    validate_job_url(route.request.url)
                except ValueError:
                    route.abort()
                    return
            route.continue_()

        page.route("**/*", guard_navigation)
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=30000)
            validate_job_url(page.url)
            send({"status": "opened"})
            scan_token = None
            scanned_url = None
            scanned_fields = []
            for line in sys.stdin:
                request = json.loads(line)
                command = request.get("command")
                if page.is_closed():
                    send({"error": "Browser window is closed."})
                    break
                try:
                    validate_job_url(page.url)
                    if command == "inspect":
                        scanned_fields = fields_on_page(page)
                        scanned_url = page.url
                        scan_token = secrets.token_urlsafe(24)
                        send(
                            {
                                "fields": scanned_fields,
                                "form_url": scanned_url,
                                "scan_token": scan_token,
                            }
                        )
                    elif command == "fill":
                        if (
                            not scan_token
                            or request.get("scan_token") != scan_token
                            or page.url != scanned_url
                        ):
                            raise ValueError("The page changed; scan again.")
                        known = {
                            (x["id"], x["label"])
                            for x in scanned_fields
                            if x["type"] == "text"
                        }
                        if any(
                            (x["id"], x["label"]) not in known
                            for x in request["answers"]
                        ):
                            raise ValueError("Fields changed; scan again.")
                        scan_token = None
                        count, attached = fill_reviewed(
                            page, request["answers"], request.get("attachment")
                        )
                        send(
                            {
                                "status": "filled",
                                "count": count,
                                "attachment_added": attached,
                            }
                        )
                    else:
                        send({"error": "Unknown command."})
                except Exception:
                    send(
                        {
                            "error": "Could not inspect or fill this job form. It may have changed or redirected. Review the browser; some fields may already be filled."
                        }
                    )
        finally:
            context.close()
            browser.close()


if __name__ == "__main__":
    main()
