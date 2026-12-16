"""Local-only LangGraph follow-up workflow. Checkpoints contain user text."""

import os
import sqlite3
from typing import TypedDict
from uuid import uuid4

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt


class State(TypedDict, total=False):
    question: str
    prompt: str
    detail: str


def request_detail(state: State):
    detail = interrupt({"question": state["question"], "prompt": state["prompt"]})
    return {"detail": detail}


connection = sqlite3.connect(
    os.getenv("WORKFLOW_SQLITE_PATH", "applypilot-local.sqlite3"),
    check_same_thread=False,
)
checkpointer = SqliteSaver(connection)
builder = StateGraph(State)
builder.add_node("request_detail", request_detail)
builder.add_edge(START, "request_detail")
builder.add_edge("request_detail", END)
graph = builder.compile(checkpointer=checkpointer)


def start(question: str, prompt: str):
    run_id = uuid4().hex
    config = {"configurable": {"thread_id": run_id}}
    graph.invoke({"question": question, "prompt": prompt}, config)
    return run_id


def get(run_id: str):
    state = graph.get_state({"configurable": {"thread_id": run_id}})
    if not state.values:
        return None
    return {
        "question": state.values["question"],
        "prompt": state.values["prompt"],
        "detail": state.values.get("detail", ""),
        "status": "awaiting_input" if state.next else "completed",
    }


def resume(run_id: str, detail: str):
    current = get(run_id)
    if current is None:
        return None
    if current["status"] != "awaiting_input":
        raise ValueError("Workflow is already complete")
    graph.invoke(Command(resume=detail), {"configurable": {"thread_id": run_id}})
    return get(run_id)
