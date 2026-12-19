"""The one provider layer for every AI call.

It keeps ApplyPilot inside a provider's rate limit instead of failing against it:
  * spaces calls with a sliding one-minute window (LLM_RPM) and queues instead of erroring,
  * caches identical prompts (LLM_CACHE_SECONDS), so re-scans and "ask again" cost nothing,
  * retries busy/slow answers, honouring Retry-After on 429,
  * routes simple steps to an optional cheaper model (LLM_FAST_MODEL),
  * counts calls, tokens, cache hits and waits, shown on the Profile page.
Any OpenAI-compatible API works; Gemini is the default.
"""

import asyncio
import copy
import hashlib
import json
import logging
import os
import threading
import time
from collections import OrderedDict, deque
from dataclasses import asdict, dataclass

import httpx
from fastapi import HTTPException

from app import config

log = logging.getLogger("applypilot.llm")

RETRIES = 1                    # one extra try when the provider is busy or slow
RETRY_STATUS = {429, 500, 502, 503, 504}
RETRY_WAIT = [2.0]
CACHE_ENTRIES = 200

_now = time.monotonic          # replaced in tests
_sleep = asyncio.sleep
_lock = threading.Lock()
_window: deque[float] = deque()                # start times of calls in the last minute (including reserved slots)
_cache: OrderedDict[str, tuple[float, dict]] = OrderedDict()


@dataclass
class Usage:
    calls: int = 0
    cache_hits: int = 0
    retries: int = 0
    rate_limited: int = 0       # 429 answers from the provider
    errors: int = 0
    embed_calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    queued_seconds: float = 0.0  # time spent waiting for a free rate-limit slot
    last_error: str = ""


usage = Usage()


def reset() -> None:
    """Clear counters, spacing and cache (used by tests)."""
    global usage
    with _lock:
        usage = Usage()
        _window.clear()
        _cache.clear()


def status() -> dict:
    base, _, model = config.llm_settings()
    return {
        "configured": config.llm_configured(), "model": model, "fast_model": config.llm_fast_model(), "embed_model": config.embed_model() if config.embed_configured() else "",
        "rpm": config.llm_rpm(), "cache_seconds": config.llm_cache_seconds(),
        "reasoning_effort": os.environ.get("LLM_REASONING_EFFORT", "").strip(),
        "usage": {**asdict(usage), "queued_seconds": round(usage.queued_seconds, 1)},
    }


def _strip_fences(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else ""
        if text.rstrip().endswith("```"):
            text = text.rstrip()[:-3]
    return text.strip()


def _reserve() -> float:
    """Claim the next call slot. Returns seconds to wait; raises if the queue is longer than LLM_MAX_WAIT."""
    rpm = config.llm_rpm()
    if rpm <= 0:
        return 0.0
    with _lock:
        now = _now()
        while _window and _window[0] + 60 <= now:
            _window.popleft()
        if len(_window) < rpm:
            _window.append(now)
            return 0.0
        start = _window[0] + 60
        wait = start - now
        if wait > config.llm_max_wait():
            raise HTTPException(429, f"AI is busy: the free-tier limit of {rpm} calls per minute is used up. Try again in about {int(wait) + 1} seconds, or raise LLM_RPM if your key allows more.")
        _window.popleft()
        _window.append(start)
        return wait


def _cache_key(model: str, system: str, user: str, effort: str) -> str:
    return hashlib.sha256("\x00".join([model, effort, system, user]).encode()).hexdigest()


async def chat_json(system: str, user: str, timeout: float = 60.0, tier: str = "main", cache: bool = True, effort: str = "") -> dict:
    """Send one prompt and return the parsed JSON object the model replies with.

    tier="fast" uses LLM_FAST_MODEL (when set) for simple steps. Identical prompts are served from a short cache.
    effort is a default reasoning effort for this call ("low" keeps thinking models quick); LLM_REASONING_EFFORT overrides it.
    """
    base, key, main_model = config.llm_settings()
    if not config.llm_configured():
        raise HTTPException(503, "AI is not configured. Set LLM_API_KEY and LLM_MODEL on the backend.")
    model = config.llm_fast_model() if tier == "fast" else main_model
    effort = os.environ.get("LLM_REASONING_EFFORT", "").strip() or effort   # "low" or "none" makes thinking models much faster
    ttl = config.llm_cache_seconds()
    ckey = _cache_key(model, system, user, effort)
    if cache and ttl > 0:
        with _lock:
            hit = _cache.get(ckey)
            if hit and hit[0] > _now():
                _cache.move_to_end(ckey)
                usage.cache_hits += 1
                return copy.deepcopy(hit[1])
    payload = {
        "model": model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "response_format": {"type": "json_object"},
        "temperature": 0.3,
    }
    if effort:
        payload["reasoning_effort"] = effort
    response = None
    for attempt in range(RETRIES + 1):
        last = attempt == RETRIES
        wait = _reserve()
        if wait:
            usage.queued_seconds += wait
            await _sleep(wait)
        usage.calls += 1
        try:
            async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
                response = await client.post(base + "/chat/completions", headers={"Authorization": f"Bearer {key}"}, json=payload)
        except httpx.TimeoutException as exc:
            usage.errors += 1
            # Repeating an identical request that just timed out rarely helps and doubles the wait, so fail now.
            usage.last_error = "timeout"
            raise HTTPException(504, "The AI provider took too long to respond. Try again.") from exc
        except httpx.RequestError as exc:
            usage.errors += 1
            if last:
                usage.last_error = "unreachable"
                raise HTTPException(503, "Could not reach the AI provider. Check LLM_BASE_URL and your connection.") from exc
        else:
            if response.status_code == 400 and "reasoning_effort" in payload:
                payload.pop("reasoning_effort")   # this model does not take the setting: ask again without it
                continue
            if response.status_code == 429:
                usage.rate_limited += 1
            if response.status_code not in RETRY_STATUS or last:
                break
            log.warning("AI provider busy (HTTP %s), retrying", response.status_code)
            usage.retries += 1
            if response.status_code == 429:   # per-minute free quota: wait as long as the provider asks, up to 20 s
                try:
                    pause = min(float(response.headers.get("retry-after", "")), 20.0)
                except ValueError:
                    pause = 10.0
                await _sleep(pause)
                continue
        await _sleep(RETRY_WAIT[min(attempt, len(RETRY_WAIT) - 1)])
    if response.status_code == 429:
        usage.last_error = "rate limit"
        raise HTTPException(429, "AI rate limit or free quota reached. Wait a minute and try again, or switch LLM_MODEL to a model with more free quota (for example a Flash-Lite model).")
    if response.status_code in {401, 403}:
        usage.errors += 1
        usage.last_error = "key rejected"
        raise HTTPException(502, "The AI provider rejected the API key. Check LLM_API_KEY.")
    if response.status_code >= 400:
        usage.errors += 1
        usage.last_error = f"HTTP {response.status_code}"
        log.warning("AI provider error: HTTP %s", response.status_code)
        if response.status_code >= 500:
            raise HTTPException(502, f"The AI provider is busy or down (HTTP {response.status_code}). Try again in a minute. If it keeps happening, set LLM_MODEL to a lighter model, for example a Flash-Lite one.")
        raise HTTPException(502, f"The AI provider returned an error (HTTP {response.status_code}). Check LLM_MODEL.")
    try:
        body = response.json()
        content = body["choices"][0]["message"]["content"]
        parsed = json.loads(_strip_fences(content))
        if not isinstance(parsed, dict):
            raise ValueError("not an object")
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        usage.errors += 1
        usage.last_error = "unreadable answer"
        log.warning("AI returned unparseable output: %s", type(exc).__name__)
        raise HTTPException(502, "The AI returned an unreadable answer. Try again.") from exc
    token_use = body.get("usage") or {}
    usage.prompt_tokens += int(token_use.get("prompt_tokens") or 0)
    usage.completion_tokens += int(token_use.get("completion_tokens") or 0)
    if cache and ttl > 0:
        with _lock:
            _cache[ckey] = (_now() + ttl, copy.deepcopy(parsed))
            while len(_cache) > CACHE_ENTRIES:
                _cache.popitem(last=False)
    return parsed


async def embed(texts: list[str], timeout: float = 30.0) -> list[list[float]]:
    """Vectors for the texts from the provider's OpenAI-compatible /embeddings endpoint (one call for the whole batch)."""
    base, key, _ = config.llm_settings()
    if not config.embed_configured():
        raise HTTPException(503, "Embeddings are not configured. Set EMBED_MODEL (and the AI key) on the backend.")
    if not texts:
        return []
    payload = {"model": config.embed_model(), "input": [text[:2000] for text in texts]}
    response = None
    for attempt in range(RETRIES + 1):
        wait = _reserve()
        if wait:
            usage.queued_seconds += wait
            await _sleep(wait)
        usage.embed_calls += 1
        try:
            async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
                response = await client.post(base + "/embeddings", headers={"Authorization": f"Bearer {key}"}, json=payload)
        except httpx.RequestError as exc:
            usage.errors += 1
            if attempt == RETRIES:
                raise HTTPException(503, "Could not reach the embeddings service.") from exc
            await _sleep(RETRY_WAIT[0])
            continue
        if response.status_code in RETRY_STATUS and attempt < RETRIES:
            usage.retries += 1
            await _sleep(RETRY_WAIT[0])
            continue
        break
    if response.status_code >= 400:
        usage.errors += 1
        usage.last_error = f"embeddings HTTP {response.status_code}"
        raise HTTPException(502, f"The embeddings service returned an error (HTTP {response.status_code}). Check EMBED_MODEL.")
    try:
        rows = sorted(response.json()["data"], key=lambda row: row.get("index", 0))
        vectors = [[float(x) for x in row["embedding"]] for row in rows]
    except (ValueError, KeyError, TypeError) as exc:
        usage.errors += 1
        raise HTTPException(502, "The embeddings service returned an unreadable answer.") from exc
    if len(vectors) != len(texts):
        raise HTTPException(502, "The embeddings service returned the wrong number of vectors.")
    return vectors
