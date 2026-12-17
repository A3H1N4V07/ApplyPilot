"""Answer memory: retrieval over the candidate's own past approved answers.

This is the one place where retrieval is genuinely needed. The résumé fits in every prompt, so it is never
searched. Past answers keep growing (hundreds after a few dozen applications) and are worded differently each
time, so the app looks up the few that match a new question and offers them to the AI as a starting point.

Search is hybrid: keyword ranking (BM25) fused with embedding similarity by reciprocal rank fusion. Without an
embedding model it falls back to keywords alone, so everything still works offline.
"""

import logging
import math
import re
import uuid
from collections import Counter
from dataclasses import dataclass

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import config, llm
from app.db import AnswerMemory, User

log = logging.getLogger("applypilot.memory")

MAX_PER_USER = 300
MIN_ANSWER_CHARS = 25
STOP = frozenset(
    "a an and are as at be but by can do does for from have how i if in is it its me my of on or our so than that the their "
    "this to us was we were what when where which who why will with would you your about tell describe please give share "
    "explain".split()
)
WORD = re.compile(r"[a-z0-9+#]+")


def stem(word: str) -> str:
    """Very light stemming so that "leave" and "leaving", or "project" and "projects", match."""
    for suffix in ("ing", "ed", "es", "s", "e"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            return word[: -len(suffix)]
    return word


def tokens(text: str) -> list[str]:
    return [stem(t) for t in WORD.findall(text.casefold()) if t not in STOP and len(t) > 1]


def cosine(a: list[float], b: list[float]) -> float:
    if not a or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def bm25(query: str, docs: list[str], k1: float = 1.5, b: float = 0.75) -> list[float]:
    """BM25 score of every doc for the query."""
    corpus = [tokens(doc) for doc in docs]
    q = set(tokens(query))
    if not q or not corpus:
        return [0.0] * len(docs)
    avg = sum(len(d) for d in corpus) / len(corpus) or 1.0
    df = Counter(t for d in corpus for t in set(d) if t in q)
    scores = []
    for d in corpus:
        tf = Counter(d)
        score = 0.0
        for t in q:
            if t not in tf:
                continue
            idf = math.log(1 + (len(corpus) - df[t] + 0.5) / (df[t] + 0.5))
            score += idf * tf[t] * (k1 + 1) / (tf[t] + k1 * (1 - b + b * len(d) / avg))
        scores.append(score)
    return scores


def rrf(rankings: list[list[int]], k: int = 60) -> dict[int, float]:
    """Reciprocal rank fusion: documents ranked high by several rankers rise to the top."""
    fused: dict[int, float] = {}
    for ranking in rankings:
        for rank, index in enumerate(ranking):
            fused[index] = fused.get(index, 0.0) + 1.0 / (k + rank + 1)
    return fused


@dataclass
class Hit:
    id: str
    question: str
    answer: str
    context: str
    score: float
    how: str   # "keywords", "meaning" or "both"


def rank(query: str, questions: list[str], vectors: list[list[float]] | None, query_vector: list[float] | None,
         min_similarity: float, min_keyword_overlap: float = 0.5) -> list[tuple[int, float, str]]:
    """Order stored questions for one query. Returns (index, score, how) for the ones worth offering."""
    lexical = bm25(query, questions)
    q_tokens = set(tokens(query))

    def keyword_match(text: str) -> bool:
        # Several shared content words, not one: a single shared word ("date", "work") is a coincidence, not a match.
        shared = q_tokens & set(tokens(text))
        return bool(q_tokens) and len(shared) >= min(2, len(q_tokens), len(set(tokens(text)))) and len(shared) / len(q_tokens) >= min_keyword_overlap

    lexical_ok = {i for i, text in enumerate(questions) if lexical[i] > 0 and keyword_match(text)}
    semantic = {}
    if vectors is not None and query_vector:
        semantic = {i: cosine(query_vector, v) for i, v in enumerate(vectors) if v}
    semantic_ok = {i for i, sim in semantic.items() if sim >= min_similarity}
    candidates = lexical_ok | semantic_ok
    if not candidates:
        return []
    rankings = [sorted(lexical_ok, key=lambda i: -lexical[i])]
    if semantic_ok:
        rankings.append(sorted(semantic_ok, key=lambda i: -semantic[i]))
    fused = rrf(rankings)
    out = []
    for i in sorted(candidates, key=lambda i: -fused[i]):
        how = "both" if i in lexical_ok and i in semantic_ok else "meaning" if i in semantic_ok else "keywords"
        out.append((i, fused[i], how))
    return out


async def recall(session: Session, user: User, queries: list[str], k: int = 2) -> dict[int, list[Hit]]:
    """For each query (by position) the best matching past answers. Never raises: memory is a helper, not a requirement."""
    rows = list(session.scalars(select(AnswerMemory).where(AnswerMemory.user_id == user.id)))
    if not rows or not queries:
        return {}
    questions = [row.question for row in rows]
    vectors = query_vectors = None
    if config.embed_configured():
        model = config.embed_model()
        usable = [row.embedding if row.embed_model == model and row.embedding else [] for row in rows]
        if any(usable):
            try:
                query_vectors = await llm.embed(queries)
                vectors = usable
            except HTTPException as exc:
                log.warning("Embedding lookup failed, using keywords only: %s", exc.detail)
    results: dict[int, list[Hit]] = {}
    for position, query in enumerate(queries):
        ranked = rank(query, questions, vectors, query_vectors[position] if query_vectors else None, config.memory_min_similarity())[:k]
        if ranked:
            results[position] = [Hit(rows[i].id, rows[i].question, rows[i].answer, rows[i].context, round(score, 4), how) for i, score, how in ranked]
    return results


def is_prose(text: str) -> bool:
    """A written answer, not a contact detail: several words and no link or email address."""
    return len(text.split()) >= 5 and "://" not in text and "@" not in text


def normalise(text: str) -> str:
    return " ".join(tokens(text))


async def remember(session: Session, user: User, items: list[dict]) -> int:
    """Store approved answers. Each item: question, answer, context, source. Returns how many were saved or refreshed."""
    existing = {(normalise(r.question), normalise(r.answer)): r for r in session.scalars(select(AnswerMemory).where(AnswerMemory.user_id == user.id))}
    fresh: list[AnswerMemory] = []
    saved = 0
    for item in items:
        question, answer = " ".join(str(item.get("question", "")).split())[:1000], str(item.get("answer", "")).strip()[:4000]
        if not question or len(answer) < MIN_ANSWER_CHARS or not is_prose(answer) or re.search(r"\[[^\]]{3,80}\]", answer):
            continue   # empty, too short to be worth reusing, or an unfinished draft with [placeholders]
        key = (normalise(question), normalise(answer))
        if key in existing:
            saved += 1
            continue
        row = AnswerMemory(id=uuid.uuid4().hex, user_id=user.id, question=question, answer=answer,
                           context=" ".join(str(item.get("context", "")).split())[:200], source=str(item.get("source", ""))[:20])
        session.add(row)
        existing[key] = row
        fresh.append(row)
        saved += 1
    if fresh and config.embed_configured():
        try:
            vectors = await llm.embed([row.question for row in fresh])
            for row, vector in zip(fresh, vectors):
                row.embedding, row.embed_model = vector, config.embed_model()
        except HTTPException as exc:
            log.warning("Saved without embeddings: %s", exc.detail)
    session.flush()
    extra = session.scalars(select(AnswerMemory).where(AnswerMemory.user_id == user.id).order_by(AnswerMemory.created_at.desc()).offset(MAX_PER_USER)).all()
    for row in extra:
        session.delete(row)
    session.commit()
    return saved


def as_prompt_block(hits_by_position: dict[int, list[Hit]], ids: list[str]) -> str:
    """The retrieved answers as data for a prompt, keyed by the field or question they belong to."""
    import json
    block = [{"for": ids[pos], "past_question": h.question, "past_answer": h.answer} for pos, hits in hits_by_position.items() for h in hits]
    return json.dumps(block, ensure_ascii=False)
