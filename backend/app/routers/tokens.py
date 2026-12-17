"""API tokens for tools that act for you, such as an MCP client (Claude Desktop and others).

A token is shown once and stored only as a hash, so it can be revoked here but never read back. It can prepare
drafts and answers; see API_TOKEN_ALLOWED in auth.py for exactly what it may call.
"""

import secrets
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import API_TOKEN_PREFIX, current_user, hash_api_token
from app.db import ApiToken, User, get_session
from app.validation import single_line

router = APIRouter(prefix="/v1/tokens", tags=["tokens"])
MAX_TOKENS = 5


class NewToken(BaseModel):
    name: str = Field(min_length=1, max_length=80)

    @field_validator("name")
    @classmethod
    def _name(cls, value):
        return single_line(value)


def _json(row: ApiToken) -> dict:
    last: datetime | None = row.last_used_at
    return {"id": row.id, "name": row.name, "created_at": row.created_at.isoformat(), "last_used_at": last.isoformat() if last else None}


@router.get("")
def list_tokens(user: User = Depends(current_user), session: Session = Depends(get_session)):
    rows = session.scalars(select(ApiToken).where(ApiToken.user_id == user.id).order_by(ApiToken.created_at.desc())).all()
    return [_json(row) for row in rows]


@router.post("")
def create_token(data: NewToken, user: User = Depends(current_user), session: Session = Depends(get_session)):
    if session.scalar(select(func.count()).select_from(ApiToken).where(ApiToken.user_id == user.id)) >= MAX_TOKENS:
        raise HTTPException(400, f"You can have at most {MAX_TOKENS} tokens. Revoke one you no longer use.")
    token = API_TOKEN_PREFIX + secrets.token_urlsafe(32)
    row = ApiToken(id=secrets.token_hex(8), user_id=user.id, name=data.name, token_hash=hash_api_token(token))
    session.add(row)
    session.commit()
    return {**_json(row), "token": token}   # the only time the token is visible


@router.delete("/{token_id}")
def revoke_token(token_id: str, user: User = Depends(current_user), session: Session = Depends(get_session)):
    row = session.get(ApiToken, token_id)
    if row is None or row.user_id != user.id:
        raise HTTPException(404, "No such token.")
    session.delete(row)
    session.commit()
    return {"revoked": True}
