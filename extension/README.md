# ApplyPilot Google Forms extension

The extension reads and fills a Google Form in the Chrome or Edge profile already signed in to Google. It only handles a form opened through ApplyPilot. It never reads Google cookies or passwords. ApplyPilot still needs the user's uploaded résumé and Gemini configuration to draft answers.

## Local setup

1. Open `chrome://extensions` or `edge://extensions`, turn on **Developer mode**, and select **Load unpacked**.
2. Select this `extension` directory. Copy the displayed extension ID.
3. Open ApplyPilot at `http://localhost:5173` or `http://127.0.0.1:5173`. On Google Forms, paste the extension ID.
4. Upload a PDF or DOCX on Profile & résumé, then paste a responder link and select **Start Agent**.
5. The agent walks through sections and pauses for missing required or manual fields. Complete these, then select **Fill and continue**.
6. Review the form-ordered read-back values, edit as needed, confirm declarations, and select **Submit reviewed form**. This writes edits back before the single-use submission attempt.

The extension permits scripts only on `docs.google.com/forms/*`, and accepts website messages only from the local ApplyPilot origins in `manifest.json`. The extension ID is stored in this browser's local storage; no Google session data is copied into ApplyPilot.

## Hosted website

After choosing an exact deployed HTTPS origin, package a build that allows that origin:

```powershell
python extension\build.py --origin https://YOUR-EXACT-VERCEL-ORIGIN --output frontend\public\applypilot-extension.zip
```

Redeploy the frontend so users can download that ZIP, extract it, and load the extracted directory as an unpacked extension. They must install it on each browser where they use signed-in forms. Chrome Web Store distribution requires a separate publication process. The local companion is still required for job browser features; the extension path for Google Forms does not use Playwright.

Install the companion dependencies and Chromium, then run the synthetic integration test:

```powershell
python -m pip install -r companion\requirements.txt
python -m playwright install chromium
python extension\smoke_test.py
```

The test checks a two-section path, read-back values, a declaration, SHA-256 approval, rejected and reused approval tokens, and a synthetic response page. It does not submit a real Google Form. Google can change form markup. Grids, file uploads, CAPTCHA, OTP, and login remain manual.
