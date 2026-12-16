"""Run a small synthetic evaluation against demo mode or a configured API provider."""

import argparse
import json
import os
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402


def score(case, answer, resume):
    text = answer.get("answer", "")
    excerpts = answer.get("evidence", [])
    exact_evidence = bool(excerpts) and all(
        isinstance(e, str) and e.strip() and e in resume for e in excerpts
    )
    if case["expected"] == "unknown":
        passed = answer.get("needs_input") is True and not text.strip()
    else:
        folded = text.casefold()
        passed = (
            bool(text.strip())
            and exact_evidence
            and all(term.casefold() in folded for term in case["required_terms"])
        )
    return {
        "passed": passed,
        "exact_evidence_present": exact_evidence,
        "needs_input": answer.get("needs_input"),
        "answer": text,
        "evidence": excerpts,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["demo", "provider"], default="demo")
    parser.add_argument(
        "--limit", type=int, default=12, help="Number of synthetic cases to run, 1–12"
    )
    parser.add_argument("--output", type=Path, help="Write JSON report at this path")
    args = parser.parse_args()
    if not 1 <= args.limit <= 12:
        parser.error("--limit must be between 1 and 12")
    if args.mode == "demo":
        os.environ["LLM_MODE"] = "demo"
    elif os.environ.get("LLM_MODE") != "openai_compatible" or not all(
        os.environ.get(k) for k in ("LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL")
    ):
        parser.error(
            "Provider mode requires LLM_MODE=openai_compatible, LLM_BASE_URL, LLM_API_KEY, and LLM_MODEL"
        )
    dataset = json.loads(
        (Path(__file__).parent / "dataset.json").read_text(encoding="utf-8")
    )
    resume = dataset["resume"]
    cases = dataset["cases"][: args.limit]
    results = []
    with TestClient(app) as client:
        for case in cases:
            start = time.perf_counter()
            try:
                response = client.post(
                    "/v1/answers",
                    json={
                        "resume": resume,
                        "questions": [case["question"]],
                        "consent_to_cloud": args.mode == "provider",
                    },
                )
                response.raise_for_status()
                item = response.json()["answers"][0]
                result = score(case, item, resume)
                result["error"] = None
            except Exception as exc:
                result = {"passed": False, "error": type(exc).__name__}
            result.update(
                {
                    "id": case["id"],
                    "expected": case["expected"],
                    "latency_ms": round((time.perf_counter() - start) * 1000, 2),
                }
            )
            results.append(result)
    supported = [x for x in results if x["expected"] == "supported"]
    unknown = [x for x in results if x["expected"] == "unknown"]
    report = {
        "dataset_version": dataset["version"],
        "run_at_utc": datetime.now(timezone.utc).isoformat(),
        "mode": args.mode,
        "model": os.getenv("LLM_MODEL")
        if args.mode == "provider"
        else "deterministic demo",
        "cases": len(results),
        "passed": sum(x["passed"] for x in results),
        "supported_passed": sum(x["passed"] for x in supported),
        "supported_total": len(supported),
        "unknown_passed": sum(x["passed"] for x in unknown),
        "unknown_total": len(unknown),
        "errors": sum(x["error"] is not None for x in results),
        "median_latency_ms": round(
            statistics.median(x["latency_ms"] for x in results), 2
        ),
        "results": results,
        "limitations": "Synthetic smoke test. Keyword and exact-quote checks are not semantic correctness or hallucination guarantees. Small dataset; no real submissions or provider reliability claims.",
    }
    serialized = json.dumps(report, indent=2, ensure_ascii=False)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(serialized + "\n", encoding="utf-8")
        print(f"Saved report to {args.output}")
    print(
        f"{report['passed']}/{report['cases']} passed; supported: {report['supported_passed']}/{report['supported_total']}; unknown: {report['unknown_passed']}/{report['unknown_total']}; errors: {report['errors']}"
    )
    print(report["limitations"])


if __name__ == "__main__":
    main()
