"""Job filler against a synthetic application page, with the real extension loaded."""

import base64
import json
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

from testserver import Server

ROOT = Path(__file__).resolve().parent
JOB = "https://jobs.example-careers.test/acme/apply"
PAGE = """<!doctype html><html><head><title>Backend Engineer - Acme</title></head><body>
<h1>Backend Engineer</h1><p>We use Python and PostgreSQL.</p>
<form id="app" onsubmit="event.preventDefault(); history.pushState({}, '', '/acme/thanks'); document.body.innerHTML='<h1>Thank you for applying!</h1>'">
  <label for="first">First Name *</label><input id="first" name="first" required>
  <label for="last">Last Name</label><input id="last" name="last">
  <label for="mail">Email</label><input id="mail" type="email" name="email" required>
  <div class="field"><label>Phone</label><input type="tel" name="phone"></div>
  <label for="cv">Resume/CV *</label><input id="cv" type="file" name="resume" required>
  <div class="upload"><div class="label">Cover Letter</div><label for="cl" class="btn">Attach</label><input id="cl" type="file" name="cover" style="display:none"></div>
  <label for="why">Why Acme?</label><textarea id="why" name="why"></textarea>
  <label for="exp">Years of experience</label><select id="exp" name="exp"><option value="">Select...</option><option value="0">0-1</option><option value="2">2-4</option></select>
  <fieldset><legend>Willing to relocate?</legend><label><input type="radio" name="relocate" value="y"> Yes</label><label><input type="radio" name="relocate" value="n"> No</label></fieldset>
  <label for="pol">Recording policy *</label><div class="rs-box"><input id="pol" role="combobox" aria-expanded="false" autocomplete="off"><div id="pol-value"></div><div id="pol-menu" hidden><div role="option">I acknowledge the policy</div></div></div>
  <label for="kd">Team size *</label><div class="rs-box"><input id="kd" role="combobox" aria-expanded="false" autocomplete="off"><div id="kd-value"></div><div id="kd-menu" hidden><div role="option">1-10</div><div role="option">11-50</div></div></div>
  <label for="rs">Are you legally authorized to work here? *</label>
  <div class="rs-box"><input id="rs" role="combobox" aria-expanded="false" autocomplete="off"><div id="rs-value"></div><div id="rs-menu" hidden></div></div>
  <div><span id="lb-label">Preferred office *</span><button type="button" id="lb" aria-haspopup="listbox" aria-labelledby="lb-label">Select...</button>
    <ul role="listbox" id="lb-menu" hidden><li role="option">Pune</li><li role="option">Bengaluru</li><li role="option">Remote</li></ul></div>
  <label><input type="checkbox" name="terms" required> I agree to the privacy policy</label>
  <input type="hidden" name="token" value="x">
  <button type="submit">Submit Application</button>
</form><script>
const rs = document.getElementById('rs'), menu = document.getElementById('rs-menu'), shown = document.getElementById('rs-value');
for (const label of ['Yes', 'No', 'Not sure']) { const o = document.createElement('div'); o.setAttribute('role', 'option'); o.textContent = label;
  o.onclick = () => { shown.textContent = label; rs.value = ''; menu.hidden = true; }; menu.append(o); }
rs.addEventListener('mousedown', () => { menu.hidden = false; });
rs.addEventListener('keydown', e => { if (e.key === 'Escape') menu.hidden = true; });
const kd = document.getElementById('kd'), kdMenu = document.getElementById('kd-menu');   // opens only from the keyboard
kd.addEventListener('keydown', e => { if (e.key === 'ArrowDown') kdMenu.hidden = false; if (e.key === 'Escape') kdMenu.hidden = true; });
for (const o of kdMenu.children) o.onclick = () => { document.getElementById('kd-value').textContent = o.textContent; kdMenu.hidden = true; };
const pol = document.getElementById('pol'), polMenu = document.getElementById('pol-menu');
pol.addEventListener('mousedown', () => { polMenu.hidden = false; });
polMenu.firstChild.onclick = () => { document.getElementById('pol-value').textContent = polMenu.firstChild.textContent; polMenu.hidden = true; };
const lb = document.getElementById('lb'), lbMenu = document.getElementById('lb-menu');
lb.onclick = () => { lbMenu.hidden = !lbMenu.hidden; };
for (const o of lbMenu.children) o.onclick = () => { lb.textContent = o.textContent; lbMenu.hidden = true; };
</script></body></html>"""


def main():
    server = Server({"/acme/apply": PAGE})
    with tempfile.TemporaryDirectory(prefix="applypilot-jobs-") as profile, sync_playwright() as playwright:
        context = playwright.chromium.launch_persistent_context(
            profile, headless=True, channel="chromium",
            args=[f"--disable-extensions-except={ROOT}", f"--load-extension={ROOT}", *server.browser_args("jobs.example-careers.test")],
        )
        try:
            context.route("http://localhost:5173/**", lambda route: route.fulfill(status=200, content_type="text/html", body="<html><body>ApplyPilot</body></html>"))
            worker = context.service_workers[0] if context.service_workers else context.wait_for_event("serviceworker", timeout=10000)
            extension_id = worker.url.split("/")[2]
            page = context.new_page()
            page.goto("http://localhost:5173/")
            page.wait_for_function("document.documentElement.dataset.applypilotExtensionId")
            assert page.evaluate("document.documentElement.dataset.applypilotExtensionId") == extension_id, "bridge did not announce the ID"

            def command(action, **data):
                return page.evaluate("""([id, payload]) => new Promise(resolve => chrome.runtime.sendMessage(id, payload, response => resolve(response || {error: chrome.runtime.lastError?.message})))""", [extension_id, {"action": action, **data}])

            assert command("ping")["protocol"] == 12
            assert "error" in command("job_open", url="http://insecure.example.test/apply")
            assert command("job_open", url=JOB)["status"] == "opened"
            scanned = command("job_scan")
            assert "error" not in scanned, scanned
            fields = {f["question"]: f for f in scanned["fields"]}
            assert list(fields) == ["First Name", "Last Name", "Email", "Phone", "Resume/CV", "Cover Letter", "Why Acme?", "Years of experience", "Willing to relocate?", "Recording policy", "Team size", "Are you legally authorized to work here?", "Preferred office", "I agree to the privacy policy"], list(fields)
            assert fields["Email"]["type"] == "email" and fields["Phone"]["type"] == "tel"
            assert fields["Resume/CV"]["type"] == "file" and fields["Resume/CV"]["required"]
            assert fields["Years of experience"] == {**fields["Years of experience"], "type": "dropdown", "options": ["0-1", "2-4"]}
            assert fields["Willing to relocate?"]["options"] == ["Yes", "No"]
            assert fields["Are you legally authorized to work here?"]["type"] == "dropdown" and fields["Are you legally authorized to work here?"]["options"] == ["Yes", "No", "Not sure"], fields
            assert fields["Team size"]["type"] == "dropdown" and fields["Team size"]["options"] == ["1-10", "11-50"], fields
            assert scanned["unopened"] == [], scanned["unopened"]
            assert fields["Cover Letter"]["type"] == "file", fields
            assert fields["Recording policy"]["type"] == "dropdown" and fields["Recording policy"]["options"] == ["I acknowledge the policy"], fields
            assert fields["Preferred office"]["type"] == "dropdown" and fields["Preferred office"]["options"] == ["Pune", "Bengaluru", "Remote"], fields
            assert fields["I agree to the privacy policy"]["type"] == "declaration"
            assert scanned["has_submit"] and not scanned["captcha"] and "Python and PostgreSQL" in scanned["page_text"]

            snap = command("job_snapshot", target=fields["Years of experience"]["id"])
            names = {e["name"]: e for e in snap["elements"]}
            assert names["Years of experience"].get("target") and names["Years of experience"]["role"] == "select", snap
            assert not any(e["role"] == "textbox" and e["name"] == "token" for e in snap["elements"]), "hidden fields must not appear"
            submit_ref = names["Submit Application"]["ref"]
            assert "error" in command("job_act", kind="click", ref=submit_ref, target=""), "the page loop must never click submit"
            assert "error" in command("job_act", kind="navigate", ref=submit_ref, target="")
            assert "error" in command("job_act", kind="click", ref="e999", target="")
            assert "error" in command("job_act", kind="press", ref=names["Years of experience"]["ref"], text="F12", target="")
            typed = command("job_act", kind="type", ref=names["Why Acme?"]["ref"], text="x" * 300, target="")
            assert "error" not in typed, typed
            assert command("job_check", id=fields["Why Acme?"]["id"], expected="x" * 200)["ok"] and not command("job_check", id=fields["Why Acme?"]["id"], expected="y")["ok"]
            command("job_act", kind="type", ref=[e for e in typed["elements"] if e["name"] == "Why Acme?"][0]["ref"], text="", target="")

            blocked = command("job_submit")
            assert blocked["status"] == "needs_input" and "First Name" in blocked["missing"], blocked

            values = {"First Name": "Maya", "Last Name": "Rao", "Email": "maya@example.com", "Phone": "+91 98765 43210",
                      "Resume/CV": "__resume__", "Why Acme?": "I enjoy building APIs.", "Years of experience": "2-4",
                      "Willing to relocate?": "Yes", "Recording policy": "I acknowledge the policy", "Team size": "11-50", "Are you legally authorized to work here?": "yes", "Preferred office": "Pune", "I agree to the privacy policy": ["I agree to the privacy policy"]}
            attachment = {"name": "maya.pdf", "type": "application/pdf", "base64": base64.b64encode(b"%PDF-1.4 test").decode()}
            assert "error" in command("job_fill", scan_id="stale", answers=[])
            filled = command("job_fill", scan_id=scanned["scan_id"], attachment=attachment,
                             answers=[{"id": fields[q]["id"], "value": v} for q, v in values.items()])
            assert not filled.get("problems"), filled
            read = {item["question"]: item["value"] for item in filled["read_back"]}
            assert read == {**values, "Resume/CV": "maya.pdf", "Cover Letter": "", "Are you legally authorized to work here?": "Yes"}, read
            marks = command("job_mark", items=[{"id": fields["Cover Letter"]["id"], "note": "Needs you"}, {"id": fields["Why Acme?"]["id"], "note": "Check this AI answer"}, {"id": "nope", "note": "x"}],
                            text="ApplyPilot filled 12 fields. 2 need you.")
            assert marks == {"marked": 3}, marks
            job_page = next(p for p in context.pages if "jobs.example-careers.test" in p.url)
            seen = job_page.evaluate("""() => ({marked: document.querySelectorAll('[data-applypilot-mark]').length,
              banner: document.getElementById('applypilot-banner')?.innerText || '', title: document.querySelector('[data-applypilot-mark]')?.title,
              submitted: /thank|received/i.test(document.body.innerText)})""")
            assert seen["marked"] == 2 and "2 need you" in seen["banner"] and not seen["submitted"], seen
            assert "error" in command("job_mark", items="nope")
            command("job_mark", items=[], text="again")   # marking again replaces the earlier marks and banner
            assert job_page.evaluate("[document.querySelectorAll('[data-applypilot-mark]').length, document.querySelectorAll('#applypilot-banner').length]") == [0, 1]
            submitted = command("job_submit")
            assert submitted["status"] == "submitted", submitted
            print(json.dumps({"fields": len(fields), "read_back": True, "marks": 2, "submitted": submitted["status"]}))
        finally:
            context.close()
            server.close()


if __name__ == "__main__":
    main()
