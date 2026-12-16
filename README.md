# ApplyPilot

ApplyPilot is a human-reviewed job application assistant. It helps users prepare evidence-linked answers from a résumé, inspect supported forms, and review an application email before sending it. The public website runs a synthetic no-key demo; personal features run in a local Python backend and browser companion. This is a portfolio prototype, not a production multi-user service.

## What works

- Upload a text-based PDF (up to 10 pages) or DOCX résumé of up to 2 MB, review the extracted text, and reuse the original selected file as a job or email attachment. Editing the extracted text does not modify the file.
- Paste application questions and optionally a job description. A configured AI provider can draft answers with cited excerpts, or ask for more information. Local LangGraph follow-ups pause and resume from SQLite checkpoints.
- Import job details from direct Greenhouse and Lever job-board links. Greenhouse also exposes some application fields. The local companion can inspect supported Greenhouse pages, fill up to ten reviewed text fields, and attach a PDF or DOCX to a standard résumé upload. The user submits manually.
- Open an owned or permitted Google Form in a local visible browser, sign in directly if needed, scan visible fields, and approve filling supported text, radio, and checkbox answers. The user submits manually.
- Prepare editable role-based email templates and, after connecting Gmail, review the exact recipient and message, with an optional PDF or DOCX attachment, before sending. Approvals are single-use; an uncertain send is not automatically retried.
- Run a restricted synthetic demo and a small reproducible synthetic evaluation without API keys.

## Requirements

- Windows 10/11, Python 3.11 or 3.12, Node.js 20+ and npm. The supplied setup script is for Windows PowerShell.
- Internet access for installing packages and Chromium. Free-tier AI and Gmail accounts are optional and require separate configuration.
- Chrome or another Chromium-based browser for the hosted-to-local connection. A browser may require loopback/local-network permission.

## Local setup

From PowerShell at the project root:

```powershell
cd "C:\Users\ADMIN\Documents\Languages\web\ApplyPilot"
powershell -ExecutionPolicy Bypass -File .\scripts\setup-local.ps1
npm.cmd --prefix frontend install
```

In one terminal, start the frontend:

```powershell
npm.cmd --prefix frontend run dev
```

In a second terminal, start the backend and companion:

```powershell
python scripts\run_local.py --origin http://localhost:5173
```

Open the Vite URL, usually `http://localhost:5173`. Paste the pairing code printed by the launcher into the Local browser companion section. Keep both terminals open. The launcher binds both services to loopback only; Ctrl+C stops them. Close any companion browser windows yourself.

The default `LLM_MODE=demo` does not call an AI provider and normally asks for missing information instead of drafting answers. The local application does not auto-load `.env.example` files; set the environment variables in the launcher terminal.

## Configure a free AI provider

Choose an OpenAI-compatible provider and model that support chat completions and JSON mode, then check its current free quota, availability, and data-use terms. Set these variables before running the local launcher:

```powershell
$env:LLM_MODE = "openai_compatible"
$env:LLM_BASE_URL = "https://YOUR-PROVIDER-BASE/v1"
$env:LLM_MODEL = "YOUR-AVAILABLE-FREE-MODEL"
$env:LLM_API_KEY = "YOUR-LOCAL-KEY"
python scripts\run_local.py --origin http://localhost:5173
```

The values above are configuration examples, not working credentials. For example, Groq documents an OpenAI-compatible base URL at `https://api.groq.com/openai/v1`; choose a currently free model from your own account rather than assuming a particular model or quota. See https://console.groq.com/docs/models and https://console.groq.com/docs/rate-limits. Do not commit or share keys. With explicit consent in the UI, the complete résumé text, job description, questions, and follow-up detail are sent to the configured provider. Source quotes are checked against the provided text; unmatched quotes are removed. Draft answers may still contain unsupported claims, so review and edit every answer before using it. Rate-limit responses are reported without a paid fallback. Demo mode uses no model API.

## Configure Gmail locally

Gmail is disabled unless explicitly enabled. In Google Cloud, enable Gmail API, configure an external OAuth consent screen in Testing, add your own Google account as a test user, and create a Web application OAuth client. Add this exact authorized redirect URI:

```text
http://127.0.0.1:8000/v1/gmail/callback
```

Set these in the launcher terminal (do not share the values):

```powershell
$env:ENABLE_LOCAL_GMAIL = "true"
$env:GOOGLE_CLIENT_ID = "YOUR-CLIENT-ID"
$env:GOOGLE_CLIENT_SECRET = "YOUR-CLIENT-SECRET"
$env:GOOGLE_REDIRECT_URI = "http://127.0.0.1:8000/v1/gmail/callback"
$env:GMAIL_FERNET_KEY = "YOUR-PERSISTENT-FERNET-KEY"
$env:SEND_DAILY_CAP = "10"
python scripts\run_local.py --origin http://localhost:5173
```

Generate a Fernet key once with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` while the backend environment is active, or use `backend\.venv\Scripts\python.exe` instead of `python`. Keep the key privately and reuse it after restarts. The refresh token and pending approvals are encrypted in a local SQLite file. Losing the key makes them unreadable. Gmail's sensitive `gmail.send` scope may require verification for public users; Testing has restrictions and refresh tokens may expire. Disconnect removes the local token but does not revoke the Google grant.

Sign in with Google to populate your profile name and sender email. Select a starter template or save a custom one for each role; the supported placeholders are `{{name}}`, `{{email}}`, `{{company}}`, and `{{role}}`. Enter the recruiter address, role and company, prepare the draft, optionally attach a résumé, review the message, then explicitly approve sending. Google sign-in also authorizes Gmail sending. ApplyPilot checks the verified Google account address before sending. After upgrading, sign in and grant the requested account and sending permissions. Alternate Gmail send-as aliases are not supported. Profile and template data are stored unencrypted locally in `backend/applypilot-profile-local.sqlite3` (configurable with `PROFILE_SQLITE_PATH`), and are not synchronized between computers. Approvals expire after 10 minutes. The daily cap defaults to 10 and resets at midnight UTC. A timeout can leave delivery uncertain: check Gmail Sent and the recipient before doing anything else. After verifying an uncertain message was not sent, you can explicitly unlock it and create a fresh approval; unlocking does not send it. No real account or real email has been tested by the developer; use your own address for the first test.

## Hosted synthetic demo and local connection

The included `render.yaml` creates a free Render web service in restricted `DEMO_MODE`. It forces deterministic no-key responses and blocks uploads, live job imports, Gmail, and local workflow endpoints. It includes one prewritten example answer clearly labeled as demo content. It has no database-backed rate limits or user accounts and is not production hosting. Render free services can sleep and have usage limits.

1. Put the project in a Git repository. Create a Vercel Vite project with root directory `frontend`; deploy once to get its HTTPS origin.
2. Create a Render Blueprint from `render.yaml`. Set `ALLOWED_ORIGINS` to the exact Vercel origin without a trailing slash.
3. Set `VITE_API_URL` in Vercel to the Render service origin and redeploy. Optionally set `VITE_SETUP_URL` to an HTTPS link to this repository's setup instructions.
4. To use personal features from the hosted frontend, run the local setup above, then start `python scripts\run_local.py --origin https://YOUR-EXACT-VERCEL-ORIGIN`. Select **Connect local app** on the hosted page and allow browser loopback/local-network access when prompted. Paste the local pairing code.

The hosted-to-local switch was tested in Chromium using a simulated HTTPS origin and pre-granted permission. It has not been verified on an actual Vercel deployment or with an interactive permission prompt. Personal processing and Gmail stay on the user's computer; this design does not use Neon or provide cross-device synchronization. Vercel Hobby is subject to its personal, non-commercial terms; verify all free-tier limits before deployment.

## Limitations and privacy

- Only direct Greenhouse and Lever links are imported. Only supported Greenhouse forms can be browser-filled. Some Greenhouse jobs redirect to employer sites; those and LinkedIn, Indeed, Wellfound, and other sites require manual application. Do not bypass site rules, CAPTCHA, login, or assessments.
- Google Form dropdowns, grids, custom options, file uploads, and multi-page automation require manual handling. Google may reject sign-in from automated browsers. Form layouts can change; a failed operation can partially fill a page. Always review the browser and submit yourself.
- The current companion is an install-from-source prototype, not a packaged installer. The website-to-companion connection is local and protected by an exact origin allowlist and a temporary pairing code.
- Résumé uploads are processed in local backend memory, not saved as files by ApplyPilot. Browser-selected files are held in the browser and sent to the local companion or backend when needed. Local LangGraph checkpoints store follow-up text unencrypted; Gmail refresh tokens and pending approval payloads are encrypted locally. AI-provider data handling depends on the selected provider.
- The public demo intentionally has no accounts, Neon database, persistent personal data, or public AI calls. Full hosted multi-user access, cloud persistence, and production security are not implemented.

## Testing and evaluation

Run backend checks with the backend environment and companion checks with the separate companion environment:

```powershell
cd backend
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
cd ..\companion
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
cd ..\frontend
npm.cmd run build
```

With Vite running, `companion\.venv\Scripts\python.exe scripts\smoke_account_ui.py` checks Google login, navigation, profile email, and logout using simulated services. It does not send email or contact Google. Set `APPLYPILOT_UI_URL` to your local Vite URL if it differs from `http://localhost:5173`. The older `smoke_local.py` predates account authentication.

The tests use synthetic data and mocked Google/model services. A small synthetic answer smoke test is documented in `evaluation/README.md`; keyword and excerpt checks do not prove semantic correctness. CI is defined in `.github/workflows/ci.yml` but requires a GitHub repository to run.

## Project layout

- `frontend/`: React, TypeScript, Vite UI.
- `backend/`: FastAPI, LangGraph follow-ups, provider integration, local Gmail OAuth, job import, and tests.
- `companion/`: local Playwright browser helpers and read-only MCP tools.
- `scripts/`: Windows setup and local service launcher.
- `evaluation/`: synthetic cases and measured demo report.
- `render.yaml`: restricted Render demo configuration.


## Account and navigation update

The interface uses the charcoal/mint theme. The sidebar contains only Job applications, Answer assistant, Google Forms, and Email applications. Use the logo or Home to return home; the top-right user menu contains Profile & résumé, Templates, and Logout.

Login and Register both use Continue with Google. Registration creates the local workspace on the first authorized login; subsequent logins reopen it. The existing Google OAuth client and callback URI are reused. The combined consent requests `openid email profile` and `gmail.send`; allow the sending permission. There is no separate Gmail connection button. The verified Google account supplies the profile email, which cannot be edited manually. No email is sent during login.

This is a single-owner local workspace, not public multi-user hosting. The first login adopts the existing local profile/templates and binds the workspace to that Google subject. Other Google accounts are rejected before accessing this data. Website login does not sign you into third-party job portals or a browser's Google Forms session; those may still need manual sign-in.

Private API routes require an opaque bearer session. The browser keeps it in sessionStorage for that tab; the server stores only a hash in memory. Sessions expire after eight hours or a backend restart. Logout invalidates sessions, clears the locally stored Gmail refresh token and pending send approvals, and removes the browser session. It does not revoke the Google account grant or erase templates. Reload/login after restarting the backend. Existing saved profile and template data remain on disk.

Feature unit tests use synthetic sessions from `tests/session_fixture.py`; `tests/test_account.py` exercises login, session enforcement, account ownership, and logout with mocked Google responses. No real Google login or email delivery is exercised by tests.


## Google Forms review and submission

The signed-in multi-section extension workflow, hosted deployment settings, limitations, and test instructions are in [HOSTED_FORMS.md](HOSTED_FORMS.md).
