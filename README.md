# ApplyPilot

AI agents that handle the busywork of job applications. Upload your résumé once, then:

| Agent | You give it | It does |
|---|---|---|
| **Job applications** | An application link | Opens the form in your browser, fills the real page from your résumé (contact details, education, AI-written answers, résumé upload), clicks Next on multi-page forms, marks anything that needs you in amber, and stops. You check the form in the tab and click Submit yourself. |
| **Google Forms** | A Google Form link | Walks through every section in your signed-in browser, fills answers, clicks Next, marks anything that needs you in amber on the form, and stops at the last section. You check the form and click Submit yourself. |
| **Email applications** | Recipient, company, role | Picks your template for that role (AI/ML, Backend, Frontend, Full Stack…), fills it in, attaches your résumé and sends it through your Gmail. |
| **Answer assistant** | Application questions | Writes a ready-to-paste answer to each question from your résumé. |

You always see the answers before anything is submitted or sent. Sensitive questions (salary, visa, gender, disability and similar) are left for you to answer.

## How it works

```
React app (Vite) ──► FastAPI backend ──► SQLite (local) / PostgreSQL (hosted)
     │                    ├──► Gemini (OpenAI-compatible API)
     │                    └──► Gmail API
     ▼
Browser extension ──► fills job applications and Google Forms in your own browser tab
```

- **Backend** (`backend/`): FastAPI, SQLAlchemy, Pydantic. Résumé parsing (PDF/DOCX), a structured profile extracted once from the résumé, email templates, Gmail sending, and the form-filling planner.
- **Form-filling planner**: exact facts (name, email, phone, links, university, degree, GPA, graduation year) come straight from your profile, without AI. Everything else is answered in one batched AI call with your full résumé as context. Dropdown and radio answers must match a listed option.
- **Frontend** (`frontend/`): React, TypeScript, React Router.
- **Extension** (`extension/`): Chrome/Edge Manifest V3. `jobs.js` handles job application pages, `content.js` handles Google Forms, `bridge.js` lets the website find the extension automatically.

## Run it locally

Requirements: Python 3.11+, Node.js 20+, and Chrome or Edge.

```bash
python scripts/setup.py     # once: backend virtualenv + frontend packages
python scripts/dev.py       # builds the frontend, then starts backend :8000 and frontend :5173
                            # (add --hmr for the live-reload dev server when editing the frontend)
```

Open http://localhost:5173. You land on the home page; opening any feature sends you to the sign-in page.

- **No Google client configured:** the sign-in page offers **Start local workspace**, a private workspace stored in `backend/.data/` (ignored by git).
- **`GOOGLE_CLIENT_ID` set in `backend/.env`:** the page shows **Continue with Google** instead. Add `http://localhost:5173` as an authorized JavaScript origin on the OAuth client. A Google account has its own résumé and templates, separate from the local workspace.

Pages: `/` home, `/login`, `/dashboard`, the four agents (`/jobs`, `/forms`, `/email`, `/answers`), and the profile menu in the top-right corner: **Profile**, **Résumé** and **Templates** (`/account/...`). Templates holds one email template per role (AI/ML, Backend, Frontend, Full Stack). The email agent uses the matching one and fills `{{company}}` and `{{role}}` from what you type when sending.

Google Forms with several sections work automatically: the agent fills a section, clicks Next, scans the new section and repeats. A required file-upload question (for example "Resume") is filled by attaching your saved résumé through Google's picker. If that fails it says so and you attach the file in the form tab, then click **Fill and continue**. Google makes people sign in before uploading files, so be signed in to Google in this browser first.

When you are signed in with Google, the Google Forms agent opens `docs.google.com` form links as that account (`authuser`). It still relies on your browser being signed in to that account; `forms.gle` short links open in whichever account the browser picks.

### 1. Load the browser extension

1. Open `chrome://extensions` (or `edge://extensions`) and turn on **Developer mode**.
2. Click **Load unpacked** and select the `extension` folder.
3. Reload ApplyPilot. The Profile page readiness list should show "Browser extension installed".

### 2. Add an AI key (Gemini, free tier)

1. Create an API key at https://aistudio.google.com/apikey.
2. Choose a model your key can use (for example a current "Flash" model listed in AI Studio).
3. Create `backend/.env`:

```env
LLM_API_KEY=your-gemini-key
LLM_MODEL=your-chosen-model
```

Restart `scripts/dev.py`. `LLM_BASE_URL` defaults to Gemini's OpenAI-compatible endpoint; any OpenAI-compatible provider works if you set it.

Every AI call goes through one provider layer (`backend/app/llm.py`) that keeps you inside a free tier's limits. All of these settings are optional:

| Setting | Default | What it does |
|---|---|---|
| `LLM_RPM` | `10` | Calls per minute your key allows. Extra calls wait for a free slot instead of failing. `0` turns spacing off. |
| `LLM_MAX_WAIT` | `30` | Longest a call may queue (seconds) before it fails with a clear message. |
| `LLM_CACHE_SECONDS` | `1800` | Identical prompts are answered from memory, so re-scans and "Ask the AI again" cost nothing. `0` turns it off. |
| `LLM_FAST_MODEL` | same as `LLM_MODEL` | A cheaper model used for simple steps such as reading your résumé. |
| `LLM_REASONING_EFFORT` | unset | `low` makes "thinking" models much faster. |
| `EMBED_MODEL` | unset | An embedding model from your provider, for searching answer memory by meaning (see below). Unset means keyword search only. |
| `MEMORY_MIN_SIMILARITY` | `0.7` | How similar (0 to 1) a saved answer must be before it is offered. Depends on the embedding model, so tune it with `rag_eval.py --embed`. |

The Profile page shows calls, tokens, cache hits and rate-limit hits since the backend started.

### 3. Connect Gmail (for the email agent)

In [Google Cloud Console](https://console.cloud.google.com/):

1. Create a project and enable the **Gmail API**.
2. **OAuth consent screen**: External, publishing status *Testing*. Add your own Gmail address as a test user.
3. **Credentials → Create OAuth client ID → Web application**:
   - Authorized JavaScript origins: `http://localhost:5173`
   - Authorized redirect URIs: `http://localhost:8000/v1/email/gmail/callback`
4. Add to `backend/.env`:

```env
GOOGLE_CLIENT_ID=...apps.googleusercontent.com
GOOGLE_CLIENT_SECRET=...
```

Restart, open **Email applications** and click **Connect Gmail**. In Testing mode Google expires the connection after 7 days; click Connect Gmail again when that happens.

### Tests

```bash
cd backend && .venv/bin/python -m unittest discover -s tests     # Windows: .venv\Scripts\python
pip install -r extension/requirements-test.txt && python -m playwright install chromium
python extension/test_jobs.py && python extension/smoke_test.py
cd frontend && npm run build
```

Set `TEST_DATABASE_URL=postgresql://...` to run the backend tests against PostgreSQL. The extension tests serve their pages from a local HTTPS server, so they need no network access.

## Host it for free (Vercel + Render + Neon)

1. **Database (Neon)**: create a free project at https://neon.tech and copy the connection string.
2. **Backend (Render)**: New → Blueprint → select this repository (uses `render.yaml`). Set:

   | Variable | Value |
   |---|---|
   | `DATABASE_URL` | Neon connection string |
   | `FERNET_KEY` | output of `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` (keep it; it encrypts Gmail tokens) |
   | `ALLOWED_ORIGINS`, `FRONTEND_URL` | your Vercel URL, e.g. `https://applypilot-sandy.vercel.app` (no trailing slash) |
   | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | the same OAuth client |
   | `GOOGLE_REDIRECT_URI` | `https://applypilot-api-f13a.onrender.com/v1/email/gmail/callback` |
   | `LLM_API_KEY`, `LLM_MODEL` | your Gemini key and model |

   `AUTH_MODE=google` and a random `SESSION_SECRET` are set by the blueprint.
3. **Google Cloud**: add the Vercel URL to *Authorized JavaScript origins*, add the Render callback URL to *Authorized redirect URIs*, and add every user as a test user.
4. **Extension for the hosted site**: package it for your Vercel origin and commit the ZIP so the site can serve it:

   ```bash
   python extension/build.py --origin https://applypilot-sandy.vercel.app --output frontend/public/applypilot-extension.zip
   ```

5. **Frontend (Vercel)**: import the repository, set **Root Directory** to `frontend`, and set `VITE_API_URL` to your Render URL. Deploy.

Users sign in with Google on the hosted site; each account's résumé, templates and Gmail connection are separate.

Free-tier notes: Render's free service sleeps after 15 minutes idle, so the first request takes about a minute. Gemini's free tier has rate limits. Vercel Hobby is for personal, non-commercial use.

## MCP server

`mcp_server/server.py` exposes ApplyPilot to any MCP client (Claude Desktop, Claude Code, Cursor and others) over stdio. From the client you can say "draft an email to hr@acme.com for the Backend role at Acme" or "answer these three application questions" and it uses your résumé, templates and answer memory.

| Tool | What it does |
|---|---|
| `ask_applypilot` | Hands any request to the Supervisor, which picks the agent (the same graph as the Dashboard box) |
| `draft_email` | Drafts a recruiter email from your role template |
| `write_answers` | Writes résumé-grounded answers with confidence and résumé quotes |
| `search_answer_memory` | Finds answers you approved earlier to similar questions |
| `list_email_templates`, `get_profile` | Read-only lookups |

**What it cannot do, by design:** there is no tool that sends an email, submits a form, saves or deletes anything. That is enforced by the backend, not by the client being polite: the MCP server uses an API token, and the backend rejects every call outside a short allowlist (`API_TOKEN_ALLOWED` in `backend/app/auth.py`) with HTTP 403. Review and the final click stay in the ApplyPilot app. The job and Google Forms agents need your signed-in browser, so they are not MCP tools; `ask_applypilot` hands their links back for you to open in the app.

Setup:
1. `pip install -r mcp_server/requirements.txt`
2. In the app, open **Profile → Use ApplyPilot from an AI app (MCP)** and create a token. It is shown once, and ApplyPilot stores only a hash, so you can revoke it there at any time (up to 5 tokens).
3. Paste the config shown into the client's MCP settings (Claude Desktop: `claude_desktop_config.json`) and restart the client. It sets `APPLYPILOT_URL` (your backend, `http://localhost:8000` locally) and `APPLYPILOT_TOKEN`.

A token holder can read your résumé and profile and spend your AI quota, so treat it like a password. `python mcp_server/test_server.py` starts the real backend with a fake AI and drives the server through the MCP protocol; CI runs it.

## Answer memory (RAG)

Retrieval is used in exactly one place, on purpose. Your résumé is one page, so it goes into every prompt whole; searching it would only risk missing something. What does grow without limit is **the answers you have approved before**: after a few dozen applications there are hundreds, each worded a little differently ("Why do you want to join us?", "What motivates you to apply here?"). So that is what gets searched.

- **Saving:** "Remember this answer" in the Answer assistant, or the "Remember my written answers" button the Job and Forms agents show after they finish. Use it once you have submitted, so unreviewed drafts are never saved. Only real prose is saved: no contact details or links, nothing under about five words, and nothing with an unfinished `[placeholder]`. Everything is stored in your own database and can be deleted on the **Answer memory** page.
- **Retrieval:** a new written question is compared with your saved questions. Keyword ranking (BM25, with light stemming) is fused with embedding similarity by reciprocal rank fusion. A saved answer is only offered when it clears a threshold, so an unrelated question gets nothing rather than a wrong answer. Without `EMBED_MODEL` it uses keywords alone.
- **Use:** the best matches go into the prompt as data, with the rule that the résumé stays the source of truth. The review screen says when an earlier answer was offered. The résumé-quote check still applies, so a claim that only exists in an old answer is rated "Check this one".
- **Embedding model:** set `EMBED_MODEL` to an embedding model your provider offers (list them in Google AI Studio, as you did for `LLM_MODEL`). It is called through the provider's OpenAI-compatible `/embeddings` endpoint, one batched call per lookup, and shares the `LLM_RPM` budget.
- **Scale:** vectors are stored with each answer and compared in Python, capped at 300 answers per user. That is plenty for one person's applications; a vector index (pgvector on Neon) would be the step beyond it.

Measured with `python evaluation/rag_eval.py` (20 saved questions, 24 new ones):

| Kind of new question | Keywords only: right answer first | In top 3 |
|---|---|---|
| Identical wording (3) | 100% | 100% |
| Lightly reworded (7) | 86% | 86% |
| Paraphrase with almost no shared words (10) | 0% | 0% |
| Unanswerable (4): wrong answers offered | 0% | |

The paraphrase row is the point of embeddings, and **I have not measured it yet**: it needs your embedding key. Run `python evaluation/rag_eval.py --embed` to fill in the meaning-only and hybrid rows for your model, and use them to set `MEMORY_MIN_SIMILARITY`.

## The agents

One request box on the Dashboard ("Ask ApplyPilot") sends your text to a LangGraph graph in `backend/app/agents/graph.py`:

```mermaid
graph TD;
    start([request]) --> supervisor
    supervisor -.-> email
    supervisor -.-> answers
    supervisor -.-> jobs
    supervisor -.-> forms
    email --> verifier
    answers --> verifier
    jobs --> verifier
    forms --> verifier
    verifier --> done([result])
    supervisor -.-> done
```

| Node | What it does | Where it runs |
|---|---|---|
| **Supervisor** | Decides which specialist should take the request. Links and obvious patterns are routed by plain rules, so no AI call is spent. Only unclear text goes to the AI. A route the AI invents is rejected. | backend |
| **Email agent** | Picks the role template, fills in recipient, company and role, writes the draft. | backend |
| **Answer agent** | Writes résumé-grounded answers to application questions. | backend |
| **Job / Forms agents** | Read and fill forms in your signed-in browser, so on the Dashboard they only prepare the hand-over (the link) to their own screen. | your browser, via the extension |
| **Verifier** | Independent checks on what an agent produced: answers without a résumé quote or with `[placeholders]`; an email draft with an unfilled `{{placeholder}}`, a missing company or role, a template that did not match, or no résumé to attach. | backend |

The graph only prepares work. Nothing is sent or submitted from it; the Email, Job and Forms screens keep their own review step and final click.

Be clear about what this is: a fixed graph with a router, not agents that choose their own tools in open-ended loops. The Verifier is rule-based text checking, not a second AI. The page loop (below) is the part where the AI decides moves.

## Review before anything is sent

Nothing is submitted or sent without you:
- **Job applications:** the agent fills the real page and never clicks Submit. It marks the fields that need you in amber and shows a banner on the page, and you review the actual form and click Submit yourself. A report in the app lists what was filled, with the same confidence chips as below.
- **Google Forms:** same as the job agent. It fills every section, marks what needs you on the form, and never submits. Declarations ("I agree…") are never ticked for you.
- **Email:** the email is written first, you review the preview, then press Send once.

On that screen every AI answer shows how far to trust it:
- The AI must quote the résumé line that supports its answer. The server checks that the quote really appears in your résumé (plain text matching, no extra AI call). A quote that is not there does not count.
- **Backed by your résumé** means a verified quote and a confident model. **Partly backed** means a verified quote. **Check this one** means no verified quote, so the answer may be a guess. Open "Why this answer" to see the quote.
- Facts from your profile (name, email, phone, education) are marked as such and never come from the AI.
- The Answer assistant shows the same chip and quotes, and lists any `[placeholders]` you still have to fill in.

Sensitive questions (salary, visa, gender, disability and similar) are never answered by the AI. On the Job agent they are marked on the page for you; on the other agents they appear on the review screen. A verified quote shows the answer is *supported by* your résumé; it does not prove the answer is right for the question, so read the answers.

## The page loop

The fast path in the extension fills fields it understands (plain inputs, native selects, common dropdown libraries). When it cannot confirm a field, for example a menu whose choices it cannot read, the app runs a short loop on that one field:

1. **Look:** the extension returns a compact snapshot of the page's controls (role, name, value, open or closed), not raw HTML.
2. **Decide:** the backend asks the AI for one move (`/v1/autofill/act`).
3. **Act:** the extension performs it: click, type, or press a key.
4. **Check:** the extension reads what the page now shows for that field. Only this check counts as success.

Safety rules are enforced in code, not in the prompt: the loop never submits, goes to the next step or follows links; typed text can only be part of the value you already approved; a repeated move is dropped; the page text is passed as data. It runs on at most three fields per page and five moves per field, and each move is one AI call, so it stays within a free tier. Anything it cannot set is listed in the activity log for you to choose in the tab.

## Evaluation

`evaluation/` holds saved application pages written in different styles (plain HTML, react-select-style comboboxes, button listboxes, a two-step form) with gold answers. The script loads the real extension in Chromium and scores how well it finds questions, reads dropdown choices and fills the right values. It needs no AI key.

```
python evaluation/run.py                  # all cases, prints a table, writes evaluation/results.json
python evaluation/run.py native listbox   # some cases
python evaluation/run.py --min 0.95       # exit 1 if a score falls below 95%
python evaluation/run.py --no-loop        # fast path only, to see what the page loop adds
```

The harness reports a **loop** column: fields the fast path could not confirm that the page loop then fixed. It uses a small rule-based stand-in for the AI decision (`evaluation/policy.py`), so the browser side is scored without an API key. On the current pages the fast path alone fills 94% of values correctly and the loop brings that to 100%. The AI's own choices are covered by backend tests with a fake model; they have not been scored against a real model yet.

CI runs it on every push. When a real site misbehaves, save its form as a new page in `evaluation/fixtures/`, add its gold values to `evaluation/cases.py`, and fix the extension until the score is back at 100%. These are synthetic pages, so a perfect score shows the common widget patterns work, not that every real site does.

## Limitations

- Job sites: best on single-page forms such as Greenhouse, Lever and Ashby. Multi-step forms are filled page by page. Sites that require an account (Workday, LinkedIn Easy Apply) or show a CAPTCHA need you to finish in the tab. ApplyPilot never bypasses logins or CAPTCHAs.
- Custom form widgets that are not standard inputs are flagged for you to complete by hand.
- Google Forms grids and file uploads are manual.
- AI answers can be wrong. Review every draft; ApplyPilot will not submit until you click the button.

## Project layout

```
backend/    FastAPI app (app/), tests (tests/), requirements.txt
frontend/   React app (src/pages/ holds one page per agent)
extension/  Browser extension + Playwright tests
mcp_server/ MCP server (stdio) and its end-to-end test
evaluation/ Saved application pages, gold answers and the scoring scripts (forms and memory retrieval)
scripts/    setup.py and dev.py
render.yaml Render blueprint for the backend
```
