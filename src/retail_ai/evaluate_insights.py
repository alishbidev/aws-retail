"""Score the sales-drop explanations.

    python -m retail_ai.evaluate_insights planted --out evals/results/<name>.json
    python -m retail_ai.evaluate_insights wording --split test --out evals/results/<name>.json

planted: a real week is copied to the week after it and one known change is made to the copy, so the true cause and
         its exact size are known. Checks the calculations. Tables are not touched: the change is made in the query.
wording: the model describes real drops. Reports how often its text passes the checks, and end-to-end time.
"""

from __future__ import annotations

import argparse
import json
import time
from datetime import UTC, date, datetime
from pathlib import Path

from retail_ai.clients import DEFAULT_MODEL, DatabricksChat, DatabricksWarehouse, workspace_client
from retail_ai.insights import analyse, list_drops, month, previous, week, year_earlier
from retail_ai.narrate import tell

CASES = Path(__file__).resolve().parents[2] / "evals" / "planted_drops.json"
SILVER = "workspace.retail.silver_sales_lines"
COLUMNS = "invoice, stock_code, description, country, invoice_date, line_type, line_value"


def planted_source(case: dict) -> str:
    """The copied week, changed. ``keep`` drops rows, ``value`` rewrites line_value, ``extra`` adds rows."""
    start = case["week"]
    rows = f"SELECT {COLUMNS} FROM {SILVER} WHERE invoice_date BETWEEN DATE'{start}' AND DATE'{start}' + INTERVAL 6 DAYS"
    copied = "invoice, stock_code, description, country, invoice_date + INTERVAL 7 DAYS AS invoice_date"
    value, keep = case.get("value", "line_value"), case.get("keep", "TRUE")
    source = (f"{rows} UNION ALL SELECT {copied}, line_type, CAST({value} AS DECIMAL(18,3)) AS line_value "
              f"FROM ({rows}) WHERE {keep}")
    if extra := case.get("extra"):
        source += (f" UNION ALL SELECT {copied}, '{extra['line_type']}' AS line_type, {extra['line_type_value']} "
                   f"FROM ({rows}) WHERE {extra['where']}")
    return f"({source})"


def run_planted(warehouse) -> dict:
    results = []
    for case in json.loads(CASES.read_text(encoding="utf-8")):
        first = date.fromisoformat(case["week"])
        baseline = week(first)
        current = week(date.fromordinal(first.toordinal() + 7))
        found = analyse(warehouse, current, baseline, source=planted_source(case))
        size = warehouse.run(f"SELECT {case['size']} FROM {SILVER} WHERE line_type IN ('sale', 'cancellation') "
                             f"AND {baseline.where()}").rows[0][0] or 0.0
        got = {"driver": found.main_driver, "country": found.main_country and found.main_country.name,
               "product": found.main_product and found.main_product.code, "one_large_order": found.one_large_order}
        wrong = [k for k, v in case["expect"].items() if got[k] != v]
        if abs(found.change - size) > 0.05:
            wrong.append("size")
        results.append({"id": case["id"], "what": case["what"], "passed": not wrong, "wrong": wrong,
                        "expected": case["expect"], "found": got, "true_change": round(size, 2),
                        "found_change": round(found.change, 2),
                        "drivers": {k: round(v, 2) for k, v in found.drivers.items()}})
    return {"kind": "planted", "passed": f"{sum(r['passed'] for r in results)}/{len(results)}", "results": results}


def run_wording(warehouse, model, split: str) -> dict:
    weeks, months = (sorted((p for p, _, _ in list_drops(warehouse, by)), key=lambda p: p.start) for by in ("week", "month"))
    dev = [*weeks[::5], *months[::5]]
    periods = [p for p in [*weeks, *months] if (p in dev) == (split == "dev")]
    compare = previous
    if split == "year":  # a second unseen set: periods that fell against the same period one year earlier
        compare, periods = year_earlier, []
        every = [week(date.fromordinal(date(2010, 12, 6).toordinal() + 7 * n)) for n in range(52)]
        every += [month(2010, 12), *(month(2011, n) for n in range(1, 12))]
        for period in every:
            now, then = warehouse.run(
                f"SELECT SUM(CASE WHEN {period.where()} THEN net_sales END), SUM(CASE WHEN {year_earlier(period).where()} "
                "THEN net_sales END) FROM workspace.retail.gold_daily_sales").rows[0]
            if now and then and now < then:
                periods.append(period)
    results = []
    for period in periods:
        started = time.monotonic()
        story = tell(analyse(warehouse, period, compare(period)), model)
        results.append({"period": period.label, "worded": bool(story.summary), "rejected": story.rejected,
                        "headline": story.headline, "summary": story.summary, "ideas": story.ideas, "facts": story.facts,
                        "seconds": round(time.monotonic() - started, 2), "tokens": story.tokens})
    times = sorted(r["seconds"] for r in results)
    return {"kind": "wording", "split": split, "model": model.name, "drops": len(results),
            "accepted_first_time": sum(r["worded"] and not r["rejected"] for r in results),
            "accepted_after_retry": sum(r["worded"] and bool(r["rejected"]) for r in results),
            "facts_only": sum(not r["worded"] for r in results), "median_seconds": times[len(times) // 2],
            "p95_seconds": times[-(-95 * len(times) // 100) - 1], "tokens": sum(r["tokens"] for r in results),
            "results": results}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("what", choices=["planted", "wording"])
    parser.add_argument("--split", choices=["dev", "test", "year"], default="dev")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    client = workspace_client()
    warehouse = DatabricksWarehouse(client)
    report = run_planted(warehouse) if args.what == "planted" else run_wording(
        warehouse, DatabricksChat(client, args.model), args.split)
    report = {"at": datetime.now(UTC).isoformat(timespec="seconds"), **report}
    if args.out:
        args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "results"}))
    for r in report["results"]:
        if args.what == "planted":
            print("ok  " if r["passed"] else "FAIL", r["id"], r["wrong"], r["found"], r["true_change"], r["drivers"])
        else:
            print(f"\n[{r['period']}] {r['seconds']} s {r['rejected'] or ''}")
            print("  " + "\n  ".join([r["headline"], r["summary"], str(r["ideas"])]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
