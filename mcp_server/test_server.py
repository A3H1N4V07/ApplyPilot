"""End-to-end test: real backend (fake AI), real MCP server over stdio, driven by an MCP client."""

import asyncio
import json
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend" / "tests"))
sys.path.insert(0, str(ROOT / "backend"))
from test_features import RESUME_XML  # noqa: E402
from test_resume_parser import docx  # noqa: E402

ORIGIN = {"Origin": "http://localhost:5173"}


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def text(result) -> str:
    return "\n".join(block.text for block in result.content if block.type == "text")


async def session_for(url: str, token: str):
    params = StdioServerParameters(command=sys.executable, args=[str(ROOT / "mcp_server" / "server.py")], env={"APPLYPILOT_URL": url, "APPLYPILOT_TOKEN": token, "PATH": ""})
    return stdio_client(params), params


async def run(url: str, token: str, revoke):
    client_cm, _ = await session_for(url, token)
    async with client_cm as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        tools = {t.name: t for t in (await session.list_tools()).tools}
        assert set(tools) == {"ask_applypilot", "draft_email", "write_answers", "search_answer_memory", "list_email_templates", "get_profile"}, set(tools)
        assert all(t.annotations and t.annotations.readOnlyHint and not t.annotations.destructiveHint for t in tools.values())
        assert not any(word in name for name in tools for word in ("send", "submit", "delete", "save")), "no tool may send, submit, save or delete"

        profile = text(await session.call_tool("get_profile", {}))
        assert "maya.rao@example.com" in profile or "Maya Rao" in profile, profile

        templates = text(await session.call_tool("list_email_templates", {}))
        assert "backend" in templates and "full_stack" in templates, templates

        draft = text(await session.call_tool("draft_email", {"recipient": "hr@acme.com", "company": "Acme", "role": "Backend Engineer"}))
        assert "Backend Developer" in draft and "NOT SENT" in draft and "Acme" in draft, draft

        routed = text(await session.call_tool("ask_applypilot", {"request": "send an email to hr@acme.com for the Backend Engineer role at Acme"}))
        assert "Route: email" in routed and "Verifier: all checks passed" in routed and "NOT SENT" in routed, routed

        handoff = text(await session.call_tool("ask_applypilot", {"request": "https://job-boards.greenhouse.io/acme/jobs/1"}))
        assert "Route: jobs" in handoff and "Open ApplyPilot > Job applications" in handoff, handoff

        answers = text(await session.call_tool("write_answers", {"questions": ["Describe a project you built?", "Why us?"]}))
        assert "Résumé source: “Built a Python FastAPI service with PostgreSQL and pytest.”" in answers, answers
        assert "CHECK THIS ONE" in answers, "an answer without a verified quote must be flagged"

        memory = text(await session.call_tool("search_answer_memory", {"question": "Why do you want to join us?"}))
        assert "No saved answer is similar enough" in memory, memory

        bad = await session.call_tool("draft_email", {"recipient": "not-an-email", "company": "Acme", "role": "x"})
        assert bad.isError and "ApplyPilot said" in text(bad), text(bad)

        revoke()
        revoked = await session.call_tool("get_profile", {})
        assert revoked.isError and "revoked" in text(revoked), text(revoked)
    return len(tools)


async def unreachable():
    client_cm, _ = await session_for(f"http://127.0.0.1:{free_port()}", "apmcp_x")
    async with client_cm as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        result = await session.call_tool("get_profile", {})
        assert result.isError and "Could not reach ApplyPilot" in text(result), text(result)
    client_cm, _ = await session_for("", "")
    async with client_cm as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        result = await session.call_tool("get_profile", {})
        assert result.isError and "not configured" in text(result), text(result)


def main():
    port = free_port()
    url = f"http://127.0.0.1:{port}"
    with tempfile.TemporaryDirectory(prefix="applypilot-mcp-") as data:
        backend = subprocess.Popen([sys.executable, str(ROOT / "mcp_server" / "fake_backend.py"), str(port), data], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        try:
            for _ in range(60):
                try:
                    if httpx.get(url + "/healthz").status_code == 200:
                        break
                except httpx.RequestError:
                    time.sleep(0.5)
            else:
                raise SystemExit("backend did not start:\n" + backend.stdout.read().decode())
            with httpx.Client(base_url=url, headers=ORIGIN) as api:
                session = api.post("/v1/auth/local").json()
                api.headers["Authorization"] = "Bearer " + session["token"]
                api.put("/v1/auth/me", json={"name": "Maya Rao", "email": "maya.rao@example.com"}).raise_for_status()
                api.post("/v1/resume", files={"file": ("maya.docx", docx(RESUME_XML), "application/octet-stream")}).raise_for_status()
                made = api.post("/v1/tokens", json={"name": "test"}).json()
                tool_count = asyncio.run(run(url, made["token"], lambda: api.delete(f"/v1/tokens/{made['id']}").raise_for_status()))
            asyncio.run(unreachable())
            print(json.dumps({"tools": tool_count, "result": "ok"}))
        finally:
            backend.terminate()
            backend.wait(timeout=10)


if __name__ == "__main__":
    main()
