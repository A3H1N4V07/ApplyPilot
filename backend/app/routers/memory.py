"""Answer memory: see, add, test and delete the past answers the agents can reuse."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app import memory
from app.auth import current_user
from app.db import AnswerMemory, User, get_session

router = APIRouter(prefix="/v1/memory", tags=["memory"])


class Item(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    answer: str = Field(min_length=1, max_length=4000)
    context: str = Field(default="", max_length=200)
    source: str = Field(default="", max_length=20)


class SaveInput(BaseModel):
    items: list[Item] = Field(min_length=1, max_length=30)


class SearchInput(BaseModel):
    question: str = Field(min_length=1, max_length=1000)


def _json(row: AnswerMemory) -> dict:
    return {"id": row.id, "question": row.question, "answer": row.answer, "context": row.context, "source": row.source,
            "uses": row.uses, "embedded": bool(row.embedding), "created_at": row.created_at.isoformat()}


@router.get("")
def list_memory(user: User = Depends(current_user), session: Session = Depends(get_session)):
    rows = session.scalars(select(AnswerMemory).where(AnswerMemory.user_id == user.id).order_by(AnswerMemory.created_at.desc())).all()
    return [_json(row) for row in rows]


@router.post("")
async def save(data: SaveInput, user: User = Depends(current_user), session: Session = Depends(get_session)):
    return {"saved": await memory.remember(session, user, [item.model_dump() for item in data.items])}


@router.post("/search")
async def search(data: SearchInput, user: User = Depends(current_user), session: Session = Depends(get_session)):
    """What would be offered for this question: lets you see why a past answer is (or is not) reused."""
    hits = (await memory.recall(session, user, [data.question], k=5)).get(0, [])
    return {"hits": [{"id": h.id, "question": h.question, "answer": h.answer, "context": h.context, "score": h.score, "how": h.how} for h in hits]}


@router.delete("/{memory_id}")
def forget(memory_id: str, user: User = Depends(current_user), session: Session = Depends(get_session)):
    row = session.get(AnswerMemory, memory_id)
    if row is None or row.user_id != user.id:
        raise HTTPException(404, "That answer is not in your memory.")
    session.delete(row)
    session.commit()
    return {"deleted": True}


@router.delete("")
def forget_all(user: User = Depends(current_user), session: Session = Depends(get_session)):
    result = session.execute(delete(AnswerMemory).where(AnswerMemory.user_id == user.id))
    session.commit()
    return {"deleted": result.rowcount}
