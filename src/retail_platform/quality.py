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


MAX_EMPTY_CUSTOMER_SHARE = 0.90  # the highest day so far was 87.5%, on 2011-08-30


def silver_warnings(silver: DataFrame) -> list[CheckResult]:
    """Checks approved from the Suggested checks page (docs/SUGGESTED_CHECKS.md). They warn and never stop a load."""
    def count(condition):
        return F.sum(F.coalesce(condition, F.lit(False)).cast("int"))

    def differing(column: str):
        """More than one value in the group; an empty value next to a filled one counts as different."""
        return F.countDistinct(column) + F.max(F.col(column).isNull().cast("int")) > 1

    kind = F.col("line_type")
    # Lines, then invoices, then days, in one pass: Databricks serverless cannot cache, so every pass costs time.
    found = (silver.groupBy("invoice_date", "invoice")
             .agg(count(kind.isin("sale", "cancellation") & F.col("description").isNull()).alias("description"),
                  count(F.col("country").isNull()).alias("country"),
                  count(~F.col("customer_id").rlike(r"^[0-9]{5}$")).alias("customer_format"),
                  count(kind.isin("stock_adjustment", "zero_price") & (F.col("unit_price") != 0)).alias("priced"),
                  differing("customer_id").cast("int").alias("customers"),
                  differing("country").cast("int").alias("countries"),
                  count(F.col("customer_id").isNull()).alias("empty"), F.count("*").alias("lines"))
             .groupBy("invoice_date")
             .agg(*(F.sum(c).alias(c) for c in ("description", "country", "customer_format", "priced", "customers",
                                                "countries", "empty", "lines")))
             .agg(*(F.sum(c).alias(c) for c in ("description", "country", "customer_format", "priced", "customers",
                                                "countries")),
                  count(F.col("empty") > MAX_EMPTY_CUSTOMER_SHARE * F.col("lines")).alias("days")).first())
    customers = (silver.where(F.col("customer_id").isNotNull()).groupBy("invoice_date", "customer_id")
                 .agg(differing("country").alias("countries")).agg(count(F.col("countries")).alias("countries")).first())
    results = [("silver_description_filled", found.description, "lines"),
               ("silver_country_filled", found.country, "lines"),
               ("silver_customer_id_five_digits", found.customer_format, "lines"),
               ("silver_unsold_lines_have_no_price", found.priced, "lines"),
               ("silver_one_customer_per_invoice", found.customers, "invoices"),
               ("silver_one_country_per_invoice", found.countries, "invoices"),
               ("silver_one_country_per_customer_day", customers.countries, "customers"),
               ("silver_customer_id_mostly_filled", found.days, "days")]
    return [CheckResult(name, not bad, "warn", f"{bad or 0} {what}", "0") for name, bad, what in results]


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
