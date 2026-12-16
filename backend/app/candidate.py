"""Conservative résumé facts and evidence chunks for form resolution."""

import hashlib
import re
import time

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from app.account import authenticated_account
from app.profile import profile_db

router = APIRouter(prefix="/v1/candidate", tags=["candidate"])

FACT_PATTERNS = {
    "phone": re.compile(r"(?<!\d)(?:\+\d{1,3}[- .]?)?(?:\(?\d{3}\)?[- .]?){2}\d{4}(?!\d)"),
    "cgpa": re.compile(r"\b(?:CGPA|GPA)\s*[:=-]?\s*(\d(?:\.\d{1,2})?)\b", re.I),
    "graduation_year": re.compile(r"\b(?:graduat(?:ion|ed|ing)|class of|expected)\D{0,25}(20\d{2})\b", re.I),
    "degree": re.compile(r"\b(?:B\.?Tech|B\.?Sc|B\.?E\.?|M\.?Tech|M\.?Sc|Bachelor(?:'s)?\s+of\s+[A-Za-z ]{3,50}|Master(?:'s)?\s+of\s+[A-Za-z ]{3,50})\b", re.I),
    "linkedin": re.compile(r"https?://(?:www\.)?linkedin\.com/in/[A-Za-z0-9_-]+/?", re.I),
    "github": re.compile(r"https?://(?:www\.)?github\.com/[A-Za-z0-9_-]+/?", re.I),
    "portfolio": re.compile(r"\b(?:portfolio|website)\s*[:=-]\s*(https?://[^\s]+)", re.I),
    "location": re.compile(r"\b(?:current\s+)?location\s*[:=-]\s*([^\n,;]{3,80})", re.I),
}


def chunks(text):
    blocks = [block.strip() for block in re.split(r"\n\s*\n", text) if block.strip()]
    if len(blocks) < 2:
        blocks = [line.strip() for line in text.splitlines() if line.strip()]
    result = []
    seen = set()
    for block in blocks:
        for start in range(0, len(block), 700):
            body = block[start : start + 700]
            chunk_id = hashlib.sha256(body.encode()).hexdigest()[:20]
            if chunk_id not in seen:
                result.append({"id": chunk_id, "body": body})
                seen.add(chunk_id)
    return result[:80]


def extract_facts(text, account):
    facts = {
        "name": (account["name"], "google-profile"),
        "email": (account["email"], "google-profile"),
    }
    for key, pattern in FACT_PATTERNS.items():
        matches = {m.group(1) if m.lastindex else m.group(0) for m in pattern.finditer(text)}
        if len(matches) == 1:
            value = next(iter(matches)).strip(" ,.;")
            facts[key] = (value, next((c["id"] for c in chunks(text) if value in c["body"]), "resume"))
    education = [line.strip() for line in text.splitlines() if re.search(r"\b(university|college|institute)\b", line, re.I)]
    if len(education) == 1 and len(education[0]) <= 160:
        value = education[0]
        facts["college"] = (value, next((c["id"] for c in chunks(text) if value in c["body"]), "resume"))
    return facts


class ResumeText(BaseModel):
    text: str = Field(min_length=20, max_length=20000)


@router.get("/status")
def status(request: Request):
    account = authenticated_account(request)
    facts, parts, _memory = stored_candidate(account["sub"])
    return {"has_resume": bool(facts and parts), "evidence_chunks": len(parts)}


@router.post("/ingest")
def ingest(data: ResumeText, request: Request):
    account = authenticated_account(request)
    parts = chunks(data.text)
    facts = extract_facts(data.text, account)
    resume_hash = hashlib.sha256(data.text.encode()).hexdigest()
    from app.hosted_auth import enabled
    if enabled():
        from app.hosted_store import replace_resume
        replace_resume(account["sub"], resume_hash, facts, parts)
        return {"facts": {key: value for key, (value, _evidence) in facts.items()}, "evidence_chunks": len(parts)}
    with profile_db() as connection:
        saved = connection.execute("SELECT value FROM profile_settings WHERE key='resume_hash'").fetchone()
        if not saved or saved[0] != resume_hash:
            connection.execute("DELETE FROM candidate_facts")
            connection.execute("DELETE FROM resume_chunks")
            connection.execute("DELETE FROM answer_memory")
            connection.executemany("INSERT INTO resume_chunks(id,body) VALUES (?,?)", [(c["id"], c["body"]) for c in parts])
            connection.executemany("INSERT INTO candidate_facts(key,value,evidence_id) VALUES (?,?,?)", [(key, *value) for key, value in facts.items()])
            connection.execute("INSERT INTO profile_settings(key,value) VALUES('resume_hash',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (resume_hash,))
    return {"facts": {key: value for key, (value, _evidence) in facts.items()}, "evidence_chunks": len(parts)}


def stored_candidate(owner=None):
    from app.hosted_auth import enabled
    if enabled():
        from app.hosted_store import read
        if not owner:
            raise ValueError("Owner required for hosted candidate data")
        facts = read(owner, "fact")
        parts = [{"id": key, "body": body} for key, body in read(owner, "chunk").items()]
        memory = read(owner, "memory")
        return facts, parts, memory
    with profile_db() as connection:
        facts = {key: {"value": value, "evidence_id": evidence} for key, value, evidence in connection.execute("SELECT key,value,evidence_id FROM candidate_facts")}
        parts = [{"id": key, "body": body} for key, body in connection.execute("SELECT id,body FROM resume_chunks")]
        memory = {key: answer for key, answer in connection.execute("SELECT question_key,answer FROM answer_memory")}
    return facts, parts, memory


def remember_answer(question, answer, owner=None):
    key = normal_question(question)
    from app.hosted_auth import enabled
    if enabled():
        from app.hosted_store import write
        if not owner:
            raise ValueError("Owner required for hosted answer memory")
        write(owner, "memory", key, answer)
        return
    with profile_db() as connection:
        connection.execute("INSERT INTO answer_memory(question_key,answer,saved_at) VALUES (?,?,?) ON CONFLICT(question_key) DO UPDATE SET answer=excluded.answer,saved_at=excluded.saved_at", (key, answer, int(time.time())))


def normal_question(question):
    return re.sub(r"\s+", " ", question.strip().casefold())
