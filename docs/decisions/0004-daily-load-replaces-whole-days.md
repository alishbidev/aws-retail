# 0004: The daily load replaces whole days instead of merging rows

**Status:** accepted, 2026-12-21

## Context
The full load reprocesses about one million rows every time. A shop's system would deliver one file per day, sometimes late and sometimes corrected. The dataset is a finished extract, so the feed has to be simulated by replaying it.

The earlier plan was a Delta `MERGE` on `(invoice, stock_code, invoice_ts, quantity, price)`. The source has no line number, so that key is not guaranteed to be unique, and a `MERGE` needs separate handling for lines that disappear from a corrected file.

## Decision
- **Unit of work: one day, one file** (`sales_YYYY-MM-DD.csv`). Loading a file replaces that day's rows in bronze, silver and quarantine. On Databricks each table is replaced in one atomic Delta commit (`replaceWhere`).
- **Why this is exact:** each source line has one timestamp and so belongs to one day. Exact duplicates share all 8 columns, including the timestamp, so de-duplicating within a day removes the same rows as de-duplicating the whole history.
- **What to load is decided by content, not by date.** `feed_files` records the SHA-256 of every loaded file. New, late and corrected files are all picked up; unchanged files are skipped.
- **`feed_files` is written last.** If a run fails part-way, its files stay pending and the next run replaces the same days again.
- **Gold:** daily sales are refreshed for the days in the batch and return rates for the months in the batch. Monthly KPIs and cohorts are rebuilt from silver, because new customers, month-on-month change and retention depend on earlier history.
- **Separate tables:** the daily load writes to its own schema (`retail_daily`; `data/lakehouse_daily` locally), so it can be compared with the full load and does not affect the dashboard.

## Evidence
A local replay of all 604 trading days in three loads (299 days, 1 day, 304 days) ended with silver, quarantine and all four gold tables equal to the full load, with 0 rows different in either direction (`retail-pipeline compare`). The tests cover the same equality, a corrected file and a rejected file.

## Consequences and limits
- A file must contain only its own day's rows; otherwise the load is rejected (`feed_rows_match_file_day`).
- Each table is updated atomically, but the set of tables is not. A run that fails between tables leaves them briefly inconsistent until the next successful run.
- A missing day is not detected: the shop has days without sales, and the feed has no calendar to check against.
- Deleting a file does not remove its rows. Deliver a corrected file instead.
- Locally, replacing a day rewrites the whole Parquet table. This is fine at this size.
