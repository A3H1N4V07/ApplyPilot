"""Synthetic browser smoke test. Requires local frontend and launcher running."""

import io
import json
import zipfile
from playwright.sync_api import sync_playwright

TYPES = b'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>'
DOCUMENT = b'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Built Python APIs for a synthetic project.</w:t></w:r></w:p></w:body></w:document>'


def sample_docx():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", TYPES)
        archive.writestr("word/document.xml", DOCUMENT)
    return buffer.getvalue()


def main():
    sent = []

    def fake_gmail(route):
        request = route.request
        headers = {
            "Access-Control-Allow-Origin": "http://localhost:5173",
            "Access-Control-Allow-Headers": "x-applypilot-local,content-type",
            "Access-Control-Allow-Methods": "POST,OPTIONS",
        }
        if request.method == "OPTIONS":
            route.fulfill(status=204, headers=headers)
            return
        data = request.post_data_json
        if request.url.endswith("prepare-send"):
            assert data["filename"] == "synthetic.docx"
            response = {
                "approval_id": "synthetic-id",
                "digest": "a" * 64,
                "recipient": data["recipient"],
                "subject": data["subject"],
                "body": data["body"],
                "attachment": {"name": data["filename"], "sha256": "b" * 64},
                "expires_in_seconds": 600,
            }
        else:
            sent.append(data)
            response = {"status": "sent"}
        route.fulfill(
            status=200,
            headers={**headers, "Content-Type": "application/json"},
            body=json.dumps(response),
        )

    profile = {"name": "", "email": ""}
    template = {"id": "synthetic", "name": "Backend", "subject": "{{role}} at {{company}}", "body": "Regards, {{name}} ({{email}})"}

    def fake_profile(route):
        request = route.request
        headers = {"Access-Control-Allow-Origin": "http://localhost:5173", "Access-Control-Allow-Headers": "x-applypilot-local,content-type", "Access-Control-Allow-Methods": "GET,POST,OPTIONS"}
        if request.method == "OPTIONS":
            route.fulfill(status=204, headers=headers)
            return
        if request.url.endswith("/templates"):
            response = [template]
        elif request.url.endswith("/draft"):
            data = request.post_data_json
            response = {"recipient": data["recipient"], "subject": f'{data["role"]} at {data["company"]}', "body": f'Regards, {profile["name"]} ({profile["email"]})'}
        elif request.method == "POST":
            profile.update(request.post_data_json)
            response = profile
        else:
            response = profile
        route.fulfill(status=200, headers={**headers, "Content-Type": "application/json"}, body=json.dumps(response))

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        page.route("http://localhost:8000/v1/profile**", fake_profile)
        page.route("http://localhost:8000/v1/profile/**", fake_profile)
        page.route("http://localhost:8000/v1/gmail/prepare-send", fake_gmail)
        page.route("http://localhost:8000/v1/gmail/send-approved", fake_gmail)
        page.goto("http://localhost:5173/", wait_until="networkidle")
        page.get_by_label("Upload PDF or DOCX resume").set_input_files(
            {
                "name": "synthetic.docx",
                "mimeType": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                "buffer": sample_docx(),
            }
        )
        page.get_by_text("Selected: synthetic.docx.", exact=False).wait_for()
        assert "Built Python APIs" in page.get_by_label("Résumé text").input_value()
        page.get_by_label("Your name").fill("Demo User")
        page.get_by_label("Your email address").fill("sender@example.com")
        page.get_by_role("button", name="Save profile").click()
        page.get_by_text("Profile saved on this computer.").wait_for()
        page.get_by_label("Recruiter email").fill("demo@example.com")
        page.get_by_label("Job title").fill("Backend Engineer")
        page.get_by_label("Company", exact=True).fill("Example")
        page.get_by_role("button", name="Prepare email draft").click()
        page.get_by_role("button", name="Review message").click()
        page.get_by_text("Confirm before sending").wait_for()
        assert not sent
        page.get_by_role("button", name="Approve and send").click()
        page.get_by_text("Gmail accepted the message for sending.").wait_for()
        assert len(sent) == 1
        page.get_by_label("Questions", exact=True).fill("Describe your project.")
        page.get_by_role("button", name="Prepare answers").click()
        page.get_by_role("button", name="Start follow-up").first.click()
        page.get_by_text("Paused.", exact=False).first.wait_for()
        page.get_by_label("Your experience").fill("I built a library API.")
        page.get_by_role("button", name="Save detail").first.click()
        page.get_by_text("Saved. Your detail", exact=False).wait_for()
        assert (
            page.get_by_label("Your answer").first.input_value()
            == "I built a library API."
        )
        browser.close()
    print(
        "Synthetic résumé upload, shared attachment, simulated send, and follow-up passed; no email was sent."
    )


if __name__ == "__main__":
    main()
