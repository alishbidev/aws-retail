"""Bronze: the landed CSV files, unchanged, plus lineage columns.

Values stay strings. Only column names are standardised to snake_case
(Delta rejects names such as ``Customer ID`` without column mapping).
"""

from __future__ import annotations

import csv
from pathlib import Path

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F
from pyspark.sql.types import StringType, StructField, StructType

from retail_platform.ingestion import SourceIntegrityError

SOURCE_COLUMNS = ["Invoice", "StockCode", "Description", "Quantity", "InvoiceDate", "Price", "Customer ID", "Country"]
BRONZE_COLUMNS = ["invoice", "stock_code", "description", "quantity", "invoice_date", "price", "customer_id", "country"]
RAW_SCHEMA = StructType([StructField(name, StringType()) for name in SOURCE_COLUMNS])


def check_headers(paths: list[str]) -> None:
    """Reject files whose column names or order differ.

    Spark applies the schema by position and ignores the names, so a renamed or swapped column would
    otherwise be loaded into the wrong place without an error.
    """
    for path in paths:
        with open(path, newline="", encoding="utf-8-sig") as handle:
            header = next(csv.reader(handle), [])
        if header != SOURCE_COLUMNS:
            raise SourceIntegrityError(f"unexpected columns in {Path(path).name}: found {header}, expected {SOURCE_COLUMNS}")


def read_landing_csv(spark: SparkSession, paths: list[str]) -> DataFrame:
    check_headers(paths)
    return (spark.read
            .option("header", True)
            .option("multiLine", True)   # descriptions can contain commas and quotes
            .option("escape", '"')
            .option("mode", "FAILFAST")
            .schema(RAW_SCHEMA)
            .csv(paths))


def to_bronze(raw: DataFrame, run_id: str) -> DataFrame:
    return (raw.toDF(*BRONZE_COLUMNS)
            .withColumn("_source_file", F.regexp_extract(F.col("_metadata.file_path"), r"([^/\\]+)$", 1))
            .withColumn("_ingested_at", F.current_timestamp())
            .withColumn("_run_id", F.lit(run_id)))
