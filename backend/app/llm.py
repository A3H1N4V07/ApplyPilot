"""One client for any OpenAI-compatible chat API (Gemini by default)."""

import asyncio
import json
import logging
import os

import httpx
from fastapi import HTTPException

from app import config

log = logging.getLogger("applypilot.llm")

RETRIES = 1                    # one extra try when the provider is busy or slow
RETRY_STATUS = {429, 500, 502, 503, 504}
RETRY_WAIT = [2.0]


def _strip_fences(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else ""
        if text.rstrip().endswith("```"):
            text = text.rstrip()[:-3]
    return text.strip()


async def chat_json(system: str, user: str, timeout: float = 60.0) -> dict:
    """Send one prompt and return the parsed JSON object the model replies with."""
    base, key, model = config.llm_settings()
    if not config.llm_configured():
        raise HTTPException(503, "AI is not configured. Set LLM_API_KEY and LLM_MODEL on the backend.")
    payload = {
        "model": model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "response_format": {"type": "json_object"},
        "temperature": 0.3,
    }
    effort = os.environ.get("LLM_REASONING_EFFORT", "").strip()   # optional: "low" or "none" makes thinking models much faster
    if effort:
        payload["reasoning_effort"] = effort
    response = None
    for attempt in range(RETRIES + 1):
        last = attempt == RETRIES
        try:
            async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
                response = await client.post(base + "/chat/completions", headers={"Authorization": f"Bearer {key}"}, json=payload)
        except httpx.TimeoutException as exc:
            if last:
                raise HTTPException(504, "The AI provider took too long to respond. Try again.") from exc
        except httpx.RequestError as exc:
            if last:
                raise HTTPException(503, "Could not reach the AI provider. Check LLM_BASE_URL and your connection.") from exc
        else:
            if response.status_code not in RETRY_STATUS or last:
                break
            log.warning("AI provider busy (HTTP %s), retrying", response.status_code)
            if response.status_code == 429:   # per-minute free quota: wait as long as the provider asks, up to 20 s
                try: wait = min(float(response.headers.get("retry-after", "")), 20.0)
                except ValueError: wait = 10.0
                await asyncio.sleep(wait)
                continue
        await asyncio.sleep(RETRY_WAIT[attempt])
    if response.status_code == 429:
        raise HTTPException(429, "AI rate limit or free quota reached. Wait a minute and try again, or switch LLM_MODEL to a model with more free quota (for example a Flash-Lite model).")
    if response.status_code in {401, 403}:
        raise HTTPException(502, "The AI provider rejected the API key. Check LLM_API_KEY.")
    if response.status_code >= 400:
        log.warning("AI provider error: HTTP %s", response.status_code)
        raise HTTPException(502, f"The AI provider returned an error (HTTP {response.status_code}). Check LLM_MODEL.")
    try:
        content = response.json()["choices"][0]["message"]["content"]
        parsed = json.loads(_strip_fences(content))
        if not isinstance(parsed, dict):
            raise ValueError("not an object")
        return parsed
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        log.warning("AI returned unparseable output: %s", type(exc).__name__)
        raise HTTPException(502, "The AI returned an unreadable answer. Try again.") from exc
