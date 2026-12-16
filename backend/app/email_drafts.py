"""Deterministic email drafts; generation does not send or attach documents."""

import re
from typing import Literal
from pydantic import BaseModel, Field, field_validator

Role = Literal["ai", "backend", "frontend", "data_analyst"]
ROLE_NAMES = {
    "ai": "AI / Machine Learning",
    "backend": "Backend Engineering",
    "frontend": "Frontend Engineering",
    "data_analyst": "Data Analysis",
}


class DraftRequest(BaseModel):
    recipient: str = Field(min_length=3, max_length=254)
    role_type: Role
    job_title: str = Field(min_length=1, max_length=120)
    company: str = Field(min_length=1, max_length=120)
    candidate_name: str = Field(min_length=1, max_length=120)
    relevant_experience: str = Field(default="", max_length=2000)

    @field_validator("recipient")
    @classmethod
    def valid_recipient(cls, value):
        value = value.strip()
        if not re.fullmatch(r"[^\s@,;<>]+@[^\s@,;<>]+\.[^\s@,;<>]+", value):
            raise ValueError("Enter one valid email address.")
        return value

    @field_validator("job_title", "company", "candidate_name")
    @classmethod
    def valid_single_line(cls, value):
        value = value.strip()
        if not value or "\r" in value or "\n" in value:
            raise ValueError("Enter a non-empty single line.")
        return value

    @field_validator("relevant_experience")
    @classmethod
    def clean_experience(cls, value):
        return value.strip()


class EmailDraft(BaseModel):
    recipient: str
    subject: str
    body: str


def create_draft(data: DraftRequest) -> EmailDraft:
    body = f"Hello Hiring Team,\n\nI am writing to express my interest in the {data.job_title} position at {data.company}."
    focus = {
        "ai": "I am interested in opportunities to work on applied AI and machine learning.",
        "backend": "I am interested in opportunities to build and maintain backend systems.",
        "frontend": "I am interested in opportunities to build accessible and effective user interfaces.",
        "data_analyst": "I am interested in opportunities to analyze data and communicate useful insights.",
    }
    body += "\n\n" + focus[data.role_type]
    if data.relevant_experience:
        body += f"\n\n{data.relevant_experience}"
    body += (
        "\n\nThank you for your time and consideration. I would welcome the opportunity to discuss my application.\n\nBest regards,\n"
        + data.candidate_name
    )
    return EmailDraft(
        recipient=data.recipient,
        subject=f"Application for {data.job_title} - {data.candidate_name}",
        body=body,
    )
