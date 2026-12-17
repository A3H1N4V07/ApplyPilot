"""Scores answer-memory retrieval on labelled questions.

    python evaluation/rag_eval.py            # keyword search only, no AI key needed
    python evaluation/rag_eval.py --embed    # also meaning-only and hybrid (needs LLM_API_KEY and EMBED_MODEL)

For each kind of query it reports how often the right past question was the top result (hit@1), among the top
three (hit@3), and the mean reciprocal rank (MRR). For unanswerable questions it reports how often something was
offered anyway (false offers: lower is better).

The "hard" queries are paraphrases that share almost no words with the stored question. Keyword search cannot be
expected to solve them; that is what embeddings are for. This script does not pretend otherwise: without --embed it
prints only the keyword numbers.
"""

import argparse
import asyncio
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "backend"))
sys.path.insert(0, str(HERE))

from rag_cases import MEMORY, QUERIES  # noqa: E402

from app import config, llm, memory  # noqa: E402

IDS = list(MEMORY)
QUESTIONS = [MEMORY[i] for i in IDS]
KINDS = ("same", "light", "hard", "none")


def search(mode, query, vectors, query_vector, min_similarity):
    if mode == "keywords":
        ranked = memory.rank(query, QUESTIONS, None, None, min_similarity)
    elif mode == "meaning":
        ranked = memory.rank(query, QUESTIONS, vectors, query_vector, min_similarity, min_keyword_overlap=2.0)   # overlap above 1 turns keywords off
    else:
        ranked = memory.rank(query, QUESTIONS, vectors, query_vector, min_similarity)
    return [IDS[i] for i, _, _ in ranked][:3]


def score(mode, vectors=None, query_vectors=None, min_similarity=0.7):
    rows = {kind: [] for kind in KINDS}
    for number, (query, gold, kind) in enumerate(QUERIES):
        found = search(mode, query, vectors, query_vectors[number] if query_vectors else None, min_similarity)
        if gold is None:
            rows[kind].append(1.0 if found else 0.0)   # a false offer
        else:
            rows[kind].append((1.0 if found[:1] == [gold] else 0.0, 1.0 if gold in found else 0.0, 1.0 / (found.index(gold) + 1) if gold in found else 0.0))
    out = {}
    for kind, items in rows.items():
        if kind == "none":
            out[kind] = {"n": len(items), "false_offers": sum(items) / len(items)}
        else:
            n = len(items)
            out[kind] = {"n": n, "hit@1": sum(i[0] for i in items) / n, "hit@3": sum(i[1] for i in items) / n, "mrr": sum(i[2] for i in items) / n}
    return out


def table(results):
    lines = [f"{'mode':<10}{'kind':<7}{'n':>3}{'hit@1':>8}{'hit@3':>8}{'MRR':>7}{'false offers':>14}"]
    for mode, by_kind in results.items():
        for kind in KINDS:
            r = by_kind[kind]
            if kind == "none":
                lines.append(f"{mode:<10}{kind:<7}{r['n']:>3}{'':>8}{'':>8}{'':>7}{r['false_offers']:>14.0%}")
            else:
                lines.append(f"{mode:<10}{kind:<7}{r['n']:>3}{r['hit@1']:>8.0%}{r['hit@3']:>8.0%}{r['mrr']:>7.2f}{'':>14}")
        lines.append("")
    return "\n".join(lines)


async def embed_everything():
    vectors = await llm.embed(QUESTIONS)
    queries = await llm.embed([q for q, _, _ in QUERIES])
    return vectors, queries


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--embed", action="store_true", help="also score meaning-only and hybrid search with the configured embedding model")
    parser.add_argument("--json", default=str(HERE / "rag_results.json"))
    parser.add_argument("--no-gate", action="store_true", help="never exit 1")
    args = parser.parse_args()
    results = {"keywords": score("keywords")}
    if args.embed:
        if not config.embed_configured():
            sys.exit("--embed needs LLM_API_KEY and EMBED_MODEL in the environment.")
        vectors, query_vectors = asyncio.run(embed_everything())
        floor = config.memory_min_similarity()
        results["meaning"] = score("meaning", vectors, query_vectors, floor)
        results["hybrid"] = score("hybrid", vectors, query_vectors, floor)
        print(f"embedding model: {config.embed_model()}, minimum similarity {floor}\n")
    print(table(results))
    Path(args.json).write_text(json.dumps(results, indent=2))
    k = results["keywords"]
    failures = []
    if k["same"]["hit@1"] < 1.0:
        failures.append("keywords must find identical questions")
    if k["light"]["hit@3"] < 0.8:
        failures.append("keywords must find at least 80% of lightly reworded questions in the top 3")
    if k["none"]["false_offers"] > 0:
        failures.append("nothing may be offered for unanswerable questions")
    if args.embed and results["hybrid"]["none"]["false_offers"] > 0.25:
        failures.append("hybrid search offers too many wrong answers: raise MEMORY_MIN_SIMILARITY")
    for failure in failures:
        print("FAIL:", failure)
    if failures and not args.no_gate:
        sys.exit(1)


if __name__ == "__main__":
    main()
