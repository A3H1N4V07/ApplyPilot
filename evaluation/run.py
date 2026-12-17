"""Scores the job-application extension on saved pages, with the real extension loaded in Chromium.

For every case it measures, per page of the form:
  found    expected questions that were detected (and had the right type, when the gold says so)
  options  expected dropdown choices that were read from the page
  filled   gold values that read back correctly after filling
  unopened menus the agent could not open
and how long scanning and filling took.

    python evaluation/run.py                 # all cases, table + results.json
    python evaluation/run.py native listbox  # some cases
    python evaluation/run.py --min 0.95      # exit 1 if any score is below 95%

No AI key is needed: this scores the browser layer. The planner is scored separately by the backend tests.
"""

import argparse
import base64
import json
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXTENSION = HERE.parent / "extension"
sys.path.insert(0, str(EXTENSION))
sys.path.insert(0, str(HERE))

from playwright.sync_api import sync_playwright  # noqa: E402

from cases import CASES, RESUME  # noqa: E402
from testserver import Server  # noqa: E402

HOST = "jobs.example-careers.test"
ATTACHMENT = {"name": RESUME["name"], "type": RESUME["type"], "base64": base64.b64encode(b"%PDF-1.4 evaluation").decode()}


def norm(value):
    if isinstance(value, list):
        return sorted(norm(v) for v in value)
    return " ".join(str(value).lower().split())


def same(expected, got) -> bool:
    if expected == "__resume__":
        return norm(got) == norm(RESUME["name"])
    return norm(expected) == norm(got)


def score_step(command, step, scan_error_ok=False):
    started = time.time()
    scanned = command("job_scan")
    scan_seconds = time.time() - started
    if "error" in scanned:
        total = len(step["fields"])
        return {"expected": total, "found": 0, "options": [0, sum(len(f.get("options", [])) for f in step["fields"].values())],
                "filled": 0, "unopened": 0, "scan_s": scan_seconds, "fill_s": 0, "missed": list(step["fields"]), "wrong": [], "error": scanned["error"]}, scanned
    by_question = {f["question"]: f for f in scanned["fields"]}
    missed, found, option_hits, option_total = [], 0, 0, 0
    for question, gold in step["fields"].items():
        field = by_question.get(question)
        wanted = gold.get("options", [])
        option_total += len(wanted)
        if field is None or (gold.get("type") and field["type"] != gold["type"]):
            missed.append(question)
        else:
            found += 1
        if field is not None:
            option_hits += sum(1 for o in wanted if o in (field.get("options") or []))
    answers = [{"id": by_question[q]["id"], "value": gold["value"]} for q, gold in step["fields"].items() if q in by_question]
    started = time.time()
    filled = command("job_fill", scan_id=scanned["scan_id"], attachment=ATTACHMENT, answers=answers)
    fill_seconds = time.time() - started
    read = {item["question"]: item["value"] for item in filled.get("read_back", [])}
    wrong = [q for q, gold in step["fields"].items() if q in by_question and not same(gold["value"], read.get(q, ""))]
    return {"expected": len(step["fields"]), "found": found, "options": [option_hits, option_total],
            "filled": len([q for q in step["fields"] if q in by_question]) - len(wrong), "unopened": len(scanned.get("unopened", [])),
            "scan_s": scan_seconds, "fill_s": fill_seconds, "missed": missed, "wrong": wrong, "error": filled.get("error", "")}, scanned


def run_case(context, command, server_url, case):
    page = command.page
    page.bring_to_front()
    opened = command("job_open", url=f"{server_url}/{case['name']}")
    if opened.get("status") != "opened":
        return {"case": case["name"], "error": str(opened), "steps": []}
    steps = []
    for index, step in enumerate(case["steps"]):
        result, scanned = score_step(command, step)
        steps.append(result)
        if index < len(case["steps"]) - 1:
            if not scanned.get("has_next"):
                result["error"] = result["error"] or "no Next button found"
                break
            command("job_next")
    return {"case": case["name"], "steps": steps}


def totals(rows):
    expected = sum(s["expected"] for r in rows for s in r["steps"])
    wanted = sum(len(step["fields"]) for r in rows for step in next(c for c in CASES if c["name"] == r["case"])["steps"]) if rows else 0
    options = [sum(s["options"][0] for r in rows for s in r["steps"]), sum(s["options"][1] for r in rows for s in r["steps"])]
    return {
        "fields": wanted, "found": sum(s["found"] for r in rows for s in r["steps"]),
        "options": options, "filled": sum(s["filled"] for r in rows for s in r["steps"]),
        "unopened": sum(s["unopened"] for r in rows for s in r["steps"]),
        "scan_s": round(sum(s["scan_s"] for r in rows for s in r["steps"]), 2), "fill_s": round(sum(s["fill_s"] for r in rows for s in r["steps"]), 2),
        "_expected_in_pages": expected,
    }


def ratio(hit, total):
    return 1.0 if total == 0 else hit / total


def table(rows, summary):
    out = [f"{'case':<11}{'found':>9}{'options':>10}{'filled':>9}{'unopened':>10}{'scan s':>8}{'fill s':>8}"]
    for row in rows:
        steps = row["steps"]
        want = sum(s["expected"] for s in steps)
        out.append(f"{row['case']:<11}{sum(s['found'] for s in steps):>5}/{want:<3}{sum(s['options'][0] for s in steps):>6}/{sum(s['options'][1] for s in steps):<3}"
                   f"{sum(s['filled'] for s in steps):>5}/{want:<3}{sum(s['unopened'] for s in steps):>10}{sum(s['scan_s'] for s in steps):>8.1f}{sum(s['fill_s'] for s in steps):>8.1f}")
        for step in steps:
            for problem, label in ((step["missed"], "missed"), (step["wrong"], "wrong value")):
                if problem:
                    out.append(f"    {label}: {', '.join(problem)}")
            if step["error"]:
                out.append(f"    error: {step['error']}")
        if row.get("error"):
            out.append(f"    error: {row['error']}")
    out.append("-" * 65)
    out.append(f"{'total':<11}{summary['found']:>5}/{summary['fields']:<3}{summary['options'][0]:>6}/{summary['options'][1]:<3}{summary['filled']:>5}/{summary['fields']:<3}{summary['unopened']:>10}{summary['scan_s']:>8.1f}{summary['fill_s']:>8.1f}")
    return "\n".join(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("cases", nargs="*", help="case names to run (default: all)")
    parser.add_argument("--min", type=float, default=1.0, help="exit 1 if found, options or filled drop below this share (default 1.0)")
    parser.add_argument("--json", default=str(HERE / "results.json"), help="where to write the results")
    args = parser.parse_args()
    chosen = [c for c in CASES if not args.cases or c["name"] in args.cases]
    if not chosen:
        sys.exit(f"No such case. Available: {', '.join(c['name'] for c in CASES)}")
    pages = {f"/{c['name']}": (HERE / "fixtures" / c["page"]).read_text() for c in chosen}
    server = Server(pages)
    rows = []
    with tempfile.TemporaryDirectory(prefix="applypilot-eval-") as profile, sync_playwright() as playwright:
        context = playwright.chromium.launch_persistent_context(
            profile, headless=True, channel="chromium",
            args=[f"--disable-extensions-except={EXTENSION}", f"--load-extension={EXTENSION}", *server.browser_args(HOST)])
        try:
            context.route("http://localhost:5173/**", lambda route: route.fulfill(status=200, content_type="text/html", body="<html><body>ApplyPilot</body></html>"))
            worker = context.service_workers[0] if context.service_workers else context.wait_for_event("serviceworker", timeout=10000)
            extension_id = worker.url.split("/")[2]
            page = context.new_page()
            page.goto("http://localhost:5173/")
            page.wait_for_function("document.documentElement.dataset.applypilotExtensionId")

            def command(action, **data):
                return page.evaluate("""([id, payload]) => new Promise(resolve => chrome.runtime.sendMessage(id, payload, response => resolve(response || {error: chrome.runtime.lastError?.message})))""",
                                     [extension_id, {"action": action, **data}])
            command.page = page
            for case in chosen:
                rows.append(run_case(context, command, f"https://{HOST}", case))
        finally:
            context.close()
            server.close()
    done = [r for r in rows if r["steps"]]
    summary = totals(done)
    print(table(rows, summary))
    Path(args.json).write_text(json.dumps({"cases": rows, "summary": summary}, indent=2))
    scores = {"found": ratio(summary["found"], summary["fields"]), "options": ratio(*summary["options"]), "filled": ratio(summary["filled"], summary["fields"])}
    print("scores: " + ", ".join(f"{k} {v:.0%}" for k, v in scores.items()))
    if len(done) < len(rows) or any(v < args.min for v in scores.values()):
        print(f"FAIL: a score is below {args.min:.0%} or a case did not run")
        sys.exit(1)


if __name__ == "__main__":
    main()
