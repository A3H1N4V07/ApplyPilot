"""One email template per role, with {{placeholders}} filled from your profile and the job."""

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
    "full_stack": "Full Stack Engineer",
}
PLACEHOLDERS = {"name", "email", "phone", "linkedin", "github", "company", "role"}
VARIABLE = re.compile(r"\{\{\s*([a-z_]+)\s*\}\}")

SUBJECT = "Application for {{role}} at {{company}} - {{name}}"
_BODY = (
    "Dear Hiring Team,\n\n"
    "I am writing to apply for the {{role}} position at {{company}}. {focus}\n\n"
    "I have attached my résumé for your review and would welcome the chance to discuss how I can contribute to {{company}}.\n\n"
    "Thank you for your time and consideration.\n\n"
    "Best regards,\n{{name}}\n{{email}}\n{{phone}}"
)
FOCUS = {
    "ai_ml": "I enjoy building machine learning and LLM-powered systems, from data preparation and model evaluation to deploying them behind reliable APIs.",
    "backend": "I enjoy designing reliable APIs, data models and services, with a focus on clean code, testing and performance.",
    "frontend": "I enjoy building fast, accessible user interfaces and turning designs into polished, maintainable components.",
    "full_stack": "I enjoy owning features end to end, from the database and API to a polished, accessible user interface.",
}
DEFAULTS = {role: {"subject": SUBJECT, "body": _BODY.replace("{focus}", FOCUS[role])} for role in ROLES}


def ensure_roles(session: Session, user: User) -> dict[str, Template]:
    """Every user always has one template per role; missing ones start from the default text."""
    existing: dict[str, Template] = {}
    for template in session.scalars(select(Template).where(Template.user_id == user.id).order_by(Template.id)):
        existing.setdefault(template.role, template)
    created = False
    for role in ROLES:
        if role not in existing:
            existing[role] = Template(id=secrets.token_urlsafe(12), user_id=user.id, role=role, name=ROLES[role], **DEFAULTS[role])
            session.add(existing[role])
            created = True
    if created:
        session.commit()
    return {role: existing[role] for role in ROLES}


def validate_placeholders(value: str) -> str:
    for variable in VARIABLE.findall(value):
        if variable not in PLACEHOLDERS:
            raise ValueError("Unknown placeholder {{" + variable + "}}. Use: " + ", ".join("{{%s}}" % p for p in sorted(PLACEHOLDERS)))
    leftover = VARIABLE.sub("", value)
    if "{{" in leftover or "}}" in leftover:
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
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=10000)

    @field_validator("subject")
    @classmethod
    def _single(cls, value):
        return single_line(value)

    @field_validator("subject", "body")
    @classmethod
    def _placeholders(cls, value):
        return validate_placeholders(value)


def as_json(template: Template) -> dict:
    return {"id": template.id, "role": template.role, "name": ROLES.get(template.role, template.name), "subject": template.subject, "body": template.body}


def check_role(role: str) -> str:
    if role not in ROLES:
        raise HTTPException(404, "Unknown role.")
    return role


@router.get("")
def list_templates(user: User = Depends(current_user), session: Session = Depends(get_session)):
    templates = ensure_roles(session, user)
    return {
        "roles": ROLES,
        "placeholders": sorted(PLACEHOLDERS),
        "defaults": DEFAULTS,
        "templates": [as_json(templates[role]) for role in ROLES],
    }


@router.put("/{role}")
def save_template(role: str, data: TemplateInput, user: User = Depends(current_user), session: Session = Depends(get_session)):
    template = ensure_roles(session, user)[check_role(role)]
    template.subject, template.body, template.name = data.subject, data.body, ROLES[role]
    session.commit()
    return as_json(template)


@router.post("/{role}/reset")
def reset_template(role: str, user: User = Depends(current_user), session: Session = Depends(get_session)):
    template = ensure_roles(session, user)[check_role(role)]
    template.subject, template.body = DEFAULTS[role]["subject"], DEFAULTS[role]["body"]
    session.commit()
    return as_json(template)
