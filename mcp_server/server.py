"""ApplyPilot as an MCP server.

Lets an MCP client (Claude Desktop, Claude Code, Cursor, ...) use ApplyPilot's agents as tools: route a request,
draft a recruiter email, answer application questions, search your answer memory.

Every tool only PREPARES work. Nothing here sends an email, submits a form or saves or deletes anything: the
backend rejects those calls for API tokens, and the review-and-send step stays in the ApplyPilot app.
The browser agents (job applications, Google Forms) need your browser, so they are not tools here.

Configure with two environment variables:
    APPLYPILOT_URL    where the backend runs, e.g. http://localhost:8000
    APPLYPILOT_TOKEN  a token created on the Profile page of the app (starts with apmcp_)
"""

import os
from typing import Literal

import httpx
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

ROLES = Literal["", "ai_ml", "backend", "frontend", "full_stack"]
PREPARE_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=False, openWorldHint=False)
INSTRUCTIONS = (
    "ApplyPilot helps with job applications using the user's own résumé. All tools prepare drafts and answers only; "
    "nothing is sent or submitted. When a draft is ready, tell the user to review and send it in the ApplyPilot app. "
    "Never invent résumé facts: answers marked low confidence or containing [placeholders] must be reviewed by the user."
)


class ApplyPilotError(RuntimeError):
    """A problem the user can act on (shown to the model as the tool result)."""


class Api:
    """The ApplyPilot REST API, called with the user's API token."""

    def __init__(self, base_url: str, token: str, transport: httpx.AsyncBaseTransport | None = None):
        self.base_url, self.token, self.transport = base_url.rstrip("/"), token, transport

    async def call(self, method: str, path: str, body: dict | None = None) -> dict | list:
        if not self.base_url or not self.token:
            raise ApplyPilotError("ApplyPilot is not configured. Set APPLYPILOT_URL and APPLYPILOT_TOKEN for this MCP server.")
        try:
            async with httpx.AsyncClient(base_url=self.base_url, transport=self.transport, timeout=120.0, follow_redirects=False) as client:
                response = await client.request(method, path, json=body, headers={"Authorization": f"Bearer {self.token}"})
        except httpx.RequestError as exc:
            raise ApplyPilotError(f"Could not reach ApplyPilot at {self.base_url}. Is the backend running?") from exc
        if response.status_code >= 400:
            try:
                detail = response.json().get("detail", "")
            except ValueError:
                detail = ""
            if isinstance(detail, list):   # validation errors
                detail = "; ".join(str(item.get("msg", "")) for item in detail if isinstance(item, dict))
            raise ApplyPilotError(f"ApplyPilot said (HTTP {response.status_code}): {detail or 'request failed'}")
        return response.json()


def _answers_text(answers: list[dict]) -> str:
    chips = {"high": "backed by your résumé", "medium": "partly backed by your résumé", "low": "CHECK THIS ONE: not backed by a résumé quote"}
    out = []
    for item in answers:
        out.append(f"Q: {item['question']}\nA: {item['answer'] or '(no answer produced)'}")
        out.append(f"   Confidence: {chips.get(item.get('confidence') or 'low', 'unknown')}")
        for quote in item.get("sources") or []:
            out.append(f"   Résumé source: “{quote}”")
        if item.get("placeholders"):
            out.append(f"   The user must fill in: {', '.join(item['placeholders'])}")
        if item.get("memory"):
            out.append(f"   Started from the user's earlier answer to: “{item['memory']['question']}”")
        out.append("")
    return "\n".join(out).rstrip()


def _draft_text(draft: dict) -> str:
    return (f"To: {draft['recipient']}\nSubject: {draft['subject']}\nTemplate: {draft['template']['name']}"
            f"{'' if draft.get('matched') else ' (no template matched the role; the default was used)'}\n"
            f"Résumé attachment: {draft['resume']['filename'] if draft.get('resume') else 'none saved'}\n\n{draft['body']}\n\n"
            "NOT SENT. The user reviews and sends it in ApplyPilot (Email applications).")


def _verification_text(result: dict) -> str:
    check = result.get("verification")
    if not check:
        return ""
    return "\nVerifier: all checks passed." if check["verdict"] == "ok" else "\nVerifier found things to look at:\n" + "\n".join(f"- {i}" for i in check["issues"])


def build(api: Api | None = None) -> FastMCP:
    api = api or Api(os.environ.get("APPLYPILOT_URL", "http://localhost:8000"), os.environ.get("APPLYPILOT_TOKEN", ""))
    mcp = FastMCP("ApplyPilot", instructions=INSTRUCTIONS)

    @mcp.tool(annotations=PREPARE_ONLY)
    async def ask_applypilot(request: str) -> str:
        """Hand any job-application request to ApplyPilot's Supervisor, which picks the right agent.
        Accepts a job link, a Google Form link, pasted application questions, or something like
        "email hr@acme.com about the Backend Engineer role at Acme". Returns what the agents prepared.
        Emails and answers are drafted here; job and form links are handed back for the user to open in the app."""
        run = await api.call("POST", "/v1/agents/run", {"request": request})
        result = run["result"]
        steps = " → ".join(f"{s['agent']}: {s['summary']}" for s in run["trace"])
        head = f"Route: {run['route']}\nSteps: {steps}\n\n"
        kind = result["kind"]
        if kind == "email_draft":
            return head + _draft_text(result["draft"]) + _verification_text(result)
        if kind == "answers":
            return head + _answers_text(result["answers"]) + _verification_text(result)
        if kind == "handoff":
            page = {"jobs": "Job applications", "forms": "Google Forms", "email": "Email applications"}[result["page"]]
            link = result["prefill"].get("url")
            return head + (f"Open ApplyPilot > {page}" + (f" and paste {link}" if link else "") + ". These agents work inside the user's browser, so they cannot run from here."
                           + (f" {result['note']}" if result.get("note") else ""))
        return head + (result.get("message") or "Nothing to do.")

    @mcp.tool(annotations=PREPARE_ONLY)
    async def draft_email(recipient: str, company: str, role: str, template_role: ROLES = "") -> str:
        """Draft (never send) a recruiter email from the user's saved template for the role.
        The template is chosen from the role title, or set template_role explicitly:
        ai_ml, backend, frontend or full_stack. Company and role fill the template."""
        draft = await api.call("POST", "/v1/email/preview", {"recipient": recipient, "company": company, "role": role, "template_role": template_role})
        return _draft_text(draft)

    @mcp.tool(annotations=PREPARE_ONLY)
    async def write_answers(questions: list[str], job_description: str = "", max_words: int = 150) -> str:
        """Write answers to application questions from the user's résumé. Up to 15 questions.
        Each answer reports its confidence and the résumé quote that supports it. Answers with low confidence
        or [placeholders] must be reviewed by the user before use."""
        result = await api.call("POST", "/v1/answers", {"questions": questions, "job_description": job_description, "max_words": max_words})
        return _answers_text(result["answers"])

    @mcp.tool(annotations=PREPARE_ONLY)
    async def search_answer_memory(question: str) -> str:
        """Find answers the user approved earlier to questions similar to this one, so new answers stay consistent."""
        hits = (await api.call("POST", "/v1/memory/search", {"question": question}))["hits"]
        if not hits:
            return "No saved answer is similar enough."
        return "\n\n".join(f"Earlier question: {h['question']}{' (' + h['context'] + ')' if h['context'] else ''}\nAnswer: {h['answer']}\n(match: {h['how']})" for h in hits)

    @mcp.tool(annotations=PREPARE_ONLY)
    async def list_email_templates() -> str:
        """List the user's saved email templates (AI/ML, Backend, Frontend, Full Stack) with their subjects."""
        data = await api.call("GET", "/v1/templates")
        return "\n".join(f"- {t['role']} ({data['roles'][t['role']]}): subject “{t['subject']}”" for t in data["templates"])

    @mcp.tool(annotations=PREPARE_ONLY)
    async def get_profile() -> str:
        """The contact details and background ApplyPilot read from the user's résumé (name, email, phone, links, education, skills)."""
        resume = await api.call("GET", "/v1/resume")
        if not resume.get("has_resume"):
            return "No résumé is saved yet. Ask the user to upload one in ApplyPilot."
        profile = {k: v for k, v in (resume.get("profile") or {}).items() if v}
        lines = [f"Résumé file: {resume['filename']}"] + [f"{k}: {v}" for k, v in profile.items()]
        return "\n".join(lines)

    return mcp


if __name__ == "__main__":
    build().run()   # stdio, as MCP clients launch it
