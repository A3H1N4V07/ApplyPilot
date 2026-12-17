"""One entry point for all agents: describe what you want, the Supervisor hands it to the right specialist."""

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.agents.graph import GRAPH
from app.auth import current_user
from app.db import User, get_session

router = APIRouter(prefix="/v1/agents", tags=["agents"])

UNKNOWN = "I could not tell what you want. Paste a job link, a Google Form link, application questions, or say who to email (for example: “email recruiter@acme.com about the Backend role at Acme”)."


class RunInput(BaseModel):
    request: str = Field(min_length=1, max_length=6000)
    url: str = Field(default="", max_length=2000)


@router.post("/run")
async def run(data: RunInput, user: User = Depends(current_user), session: Session = Depends(get_session)):
    state = await GRAPH.ainvoke({"request": data.request, "url": data.url, "trace": []}, {"configurable": {"user": user, "session": session}})
    result = state.get("result") or {"kind": "unknown", "message": UNKNOWN}
    return {"route": state.get("route", "unknown"), "trace": state["trace"], "result": result}
