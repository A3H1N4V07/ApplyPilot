"""Checks that an AI answer is backed by the candidate's own résumé.

The AI is asked to quote the résumé line that supports each answer. A quote only counts when it really
appears in the résumé (or the profile read from it). This costs no extra AI call and cannot be talked into
agreeing: it is plain text matching.
"""

import json
import re

TOKEN = re.compile(r"[\w+#]+(?:[.'’-][\w+#]+)*")


def squash(text: str) -> str:
    return " ".join(TOKEN.findall(str(text).casefold()))


def source_text(resume_text: str, profile: dict | None) -> str:
    """The résumé plus the profile values read from it, squashed once for repeated lookups."""
    return squash(resume_text + " " + json.dumps(profile or {}, ensure_ascii=False))


def verified_quote(evidence: object, source: str) -> str:
    """Return the quote (trimmed) if it appears in the source text, otherwise an empty string."""
    quote = " ".join(str(evidence or "").split())[:300]
    parts = [squash(part) for part in re.split(r"\.\.\.|…", quote)]
    parts = [part for part in parts if len(part.split()) >= 2]
    if not parts or max(len(part.split()) for part in parts) < 3 and len(parts) < 2:
        return ""
    haystack = f" {source} "
    return quote if all(f" {part} " in haystack for part in parts) else ""


def rate(claimed: object, quote: str) -> str:
    """high: the quote is real and the model was sure. medium: the quote is real. low: no real quote, or the model was unsure."""
    claimed = str(claimed or "").casefold()
    if not quote or claimed == "low":
        return "low"
    return "high" if claimed == "high" else "medium"
