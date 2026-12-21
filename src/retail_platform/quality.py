"""Data-quality checks that gate the pipeline.

A check returns a :class:`CheckResult`. ``severity="error"`` failures stop the
pipeline before the next layer is published; ``"warn"`` failures are logged.
"""

from __future__ import annotations

from dataclasses import dataclass

from pyspark.sql import DataFrame
from pyspark.sql import functions as F

from retail_platform import config


@dataclass(frozen=True)
class CheckResult:
    name: str
    passed: bool
    severity: str
    observed: str
    expected: str

    def line(self) -> str:
        status = "PASS" if self.passed else ("FAIL" if self.severity == "error" else "WARN")
        return f"check={self.name} status={status} observed={self.observed} expected={self.expected}"


class QualityGateError(Exception):
    def __init__(self, failures: list[CheckResult]):
        super().__init__("; ".join(f.line() for f in failures))
        self.failures = failures


def enforce(results: list[CheckResult]) -> None:
    failures = [r for r in results if not r.passed and r.severity == "error"]
    if failures:
        raise QualityGateError(failures)


def bronze_checks(bronze: DataFrame, expected_rows: int | None = config.SOURCE_PUBLISHED_ROWS) -> list[CheckResult]:
    stats = bronze.agg(F.count("*").alias("rows"),
                       F.countDistinct("_source_file").alias("files"),
                       F.sum(F.col("invoice").isNull().cast("int")).alias("null_invoice")).first()
    results = [CheckResult("bronze_has_rows", stats.rows > 0, "error", str(stats.rows), "> 0"),
               CheckResult("bronze_null_invoice", stats.null_invoice == 0, "error", str(stats.null_invoice), "0")]
    if expected_rows is not None:
        results.append(CheckResult("bronze_matches_published_count", stats.rows == expected_rows, "error",
                                   str(stats.rows), str(expected_rows)))
    return results


def silver_checks(bronze_rows: int, silver: DataFrame, quarantine: DataFrame, removed: DataFrame) -> list[CheckResult]:
    silver_rows, quarantine_rows, removed_rows = silver.count(), quarantine.count(), removed.count()
    accounted = silver_rows + quarantine_rows + removed_rows
    quarantine_pct = 100.0 * quarantine_rows / max(bronze_rows, 1)
    bad = silver.agg(
        F.sum((F.col("quantity").isNull() | F.col("unit_price").isNull() | F.col("invoice_ts").isNull())
              .cast("int")).alias("nulls"),
        F.sum(((F.col("line_type") == "sale") & ((F.col("quantity") <= 0) | (F.col("unit_price") <= 0)))
              .cast("int")).alias("bad_sales"),
        F.sum(((F.col("line_type") == "cancellation") & (F.col("quantity") >= 0)).cast("int")).alias("bad_cancels"),
    ).first()
    return [
        CheckResult("silver_reconciles_to_bronze", accounted == bronze_rows, "error",
                    f"silver {silver_rows} + quarantine {quarantine_rows} + removed {removed_rows} = {accounted}",
                    str(bronze_rows)),
        CheckResult("silver_no_null_typed_values", (bad.nulls or 0) == 0, "error", str(bad.nulls or 0), "0"),
        CheckResult("silver_sales_positive", (bad.bad_sales or 0) == 0, "error", str(bad.bad_sales or 0), "0"),
        CheckResult("silver_cancellations_negative", (bad.bad_cancels or 0) == 0, "error",
                    str(bad.bad_cancels or 0), "0"),
        CheckResult("silver_quarantine_rate", quarantine_pct <= 1.0, "warn", f"{quarantine_pct:.3f}%", "<= 1%"),
    ]


def gold_checks(silver: DataFrame, daily: DataFrame, monthly: DataFrame) -> list[CheckResult]:
    sale = F.col("line_type") == "sale"
    expected = silver.agg(F.sum(F.when(sale, F.col("line_value")).otherwise(0)).cast("decimal(18,3)").alias("gross"),
                          F.countDistinct(F.when(sale, F.col("invoice"))).alias("orders")).first()
    daily_gross = daily.agg(F.sum("gross_sales").alias("g")).first().g
    monthly_totals = monthly.agg(F.sum("gross_sales").alias("g"), F.sum("orders").alias("o")).first()
    net_ok = monthly.where(F.col("net_sales") != F.col("gross_sales") - F.col("cancelled_value")).count() == 0
    return [
        CheckResult("gold_daily_gross_equals_silver", daily_gross == expected.gross, "error",
                    str(daily_gross), str(expected.gross)),
        CheckResult("gold_monthly_gross_equals_silver", monthly_totals.g == expected.gross, "error",
                    str(monthly_totals.g), str(expected.gross)),
        CheckResult("gold_monthly_orders_equal_silver", monthly_totals.o == expected.orders, "error",
                    str(monthly_totals.o), str(expected.orders)),
        CheckResult("gold_net_equals_gross_minus_cancelled", net_ok, "error", str(net_ok), "True"),
    ]
