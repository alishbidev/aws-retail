# 0001: One PySpark codebase for local runs and Databricks

**Status:** accepted, 2026-12-21

## Context
The platform must run on a Windows laptop (development, CI) and on Databricks Free Edition, at no cost. PySpark 4.3 runs locally, but Spark's own file writes and folder listings on Windows need Hadoop's native `winutils.exe`, a third-party binary.

## Decision
Transformations are plain PySpark DataFrame functions. A small `storage.py` adapter writes managed Delta tables on Databricks, and Parquet locally through Apache Arrow. Locally, Spark reads Parquet by explicit file name.

## Consequences
- No native Hadoop binaries to download or trust; CI runs on stock Linux.
- Local tables are Parquet, not Delta, so there is no time travel or `MERGE` locally. Delta features are exercised on Databricks only.
- Local writes collect each table to the driver through Arrow. That is fine at this size (about 1M rows); larger data should run on Databricks.

## Update 2026-12-21: what the first Databricks deployment changed

Running the job on serverless compute showed three differences from local Spark, and the code now handles them:

- **pyspark is not a package dependency.** Serverless provides Spark through Spark Connect, and installing a second pyspark broke the wheel import. pyspark moved to the `local` and `dev` extras.
- **No `cache()` on serverless.** `storage.cache()` and `storage.release()` cache locally and do nothing on Databricks. The gold tables are small, so recomputing costs only a few seconds.
- **No separate setup task.** The pipeline creates its own schema and volume (`storage.ensure_namespace`), so the job needs one task type and the notebook-task failure no longer applies.
