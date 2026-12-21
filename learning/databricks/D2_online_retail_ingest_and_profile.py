# Databricks notebook source
# MAGIC %md
# MAGIC # D2 · Real data: download, land and profile Online Retail II
# MAGIC
# MAGIC **Dataset:** *Online Retail II*, UCI Machine Learning Repository, DOI 10.24432/C5CG6D,
# MAGIC licensed **CC BY 4.0** (free to use and share with attribution). About 1.07 million real
# MAGIC transactions of a UK online gift retailer, December 2009 to December 2011.
# MAGIC
# MAGIC **What this notebook does**
# MAGIC 1. Downloads the official zip into a Unity Catalog volume and verifies its checksum.
# MAGIC 2. Converts the two Excel sheets to CSV, the landing (raw) files.
# MAGIC 3. Loads them, unchanged, into a **bronze** Delta table with ingestion metadata.
# MAGIC 4. Profiles the bronze table. Every number is checked by an `assert` against values
# MAGIC    measured independently, so you know the data and the notebook are right.
# MAGIC
# MAGIC Run cells one at a time with **Shift+Enter** and read each output.

# COMMAND ----------

# STEP 0 · Configuration. One place for every name and path.
CATALOG = "workspace"
SCHEMA = "retail"
VOLUME = "raw"
LANDING_DIR = f"/Volumes/{CATALOG}/{SCHEMA}/{VOLUME}/online_retail_ii"
BRONZE_TABLE = f"{CATALOG}.{SCHEMA}.bronze_online_retail_ii"

SOURCE_URL = "https://archive.ics.uci.edu/static/public/502/online+retail+ii.zip"
EXPECTED_SHA256 = "572e36277c2390fbfde10664750731e0a86f55e33470d91919085f0408e67bfb"
ZIP_NAME = "online_retail_ii.zip"

spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.{SCHEMA}")
spark.sql(f"CREATE VOLUME IF NOT EXISTS {CATALOG}.{SCHEMA}.{VOLUME}")
print("Landing folder:", LANDING_DIR)
print("Bronze table  :", BRONZE_TABLE)

# COMMAND ----------

# MAGIC %md
# MAGIC ## Step 1 · Download with a checksum
# MAGIC
# MAGIC A **checksum** (SHA-256) is a fingerprint of the file. If UCI ever changes the file, or a
# MAGIC download is cut short, the fingerprint changes and the notebook stops. Every later
# MAGIC number depends on having exactly this file, so this is what makes the pipeline
# MAGIC **reproducible**. The cell is **idempotent**: if a verified copy already exists, it skips
# MAGIC the download.
# MAGIC
# MAGIC *If the download fails with a network error:* download the zip on your PC from the URL
# MAGIC above, then in **Catalog → workspace → retail → raw**, create the folder `online_retail_ii`
# MAGIC and upload the zip into it. Rerun this cell; it then only verifies the checksum.

# COMMAND ----------

import hashlib
import os
import shutil
import urllib.request


def sha256_of(path):
    digest = hashlib.sha256()
    with open(path, "rb") as file:
        for block in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


os.makedirs(LANDING_DIR, exist_ok=True)
zip_path = f"{LANDING_DIR}/{ZIP_NAME}"

if os.path.exists(zip_path) and sha256_of(zip_path) == EXPECTED_SHA256:
    print("Verified copy already present, download skipped.")
else:
    temp_path = zip_path + ".part"          # never leave a half-written file under the real name
    print("Downloading", SOURCE_URL)
    with urllib.request.urlopen(SOURCE_URL, timeout=120) as response, open(temp_path, "wb") as out:
        shutil.copyfileobj(response, out)
    actual = sha256_of(temp_path)
    if actual != EXPECTED_SHA256:
        os.remove(temp_path)
        raise ValueError(f"Checksum mismatch: expected {EXPECTED_SHA256}, got {actual}. Source changed or download corrupted.")
    os.replace(temp_path, zip_path)
    print("Downloaded and verified.")

print(f"{zip_path}: {os.path.getsize(zip_path):,} bytes, sha256 OK")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Step 2 · Convert the Excel workbook to CSV
# MAGIC
# MAGIC Spark reads CSV, JSON and Parquet natively, but the source is an Excel workbook with two
# MAGIC sheets. pandas with `openpyxl` reads it on the driver (one machine), which is fine for
# MAGIC 45 MB. `dtype=str` keeps every value **exactly as text**: no type guessing at the landing
# MAGIC stage. Types are applied deliberately in the silver layer (D3).
# MAGIC
# MAGIC This takes about 1–2 minutes. If it fails with `No module named 'openpyxl'`, run
# MAGIC `%pip install openpyxl` in a new cell, then rerun this cell.

# COMMAND ----------

import zipfile

import pandas as pd

SHEETS = {"Year 2009-2010": "online_retail_ii_2009_2010.csv",
          "Year 2010-2011": "online_retail_ii_2010_2011.csv"}

if all(os.path.exists(f"{LANDING_DIR}/{name}") for name in SHEETS.values()):
    print("CSV files already present, conversion skipped.")
else:
    with zipfile.ZipFile(zip_path) as archive, archive.open("online_retail_II.xlsx") as workbook:
        frames = pd.read_excel(workbook, sheet_name=None, dtype=str, engine="openpyxl")
    assert set(frames) == set(SHEETS), f"Unexpected sheet names: {list(frames)}"
    for sheet, file_name in SHEETS.items():
        target = f"{LANDING_DIR}/{file_name}"
        frames[sheet].to_csv(target + ".part", index=False, encoding="utf-8", lineterminator="\n")
        os.replace(target + ".part", target)
        print(f"{sheet}: {len(frames[sheet]):,} rows -> {file_name}")

for name in SHEETS.values():
    print(name, f"{os.path.getsize(f'{LANDING_DIR}/{name}'):,} bytes")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Step 3 · Bronze: load raw, add lineage
# MAGIC
# MAGIC **Bronze rule:** keep the source exactly as received. Every column stays a string, and
# MAGIC nothing is filtered or fixed. Only two things change:
# MAGIC - **Column names** become `snake_case`. Delta tables don't allow spaces such as `Customer ID`
# MAGIC   without extra settings.
# MAGIC - **Lineage columns** are added: which file each row came from, when it was loaded, and by
# MAGIC   which run.
# MAGIC
# MAGIC If silver later turns out wrong, you can always rebuild it from bronze without
# MAGIC downloading again. That is the point of keeping raw data.

# COMMAND ----------

import uuid

from pyspark.sql import functions as F
from pyspark.sql.types import StringType, StructField, StructType

RUN_ID = uuid.uuid4().hex[:12]
raw_schema = StructType([StructField(name, StringType()) for name in
                         ["Invoice", "StockCode", "Description", "Quantity",
                          "InvoiceDate", "Price", "Customer ID", "Country"]])

raw = (spark.read
       .option("header", True)
       .option("multiLine", True)       # a few descriptions may contain line breaks or commas
       .option("escape", '"')
       .schema(raw_schema)
       .csv([f"{LANDING_DIR}/{name}" for name in SHEETS.values()]))

bronze = (raw.toDF("invoice", "stock_code", "description", "quantity",
                   "invoice_date", "price", "customer_id", "country")
          .withColumn("_source_file", F.regexp_extract(F.col("_metadata.file_path"), r"([^/]+)$", 1))
          .withColumn("_ingested_at", F.current_timestamp())
          .withColumn("_run_id", F.lit(RUN_ID)))

bronze.write.mode("overwrite").option("overwriteSchema", True).saveAsTable(BRONZE_TABLE)
bronze = spark.table(BRONZE_TABLE)
print("run_id:", RUN_ID)
display(bronze.limit(5))

# COMMAND ----------

# CHECK 3 · Reconcile: rows in bronze = rows in each sheet = UCI's published 1,067,371
by_file = {r._source_file: r.rows for r in bronze.groupBy("_source_file").agg(F.count("*").alias("rows")).collect()}
print(by_file)
assert by_file == {"online_retail_ii_2009_2010.csv": 525_461, "online_retail_ii_2010_2011.csv": 541_910}, by_file
assert sum(by_file.values()) == 1_067_371
print("✅ Bronze holds every source row (matches the UCI instance count)")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Step 4 · Profile the real data
# MAGIC
# MAGIC Profiling answers: *what is actually in here, and what will break my metrics?* Each
# MAGIC finding below becomes a cleaning rule in silver (D3). Before running each cell, read its
# MAGIC question and **guess the answer**.
# MAGIC
# MAGIC `try_cast` returns NULL instead of failing when a value can't be converted. It is the safe way
# MAGIC to measure how many values are bad without crashing the job.

# COMMAND ----------

bronze.createOrReplaceTempView("bronze")

typed = spark.sql("""
SELECT *,
       try_cast(quantity AS INT)                                AS qty,
       try_cast(price AS DECIMAL(12, 3))                        AS unit_price,
       try_to_timestamp(invoice_date, 'yyyy-MM-dd HH:mm:ss')    AS invoice_ts,
       invoice LIKE 'C%'                                        AS is_cancellation
FROM bronze
""")
typed.createOrReplaceTempView("typed")

# P1 · Can every value be converted to its intended type?
bad_types = spark.sql("""
SELECT
  SUM(CASE WHEN quantity IS NOT NULL AND qty IS NULL THEN 1 ELSE 0 END)            AS bad_quantity,
  SUM(CASE WHEN price IS NOT NULL AND unit_price IS NULL THEN 1 ELSE 0 END)        AS bad_price,
  SUM(CASE WHEN invoice_date IS NOT NULL AND invoice_ts IS NULL THEN 1 ELSE 0 END) AS bad_timestamp
FROM typed
""").first().asDict()
print(bad_types)

# COMMAND ----------

# P2 · Completeness: how many values are missing per column?
missing = spark.sql("""
SELECT
  SUM(CASE WHEN invoice     IS NULL THEN 1 ELSE 0 END) AS invoice,
  SUM(CASE WHEN stock_code  IS NULL THEN 1 ELSE 0 END) AS stock_code,
  SUM(CASE WHEN description IS NULL THEN 1 ELSE 0 END) AS description,
  SUM(CASE WHEN quantity    IS NULL THEN 1 ELSE 0 END) AS quantity,
  SUM(CASE WHEN invoice_date IS NULL THEN 1 ELSE 0 END) AS invoice_date,
  SUM(CASE WHEN price       IS NULL THEN 1 ELSE 0 END) AS price,
  SUM(CASE WHEN customer_id IS NULL THEN 1 ELSE 0 END) AS customer_id,
  SUM(CASE WHEN country     IS NULL THEN 1 ELSE 0 END) AS country
FROM bronze
""").first().asDict()
print(missing)
print(f"customer_id missing on {missing['customer_id'] / 1_067_371:.1%} of rows")

# COMMAND ----------

# P3 · Date range per file. Do the two sheets overlap?
display(spark.sql("""
SELECT _source_file, MIN(invoice_ts) AS first_ts, MAX(invoice_ts) AS last_ts, COUNT(*) AS rows
FROM typed GROUP BY _source_file ORDER BY _source_file
"""))

# COMMAND ----------

# P4 · Duplicates
#  a) exact duplicate rows inside the data (same values in all 8 business columns)
#  b) rows that appear in BOTH files: the overlap from P3
dupes = spark.sql("""
WITH grouped AS (
  SELECT invoice, stock_code, description, quantity, invoice_date, price, customer_id, country,
         COUNT(*) AS copies, COUNT(DISTINCT _source_file) AS files
  FROM bronze
  GROUP BY ALL
)
SELECT
  SUM(copies - 1)                                       AS surplus_duplicate_rows,
  SUM(CASE WHEN files = 2 THEN 1 ELSE 0 END)            AS distinct_rows_in_both_files,
  SUM(copies)                                           AS total_rows,
  COUNT(*)                                              AS distinct_rows
FROM grouped
""").first().asDict()
print(dupes)

# COMMAND ----------

# P5 · Business meaning of quantities and prices
quality = spark.sql("""
SELECT
  SUM(CASE WHEN is_cancellation THEN 1 ELSE 0 END)                          AS cancellation_lines,
  SUM(CASE WHEN qty < 0 THEN 1 ELSE 0 END)                                  AS negative_qty_lines,
  SUM(CASE WHEN qty < 0 AND NOT is_cancellation THEN 1 ELSE 0 END)          AS negative_qty_not_cancellation,
  SUM(CASE WHEN qty > 0 AND is_cancellation THEN 1 ELSE 0 END)              AS cancellation_with_positive_qty,
  SUM(CASE WHEN unit_price = 0 THEN 1 ELSE 0 END)                           AS zero_price_lines,
  SUM(CASE WHEN unit_price < 0 THEN 1 ELSE 0 END)                           AS negative_price_lines,
  SUM(CASE WHEN invoice NOT RLIKE '^[0-9]{6}$' AND NOT is_cancellation THEN 1 ELSE 0 END) AS other_invoice_formats
FROM typed
""").first().asDict()
print(quality)

# COMMAND ----------

# P6 · Stock codes that are not products (postage, fees, adjustments)
# Product codes are 5 digits, optionally followed by letters (85123A). Everything else is suspicious.
display(spark.sql("""
SELECT stock_code, FIRST(description, true) AS example_description, COUNT(*) AS lines,
       SUM(qty) AS total_qty, ROUND(SUM(qty * unit_price), 2) AS total_value
FROM typed
WHERE stock_code NOT RLIKE '^[0-9]{5}[A-Za-z]*$'
GROUP BY stock_code
ORDER BY lines DESC
LIMIT 25
"""))

# COMMAND ----------

# P7 · Shape of the business: scale, customers, countries
shape = spark.sql("""
SELECT COUNT(DISTINCT invoice)     AS invoices,
       COUNT(DISTINCT stock_code)  AS stock_codes,
       COUNT(DISTINCT customer_id) AS customers,
       COUNT(DISTINCT country)     AS countries
FROM bronze
""").first().asDict()
print(shape)
display(spark.sql("""
SELECT country, COUNT(*) AS lines, ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2) AS pct_of_lines
FROM bronze GROUP BY country ORDER BY lines DESC LIMIT 10
"""))

# COMMAND ----------

# P8 · Extreme values: the biggest lines by absolute quantity
display(spark.sql("""
SELECT invoice, stock_code, description, qty, unit_price, invoice_ts, customer_id
FROM typed ORDER BY ABS(qty) DESC LIMIT 10
"""))

# COMMAND ----------

# CHECK 4 · Every profile number must match the values Claude measured independently
# (local PySpark 4.3.0 on the same verified file, 2026-12-21). Any difference means the
# source file, the conversion or a query changed, and must be explained before D3.
EXPECTED_PROFILE = {
    "bad_types": {"bad_quantity": 0, "bad_price": 0, "bad_timestamp": 0},
    "missing": {"invoice": 0, "stock_code": 0, "description": 4_382, "quantity": 0,
                "invoice_date": 0, "price": 0, "customer_id": 243_007, "country": 0},
    "dupes": {"surplus_duplicate_rows": 34_335, "distinct_rows_in_both_files": 22_202,
              "total_rows": 1_067_371, "distinct_rows": 1_033_036},
    "quality": {"cancellation_lines": 19_494, "negative_qty_lines": 22_950,
                "negative_qty_not_cancellation": 3_457, "cancellation_with_positive_qty": 1,
                "zero_price_lines": 6_202, "negative_price_lines": 5, "other_invoice_formats": 6},
    "shape": {"invoices": 53_628, "stock_codes": 5_305, "customers": 5_942, "countries": 43},
}
for name, expected in EXPECTED_PROFILE.items():
    actual = globals()[name]
    assert actual == expected, f"{name}: expected {expected}, got {actual}"
print("✅ All profile figures match the independent measurement")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Step 5 · Write down what you found
# MAGIC
# MAGIC Before D3, answer these in `learning/progress_tracker.md` or in chat. They become the
# MAGIC silver-layer rules.
# MAGIC 1. Which rows would **inflate revenue** if you summed `quantity * price` naively?
# MAGIC 2. How should the overlapping December 2010 rows be handled, and why does it matter for the
# MAGIC    December 2010 revenue figure?
# MAGIC 3. Exact duplicate lines: are they errors, or could a customer really buy the same item twice
# MAGIC    on one invoice? What would you ask the business?
# MAGIC 4. Rows without `customer_id`: drop, keep, or keep but exclude from customer metrics?
# MAGIC 5. Cancellations (`C` invoices): how do they map to the **returns** in our return-rate
# MAGIC    metric, and what is missing compared with the seed's `return_events` (status, link to
# MAGIC    the original sale)?
