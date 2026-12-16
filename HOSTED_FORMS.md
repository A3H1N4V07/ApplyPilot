# Hosted Google Forms workflow

The signed-in browser extension scans and fills the form in the user's Chrome or Edge session. It does not read Google cookies, passwords, or OAuth tokens. The React site sends résumé evidence and narrative questions to FastAPI after AI consent; Gemini keys stay on the backend.

1. Upload a PDF or DOCX on Profile & résumé. The backend extracts text, saves conservative facts and evidence chunks, and encrypts hosted candidate data in PostgreSQL under the verified Google account ID.
2. Install the extension as described in [extension/README.md](extension/README.md), paste its ID in ApplyPilot, and enter a Google Forms responder URL.
3. **Start Agent** scans each section, resolves factual questions from SQL, drafts grounded narrative answers with Gemini, fills supported fields, reads values back, and clicks Next. It rescans the section actually shown after each transition. Required unknowns pause the walk for user input.
4. Review the complete form-ordered read-back, edit answers, confirm declarations, and complete manual fields in the browser. **Submit reviewed form** writes edits back through the form, computes a SHA-256 approval over the form URL, ordered read-back values, nonce, and expiry, consumes it once, and clicks the final Submit. ApplyPilot reports confirmation only when Google opens a response page; otherwise the result is uncertain and no automatic retry occurs.

Short text, paragraph, radio, checkbox, dropdown, date, time, and linear scale are supported when their DOM controls are unambiguous. Grids, file uploads, CAPTCHA, OTP, and login are manual. Conditional branches are followed by rescanning. If an edit changes the path, the review restarts on the new branch.

Factual fields use deterministic profile facts. Sensitive questions such as salary expectation, visa status, disability, and government IDs remain unknown. Narrative drafts require cited résumé excerpts; unsupported names, numbers, dates, or technologies cause one regeneration attempt and then an unknown result. User-edited narrative answers are remembered only with explicit consent.

## Deploy with free tiers

The existing `render.yaml` remains a restricted synthetic demo. Use [render.forms.yaml](render.forms.yaml) for a real Forms backend. Configure these Render environment variables:

| Variable | Value |
| --- | --- |
| `ALLOWED_ORIGINS` | Exact Vercel HTTPS origin |
| `GOOGLE_CLIENT_ID` | Google Web OAuth client ID |
| `LLM_API_KEY` | Gemini API key |
| `LLM_MODEL` | Your supported Gemini model |
| `DATABASE_URL` | Neon PostgreSQL connection string |
| `CANDIDATE_FERNET_KEY` | Persistent Fernet key |
| `HOSTED_SESSION_SECRET` | Random secret, at least 32 characters |

Generate the Fernet key with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` and the session secret with `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Keep both server-side and reuse them across redeploys.

In Vercel set `VITE_API_URL` to the Render URL, `VITE_HOSTED_MODE=true`, and `VITE_GOOGLE_CLIENT_ID` to the same Web OAuth client ID. Add the exact Vercel origin to that client's authorized JavaScript origins. Package the extension for that origin:

```powershell
python extension/build.py --origin https://YOUR-VERCEL-ORIGIN --output frontend/public/applypilot-extension.zip
```

Redeploy Vercel. Users download the ZIP, extract it, load the directory as an unpacked extension, and paste its ID in ApplyPilot. The extension's allowed origin is taken from its package manifest. Gmail and local browser-companion features remain local-only.

[Render Free web services](https://render.com/docs/free) sleep and lose local files when restarted, so hosted candidate data uses PostgreSQL. [Neon Free](https://neon.com/pricing) currently has storage and compute quotas. This workflow has automated tests with a synthetic two-section form and mocked Google login/AI, but no live Google Form, Render, Vercel, or Neon integration test has been run. Use a form you own for the first end-to-end test.
