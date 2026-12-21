"""Gold: business-ready KPI tables built only from silver.

Metric definitions (full contract: docs/BUSINESS_KPIS.md):

* Money columns keep the source precision (3 decimals) so totals reconcile exactly.
* gross_sales     Sum of line_value for ``sale`` lines (merchandise sold at a price > 0).
* cancelled_value Absolute value of ``cancellation`` lines, booked on the cancellation date.
* net_sales       gross_sales - cancelled_value.
* orders          Distinct invoices that contain at least one ``sale`` line.
* AOV             gross_sales / orders.
* Service charges, stock adjustments and zero-price lines are excluded from sales.

The dataset does not link a cancellation to its original invoice, so product
return rates compare units cancelled and units sold in the same month. The
gold table labels this ``attribution = 'same_month_approximation'``.
"""

from __future__ import annotations

from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F

# Product return-rate contract (monthly, per stock code)
RETURN_RATE_MIN_UNITS_SOLD = 100
RETURN_RATE_FLAG_PCT = 20


def _sales_parts(silver: DataFrame) -> DataFrame:
    is_sale = F.col("line_type") == "sale"
    is_cancel = F.col("line_type") == "cancellation"
    return (silver
            .withColumn("sale_value", F.when(is_sale, F.col("line_value")).otherwise(F.lit(0)))
            .withColumn("cancelled_value", F.when(is_cancel, -F.col("line_value")).otherwise(F.lit(0)))
            .withColumn("units_sold", F.when(is_sale, F.col("quantity")).otherwise(F.lit(0)))
            .withColumn("units_cancelled", F.when(is_cancel, -F.col("quantity")).otherwise(F.lit(0)))
            .withColumn("sale_invoice", F.when(is_sale, F.col("invoice")))
            .withColumn("sale_customer", F.when(is_sale & F.col("has_customer"), F.col("customer_id"))))


def daily_sales(silver: DataFrame) -> DataFrame:
    """Grain: one row per invoice_date x country."""
    return (_sales_parts(silver)
            .groupBy("invoice_date", "country")
            .agg(F.sum("sale_value").cast("decimal(18,3)").alias("gross_sales"),
                 F.sum("cancelled_value").cast("decimal(18,3)").alias("cancelled_value"),
                 (F.sum("sale_value") - F.sum("cancelled_value")).cast("decimal(18,3)").alias("net_sales"),
                 F.sum("units_sold").cast("long").alias("units_sold"),
                 F.sum("units_cancelled").cast("long").alias("units_cancelled"),
                 F.countDistinct("sale_invoice").alias("orders"),
                 F.countDistinct("sale_customer").alias("customers")))


def monthly_kpis(silver: DataFrame) -> DataFrame:
    """Grain: one row per year_month (all countries)."""
    parts = _sales_parts(silver)
    first_purchase = (parts.where(F.col("sale_customer").isNotNull())
                      .groupBy("sale_customer").agg(F.min("year_month").alias("first_month")))
    new_customers = (first_purchase.groupBy(F.col("first_month").alias("year_month"))
                     .agg(F.count("*").alias("new_customers")))
    monthly = (parts.groupBy("year_month")
               .agg(F.sum("sale_value").cast("decimal(18,3)").alias("gross_sales"),
                    F.sum("cancelled_value").cast("decimal(18,3)").alias("cancelled_value"),
                    (F.sum("sale_value") - F.sum("cancelled_value")).cast("decimal(18,3)").alias("net_sales"),
                    F.sum("units_sold").cast("long").alias("units_sold"),
                    F.sum("units_cancelled").cast("long").alias("units_cancelled"),
                    F.countDistinct("sale_invoice").alias("orders"),
                    F.countDistinct("sale_customer").alias("active_customers"))
               .join(new_customers, "year_month", "left")
               .fillna({"new_customers": 0}))
    ordered = Window.orderBy("year_month")
    # A month the data does not cover end to end (e.g. Dec 2011 ends on the 9th) must not be read as a drop.
    bounds = silver.agg(F.min("invoice_date").alias("data_start"), F.max("invoice_date").alias("data_end"))
    monthly = (monthly.crossJoin(bounds)
               .withColumn("is_partial_month",
                           ((F.col("year_month") == F.date_format("data_start", "yyyy-MM"))
                            & (F.dayofmonth("data_start") > 1))
                           | ((F.col("year_month") == F.date_format("data_end", "yyyy-MM"))
                              & (F.col("data_end") < F.last_day("data_end"))))
               .drop("data_start", "data_end"))
    return (monthly
            .withColumn("average_order_value",
                        F.round(F.col("gross_sales") / F.nullif(F.col("orders"), F.lit(0)), 2))
            .withColumn("unit_cancellation_rate_pct",
                        F.round(100.0 * F.col("units_cancelled") / F.nullif(F.col("units_sold"), F.lit(0)), 2))
            .withColumn("net_sales_prev_month", F.lag("net_sales").over(ordered))
            .withColumn("net_sales_mom_pct",
                        F.round(100.0 * (F.col("net_sales") - F.col("net_sales_prev_month"))
                                / F.nullif(F.col("net_sales_prev_month"), F.lit(0)), 2))
            .orderBy("year_month"))


def product_return_rates(silver: DataFrame) -> DataFrame:
    """Grain: one row per year_month x stock_code with at least one unit sold."""
    parts = _sales_parts(silver).where(F.col("line_type").isin("sale", "cancellation"))
    per_product = (parts.groupBy("year_month", "stock_code")
                   .agg(F.max(F.when(F.col("line_type") == "sale", F.col("description"))).alias("description"),
                        F.sum("units_sold").cast("long").alias("units_sold"),
                        F.sum("units_cancelled").cast("long").alias("units_cancelled"))
                   .where(F.col("units_sold") > 0))
    rate = 100.0 * F.col("units_cancelled") / F.col("units_sold")
    high_in_month = Window.partitionBy("year_month", "is_high_return").orderBy(F.desc("return_rate_pct"), "stock_code")
    return (per_product
            .withColumn("return_rate_pct", F.round(rate, 2))
            .withColumn("is_high_return",
                        (F.col("units_sold") >= RETURN_RATE_MIN_UNITS_SOLD)
                        & (F.col("units_cancelled") * 100 >= F.col("units_sold") * RETURN_RATE_FLAG_PCT))
            .withColumn("rank_in_month", F.when(F.col("is_high_return"), F.row_number().over(high_in_month)))
            .withColumn("attribution", F.lit("same_month_approximation"))
            .select("year_month", "stock_code", "description", "units_sold", "units_cancelled",
                    "return_rate_pct", "is_high_return", "rank_in_month", "attribution")
            .orderBy("year_month", F.asc_nulls_last("rank_in_month"), "stock_code"))


def customer_cohorts(silver: DataFrame) -> DataFrame:
    """Grain: cohort_month x months_since_first_purchase (identified customers only)."""
    purchases = (silver.where((F.col("line_type") == "sale") & F.col("has_customer"))
                 .select("customer_id", "year_month").distinct()
                 .withColumn("month_start", F.to_date(F.concat("year_month", F.lit("-01")))))
    first = purchases.groupBy("customer_id").agg(F.min("month_start").alias("cohort_start"))
    activity = (purchases.join(first, "customer_id")
                .withColumn("months_since_first", F.months_between("month_start", "cohort_start").cast("int")))
    cohort_size = first.groupBy("cohort_start").agg(F.count("*").alias("cohort_customers"))
    return (activity.groupBy("cohort_start", "months_since_first")
            .agg(F.countDistinct("customer_id").alias("active_customers"))
            .join(cohort_size, "cohort_start")
            .withColumn("retention_pct", F.round(100.0 * F.col("active_customers") / F.col("cohort_customers"), 2))
            .withColumn("cohort_month", F.date_format("cohort_start", "yyyy-MM"))
            .select("cohort_month", "months_since_first", "cohort_customers", "active_customers", "retention_pct")
            .orderBy("cohort_month", "months_since_first"))
