"""The multi-agent graph.

    START -> supervisor -> (email | answers | jobs | forms) -> verifier -> END

* supervisor: routes the request (rules first, the AI only for unclear text).
* email agent: picks the role template and writes the draft (server side).
* answers agent: writes résumé-grounded answers to application questions (server side).
* jobs / forms agents: these work inside your browser through the extension, so here they only prepare the hand-off.
* verifier: independent checks on what an agent produced, before you see it.

Nothing is sent or submitted by this graph. It prepares work for the review screens.
"""

import operator
import re
from typing import Annotated, TypedDict

from fastapi import HTTPException
from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph

from app import config as settings
from app import llm
from app.agents import routing
from app.db import Resume
from app.routers.answers import AnswerInput, answer_questions
from app.routers.email import PreviewInput, preview as email_preview


class State(TypedDict, total=False):
    request: str
    url: str
    route: str
    params: dict
    result: dict
    trace: Annotated[list[dict], operator.add]


def step(agent: str, summary: str) -> list[dict]:
    return [{"agent": agent, "summary": summary}]


def _ctx(config: RunnableConfig):
    c = config["configurable"]
    return c["user"], c["session"]


# ---------- Supervisor ----------

async def supervisor(state: State) -> dict:
    request, url = state.get("request", ""), state.get("url", "")
    routed = routing.route_by_rules(request, url)
    how = "rules"
    if routed is None and settings.llm_configured():
        try:
            reply = await llm.chat_json(routing.CLASSIFY, request[:4000], timeout=30.0, tier="fast")
        except HTTPException:
            reply = {}
        route = str(reply.get("route") or "unknown")
        params = {k: reply.get(k) for k in ("recipient", "company", "role")}
        params["questions"] = [routing.clean_line(q, 1000) for q in reply.get("questions", []) if isinstance(q, str)][:15] if isinstance(reply.get("questions"), list) else []
        routed, how = ((route, params) if route in routing.ROUTES else ("unknown", {})), "AI"
    route, params = routed or ("unknown", {})
    if route == "email":
        params = await _email_details(request, params)
    summary = {"unknown": "Could not tell what to do with this request"}.get(route, f"Routed to the {route} agent (by {how})")
    return {"route": route, "params": params, "trace": step("Supervisor", summary)}


async def _email_details(request: str, params: dict) -> dict:
    """Company and role for an email request: ask the AI when it is available, else leave them for the Email page."""
    params = {k: routing.clean_line(v) for k, v in params.items() if k in {"recipient", "company", "role"}}
    if not params.get("recipient"):
        match = routing.EMAIL.search(request)
        params["recipient"] = match.group(0) if match else ""
    if (not params.get("company") or not params.get("role")) and settings.llm_configured():
        try:
            reply = await llm.chat_json(routing.EXTRACT, request[:2000], timeout=30.0, tier="fast")
            params["company"] = params.get("company") or routing.clean_line(reply.get("company"))
            params["role"] = params.get("role") or routing.clean_line(reply.get("role"))
        except HTTPException:
            pass
    return params


def after_supervisor(state: State) -> str:
    return state["route"] if state.get("route") in routing.ROUTES else END


# ---------- Specialist agents ----------

async def email_agent(state: State, config: RunnableConfig) -> dict:
    user, session = _ctx(config)
    p = state["params"]
    missing = [k for k in ("recipient", "company", "role") if not p.get(k)]
    if missing:
        return {"result": {"kind": "handoff", "page": "email", "prefill": p, "note": f"Still needed: {', '.join(missing)}."},
                "trace": step("Email agent", f"Needs {', '.join(missing)}: opening the Email page with what I have")}
    try:
        draft = email_preview(PreviewInput(recipient=p["recipient"], company=p["company"], role=p["role"]), user, session)
    except (HTTPException, ValueError) as exc:
        detail = exc.detail if isinstance(exc, HTTPException) else "That email address or name is not valid."
        return {"result": {"kind": "handoff", "page": "email", "prefill": p, "note": str(detail)}, "trace": step("Email agent", "Could not draft: " + str(detail))}
    return {"result": {"kind": "email_draft", "draft": draft, "prefill": p}, "trace": step("Email agent", f"Drafted with the {draft['template']['name']} template")}


async def answers_agent(state: State, config: RunnableConfig) -> dict:
    user, session = _ctx(config)
    try:
        out = await answer_questions(AnswerInput(questions=state["params"]["questions"]), user, session)
    except HTTPException as exc:
        return {"result": {"kind": "error", "message": str(exc.detail)}, "trace": step("Answer agent", "Failed: " + str(exc.detail))}
    return {"result": {"kind": "answers", "answers": out["answers"]}, "trace": step("Answer agent", f"Wrote {len(out['answers'])} answer(s) from your résumé")}


def _browser_agent(name: str, page: str):
    async def run(state: State, config: RunnableConfig) -> dict:
        user, session = _ctx(config)
        has_resume = session.get(Resume, user.id) is not None
        note = "" if has_resume else "Upload your résumé first."
        return {"result": {"kind": "handoff", "page": page, "prefill": {"url": state["params"]["url"]}, "note": note},
                "trace": step(name, "This runs in your browser through the extension: ready to hand over the link")}
    return run


# ---------- Verifier ----------

def _verify_answers(answers: list[dict]) -> list[str]:
    issues = []
    for item in answers:
        label = item["question"][:60]
        if not item["answer"]:
            issues.append(f"“{label}”: no answer was produced")
        elif item.get("placeholders"):
            issues.append(f"“{label}”: fill in {', '.join(item['placeholders'])}")
        elif item.get("confidence") == "low":
            issues.append(f"“{label}”: not backed by a quote from your résumé")
    return issues


def _verify_email(result: dict) -> list[str]:
    draft, p = result["draft"], result["prefill"]
    issues = []
    text = draft["subject"] + "\n" + draft["body"]
    if re.search(r"\{\{[^}]*\}\}", text):
        issues.append("The draft still contains an unfilled {{placeholder}}")
    if p["company"].casefold() not in text.casefold():
        issues.append("The company name does not appear in the draft")
    if p["role"].casefold() not in text.casefold():
        issues.append("The role does not appear in the draft")
    if not draft.get("resume"):
        issues.append("No résumé is saved, so nothing will be attached")
    if not draft.get("matched"):
        issues.append(f"No template matched “{p['role']}”, so the {draft['template']['name']} one was used")
    return issues


async def verifier(state: State) -> dict:
    result = dict(state["result"])
    kind = result.get("kind")
    if kind == "answers":
        issues = _verify_answers(result["answers"])
    elif kind == "email_draft":
        issues = _verify_email(result)
    else:
        return {"trace": step("Verifier", "Nothing to check yet: the review happens in the agent's own screen")}
    result["verification"] = {"verdict": "check" if issues else "ok", "issues": issues}
    return {"result": result, "trace": step("Verifier", f"{len(issues)} thing(s) to look at" if issues else "All checks passed")}


def build():
    graph = StateGraph(State)
    graph.add_node("supervisor", supervisor)
    graph.add_node("email", email_agent)
    graph.add_node("answers", answers_agent)
    graph.add_node("jobs", _browser_agent("Job agent", "jobs"))
    graph.add_node("forms", _browser_agent("Forms agent", "forms"))
    graph.add_node("verifier", verifier)
    graph.add_edge(START, "supervisor")
    graph.add_conditional_edges("supervisor", after_supervisor, {"email": "email", "answers": "answers", "jobs": "jobs", "forms": "forms", END: END})
    for node in ("email", "answers", "jobs", "forms"):
        graph.add_edge(node, "verifier")
    graph.add_edge("verifier", END)
    return graph.compile()


GRAPH = build()
