"""Score the unusual-day detector on problems planted in the second year. Its settings were chosen on the first.

    python -m retail_ai.evaluate_unusual_days --out evals/results/<name>.json

Every second-year day that is not already flagged gets each problem in turn, one day at a time, in memory only.
Days flagged without any planting are listed as well: each is either a real oddity or a false alarm.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path

from retail_ai.clients import DatabricksWarehouse, workspace_client
from retail_ai.unusual_days import SENSITIVITY, Day, add_details, load_days, watch

TEST_FROM = date(2010, 12, 1)


def _scale(sales: float = 1.0, orders: float = 1.0):
    return lambda day, normal: replace(day, sales=day.sales * sales, orders=round(day.orders * orders))


def _cancel(share: float):
    return lambda day, normal: replace(day, cancelled=day.cancelled + share * normal.expected)


PROBLEMS = {
    "Day loaded twice (sales and orders doubled)": _scale(2, 2),
    "Day loaded three times": _scale(3, 3),
    "Half of the orders missing": _scale(0.5, 0.5),
    "Two thirds of the orders missing": _scale(1 / 3, 1 / 3),
    "90% of the orders missing": _scale(0.1, 0.1),
    "All prices halved": _scale(0.5, 1),
    "Prices ten times too high": _scale(10, 1),
    "Cancellations worth half a normal day": _cancel(0.5),
    "Cancellations worth 20% of a normal day": _cancel(0.2),
}


def score(days: list[Day], sensitivity: float) -> dict:
    clean = watch(days, sensitivity)
    flagged = {f.start for f in clean.findings}
    test = [(i, day) for i, day in enumerate(clean.days) if day.date >= TEST_FROM and day.date not in flagged]
    caught = {name: 0 for name in PROBLEMS}
    removed = eligible = 0
    for i, day in test:
        history = clean.days[max(0, i - 130):i]  # more than the detector looks back
        for name, change in PROBLEMS.items():
            broken = watch([*history, change(day, clean.normal["sales"][day.date])], sensitivity)
            caught[name] += any(f.start == day.date for f in broken.findings)
        if i + 1 < len(clean.days):
            eligible += 1
            without = watch([*history, clean.days[i + 1]], sensitivity)
            removed += any(f.kind == "closed" and f.start <= day.date <= f.end for f in without.findings)
    new = [f for f in clean.findings if f.start >= TEST_FROM]
    return {"days_tested": len(test), "caught_pct": {name: round(100 * n / len(test), 1) for name, n in caught.items()}
            | {"Day missing completely": round(100 * removed / eligible, 1)},
            "flagged_without_planting": len({f.start for f in new if f.kind != "closed"}),
            "closed_periods": sum(f.kind == "closed" for f in new)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    warehouse = DatabricksWarehouse(workspace_client())
    days = load_days(warehouse)
    found = [f for f in watch(days).findings if f.start >= TEST_FROM]
    add_details(warehouse, found)
    report = {"at": datetime.now(UTC).isoformat(timespec="seconds"), "test_from": TEST_FROM.isoformat(),
              "by_sensitivity": {name: score(days, value) for name, value in SENSITIVITY.items()},
              "flagged_days": [{"date": f.start.isoformat(), "until": f.end and f.end.isoformat(), "kind": f.kind,
                                "text": f.text, "detail": f.detail} for f in found]}
    if args.out:
        args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
