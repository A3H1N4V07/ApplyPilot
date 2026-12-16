# ApplyPilot browser extension

Fills job applications and Google Forms in your own browser tab, using answers you reviewed in ApplyPilot.

- `jobs.js` scans and fills job application pages (text, dropdowns, radio buttons, checkboxes, résumé upload) and clicks submit after your approval. It is injected only into the tab ApplyPilot opened.
- `content.js` walks Google Forms section by section in your signed-in Google session.
- `bridge.js` runs only on the ApplyPilot website and tells it the extension's ID, so you never paste it.
- `background.js` accepts messages only from the ApplyPilot origins listed in `manifest.json`.

It never reads cookies or passwords, and it stops for logins and CAPTCHAs.

## Install (local)

`chrome://extensions` → Developer mode → **Load unpacked** → select this folder → reload ApplyPilot.

## Package for a hosted site

```bash
python extension/build.py --origin https://YOUR-SITE.vercel.app --output frontend/public/applypilot-extension.zip
```

Users download the ZIP from the Profile page, unzip it and load the folder the same way.

## Tests

```bash
pip install -r extension/requirements-test.txt && python -m playwright install chromium
python extension/test_jobs.py     # synthetic job application: scan, fill, résumé upload, submit
python extension/smoke_test.py    # synthetic two-section Google Form
```
