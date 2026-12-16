"""Review-first Google Form drafting with direct profile facts and Gemini."""
import re
from typing import TypedDict

from fastapi import APIRouter, HTTPException, Request
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from app.account import authenticated_account

router = APIRouter(prefix="/v1/form-agent", tags=["form-agent"])


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    type: str = Field(pattern="^(text|radio|checkbox|unsupported)$")
    options: list[str] = Field(default_factory=list, max_length=30)


class Prepare(BaseModel):
    resume: str = Field(min_length=20, max_length=20000)
    questions: list[Question] = Field(min_length=1, max_length=30)
    consent_to_cloud: bool = False


class State(TypedDict, total=False):
    resume: str
    questions: list[dict]
    profile: dict
    consent: bool
    answers: list[dict]
    needs_ai: list[str]
    status: str


def retrieve_facts(state: State):
    profile = state["profile"]
    answers, needs_ai = [], []
    name_pattern = re.compile(r"\b(full\s*name|candidate\s*name|your\s*name)\b", re.I)
    email_pattern = re.compile(r"\b(e-?mail(?:\s*address)?|contact\s*email)\b", re.I)
    sensitive = re.compile(r"\b(salary|compensation|visa|sponsorship|work authori[sz]ation|disabilit\w*|ethnicity|gender|religion|race|veteran|criminal|phone|address|date of birth|dob)\b", re.I)
    for item in state["questions"]:
        question = item["question"]
        value, source = "", "requires_user_input"
        if item["type"] == "text":
            if name_pattern.search(question):
                value, source = profile["name"], "profile"
            elif email_pattern.search(question):
                value, source = profile["email"], "profile"
            elif not sensitive.search(question):
                needs_ai.append(question)
                source = "pending_gemini"
        answers.append({"question": question, "type": item["type"], "answer": value, "source": source})
    return {"answers": answers, "needs_ai": needs_ai, "status": "retrieved_profile"}


async def generate(state: State):
    if not state["needs_ai"]:
        return {"status": "awaiting_review"}
    from app.main import AnswerRequest, prepare_answers
    result = await prepare_answers(AnswerRequest(
        resume=state["resume"], questions=state["needs_ai"][:10],
        consent_to_cloud=state["consent"]
    ))
    generated = {item.question: item for item in result.answers}
    revised = []
    for entry in state["answers"]:
        if entry["source"] == "pending_gemini":
            item = generated.get(entry["question"])
            revised.append({**entry, "answer": item.answer if item else "", "source": "gemini" if item and item.answer.strip() else "requires_user_input"})
        else:
            revised.append(entry)
    return {"answers": revised, "status": "awaiting_review"}


builder = StateGraph(State)
builder.add_node("retrieve_candidate_information", retrieve_facts)
builder.add_node("generate_and_validate_answers", generate)
builder.add_edge(START, "retrieve_candidate_information")
builder.add_edge("retrieve_candidate_information", "generate_and_validate_answers")
builder.add_edge("generate_and_validate_answers", END)
graph = builder.compile()


class ResolveQuestion(BaseModel):
    id: str = Field(min_length=1, max_length=60)
    question: str = Field(min_length=1, max_length=1000)
    type: str = Field(pattern="^(text|paragraph|radio|checkbox|dropdown|date|time|scale|manual|declaration)$")
    options: list[str] = Field(default_factory=list, max_length=50)
    required: bool = False
    section_index: int = Field(ge=0, le=50)


class ResolveInput(BaseModel):
    questions: list[ResolveQuestion] = Field(min_length=1, max_length=40)
    consent_to_cloud: bool = False


class RememberItem(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    answer: str = Field(min_length=1, max_length=2000)


class RememberInput(BaseModel):
    answers: list[RememberItem] = Field(min_length=1, max_length=40)
    consent: bool


SENSITIVE = re.compile(
    r"salary|compensation|expected pay|notice period|demograph|disabilit|visa|work authori[sz]ation|sponsorship|reference|government id|passport|aadhaar|social security|gender|ethnic|race|religion|veteran|criminal|date of birth|\bdob\b|\botp\b|captcha|password|sign.?in|log.?in",
    re.I,
)
FACT_LABELS = {
    "name": re.compile(r"\b(full name|your name|candidate name)\b", re.I),
    "email": re.compile(r"\b(e-?mail|email address)\b", re.I),
    "phone": re.compile(r"\b(phone|mobile|contact number)\b", re.I),
    "college": re.compile(r"\b(college|university|institute)\b", re.I),
    "degree": re.compile(r"\b(degree|qualification)\b", re.I),
    "cgpa": re.compile(r"\b(cgpa|gpa)\b", re.I),
    "graduation_year": re.compile(r"\b(graduation year|year of graduation|passout year)\b", re.I),
    "linkedin": re.compile(r"\blinkedin\b", re.I),
    "github": re.compile(r"\bgithub\b", re.I),
    "portfolio": re.compile(r"\b(portfolio|website|personal site)\b", re.I),
    "location": re.compile(r"\b(current location|your location|city of residence)\b", re.I),
}
TECH = {"python", "react", "node.js", "mongodb", "postgresql", "fastapi", "django", "typescript", "javascript", "sql", "aws", "docker", "kubernetes", "langgraph", "mcp", "gemini", "java", "c++", "pytorch", "tensorflow"}


def _fact_key(question):
    return next((key for key, pattern in FACT_LABELS.items() if pattern.search(question)), None)


def _retrieve(question, parts):
    terms = set(re.findall(r"[a-z0-9+#.]{3,}", question.casefold())) - {"your", "what", "with", "have", "this", "describe"}
    ranked = sorted(parts, key=lambda item: len(terms & set(re.findall(r"[a-z0-9+#.]{3,}", item["body"].casefold()))), reverse=True)
    return ranked[:4]


def _grounded(answer, evidence):
    source = " ".join(evidence).casefold()
    numbers = re.findall(r"(?<!\w)\d+(?:[.,]\d+)*(?!\w)", answer)
    if any(number.casefold() not in source for number in numbers):
        return False
    answer_tech = {word for word in TECH if re.search(r"(?<!\w)" + re.escape(word) + r"(?!\w)", answer, re.I)}
    if any(word.casefold() not in source for word in answer_tech):
        return False
    names = re.findall(r"\b[A-Z][a-zA-Z]+\b", answer)
    generic = {"My", "The", "This", "That", "During", "Through", "With", "For", "As", "In", "At", "I", "We"}
    return all(name.casefold() in source for name in names if name not in generic)


@router.post("/resolve")
async def resolve(data: ResolveInput, request: Request):
    account = authenticated_account(request)
    from app.candidate import normal_question, stored_candidate
    from app.main import AnswerRequest, prepare_answers

    facts, parts, memory = stored_candidate(account["sub"])
    if not facts or not parts:
        raise HTTPException(409, "Upload and parse a résumé on Profile & résumé first.")
    results = []
    for item in data.questions:
        q = item.question
        entry = {"id": item.id, "question": q, "type": item.type, "value": "", "status": "unknown", "confidence": 0.0, "evidence_ids": []}
        if item.type in {"manual", "declaration"} or SENSITIVE.search(q):
            results.append(entry)
            continue
        key = _fact_key(q)
        fact = facts.get(key) if key else None
        if item.type in {"text", "paragraph"} and fact:
            entry.update(value=fact["value"], status="factual", confidence=1.0, evidence_ids=[fact["evidence_id"]])
        elif item.type in {"text", "paragraph"} and normal_question(q) in memory:
            entry.update(value=memory[normal_question(q)], status="user_saved", confidence=0.95)
        elif item.type in {"radio", "dropdown", "scale", "checkbox"}:
            chosen = []
            if fact:
                chosen = [option for option in item.options if option.casefold() == fact["value"].casefold()]
            if not chosen and re.search(r"skill|technolog|language|framework|tool", q, re.I):
                source = " ".join(part["body"] for part in parts).casefold()
                chosen = [option for option in item.options if option.casefold() in TECH and option.casefold() in source]
            if chosen and (item.type == "checkbox" or len(chosen) == 1):
                entry.update(value=chosen if item.type == "checkbox" else chosen[0], status="choice", confidence=0.85, evidence_ids=[fact["evidence_id"]] if fact else [])
        elif item.type in {"text", "paragraph"} and data.consent_to_cloud:
            selected = _retrieve(q, parts)
            source = "\n".join(part["body"] for part in selected)
            if len(source) >= 20:
                for _attempt in range(2):
                    try:
                        draft = await prepare_answers(AnswerRequest(resume=source, questions=[q], consent_to_cloud=True))
                    except HTTPException:
                        break
                    candidate = draft.answers[0]
                    citations = [excerpt for excerpt in candidate.evidence if excerpt and excerpt in source]
                    ids = [part["id"] for part in selected if any(excerpt in part["body"] for excerpt in citations)]
                    if candidate.answer.strip() and citations and ids and _grounded(candidate.answer, citations):
                        entry.update(value=candidate.answer, status="narrative", confidence=0.75, evidence_ids=ids)
                        break
        results.append(entry)
    return {"answers": results}


@router.post("/remember")
def remember(data: RememberInput, request: Request):
    account = authenticated_account(request)
    if not data.consent:
        raise HTTPException(400, "Confirm consent before saving edited answers.")
    from app.candidate import remember_answer
    saved = 0
    for item in data.answers:
        if not SENSITIVE.search(item.question):
            remember_answer(item.question, item.answer, account["sub"])
            saved += 1
    return {"saved": saved}


@router.post("/prepare")
async def prepare(data: Prepare, request: Request):
    user = authenticated_account(request)
    names = [item.question for item in data.questions]
    if len(names) != len(set(names)):
        raise HTTPException(400, "Duplicate form questions require manual review.")
    state = await graph.ainvoke({
        "resume": data.resume, "questions": [item.model_dump() for item in data.questions],
        "profile": user, "consent": data.consent_to_cloud,
    })
    return {"status": state["status"], "answers": state["answers"]}
