"""Email templates per role, with {{placeholders}} filled from your profile and the job."""

import re
import secrets

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import current_user
from app.db import Template, User, get_session
from app.validation import single_line

router = APIRouter(prefix="/v1/templates", tags=["templates"])

ROLES = {
    "ai_ml": "AI / ML Engineer",
    "backend": "Backend Developer",
    "frontend": "Frontend Developer",
    "full_stack": "Full Stack Developer",
    "other": "Other",
}
PLACEHOLDERS = {"name", "email", "phone", "linkedin", "github", "company", "role"}
VARIABLE = re.compile(r"\{\{\s*([a-z_]+)\s*\}\}")

_BODY = (
    "Dear Hiring Team,\n\n"
    "I am writing to apply for the {{role}} position at {{company}}. {focus}\n\n"
    "I have attached my résumé for your review and would welcome the chance to discuss how I can contribute to {{company}}.\n\n"
    "Thank you for your time and consideration.\n\n"
    "Best regards,\n{{name}}\n{{email}}\n{{phone}}"
)
STARTERS = {
    "ai_ml": "I enjoy building machine learning and LLM-powered systems, from data preparation and model evaluation to deploying them behind reliable APIs.",
    "backend": "I enjoy designing reliable APIs, data models and services, with a focus on clean code, testing and performance.",
    "frontend": "I enjoy building fast, accessible user interfaces and turning designs into polished, maintainable components.",
    "full_stack": "I enjoy owning features end to end, from the database and API to a polished, accessible user interface.",
}


def seed_starters(session: Session, user: User) -> None:
    if session.scalar(select(Template.id).where(Template.user_id == user.id).limit(1)):
        return
    for role, focus in STARTERS.items():
        session.add(Template(
            id=secrets.token_urlsafe(12), user_id=user.id, role=role, name=ROLES[role],
            subject="Application for {{role}} at {{company}} - {{name}}", body=_BODY.replace("{focus}", focus),
        ))
    session.commit()


def validate_placeholders(value: str) -> str:
    for variable in VARIABLE.findall(value):
        if variable not in PLACEHOLDERS:
            raise ValueError("Unknown placeholder {{" + variable + "}}. Use: " + ", ".join("{{%s}}" % p for p in sorted(PLACEHOLDERS)))
    if "{{" in VARIABLE.sub("", value) or "}}" in VARIABLE.sub("", value):
        raise ValueError("A placeholder is not closed properly.")
    return value


def render(text: str, values: dict) -> str:
    lines = []
    for line in text.split("\n"):
        filled = VARIABLE.sub(lambda match: str(values.get(match.group(1)) or ""), line)
        # Drop a line that held only placeholders with no value (e.g. no phone number).
        if VARIABLE.search(line) and not filled.strip():
            continue
        lines.append(filled.rstrip())
    return "\n".join(lines).strip()


class TemplateInput(BaseModel):
    role: str = Field(pattern="^(" + "|".join(ROLES) + ")$")
    name: str = Field(min_length=1, max_length=120)
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=10000)

    @field_validator("name", "subject")
    @classmethod
    def _single(cls, value):
        return single_line(value)

    @field_validator("subject", "body")
    @classmethod
    def _placeholders(cls, value):
        return validate_placeholders(value)


def as_json(template: Template) -> dict:
    return {"id": template.id, "role": template.role, "name": template.name, "subject": template.subject, "body": template.body}


def owned(session: Session, user: User, template_id: str) -> Template:
    template = session.get(Template, template_id)
    if template is None or template.user_id != user.id:
        raise HTTPException(404, "Template not found.")
    return template


@router.get("")
def list_templates(user: User = Depends(current_user), session: Session = Depends(get_session)):
    seed_starters(session, user)
    rows = session.scalars(select(Template).where(Template.user_id == user.id).order_by(Template.role, Template.name))
    return {"roles": ROLES, "placeholders": sorted(PLACEHOLDERS), "templates": [as_json(row) for row in rows]}


@router.post("")
def create_template(data: TemplateInput, user: User = Depends(current_user), session: Session = Depends(get_session)):
    template = Template(id=secrets.token_urlsafe(12), user_id=user.id, **data.model_dump())
    session.add(template)
    session.commit()
    return as_json(template)


@router.put("/{template_id}")
def update_template(template_id: str, data: TemplateInput, user: User = Depends(current_user), session: Session = Depends(get_session)):
    template = owned(session, user, template_id)
    for key, value in data.model_dump().items():
        setattr(template, key, value)
    session.commit()
    return as_json(template)


@router.delete("/{template_id}")
def delete_template(template_id: str, user: User = Depends(current_user), session: Session = Depends(get_session)):
    session.delete(owned(session, user, template_id))
    session.commit()
    return {"deleted": True}
