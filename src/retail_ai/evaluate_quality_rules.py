"""Test the rule finder. Read-only: damaged data exists only inside the queries.

    python -m retail_ai.evaluate_quality_rules --out evals/results/<name>.json

1. Hidden rules: does it find the pipeline's own cleaning rules again in the raw data, which was never cleaned?
2. False alarms: rules learned before July 2011 are checked on every later day, unchanged.
3. Planted problems: every later day is damaged in one way at a time. A day counts as caught if a new rule alarms.

It reads the raw table, so it uses your own login, not the web app's.
"""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

from retail_ai.clients import DatabricksWarehouse, workspace_client
from retail_ai.quality_rules import Table, check, found_here, quote, suggest
from retail_ai.track import save_report
from retail_platform.silver import SERVICE_CODES, TEST_CODE_PATTERN

TEST_FROM = "2011-07-01"
SERVICE = f"stock_code IN ({', '.join(quote(c) for c in SERVICE_CODES)})"
# The same steps as retail_platform/silver.py, as SQL: calculated columns, line types and quarantine.
KIND = (f"CASE WHEN {SERVICE} THEN 'service_charge' WHEN invoice LIKE 'C%' THEN 'cancellation' "
        "WHEN quantity < 0 THEN 'stock_adjustment' WHEN unit_price = 0 THEN 'zero_price' ELSE 'sale' END")
QUARANTINE = (f"(quantity IS NULL OR unit_price IS NULL OR invoice_ts IS NULL OR invoice IS NULL OR stock_code IS NULL "
              f"OR NOT invoice RLIKE '^C?[0-9]{{6}}$' OR stock_code RLIKE '{TEST_CODE_PATTERN}' OR unit_price < 0 "
              f"OR quantity = 0 OR (invoice LIKE 'C%' AND quantity > 0) "
              f"OR (invoice LIKE 'C%' AND NOT {SERVICE} AND unit_price = 0))")
BASE = ("invoice", "stock_code", "description", "quantity", "unit_price", "invoice_ts", "customer_id", "country")
FEW = "pmod(xxhash64(invoice, stock_code, quantity, unit_price, invoice_ts), 100) = 0"   # about 1% of lines
HALF = "pmod(xxhash64(invoice), 2) = 0"

# name: (lines affected, {column: new value})
PROBLEMS = {
    "Customer numbers missing on all lines": ("true", {"customer_id": "NULL"}),
    "Customer numbers missing on half of the invoices": (HALF, {"customer_id": "NULL"}),
    "Customer number missing on 1% of lines": (FEW, {"customer_id": "NULL"}),
    "Customer number cut to 4 digits on 1% of lines": (FEW, {"customer_id": "left(customer_id, 4)"}),
    "Wrong customer number on 1% of lines": (FEW, {"customer_id": "'12346'"}),
    "Country empty on 1% of lines": (FEW, {"country": "NULL"}),
    "Country misspelled on 1% of lines": (FEW, {"country": "'Untied Kingdom'"}),
    "Country misspelled on all lines": ("true", {"country": "concat(country, ' x')"}),
    "Description missing on 1% of lines": (FEW, {"description": "NULL"}),
    "Minus sign added to 1% of sales": (f"{FEW} AND line_type = 'sale'", {"quantity": "-quantity"}),
    "Cancellations lose their letter C": ("line_type = 'cancellation'", {"invoice": "substr(invoice, 2)"}),
    "Cancellations lose their minus sign": ("line_type = 'cancellation'", {"quantity": "abs(quantity)"}),
    "Price set to zero on 1% of sales": (f"{FEW} AND line_type = 'sale'", {"unit_price": "0"}),
    "All prices ten times too high": ("true", {"unit_price": "unit_price * 10"}),
    "All prices 100 times too high": ("true", {"unit_price": "unit_price * 100"}),
}


def damaged(source: str, where: str, change: dict[str, str]) -> str:
    """A query with the damage applied and the pipeline's calculated columns worked out again."""
    base = ", ".join(f"CASE WHEN {where} THEN {change[c]} ELSE {c} END AS {c}" if c in change else c for c in BASE)
    return (f"(SELECT *, quantity * unit_price AS line_value, to_date(invoice_ts) AS invoice_date, "
            f"date_format(invoice_ts, 'yyyy-MM') AS year_month, customer_id IS NOT NULL AS has_customer, "
            f"{KIND} AS line_type FROM (SELECT {base}, ({where}) AS _hit FROM {source}))")


def hidden_rules(warehouse, schema: str) -> dict:
    raw = (f"(SELECT invoice, upper(trim(stock_code)) AS stock_code, trim(description) AS description, "
           f"try_cast(quantity AS INT) AS quantity, try_cast(price AS DECIMAL(12,3)) AS unit_price, "
           f"try_to_timestamp(invoice_date, 'yyyy-MM-dd HH:mm:ss') AS invoice_ts, customer_id, trim(country) AS country "
           f"FROM {schema}.bronze_online_retail_ii)")
    report = suggest(warehouse, Table(damaged(raw, "false", {}), name="bronze"))
    found = {r.id: r for r in report.rules}
    wanted = {"Quantity, price and time are present": ["empty:quantity", "empty:unit_price", "empty:invoice_ts"],
              "Invoice and stock code are present": ["empty:invoice", "empty:stock_code"],
              "Invoice number format": ["format:invoice"],
              "Sales have a quantity above zero": ["sign:quantity:above"],
              "Sales and cancellations have a price above zero": ["sign:unit_price:above"],
              "Cancellations have a quantity below zero": ["sign:quantity:below"],
              "Service charges have no negative price": ["sign:unit_price:not_below"],
              "No test records": ["format:stock_code"],
              "No exact duplicates": ["duplicate:all"]}
    return {"rows": report.rows,
            "found": {name: {"found": all(i in found for i in ids),
                             "rules": [f"{found[i].text} Broken by {found[i].broken:,}." for i in ids if i in found]}
                      for name, ids in wanted.items()},
            "rejected": [{"rule": r.text, "broken": r.broken, "trial_alarms": r.trial_alarms} for r in report.rejected]}


def later_days(warehouse, schema: str) -> dict:
    silver = f"{schema}.silver_sales_lines"
    report = suggest(warehouse, Table(f"(SELECT * FROM {silver} WHERE invoice_date < DATE'{TEST_FROM}')"))
    new = [r for r in report.rules if found_here(r)]
    source = f"(SELECT * FROM {silver} WHERE invoice_date >= DATE'{TEST_FROM}')"
    alarms, days = check(warehouse, Table(source), report.rules)

    def run(item):
        name, (where, change) = item
        data = damaged(source, where, change)
        hits = warehouse.run(f"SELECT invoice_date, count_if({QUARANTINE}) FROM {data} WHERE _hit GROUP BY 1").rows
        # The pipeline takes quarantined lines out first, so the rules only see what is left.
        broken, _ = check(warehouse, Table(f"(SELECT * FROM {data} WHERE NOT coalesce({QUARANTINE}, false))"), new)
        hit = {row[0][:10] for row in hits}
        by_rule = {r.text: len({d.isoformat() for d in broken[r.id]} & hit) for r in new if broken[r.id]}
        caught = {d.isoformat() for r in new for d in broken[r.id] if d not in alarms[r.id]} & hit
        return name, {"days": len(hit), "caught_by_new_rules": len(caught),
                      "caught_by_pipeline_today": sum(row[1] > 0 for row in hits), "rules": by_rule}

    with ThreadPoolExecutor(3) as pool:
        planted = dict(pool.map(run, PROBLEMS.items()))
    return {"learned_from": f"{report.first} to {report.last}", "tested_days": len(days),
            "suggested": len(report.rules), "new": [r.text for r in new], "rejected": [r.text for r in report.rejected],
            "false_alarms": {r.text: {d.isoformat(): n for d, n in alarms[r.id].items()}
                             for r in report.rules if alarms[r.id]},
            "planted": planted}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--schema", default="workspace.retail")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    warehouse = DatabricksWarehouse(workspace_client())
    with ThreadPoolExecutor(2) as pool:
        hidden, later = pool.submit(hidden_rules, warehouse, args.schema), pool.submit(later_days, warehouse, args.schema)
        result = {"run_at": datetime.now(UTC).isoformat(timespec="seconds"),
                  "hidden": hidden.result(), "later": later.result()}
    text = json.dumps(result, indent=1, ensure_ascii=False, default=str)
    if args.out:
        save_report(result, args.out)
    print(text)


if __name__ == "__main__":
    main()
