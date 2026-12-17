"""A rule-based stand-in for the AI decision step, so the page-loop primitives can be scored without an AI key.

It has the same interface the AI step has: it sees a snapshot and the history, and returns one action or None.
"""


def norm(text) -> str:
    return " ".join(str(text).lower().split())


def rule_policy(goal: dict, snapshot: dict, history: list[dict]):
    items = snapshot.get("elements", [])
    wanted = norm(goal["value"])
    for item in items:
        if item.get("popup") and not item.get("disabled") and norm(item.get("name", "")) == wanted:
            return {"kind": "click", "ref": item["ref"]}
    for item in items:
        if item.get("popup") and not item.get("disabled") and wanted and wanted in norm(item.get("name", "")):
            return {"kind": "click", "ref": item["ref"]}
    target = next((item for item in items if item.get("target")), None)
    if target is None:
        return None
    tried = {(h["kind"], h.get("text", "")) for h in history}
    if ("click", "") not in tried:
        return {"kind": "click", "ref": target["ref"]}
    if ("press", "ArrowDown") not in tried:
        return {"kind": "press", "ref": target["ref"], "text": "ArrowDown"}
    return None
