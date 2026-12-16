"""Single-user local profile and exact, user-editable email templates."""
import os
import re
import secrets
import sqlite3
from contextlib import contextmanager
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from app.email_drafts import DraftRequest
from app.local_access import require_local

router = APIRouter(prefix="/v1/profile", tags=["local profile"])
ALLOWED = {"name", "email", "company", "role"}
VARIABLE = re.compile(r"\{\{\s*([a-z_]+)\s*\}\}")
STARTERS = [
    ("AI / Machine Learning", "Application for {{role}} - {{name}}", "Hello Hiring Team,\n\nI am writing to apply for the {{role}} position at {{company}}. I am interested in AI and machine learning.\n\nThank you for your consideration.\n\nBest regards,\n{{name}}\n{{email}}"),
    ("Backend Engineering", "Application for {{role}} - {{name}}", "Hello Hiring Team,\n\nI am writing to apply for the {{role}} position at {{company}}. I am interested in backend engineering.\n\nThank you for your consideration.\n\nBest regards,\n{{name}}\n{{email}}"),
    ("Frontend Engineering", "Application for {{role}} - {{name}}", "Hello Hiring Team,\n\nI am writing to apply for the {{role}} position at {{company}}. I am interested in frontend engineering.\n\nThank you for your consideration.\n\nBest regards,\n{{name}}\n{{email}}"),
    ("Data Analysis", "Application for {{role}} - {{name}}", "Hello Hiring Team,\n\nI am writing to apply for the {{role}} position at {{company}}. I am interested in data analysis.\n\nThank you for your consideration.\n\nBest regards,\n{{name}}\n{{email}}"),
]

@contextmanager
def profile_db():
    connection = sqlite3.connect(os.getenv("PROFILE_SQLITE_PATH", "applypilot-profile-local.sqlite3"), timeout=5)
    try:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute("CREATE TABLE IF NOT EXISTS profile (id INTEGER PRIMARY KEY CHECK(id=1), name TEXT NOT NULL, email TEXT NOT NULL)")
            connection.execute("CREATE TABLE IF NOT EXISTS templates (id TEXT PRIMARY KEY, name TEXT NOT NULL, subject TEXT NOT NULL, body TEXT NOT NULL)")
            connection.execute("CREATE TABLE IF NOT EXISTS profile_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            connection.execute("CREATE TABLE IF NOT EXISTS candidate_facts (key TEXT PRIMARY KEY, value TEXT NOT NULL, evidence_id TEXT NOT NULL)")
            connection.execute("CREATE TABLE IF NOT EXISTS resume_chunks (id TEXT PRIMARY KEY, body TEXT NOT NULL)")
            connection.execute("CREATE TABLE IF NOT EXISTS answer_memory (question_key TEXT PRIMARY KEY, answer TEXT NOT NULL, saved_at INTEGER NOT NULL)")
            if not connection.execute("SELECT 1 FROM profile_settings WHERE key='starters_seeded'").fetchone():
                for name,subject,body in STARTERS:
                    connection.execute("INSERT INTO templates VALUES (?, ?, ?, ?)", (secrets.token_urlsafe(16),name,subject,body))
                connection.execute("INSERT INTO profile_settings VALUES ('starters_seeded','1')")
            yield connection
    finally:
        connection.close()

class ProfileInput(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=254)
    @field_validator("name")
    @classmethod
    def name_valid(cls, value):
        return DraftRequest.valid_single_line(value)
    @field_validator("email")
    @classmethod
    def email_valid(cls, value):
        return DraftRequest.valid_recipient(value)

class TemplateInput(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=10000)
    @field_validator("name", "subject")
    @classmethod
    def single_line(cls, value):
        return DraftRequest.valid_single_line(value)
    @field_validator("subject", "body")
    @classmethod
    def known_variables(cls, value):
        for variable in VARIABLE.findall(value):
            if variable not in ALLOWED:
                raise ValueError("Allowed placeholders: {{name}}, {{email}}, {{company}}, {{role}}.")
        stripped = VARIABLE.sub("", value)
        if "{{" in stripped or "}}" in stripped:
            raise ValueError("Malformed or unknown placeholder.")
        return value

class TemplateDraftInput(BaseModel):
    template_id: str = Field(min_length=1, max_length=100)
    recipient: str = Field(min_length=3, max_length=254)
    company: str = Field(min_length=1, max_length=120)
    role: str = Field(min_length=1, max_length=120)
    @field_validator("recipient")
    @classmethod
    def recipient_valid(cls, value):
        return DraftRequest.valid_recipient(value)
    @field_validator("company", "role")
    @classmethod
    def single_line(cls, value):
        return DraftRequest.valid_single_line(value)

def render(template, values):
    return VARIABLE.sub(lambda m: values[m.group(1)], template)

@router.get("")
def get_profile(request: Request):
    require_local(request)
    with profile_db() as connection:
        row=connection.execute("SELECT name,email FROM profile WHERE id=1").fetchone()
    return {"name":row[0],"email":row[1]} if row else {"name":"","email":""}

@router.post("")
def save_profile(data: ProfileInput, request: Request):
    require_local(request)
    from app.account import authenticated_account
    account = authenticated_account(request)
    if data.email.casefold() != account["email"].casefold():
        raise HTTPException(400, "Your email is supplied by your Google account and cannot be changed here.")
    with profile_db() as connection:
        connection.execute("INSERT INTO profile VALUES (1,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name,email=excluded.email",(data.name,data.email))
    return data

@router.get("/templates")
def list_templates(request: Request):
    require_local(request)
    with profile_db() as connection:
        rows=connection.execute("SELECT id,name,subject,body FROM templates ORDER BY name,id").fetchall()
    return [{"id":r[0],"name":r[1],"subject":r[2],"body":r[3]} for r in rows]

@router.post("/templates")
def create_template(data: TemplateInput, request: Request):
    require_local(request)
    template_id=secrets.token_urlsafe(16)
    with profile_db() as connection:
        connection.execute("INSERT INTO templates VALUES (?,?,?,?)",(template_id,data.name,data.subject,data.body))
    return {"id":template_id,**data.model_dump()}

@router.post("/templates/{template_id}")
def update_template(template_id: str, data: TemplateInput, request: Request):
    require_local(request)
    with profile_db() as connection:
        updated=connection.execute("UPDATE templates SET name=?,subject=?,body=? WHERE id=?",(data.name,data.subject,data.body,template_id)).rowcount
    if not updated: raise HTTPException(404,"Template not found.")
    return {"id":template_id,**data.model_dump()}

@router.post("/templates/{template_id}/delete")
def delete_template(template_id: str, request: Request):
    require_local(request)
    with profile_db() as connection:
        deleted=connection.execute("DELETE FROM templates WHERE id=?",(template_id,)).rowcount
    if not deleted: raise HTTPException(404,"Template not found.")
    return {"deleted":True}

@router.post("/draft")
def render_draft(data: TemplateDraftInput, request: Request):
    require_local(request)
    with profile_db() as connection:
        profile=connection.execute("SELECT name,email FROM profile WHERE id=1").fetchone()
        template=connection.execute("SELECT subject,body FROM templates WHERE id=?",(data.template_id,)).fetchone()
    if not profile: raise HTTPException(409,"Save your profile before preparing an email.")
    if not template: raise HTTPException(404,"Template not found.")
    values={"name":profile[0],"email":profile[1],"company":data.company,"role":data.role}
    subject=render(template[0],values)
    body=render(template[1],values)
    if len(subject)>200 or len(body)>10000: raise HTTPException(400,"Rendered email is too long.")
    return {"recipient":data.recipient,"subject":subject,"body":body,"profile_email":profile[1]}
