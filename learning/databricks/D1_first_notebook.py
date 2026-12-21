# Databricks notebook source
# MAGIC %md
# MAGIC # D1 · First notebook: the return-rate report in PySpark
# MAGIC
# MAGIC Run each cell in order with **Shift+Enter**. Every check cell ends with `assert`:
# MAGIC if it prints ✅ the step is correct; if it raises `AssertionError`, read the message.
# MAGIC
# MAGIC **Before you start:** upload the three files from `aws-retail/data/sample/`
# MAGIC (`stores.csv`, `sales_lines.csv`, `return_events.csv`) as described in
# MAGIC `learning/D1_databricks_setup.md`, then set `DATA_PATH` in the next cell.

# COMMAND ----------

# STEP 1 · Where are the files?
# Free Edition (Unity Catalog volume):  "/Volumes/workspace/retail/raw"
# Community Edition (DBFS upload):      "dbfs:/FileStore/tables"
DATA_PATH = "/Volumes/workspace/retail/raw"

print("Spark version  :", spark.version)
print("Current catalog:", spark.catalog.currentCatalog())
print("Files found    :")
for item in dbutils.fs.ls(DATA_PATH):
    print("   ", item.name, item.size, "bytes")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Step 2 · Read the CSV files with an explicit schema
# MAGIC
# MAGIC `inferSchema=True` guesses types by scanning the data, which is slow and can guess wrong
# MAGIC (a store code like `0012` becomes the number 12). Production pipelines declare the schema.
# MAGIC `mode="FAILFAST"` stops on the first malformed row, like `parse_positive_int` in Module P1.

# COMMAND ----------

from pyspark.sql import functions as F
from pyspark.sql.types import DateType, IntegerType, StringType, StructField, StructType

stores_schema = StructType([
    StructField("store_id", StringType(), nullable=False),
    StructField("store_name", StringType(), nullable=False),
])
sales_schema = StructType([
    StructField("sale_line_id", IntegerType(), nullable=False),
    StructField("store_id", StringType(), nullable=False),
    StructField("sold_on", DateType(), nullable=False),
    StructField("quantity", IntegerType(), nullable=False),
    StructField("status", StringType(), nullable=False),
])
returns_schema = StructType([
    StructField("return_id", IntegerType(), nullable=False),
    StructField("sale_line_id", IntegerType(), nullable=False),
    StructField("returned_on", DateType(), nullable=False),
    StructField("quantity", IntegerType(), nullable=False),
    StructField("status", StringType(), nullable=False),
])


def read_csv(file_name, schema):
    return (spark.read
            .option("header", True)
            .option("mode", "FAILFAST")
            .schema(schema)
            .csv(f"{DATA_PATH}/{file_name}"))


stores = read_csv("stores.csv", stores_schema)
sales_lines = read_csv("sales_lines.csv", sales_schema)
return_events = read_csv("return_events.csv", returns_schema)

sales_lines.printSchema()
display(sales_lines)

# COMMAND ----------

# CHECK 2 · Row counts must match the source (the same 5 / 9 / 9 as SQLite).
counts = {"stores": stores.count(), "sales_lines": sales_lines.count(), "return_events": return_events.count()}
print(counts)
assert counts == {"stores": 5, "sales_lines": 9, "return_events": 9}, f"Unexpected counts {counts}. Check the uploaded files."
print("✅ Row counts reconcile with data/sample/")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Step 3 · Explore with the DataFrame API
# MAGIC
# MAGIC Spark is **lazy**: `filter`, `groupBy` and `join` only build a plan. Nothing runs until an
# MAGIC *action* such as `display`, `count` or `collect`. Compare each result with the SQLite output
# MAGIC in `learning/02_sql_exploration_solutions.md`. They must be identical.

# COMMAND ----------

# Units per store and status (Exercise 1, B3, in PySpark)
display(sales_lines.groupBy("store_id", "status")
        .agg(F.count("*").alias("sale_lines"), F.sum("quantity").alias("units"))
        .orderBy("store_id", "status"))

# COMMAND ----------

# Stores with no sales: the anti-join (Exercise 1, B5). Expected: DEN only.
no_sales = stores.join(sales_lines, on="store_id", how="left_anti")
display(no_sales)
assert [row.store_id for row in no_sales.collect()] == ["DEN"]
print("✅ left_anti finds Denver, as NOT EXISTS did in SQLite")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Step 4 · The return-rate report in Spark SQL
# MAGIC
# MAGIC A **temporary view** gives a DataFrame a name that SQL can use. It lives only in this
# MAGIC notebook session and is not stored anywhere. The query is `sql/store_return_rates.sql`
# MAGIC with one change: the dates are typed `DATE` literals, because these columns are real dates
# MAGIC here, not text as in SQLite.

# COMMAND ----------

stores.createOrReplaceTempView("stores")
sales_lines.createOrReplaceTempView("sales_lines")
return_events.createOrReplaceTempView("return_events")

report_sql = spark.sql("""
WITH report_settings AS (
    SELECT DATE'2026-03-01' AS start_date, DATE'2026-04-01' AS end_date,
           50 AS minimum_sold_units, 20 AS high_return_rate_pct
),
eligible_sales AS (
    SELECT sale_line_id, store_id, sold_on, quantity
    FROM sales_lines CROSS JOIN report_settings
    WHERE status = 'completed' AND sold_on >= start_date AND sold_on < end_date
),
returns_by_sale_line AS (
    SELECT r.sale_line_id, SUM(r.quantity) AS returned_units
    FROM return_events AS r
    INNER JOIN eligible_sales AS s ON r.sale_line_id = s.sale_line_id
    CROSS JOIN report_settings
    WHERE r.status = 'accepted' AND r.returned_on >= s.sold_on AND r.returned_on < end_date
    GROUP BY r.sale_line_id
),
store_totals AS (
    SELECT s.store_id, SUM(s.quantity) AS sold_units,
           SUM(COALESCE(r.returned_units, 0)) AS returned_units
    FROM eligible_sales AS s
    LEFT JOIN returns_by_sale_line AS r ON s.sale_line_id = r.sale_line_id
    GROUP BY s.store_id
)
SELECT st.store_id, st.store_name, t.sold_units, t.returned_units,
       ROUND(100.0 * t.returned_units / t.sold_units, 2) AS return_rate_pct
FROM store_totals AS t
INNER JOIN stores AS st ON t.store_id = st.store_id
CROSS JOIN report_settings
WHERE t.sold_units >= minimum_sold_units
  AND 100 * t.returned_units >= high_return_rate_pct * t.sold_units
ORDER BY 100.0 * t.returned_units / t.sold_units DESC, st.store_id
""")
display(report_sql)

# COMMAND ----------

# CHECK 4 · Same answer as expected/store_return_rates.csv
EXPECTED = [("SEA", "Seattle Downtown", 200, 60, 30.00), ("BOS", "Boston Back Bay", 100, 20, 20.00)]


def as_tuples(df):
    return [(r.store_id, r.store_name, int(r.sold_units), int(r.returned_units), float(r.return_rate_pct))
            for r in df.collect()]


assert as_tuples(report_sql) == EXPECTED, f"Spark SQL result differs: {as_tuples(report_sql)}"
print("✅ Spark SQL matches the reference result")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Step 5 · The same report with the DataFrame API
# MAGIC
# MAGIC Same logic, written in Python. Read it next to the SQL: each CTE becomes one variable.
# MAGIC Notice step `returns_by_sale_line`: returns are aggregated **before** the join, which
# MAGIC prevents the double counting shown in BUG 1 of the SQL debugging script.

# COMMAND ----------

START, END = F.lit("2026-03-01").cast("date"), F.lit("2026-04-01").cast("date")

eligible_sales = sales_lines.where((F.col("status") == "completed")
                                   & (F.col("sold_on") >= START) & (F.col("sold_on") < END))

returns_by_sale_line = (return_events.alias("r")
    .join(eligible_sales.alias("s"), on="sale_line_id", how="inner")
    .where((F.col("r.status") == "accepted")
           & (F.col("r.returned_on") >= F.col("s.sold_on"))
           & (F.col("r.returned_on") < END))
    .groupBy("sale_line_id")
    .agg(F.sum("r.quantity").alias("returned_units")))

store_totals = (eligible_sales
    .join(returns_by_sale_line, on="sale_line_id", how="left")
    .groupBy("store_id")
    .agg(F.sum("quantity").alias("sold_units"),
         F.sum(F.coalesce("returned_units", F.lit(0))).alias("returned_units")))

report_df = (store_totals.join(stores, on="store_id")
    .where((F.col("sold_units") >= 50) & (F.col("returned_units") * 100 >= F.col("sold_units") * 20))
    .withColumn("rate", F.col("returned_units") * 100.0 / F.col("sold_units"))
    .orderBy(F.col("rate").desc(), "store_id")
    .select("store_id", "store_name", "sold_units", "returned_units",
            F.round("rate", 2).alias("return_rate_pct")))

display(report_df)
assert as_tuples(report_df) == EXPECTED, f"DataFrame result differs: {as_tuples(report_df)}"
print("✅ DataFrame API matches Spark SQL and SQLite")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Step 6 · See how Spark runs it
# MAGIC
# MAGIC `explain()` prints the physical plan. Look for `BroadcastHashJoin` (Spark copies the small
# MAGIC table to every worker instead of shuffling the big one) and `HashAggregate` (a `GROUP BY`).
# MAGIC Exact wording varies between Spark versions. On 23 rows none of this matters for speed,
# MAGIC but on a billion rows it decides whether a job takes minutes or hours.

# COMMAND ----------

report_df.explain(mode="formatted")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Step 7 · Save the result as a Delta table
# MAGIC
# MAGIC Until now everything lived in memory. `saveAsTable` writes a **Delta table**: Parquet files plus
# MAGIC a transaction log, giving the same all-or-nothing guarantee as the SQLite transaction in P1.
# MAGIC `mode("overwrite")` makes the cell idempotent: run it twice and you still get 2 rows.

# COMMAND ----------

spark.sql("CREATE SCHEMA IF NOT EXISTS retail")
report_df.write.mode("overwrite").saveAsTable("retail.store_return_rates")

saved = spark.table("retail.store_return_rates")
display(saved)
assert as_tuples(saved) == EXPECTED
print("✅ Saved to", spark.catalog.currentCatalog() + ".retail.store_return_rates")

# COMMAND ----------

# MAGIC %sql
# MAGIC -- Delta keeps a history of every write. Run Step 7 again, then rerun this cell:
# MAGIC -- a new version appears, and the table still has 2 rows.
# MAGIC DESCRIBE HISTORY retail.store_return_rates

# COMMAND ----------

# MAGIC %md
# MAGIC ## Done
# MAGIC
# MAGIC Record in `learning/progress_tracker.md`, or paste into the chat:
# MAGIC 1. The output of the Step 1 cell (Spark version, catalog, file list).
# MAGIC 2. Which ✅ lines you got, and the full message of any error.
# MAGIC 3. The `DESCRIBE HISTORY` result after running Step 7 twice.
