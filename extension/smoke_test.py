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
    row.append(Object.assign(document.createElement('div'), { role: 'alert' }));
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
      submit.onclick = () => { if (box.getAttribute('aria-checked') === 'true') { history.pushState({},'',location.pathname.replace('viewform','formResponse')); document.body.replaceChildren(document.createTextNode('Your response has been recorded.')); } };
      body.append(submit);
    }
  };
  window.renderSection(1);
}"""

PICKER = """<html><body><div>Drag a file here</div><button id="b">Browse</button>
<script>document.getElementById('b').onclick = () => { if (!document.getElementById('f')) { const f = document.createElement('input'); f.type='file'; f.id='f'; f.onchange = () => parent.parent.postMessage({ uploadedName: f.files[0].name }, '*'); document.body.append(f); } };</script></body></html>"""
FILE_FIXTURE = r"""() => {
  document.body.replaceChildren();
  const row = document.createElement('div'); row.setAttribute('role','listitem');
  const heading = document.createElement('div'); heading.setAttribute('role','heading'); heading.textContent = 'Resume *';
  const add = document.createElement('div'); add.setAttribute('role','button'); add.textContent = 'Add file';
  add.onclick = () => { const frame = document.createElement('iframe'); frame.src = '/picker?protocol=test'; frame.style.cssText = 'width:300px;height:200px'; document.body.append(frame); };
  addEventListener('message', event => { if (event.data?.uploadedName) { document.querySelector('iframe')?.remove(); const done = document.createElement('div'); done.textContent = event.data.uploadedName; row.append(done); } });
  row.append(heading, add); document.body.append(row);
  const submit = document.createElement('div'); submit.setAttribute('role','button'); submit.textContent = 'Submit'; document.body.append(submit);
}"""

RELOAD_FORM = "https://docs.google.com/forms/d/e/applypilotreload/viewform"
RELOAD_PAGE = """<html><body><script>
const two = location.pathname.endsWith('/formResponse');
const done = location.search.includes('done');
const row = (title, field) => { const r = document.createElement('div'); r.setAttribute('role','listitem'); const h = document.createElement('div'); h.setAttribute('role','heading'); h.textContent = title; r.append(h, field); document.body.append(r); };
const input = document.createElement('input'); input.type = 'text';
const button = document.createElement('div'); button.setAttribute('role','button');
if (done) { document.body.textContent = 'Your response has been recorded.'; }
else if (two) { row('City', input); button.textContent = 'Submit'; button.onclick = () => { location.href = location.pathname + '?done=1'; }; }
else { input.required = true; row('Name *', input); button.textContent = 'Next'; button.onclick = () => { if (input.value) location.href = location.pathname.replace('viewform', 'formResponse'); }; }
if (!done) document.body.append(button);
</script></body></html>"""


def main():
    server = Server({"/picker": PICKER, "/forms/d/e/applypilotreload/viewform": RELOAD_PAGE, "/forms/d/e/applypilotreload/formResponse": RELOAD_PAGE})  # the fixture script builds the form; /picker is a mock file picker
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

            opened = command("open", url=FORM)

            assert opened.get("status") == "opened", opened
            form_page = next(p for p in context.pages if p.url.startswith(FORM))
            form_page.evaluate(FIXTURE)
            first = command("scan")
            assert first["questions"][0]["type"] == "paragraph", first
            assert [q["type"] for q in first["questions"]] == ["paragraph", "date", "time"], first
            # A progress bar appearing (or options and required flags settling) after the scan must not make the fill fail.
            form_page.evaluate("document.body.insertAdjacentHTML('afterbegin', '<div role=progressbar aria-valuenow=50></div>')")
            assert command("advance")["status"] == "needs_input", "missing required answer was ignored"
            command("fill", scan_token=first["scan_token"], answers=[{"id": "0:0", "value": "I built useful tools."}, {"id": "0:1", "value": "2027-05-12"}, {"id": "0:2", "value": "09:30"}])
            second = command("advance")
            assert second["status"] == "advanced" and second["section"]["section_index"] == 1, second
            assert second["section"]["questions"][0]["type"] == "declaration", second
            command("fill", scan_token=second["section"]["scan_token"], answers=[])
            final = command("advance")
            assert final["status"] == "final" and len(final["sections"]) == 2, final
            assert [item["value"] for item in final["sections"][0]["read_back"]] == ["I built useful tools.", "2027-05-12", "09:30"], final
            assert command("mark", items=[{"id": "1:0", "note": "Read it and tick it yourself"}, {"id": "bad", "note": "x"}], text="ApplyPilot filled 3 fields. 1 marked in amber needs you.") == {"marked": 1}
            seen = form_page.evaluate("""() => ({marked: document.querySelectorAll('[data-applypilot-mark]').length, banner: document.getElementById('applypilot-banner')?.innerText || '',
              title: document.querySelector('[data-applypilot-mark]')?.title, done: location.pathname.includes('formResponse')})""")
            assert seen["marked"] == 1 and "needs you" in seen["banner"] and seen["title"] == "Read it and tick it yourself" and not seen["done"], seen
            assert "error" in command("mark", items="nope")
            command("mark", items=[], text="again")   # marking again replaces the earlier marks and banner
            assert form_page.evaluate("[document.querySelectorAll('[data-applypilot-mark]').length, document.querySelectorAll('#applypilot-banner').length]") == [0, 1]
            assert command("review")["unresolved"], "required declaration was not flagged"
            reviewed = command("apply_review", answers=[{"id": "0:0", "value": "I built useful tools."}, {"id": "0:1", "value": "2027-05-12"}, {"id": "0:2", "value": "09:30"}, {"id": "1:0", "value": ["I agree"]}], confirm_declarations=True)
            assert reviewed["status"] == "reviewed" and not reviewed["unresolved"], reviewed
            approval = command("prepare_submit")
            assert len(approval["approval_hash"]) == 64
            assert "error" in command("submit", approval_hash="wrong"), "incorrect approval accepted"
            submitted = command("submit", approval_hash=approval["approval_hash"])
            assert submitted["status"] == "submitted", submitted
            assert "error" in command("submit", approval_hash=approval["approval_hash"]), "approval reused"
            opened = command("open", url=FORM)
            assert opened.get("status") == "opened", opened
            branch_page = [p for p in context.pages if p.url.startswith(FORM)][-1]
            branch_page.evaluate(FIXTURE)
            branch_scan = command("scan")
            command("fill", scan_token=branch_scan["scan_token"], answers=[{"id": "0:0", "value": "alternate path"}])
            branch = command("advance")
            assert branch["status"] == "advanced" and branch["section"]["questions"][0]["question"] == "Alternative declaration", branch
            # A required file-upload question: the agent attaches the résumé through the picker iframe.
            opened = command("open", url=FORM)
            assert opened.get("status") == "opened", opened
            upload_page = [p for p in context.pages if p.url.startswith(FORM)][-1]
            upload_page.evaluate(FILE_FIXTURE)
            upload_scan = command("scan")
            assert upload_scan["questions"][0]["type"] == "file" and not upload_scan["questions"][0]["manual"], upload_scan
            import base64
            attachment = {"name": "Test Resume.pdf", "type": "application/pdf", "base64": base64.b64encode(b"%PDF-1.4 test").decode()}
            filled = command("fill", scan_token=upload_scan["scan_token"], answers=[{"id": "0:0", "value": "__resume__"}], attachment=attachment)
            assert filled["status"] == "filled" and not filled["problems"], filled
            assert filled["read_back"][0]["value"] == "Test Resume.pdf", filled
            # A form that reloads the whole page on Next must still move on to the next section.
            assert command("open", url=RELOAD_FORM)["status"] == "opened"
            reload_scan = command("scan")
            command("fill", scan_token=reload_scan["scan_token"], answers=[{"id": "0:0", "value": "Asha"}])
            moved = command("advance")
            assert moved["status"] == "advanced" and moved["section"]["questions"][0]["question"] == "City", moved
            command("fill", scan_token=moved["section"]["scan_token"], answers=[{"id": "1:0", "value": "Pune"}])
            last = command("advance")
            assert last["status"] == "final", last
            approval2 = command("prepare_submit")
            done = command("submit", approval_hash=approval2["approval_hash"])
            assert done["status"] == "submitted", done
            print(json.dumps({"sections": 2, "read_back": True, "approval": "single use", "submitted": submitted["status"], "file_upload": "ok", "page_reload": "ok"}))
        finally:
            context.close()
            server.close()


if __name__ == "__main__":
    main()
