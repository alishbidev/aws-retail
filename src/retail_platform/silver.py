"""Silver: typed, de-duplicated, classified sales lines plus a quarantine.

Every bronze row ends in exactly one place, which makes the layer reconcilable:

    bronze rows = silver rows + quarantine rows + overlap rows removed + duplicate rows removed

Rules (decision record: docs/decisions/0003-silver-rules-online-retail.md):

1. Sheet overlap. The 2009-2010 sheet repeats 2010-12-01..2010-12-09, which the
   2010-2011 sheet also contains. Those rows are taken from the later sheet only.
2. Exact duplicates. Repeated lines with identical values in every column are
   treated as source duplicates; one copy is kept.
3. Quarantine. Rows that cannot be trusted go to the quarantine with a reason
   instead of being silently dropped or "fixed".
4. Classification. Valid rows get a ``line_type`` so gold can include or
   exclude each kind deliberately.
"""

from __future__ import annotations

from pyspark.sql import Column, DataFrame, Window
from pyspark.sql import functions as F

BUSINESS_COLUMNS = ["invoice", "stock_code", "description", "quantity", "invoice_date", "price", "customer_id", "country"]

OVERLAP_SOURCE_FILE = "online_retail_ii_2009_2010.csv"
OVERLAP_START = "2010-12-01 00:00:00"

# Stock codes that are charges or adjustments rather than merchandise.
SERVICE_CODES = ("POST", "DOT", "M", "C2", "D", "S", "BANK CHARGES", "AMAZONFEE", "CRUK", "ADJUST", "ADJUST2", "B")
# Test records the retailer left in production data.
TEST_CODE_PATTERN = r"^TEST"

LINE_TYPES = ("sale", "cancellation", "stock_adjustment", "zero_price", "service_charge")


def add_typed_columns(bronze: DataFrame) -> DataFrame:
    return (bronze
            .withColumn("qty", F.expr("try_cast(quantity AS INT)"))
            .withColumn("unit_price", F.expr("try_cast(price AS DECIMAL(12,3))"))
            .withColumn("invoice_ts", F.expr("try_to_timestamp(invoice_date, 'yyyy-MM-dd HH:mm:ss')"))
            .withColumn("stock_code_clean", F.upper(F.trim("stock_code"))))


def mark_overlap(df: DataFrame) -> DataFrame:
    in_overlap = ((F.col("_source_file") == OVERLAP_SOURCE_FILE)
                  & (F.col("invoice_ts") >= F.lit(OVERLAP_START).cast("timestamp")))
    return df.withColumn("_is_overlap", F.coalesce(in_overlap, F.lit(False)))


def mark_duplicates(df: DataFrame) -> DataFrame:
    """Copy number within groups of identical business values (1 = first copy)."""
    window = Window.partitionBy(*BUSINESS_COLUMNS).orderBy("_source_file")
    return df.withColumn("_copy_number", F.row_number().over(window))


def quarantine_reason() -> Column:
    """First failing rule wins; NULL means the row is valid."""
    service = F.col("stock_code_clean").isin(*SERVICE_CODES)
    return (F.when(F.col("qty").isNull() | F.col("unit_price").isNull() | F.col("invoice_ts").isNull(),
                   "unparseable_value")
            .when(F.col("invoice").isNull() | F.col("stock_code").isNull(), "missing_key")
            .when(~F.col("invoice").rlike(r"^C?[0-9]{6}$"), "unexpected_invoice_format")
            .when(F.col("stock_code_clean").rlike(TEST_CODE_PATTERN), "test_record")
            .when(F.col("unit_price") < 0, "negative_price")
            .when(F.col("qty") == 0, "zero_quantity")
            .when(F.col("invoice").startswith("C") & (F.col("qty") > 0), "cancellation_with_positive_quantity")
            .when(F.col("invoice").startswith("C") & ~service & (F.col("unit_price") == 0),
                  "cancellation_with_zero_price"))


def line_type() -> Column:
    service = F.col("stock_code_clean").isin(*SERVICE_CODES)
    return (F.when(service, "service_charge")
            .when(F.col("invoice").startswith("C"), "cancellation")
            .when(F.col("qty") < 0, "stock_adjustment")
            .when(F.col("unit_price") == 0, "zero_price")
            .otherwise("sale"))


def build_silver(bronze: DataFrame) -> tuple[DataFrame, DataFrame, DataFrame]:
    """Return (silver, quarantine, removed). ``removed`` lists overlap and duplicate rows."""
    staged = mark_overlap(add_typed_columns(bronze))
    # Overlap first: a row present in both sheets is removed as overlap, never counted as a duplicate.
    overlap_removed = staged.where(F.col("_is_overlap")).withColumn("_removal_reason", F.lit("sheet_overlap"))
    remaining = mark_duplicates(staged.where(~F.col("_is_overlap")))
    duplicate_removed = (remaining.where(F.col("_copy_number") > 1)
                         .withColumn("_removal_reason", F.lit("exact_duplicate")))
    candidates = remaining.where(F.col("_copy_number") == 1).withColumn("_quarantine_reason", quarantine_reason())

    quarantine = (candidates.where(F.col("_quarantine_reason").isNotNull())
                  .select(*BUSINESS_COLUMNS, F.col("_quarantine_reason").alias("reason"),
                          "_source_file", "_run_id"))

    silver = (candidates.where(F.col("_quarantine_reason").isNull())
              .withColumn("line_type", line_type())
              .select(
                  "invoice",
                  F.col("stock_code_clean").alias("stock_code"),
                  F.trim("description").alias("description"),
                  F.col("qty").alias("quantity"),
                  "unit_price",
                  (F.col("qty") * F.col("unit_price")).cast("decimal(18,3)").alias("line_value"),
                  "invoice_ts",
                  F.to_date("invoice_ts").alias("invoice_date"),
                  F.date_format("invoice_ts", "yyyy-MM").alias("year_month"),
                  F.col("customer_id"),
                  F.col("customer_id").isNotNull().alias("has_customer"),
                  F.trim("country").alias("country"),
                  "line_type",
                  "_source_file",
                  "_run_id"))

    removed = (overlap_removed.select(*BUSINESS_COLUMNS, "_removal_reason", "_source_file")
               .unionByName(duplicate_removed.select(*BUSINESS_COLUMNS, "_removal_reason", "_source_file")))
    return silver, quarantine, removed
