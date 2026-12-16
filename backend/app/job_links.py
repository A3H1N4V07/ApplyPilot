"""Read-only imports using documented job-board APIs on fixed hosts."""

import html
import json
import re
from html.parser import HTMLParser
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

router = APIRouter(prefix="/v1/jobs", tags=["jobs"])


class JobLink(BaseModel):
    url: str = Field(min_length=1, max_length=2048)


class TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        void = tag in {"br", "img", "input", "meta", "link", "hr", "source", "wbr"}
        attributes = dict(attrs)
        if self.hidden:
            if not void:
                self.hidden += 1
        elif not void and (
            tag in {"script", "style", "noscript"}
            or "hidden" in attributes
            or attributes.get("aria-hidden") == "true"
            or re.search(
                r"display\s*:\s*none|visibility\s*:\s*hidden",
                attributes.get("style") or "",
                re.IGNORECASE,
            )
        ):
            self.hidden = 1
        elif tag in {"p", "div", "li", "br", "h1", "h2", "h3"}:
            self.parts.append("\n")

    def handle_startendtag(self, tag, attrs):
        if tag == "br" and not self.hidden:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if self.hidden:
            self.hidden -= 1
        elif tag in {"p", "div", "li", "h1", "h2", "h3"}:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def clean_html(value):
    parser = TextExtractor()
    parser.feed(html.unescape(str(value or "")))
    return "\n".join(
        line.strip() for line in "".join(parser.parts).splitlines() if line.strip()
    )[:12000]


def parse_job_url(url):
    try:
        parts = urlsplit(url.strip())
        if (
            parts.scheme != "https"
            or parts.username
            or parts.password
            or parts.port not in (None, 443)
        ):
            raise ValueError()
        host = parts.hostname or ""
        path = parts.path.strip("/")
        if host in {"boards.greenhouse.io", "job-boards.greenhouse.io"}:
            match = re.fullmatch(r"([A-Za-z0-9_-]{1,100})/jobs/(\d{1,20})", path)
            if match:
                company, job = match.groups()
                return (
                    "greenhouse",
                    f"https://boards-api.greenhouse.io/v1/boards/{company}/jobs/{job}?questions=true",
                )
        if host in {"jobs.lever.co", "jobs.eu.lever.co"}:
            match = re.fullmatch(
                r"([A-Za-z0-9_-]{1,100})/([0-9a-fA-F-]{36})(?:/apply)?", path
            )
            if match:
                company, job = match.groups()
                api_host = (
                    "api.eu.lever.co" if host == "jobs.eu.lever.co" else "api.lever.co"
                )
                return "lever", f"https://{api_host}/v0/postings/{company}/{job}"
    except ValueError:
        pass
    raise HTTPException(
        400,
        "Use a direct Greenhouse or Lever job link. For other sites, paste the job description and questions manually.",
    )


async def fetch_job(url):
    try:
        async with httpx.AsyncClient(timeout=15.0, follow_redirects=False) as client:
            async with client.stream(
                "GET", url, headers={"Accept": "application/json"}
            ) as response:
                if response.status_code == 404:
                    raise HTTPException(
                        404, "This job was not found or is no longer available."
                    )
                if response.status_code == 429:
                    raise HTTPException(
                        429, "The job source is rate limiting requests. Try later."
                    )
                response.raise_for_status()
                data = bytearray()
                async for chunk in response.aiter_bytes():
                    data.extend(chunk)
                    if len(data) > 1_000_000:
                        raise HTTPException(502, "The job response is too large.")
        return json.loads(data)
    except (httpx.HTTPError, ValueError):
        raise HTTPException(
            502,
            "Could not read the job source. Try again or paste the description manually.",
        )


@router.post("/import")
async def import_job(link: JobLink):
    source, api_url = parse_job_url(link.url)
    data = await fetch_job(api_url)
    if not isinstance(data, dict):
        raise HTTPException(502, "Unexpected job source response.")
    if source == "greenhouse":
        title = str(data.get("title") or "")[:200]
        description = clean_html(data.get("content"))
        items = data.get("questions") or []
        if not isinstance(items, list):
            items = []
        questions = []
        for item in items[:100]:
            if not isinstance(item, dict):
                continue
            label = clean_html(item.get("label"))[:1000]
            if label:
                questions.append(label)
    else:
        title = str(data.get("text") or "")[:200]
        parts = [str(data.get("descriptionPlain") or "")]
        lists = data.get("lists") or []
        if isinstance(lists, list):
            for item in lists[:50]:
                if isinstance(item, dict):
                    parts.append(
                        str(item.get("text") or "")
                        + "\n"
                        + clean_html(item.get("content"))
                    )
        parts.append(str(data.get("additionalPlain") or ""))
        description = "\n".join(parts)[:12000]
        questions = []
    if not title:
        raise HTTPException(502, "The source returned an incomplete job.")
    return {
        "source": source,
        "title": title,
        "description": description,
        "questions": questions[:50],
        "note": "Questions may be incomplete. Review the original application; submission is manual.",
    }
