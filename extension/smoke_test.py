"""Exercise website messaging, a two-section synthetic form, and one-use submission."""

import json
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

from testserver import Server


ROOT = Path(__file__).resolve().parent
FORM = "https://docs.google.com/forms/d/e/applypilottest/viewform"
FIXTURE = r"""() => {
  window.section = 1;
  window.renderSection = number => {
    window.section = number;
    const body = document.body; body.replaceChildren();
    const row = document.createElement('div'); row.setAttribute('role','listitem');
    const heading = document.createElement('div'); heading.setAttribute('role','heading');
    if (number === 1) {
      heading.textContent = 'Why this role? *';
      const textarea = document.createElement('textarea'); textarea.required = true;
      row.append(heading, textarea); body.append(row);
      const dateRow = document.createElement('div'); dateRow.setAttribute('role','listitem');
      const dateHeading = document.createElement('div'); dateHeading.setAttribute('role','heading'); dateHeading.textContent='Start date'; dateRow.append(dateHeading);
      for (const name of ['Year','Month','Day']) { const input=document.createElement('input'); input.type='text'; input.setAttribute('aria-label',name); dateRow.append(input); }
      body.append(dateRow);
      const timeRow = document.createElement('div'); timeRow.setAttribute('role','listitem');
      const timeHeading = document.createElement('div'); timeHeading.setAttribute('role','heading'); timeHeading.textContent='Preferred time'; timeRow.append(timeHeading);
      for (const name of ['Hour','Minute']) { const input=document.createElement('input'); input.type='text'; input.setAttribute('aria-label',name); timeRow.append(input); }
      body.append(timeRow);
      const next = document.createElement('div'); next.setAttribute('role','button'); next.textContent = 'Next';
      next.onclick = () => { if (textarea.value) window.renderSection(textarea.value.includes('alternate') ? 3 : 2); };
      body.append(next);
    } else {
      heading.textContent = number === 3 ? 'Alternative declaration *' : 'I agree *';
      const box = document.createElement('div'); box.setAttribute('role','checkbox');
      box.setAttribute('aria-label','I agree'); box.setAttribute('aria-checked','false');
      box.onclick = () => box.setAttribute('aria-checked',box.getAttribute('aria-checked') === 'true' ? 'false' : 'true');
      row.append(heading,box); body.append(row);
      const back = document.createElement('div'); back.setAttribute('role','button'); back.textContent = 'Back';
      back.onclick = () => window.renderSection(1); body.append(back);
      const submit = document.createElement('div'); submit.setAttribute('role','button'); submit.textContent = 'Submit';
      submit.onclick = () => { if (box.getAttribute('aria-checked') === 'true') history.pushState({},'',location.pathname.replace('viewform','formResponse')); };
      body.append(submit);
    }
  };
  window.renderSection(1);
}"""


def main():
    server = Server({})  # blank page; the fixture script builds the form
    with tempfile.TemporaryDirectory(prefix="applypilot-extension-") as profile, sync_playwright() as playwright:
        context = playwright.chromium.launch_persistent_context(
            profile, headless=True, channel="chromium",
            args=[f"--disable-extensions-except={ROOT}", f"--load-extension={ROOT}", *server.browser_args("docs.google.com")],
        )
        try:
            context.route("http://localhost:5173/**", lambda route: route.fulfill(status=200, content_type="text/html", body="<html>ApplyPilot test</html>"))
            worker = context.service_workers[0] if context.service_workers else context.wait_for_event("serviceworker", timeout=10000)
            extension_id = worker.url.split("/")[2]
            page = context.new_page()
            page.goto("http://localhost:5173/test")

            def command(action, **data):
                return page.evaluate("""([id, payload]) => new Promise(resolve => chrome.runtime.sendMessage(id, payload, response => resolve(response || {error: chrome.runtime.lastError?.message})))""", [extension_id, {"action": action, **data}])

            assert command("open", url=FORM)["status"] == "opened"
            form_page = next(p for p in context.pages if p.url.startswith(FORM))
            form_page.evaluate(FIXTURE)
            first = command("scan")
            assert first["questions"][0]["type"] == "paragraph", first
            assert [q["type"] for q in first["questions"]] == ["paragraph", "date", "time"], first
            assert command("advance")["status"] == "needs_input", "missing required answer was ignored"
            command("fill", scan_token=first["scan_token"], answers=[{"id": "0:0", "value": "I built useful tools."}, {"id": "0:1", "value": "2027-05-12"}, {"id": "0:2", "value": "09:30"}])
            second = command("advance")
            assert second["status"] == "advanced" and second["section"]["section_index"] == 1, second
            assert second["section"]["questions"][0]["type"] == "declaration", second
            command("fill", scan_token=second["section"]["scan_token"], answers=[])
            final = command("advance")
            assert final["status"] == "final" and len(final["sections"]) == 2, final
            assert [item["value"] for item in final["sections"][0]["read_back"]] == ["I built useful tools.", "2027-05-12", "09:30"], final
            assert command("review")["unresolved"], "required declaration was not flagged"
            reviewed = command("apply_review", answers=[{"id": "0:0", "value": "I built useful tools."}, {"id": "0:1", "value": "2027-05-12"}, {"id": "0:2", "value": "09:30"}, {"id": "1:0", "value": ["I agree"]}], confirm_declarations=True)
            assert reviewed["status"] == "reviewed" and not reviewed["unresolved"], reviewed
            approval = command("prepare_submit")
            assert len(approval["approval_hash"]) == 64
            assert "error" in command("submit", approval_hash="wrong"), "incorrect approval accepted"
            submitted = command("submit", approval_hash=approval["approval_hash"])
            assert submitted["status"] == "submitted", submitted
            assert "error" in command("submit", approval_hash=approval["approval_hash"]), "approval reused"
            assert command("open", url=FORM)["status"] == "opened"
            branch_page = [p for p in context.pages if p.url.startswith(FORM)][-1]
            branch_page.evaluate(FIXTURE)
            branch_scan = command("scan")
            command("fill", scan_token=branch_scan["scan_token"], answers=[{"id": "0:0", "value": "alternate path"}])
            branch = command("advance")
            assert branch["status"] == "advanced" and branch["section"]["questions"][0]["question"] == "Alternative declaration", branch
            print(json.dumps({"sections": 2, "read_back": True, "approval": "single use", "submitted": submitted["status"]}))
        finally:
            context.close()
            server.close()


if __name__ == "__main__":
    main()
