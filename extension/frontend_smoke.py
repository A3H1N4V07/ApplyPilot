"""Synthetic React-to-extension-to-API flow on a Vite test server at port 5174."""

import json
import shutil
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

from smoke_test import FIXTURE, FORM


ROOT = Path(__file__).resolve().parent
RESUME = "Built a Python FastAPI service with PostgreSQL in 2024. BSc Computer Science, expected graduation 2027."


def main():
    with tempfile.TemporaryDirectory(prefix="applypilot-ui-") as folder, sync_playwright() as playwright:
        extension = Path(folder) / "extension"
        extension.mkdir()
        manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
        manifest["externally_connectable"]["matches"].append("http://localhost:5174/*")
        (extension / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        for name in ("background.js", "content.js"):
            shutil.copy2(ROOT / name, extension / name)
        context = playwright.chromium.launch_persistent_context(
            str(Path(folder) / "profile"), headless=True, channel="chromium",
            args=[f"--disable-extensions-except={extension}", f"--load-extension={extension}"],
        )
        try:
            worker = context.service_workers[0] if context.service_workers else context.wait_for_event("serviceworker", timeout=10000)
            extension_id = worker.url.split("/")[2]
            context.add_init_script("sessionStorage.setItem('applypilot-session','test-session')")

            def backend(route):
                headers = {"access-control-allow-origin": "http://localhost:5174", "access-control-allow-methods": "GET,POST,OPTIONS", "access-control-allow-headers": "*"}
                if route.request.method == "OPTIONS":
                    route.fulfill(status=200, headers=headers, body="")
                    return
                path = route.request.url.split("8000", 1)[1]
                if path.startswith("/v1/config"):
                    body = {"demo": False}
                elif path.startswith("/v1/account/me"):
                    body = {"name": "Test User", "email": "test@example.com"}
                elif path.startswith("/v1/profile/templates"):
                    body = []
                elif path.startswith("/v1/profile"):
                    body = {"name": "Test User", "email": "test@example.com"}
                elif path.startswith("/v1/candidate/status"):
                    body = {"has_resume": False, "evidence_chunks": 0}
                elif path.startswith("/v1/resume/extract"):
                    body = {"text": RESUME, "truncated": False}
                elif path.startswith("/v1/candidate/ingest"):
                    body = {"facts": {"name": "Test User"}, "evidence_chunks": 1}
                elif path.startswith("/v1/form-agent/resolve"):
                    request = route.request.post_data_json
                    assert all(isinstance(q.get("section_index"), int) for q in request["questions"]), request
                    body = {"answers": [{
                        "id": q["id"], "question": q["question"], "type": q["type"],
                        "value": "I built a Python FastAPI service." if "Why this role" in q["question"] else "",
                        "status": "narrative" if "Why this role" in q["question"] else "unknown",
                        "confidence": 0.75 if "Why this role" in q["question"] else 0,
                        "evidence_ids": ["chunk-1"] if "Why this role" in q["question"] else [],
                    } for q in request["questions"]]}
                else:
                    body = {"detail": path}
                route.fulfill(status=200, headers={**headers, "content-type": "application/json"}, body=json.dumps(body))

            context.route("http://localhost:8000/**", backend)
            site = context.new_page()
            site.goto("http://localhost:5174/#/profile")
            with site.expect_response("**/v1/candidate/ingest", timeout=10000):
                site.locator('input[aria-label="Upload PDF or DOCX resume"]').set_input_files({"name": "synthetic.pdf", "mimeType": "application/pdf", "buffer": b"%PDF-1.4 test"})
            form = context.new_page()
            form.goto(FORM)
            form.evaluate(FIXTURE)
            site.goto("http://localhost:5174/#/forms")
            site.locator('input[placeholder="Copy from chrome://extensions"]').fill(extension_id)
            site.get_by_placeholder("https://docs.google.com/forms/.../viewform", exact=True).fill(FORM)
            site.get_by_text("I agree to send relevant résumé evidence").locator("input").check()
            site.get_by_role("button", name="Start Agent").click()
            site.get_by_text("Review the filled form").wait_for(timeout=20000)
            site.get_by_text("I confirm these declarations").locator("input").check()
            site.get_by_role("button", name="Submit reviewed form").click()
            site.get_by_text("Google opened the response page").wait_for(timeout=20000)
            print("React, extension, mocked backend, two-section review and submission passed")
        finally:
            context.close()


if __name__ == "__main__":
    main()
