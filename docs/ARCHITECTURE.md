# Architecture

**Audience:** engineers and reviewers. This describes how the retail data platform moves the UCI Online Retail II dataset from a public download to business KPI tables, and how the same code runs on a laptop and on Databricks.

## Data flow

```mermaid
flowchart LR
    src["UCI archive<br/>online_retail_ii.zip<br/>SHA-256 pinned"]
    land["Landing<br/>zip + 2 CSV files"]
    bronze[("bronze_online_retail_ii<br/>all strings + lineage")]
    silver[("silver_sales_lines<br/>typed, de-duplicated,<br/>classified")]
    quar[("silver_quarantine<br/>row + reason")]
    gold[("gold_daily_sales<br/>gold_monthly_kpis<br/>gold_product_return_rates<br/>gold_customer_cohorts")]
    runs[("pipeline_runs<br/>one row per run")]
    src -->|"land: download, verify,<br/>convert Excel to CSV"| land
    land -->|"bronze gate"| bronze
    bronze -->|"silver gate:<br/>reconciliation"| silver
    bronze --> quar
    silver -->|"gold gate:<br/>totals match silver"| gold
    bronze -.-> runs
    silver -.-> runs
    gold -.-> runs
```

| Stage | Module | Output | Gate (pipeline stops if it fails) |
| --- | --- | --- | --- |
| land | `ingestion.py` | zip and CSV files in the landing folder or volume | Checksum equals the pinned SHA-256; workbook has the two expected sheets |
| bronze | `bronze.py` | `bronze_online_retail_ii` | Column names and order equal the agreed layout. Row count equals UCI's published 1,067,371; no missing invoice numbers |
| silver | `silver.py` | `silver_sales_lines`, `silver_quarantine` | silver + quarantine + removed = bronze, row for row; typed values not null; sales positive; cancellations negative. Quarantine above 1% only warns, and so do [eight checks added from suggestions](SUGGESTED_CHECKS.md#in-the-pipeline). |
| gold | `gold.py` | four KPI tables | Daily and monthly gross sales equal silver to the penny (3 decimals); orders equal; net = gross − cancelled |

`pipeline.py` runs the stages in order. A layer is written only after its gate passes, so a failure leaves the previous good tables in place. Every run, successful or not, appends a row to `pipeline_runs` with its stage timings, row counts, check results and any error.

## One codebase, two environments

| | Local (laptop, CI) | Databricks (Free Edition or above) |
| --- | --- | --- |
| Settings | `config.local_settings()`: `data/landing`, `data/lakehouse` (both gitignored) | `config.databricks_settings()`: volume `/Volumes/workspace/retail/raw`, tables `workspace.retail.*` |
| Table format | Parquet written through Apache Arrow | Managed Delta tables in Unity Catalog |
| Spark | `local[*]` from PySpark 4.3 | Serverless compute |
| Entry point | `python -m retail_platform run` | Job `retail-pipeline` from `databricks.yml`, which runs the same CLI from the wheel |

Only `storage.py` knows the difference. Transformations receive and return DataFrames.

Locally, Spark never writes or lists folders itself. On Windows that path needs Hadoop's native `winutils.exe`. Arrow writes the files, and Spark reads them by explicit file name. Each local table write is atomic: the data goes to a temporary folder, which is then renamed into place.

## Why these choices

Decision records are in [docs/decisions](decisions/).

- **Bronze keeps every value as text.** Bad values stay visible and can be reprocessed. Typing happens once, in silver, with `try_cast`, so a bad value becomes a quarantined row instead of a crash or a silent NULL.
- **Quarantine, don't drop.** Every row removed or rejected is kept with a reason, so data loss can be proven absent. The reconciliation gate is the main correctness guarantee.
- **Classify, don't filter.** Silver keeps cancellations, stock adjustments, zero-price lines and service charges with a `line_type`. Each gold metric chooses explicitly which types it uses.
- **Full refresh.** The whole dataset takes about 2 minutes end to end locally. It is the reference result, and the daily load must equal it.
- **Daily load.** `retail-pipeline daily` loads only files that are new or changed, and replaces whole days. It writes to separate tables (`retail_daily`). See [decision 0004](decisions/0004-daily-load-replaces-whole-days.md).

## Measured run (local, 2026-12-21)

The full dataset ran on the development laptop (PySpark 4.3.0, `local[*]`, 4 GB driver):

| Stage | Seconds | Rows out |
| --- | ---: | --- |
| land (files already verified) | 0.06 | — |
| bronze | 26.6 | 1,067,371 |
| silver | 55.5 | 1,033,012 silver, 24 quarantine, 34,335 removed (overlap and exact duplicates) |
| gold | 46.4 | 3,237 daily, 25 monthly, 65,926 product-month, 325 cohort rows |

## Measured run (Databricks Free Edition serverless, 2026-12-21)

Job `retail-pipeline` (bundle target `dev`, serverless environment version 4), one run, 3 min 41 s from start to finish including environment start-up for each task:

| Stage | Seconds | Rows out |
| --- | ---: | --- |
| land (download 45,622,418 bytes from UCI, checksum, convert both sheets) | 84.9 | 525,461 + 541,910 CSV rows |
| bronze | 16.0 | 1,067,371 |
| silver | 22.1 | 1,033,012 silver, 24 quarantine, 34,335 removed |
| gold | 21.1 | 3,237 daily, 25 monthly, 65,926 product-month, 325 cohort rows |

Every row count equals the local run. All 12 quality checks passed, with gross sales 19,645,617.807 in both silver and gold. Spot-checked values also equal the local tables: monthly net sales 1,394,652.862 (2010-11), 1,427,124.540 (2011-11) and 440,407.890 (2011-12, marked partial), and 35.02% month-1 retention for the 2009-12 cohort.

## Measured daily load (2026-12-21)

All 604 trading days were replayed in three loads. Seconds are the sum of the bronze, silver and gold stages; job start-up is extra.

| Load | Rows in | Local | Databricks |
| --- | ---: | ---: | ---: |
| 299 days, to 2010-11-30 | 502,938 | 32.7 | 63.3 |
| 1 day, 2010-12-01 | 3,108 | 16.4 | 30.5 |
| 304 days, to 2011-12-09 | 538,802 | 32.5 | 39.3 |

On both, silver, quarantine and all four gold tables then equalled the full load with 0 rows different in either direction. A further Databricks run with no new files succeeded and loaded nothing. A single day costs about half as much as a 299-day load, not 1/299, because monthly KPIs and cohorts are rebuilt from all of silver and each run has fixed overhead.

## Next steps

1. Done: questions in plain English ([Ask your sales data](ASK_YOUR_DATA.md), [decision 0005](decisions/0005-ask-your-data-with-checked-sql.md)).
2. Done: explanations of failed runs ([Explain failed runs](EXPLAIN_FAILED_RUNS.md), [decision 0006](decisions/0006-explain-failures-from-a-fixed-runbook.md)).
3. Done: what drove a drop in sales ([Explain sales drops](EXPLAIN_SALES_DROPS.md), [decision 0007](decisions/0007-explain-sales-drops-with-exact-contributions.md)).
4. Done: a list of unusual days ([Unusual days](UNUSUAL_DAYS.md), [decision 0008](decisions/0008-find-unusual-days-with-simple-statistics.md)).
5. Done: suggestions for missing data checks ([Suggested checks](SUGGESTED_CHECKS.md), [decision 0010](decisions/0010-suggest-data-checks-by-counting.md)).
6. Done: questions about the project, answered from these documents ([Project documents](ASK_THE_DOCUMENTS.md), [decision 0011](decisions/0011-answer-from-documents-with-checked-quotes.md)).
7. Done: usage, savings and a cost estimate ([Usage and cost](USAGE_AND_COST.md), [decision 0012](decisions/0012-usage-from-billing-records.md)).
