# Databricks notebook source
# MAGIC %md
# MAGIC # Setup: schema and landing volume (idempotent). Optional: the job now does this itself.

# COMMAND ----------

dbutils.widgets.text("catalog", "workspace")  # noqa: F821 - provided by Databricks
dbutils.widgets.text("schema", "retail")  # noqa: F821
catalog = dbutils.widgets.get("catalog")  # noqa: F821
schema = dbutils.widgets.get("schema")  # noqa: F821

spark.sql(f"CREATE SCHEMA IF NOT EXISTS {catalog}.{schema}")  # noqa: F821
spark.sql(f"CREATE VOLUME IF NOT EXISTS {catalog}.{schema}.raw")  # noqa: F821
print(f"ready: {catalog}.{schema} and /Volumes/{catalog}/{schema}/raw")
