"""Score the assistant against questions with known answers.

    python -m retail_ai.evaluate --split test --out evals/results/<name>.json

Expected figures come from reference SQL run on the same warehouse, not from numbers typed by hand.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from statistics import median

from retail_ai.clients import DEFAULT_MODEL, DatabricksChat, DatabricksWarehouse, workspace_client
from retail_ai.engine import Answer, SalesAssistant

CASES = Path(__file__).resolve().parents[2] / "evals" / "analytics_cases.json"


def _same(expected, actual) -> bool:
    if isinstance(expected, (int, float)) and isinstance(actual, (int, float)):
        return abs(expected - actual) <= max(0.0051, abs(expected) * 1e-6)
    return str(expected).strip().lower() == str(actual).strip().lower()


def matches(expected: list[list], actual: list[list], mode: str) -> bool:
    if mode == "values":
        cells = [cell for row in actual for cell in row]
        return all(any(_same(value, cell) for cell in cells) for row in expected for value in row)
    if len(expected) != len(actual):
        return False
    left = list(actual)
    for row in expected:
        hit = next((r for r in left if all(any(_same(value, cell) for cell in r) for value in row)), None)
        if hit is None:
            return False
        left.remove(hit)
    return True


def score(case: dict, answer: Answer, reference: list[list] | None) -> tuple[bool, str]:
    accepted = {"unsupported": {"unsupported", "blocked"}}.get(case["expect"], {case["expect"]})
    if answer.status not in accepted:
        return False, f"expected {case['expect']}, got {answer.status}"
    if case["expect"] != "answered":
        return True, ""
    if not matches(reference or [], answer.rows, case["match"]):
        return False, f"wrong result: expected {str(reference)[:200]}, got {str(answer.rows)[:200]}"
    if case.get("must_warn_partial") and not any("incomplete" in w for w in answer.warnings):
        return False, "missing the incomplete-month warning"
    return True, ""


def run(split: str, model: str, workers: int = 4) -> dict:
    client = workspace_client()
    warehouse = DatabricksWarehouse(client)
    assistant = SalesAssistant(DatabricksChat(client, model), warehouse)
    cases = [c for c in json.loads(CASES.read_text(encoding="utf-8"))["cases"] if c["split"] == split]
    warehouse.run("SELECT 1")  # start the warehouse first, so its start-up is not counted as answer time

    def one(case: dict) -> dict:
        reference = None
        if "reference_sql" in case:
            sql = case["reference_sql"].replace("FROM gold_", "FROM workspace.retail.gold_")
            reference = warehouse.run(sql).rows
        answer = assistant.ask(case["question"])
        passed, reason = score(case, answer, reference)
        return {"id": case["id"], "question": case["question"], "expect": case["expect"], "passed": passed,
                "reason": reason, "status": answer.status, "text": answer.text, "sql": answer.sql,
                "summary_checked": answer.summary_checked, "seconds": answer.seconds, "tokens": answer.tokens,
                "attempts": answer.attempts}

    with ThreadPoolExecutor(workers) as pool:
        results = list(pool.map(one, cases))
    seconds = sorted(r["seconds"] for r in results)
    by_kind = Counter((r["expect"], r["passed"]) for r in results)
    return {"at": datetime.now(UTC).isoformat(timespec="seconds"), "split": split, "model": model,
            "passed": sum(r["passed"] for r in results), "total": len(results),
            "by_expected": {k: f"{by_kind[k, True]}/{by_kind[k, True] + by_kind[k, False]}"
                            for k in sorted({r["expect"] for r in results})},
            "summaries_verified": f"{sum(r['summary_checked'] for r in results)}/"
                                  f"{sum(r['status'] == 'answered' for r in results)}",
            "median_seconds": median(seconds), "max_seconds": seconds[-1], "tokens": sum(r["tokens"] for r in results),
            "results": results}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--split", choices=["dev", "test", "test2"], default="dev")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    report = run(args.split, args.model, args.workers)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "results"}, ensure_ascii=False))
    for r in report["results"]:
        if not r["passed"]:
            print(f"FAIL {r['id']} {r['question']!r}: {r['reason']}\n     sql: {' '.join((r['sql'] or '').split())[:300]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
