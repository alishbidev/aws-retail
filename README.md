# Retail data platform with an AI assistant

Ask a shop's sales data questions in plain English, see what drove a drop in sales, spot unusual days and find out why a data job failed. It runs on **1,067,371 real transactions** in a free Databricks account.

**[See the walkthrough](docs/WALKTHROUGH.md)**: four examples with screenshots, nothing to install.

[![A question about the top five countries, answered with a sentence, a warning, a chart and a table](docs/images/ask.png)](docs/WALKTHROUGH.md)

```mermaid
flowchart LR
    src["Public sales data"] --> pipe["Pipeline<br/>bronze → silver → gold<br/>a quality check at each step"]
    pipe --> gold[("Four gold tables<br/>in Databricks")]
    gold --> check["Checks and<br/>calculations in code"]
    check --> app["Web app"]
    model["AI model"] <--> check
```

| | Measured result |
| --- | --- |
| Questions answered correctly, first try on unseen questions | **32 of 34** |
| Causes found for unseen job failures | **22 of 23** |
| Unusual days caught when half the orders are missing | **48%**; smaller problems are caught less often |

The [release checklist](docs/RELEASE_CHECKLIST.md) lists what was tested and what is still missing. Every scored run is [recorded in MLflow](docs/COMPARE_TEST_RUNS.md) for comparison. Despite the repository's name, nothing runs on AWS yet.

## Run the pipeline on your PC

It lands the source with checksum verification and builds bronze, silver and gold tables. A quality gate guards every layer, and every run is logged. The same code runs locally and as a Databricks job. The data is UCI Online Retail II (CC BY 4.0). See [Architecture](docs/ARCHITECTURE.md), the [KPI contract](docs/BUSINESS_KPIS.md) and the [decision records](docs/decisions/).

Needs Python 3.11 or later and Java 17. The first command installs about 1 GB of packages and can take several minutes.

```powershell
python -m venv .venv; .venv\Scripts\pip install -e ".[dev]"
.venv\Scripts\python -m retail_platform run --env local
.venv\Scripts\python -m pytest -q
```

To replay the history as a daily feed and load only what is new (after a full run):

```powershell
.venv\Scripts\python -m retail_platform simulate-feed --env local --days 1
.venv\Scripts\python -m retail_platform daily --env local
```

The first run downloads 45 MB into `data/landing/` (gitignored) and writes tables to `data/lakehouse/`. To deploy to Databricks, see [Deploying to Databricks](docs/DEPLOY_DATABRICKS.md). To delete it all again, see [Remove the project](docs/REMOVE.md).

## The web app

A local web page answers plain-English questions from the gold tables, with a chart, the definition used and the exact SQL. Generated SQL is checked before it runs: read-only, four tables, known functions. On questions it had not been tuned for, it got **23 of 24** and then **9 of 10** right; the failures are [described with the results](docs/ASK_YOUR_DATA.md#measured-results-2026-12-22). See [Ask your sales data](docs/ASK_YOUR_DATA.md).

The **Sales drops** page shows what drove a weekly or monthly fall: trading days, number of orders, order size or cancellations, and which countries and products moved most. The parts always add up to the total. It found the right cause and exact amount in **19 of 19** planted changes, after corrections to the test itself. See [Explain sales drops](docs/EXPLAIN_SALES_DROPS.md).

The **Unusual days** page lists days whose sales, orders or cancellations were far from normal, using fixed rules instead of AI. It caught **94%** or more of large planted problems, but only about half of the days with half their orders missing. See [Unusual days](docs/UNUSUAL_DAYS.md).

The **Failed runs** page explains why a Databricks job failed, with the log lines that show it and what to do. It found the true cause of **22 of 23** failures it had not seen before. See [Explain failed runs](docs/EXPLAIN_FAILED_RUNS.md).

The **Suggested checks** page studies the data and proposes checks the pipeline is missing, for you to approve or reject. On 138 later days they raised **no false alarms** and always caught **9 of 14** planted problems that the pipeline missed. Eight of them now run in the pipeline as warnings. See [Suggested checks](docs/SUGGESTED_CHECKS.md).

The **Project documents** page answers questions about the project from these documents and quotes its source. It got **51 of 56** new questions right on the first try. One miss was a confident wrong answer; its cause is fixed. See [Project documents](docs/ASK_THE_DOCUMENTS.md).

The **Usage and cost** page shows what the project used in Databricks, where it could use less, and what a month might cost on a paid account. The first three days came to **$14 at list prices** (nothing was charged), 86% of it for the database. See [Usage and cost](docs/USAGE_AND_COST.md).

```powershell
.venv\Scripts\pip install -e ".[ai]"
.venv\Scripts\python -m retail_ai.app_login setup   # once: the app's read-only login
.venv\Scripts\python -m retail_ai.app_login key     # once: its key
.venv\Scripts\python -m streamlit run apps/decision_intelligence/app.py
```

| Path | Contents |
| --- | --- |
| [`src/retail_ai/`](src/retail_ai/), [`apps/decision_intelligence/`](apps/decision_intelligence/) | Question answering, sales-drop analysis, unusual days, failure explanations, suggested data checks, usage and cost, and answers from the documents: SQL checks, contribution maths, runbook, scorers and web pages |
| [`evals/`](evals/) | Test questions with reference SQL, planted sales changes, failures caused on purpose, and the scored results |
| [`src/retail_platform/`](src/retail_platform/) | Pipeline package: `ingestion`, `bronze`, `silver`, `gold`, `quality`, `pipeline`, `feed`, `daily`, `storage`, `cli` |
| [`tests/`](tests/) | Unit tests per rule and metric, plus end-to-end pipeline tests (idempotency, failed-gate behaviour, daily load equals full load) |
| [`databricks.yml`](databricks.yml), [`databricks/`](databricks/) | Databricks Asset Bundle: serverless full-load job (land and bronze → silver → gold) and daily-load job, both verified on Free Edition 2026-12-21, a dashboard on the gold tables and an exploration notebook |
| [`.github/workflows/ci.yml`](.github/workflows/ci.yml) | Lint, tests, the SQLite demo check and the wheel build |

## Store return-rate demo (SQLite)

A small, separate example with made-up data. It needs only Python.

**Which stores had unusually high return rates in March 2026?** Open the local dashboard to see the flagged stores, verify the result against an expected CSV, and simulate a failed data load. The business rule flags stores with at least 50 completed-sale units and a return rate of 20% or higher.

| Flagged store | Units sold | Units returned | Return rate |
| --- | ---: | ---: | ---: |
| Seattle Downtown | 200 | 60 | 30.00% |
| Boston Back Bay | 100 | 20 | 20.00% |

**Review in two minutes.** From the repo root, run `python scripts/serve_demo.py`, then open [the local dashboard](http://127.0.0.1:8765/). Select **Simulate failed load** to see how the app reports a pipeline problem, then select **Run report** to recover. The [quickstart](docs/QUICKSTART.md) shows how to verify the API output and trace a failure to the server logs.

```text
Dashboard request → Local HTTP API → Load fixtures into SQLite → Run reference SQL
Dashboard table   ← Local HTTP API ← JSON result rows          ← Query result
```

The query measures units sold in March that were also returned in March. It attributes each return to the original selling store and excludes pending returns and canceled sales. Use the result to prioritize investigation into returns at flagged stores. The rate alone provides no evidence about the cause.

| Path | Contents |
| --- | --- |
| [`sql/seed.sql`](sql/seed.sql) | Table definitions and synthetic data, including deliberate boundary cases. |
| [`sql/failed_load.sql`](sql/failed_load.sql) | A return with a missing parent sale, used by the failure drill. |
| [`sql/store_return_rates.sql`](sql/store_return_rates.sql) | Read-only reference query with an explicit reporting window and thresholds. |
| [`expected/store_return_rates.csv`](expected/store_return_rates.csv) | Expected output for the checked-in fixtures and query. |
| [`scripts/retail_demo.py`](scripts/retail_demo.py) | Shared seed load and query logic for the API and command-line verification. |
| [`scripts/serve_demo.py`](scripts/serve_demo.py) and [`web/index.html`](web/index.html) | Loopback HTTP API and browser dashboard. |
| [`scripts/run_demo.py`](scripts/run_demo.py) | Verifies the direct query or the running API against the expected CSV. |
| [`scripts/run_sql.py`](scripts/run_sql.py) | Runs any SQL file or statement against a SQLite database, read-only by default, and prints each result as a table. |
| [`sql/exploration/`](sql/exploration/) | Schema inspection and source-data profiling queries with expected results. |
| [`sql/validation/`](sql/validation/) | Twenty data-quality checks and a load gate (completeness, uniqueness, validity, referential integrity, business consistency). |
| [`sql/troubleshooting/`](sql/troubleshooting/) | Eight reproducible return-rate bugs (join fan-out, date boundaries, status filters, integer division, rounding) with their wrong outputs. |
| [`data/sample/`](data/sample/) | The seed fixtures as CSV files, the source for the file-ingestion and Databricks exercises. |
| [`docs/DATA_SOURCES.md`](docs/DATA_SOURCES.md) | Origin, license, checksum, measured profile and limitations of every dataset (synthetic seed and UCI Online Retail II). |
| [`learning/`](learning/) | Hands-on learning modules and a progress tracker, kept separate from the engineering docs. |

The local demo uses Python’s standard library, SQLite, and a browser, with no package installs or cloud subscriptions. The reference result is the acceptance baseline for the planned cloud and AI milestones.

**Two databases.** The API builds a fresh in-memory SQLite database from `sql/seed.sql` for every request and discards it afterwards, so results never depend on leftover state. `retail-practice.sqlite` is a separate, persistent copy of the same fixtures for manual SQL practice. It is generated, excluded from Git, and can be rebuilt from the seed at any time ([instructions](learning/01_database_fundamentals.md#7-recovering-the-practice-database)). To inspect it without the pipeline, run `python scripts/run_sql.py sql/exploration/01_database_inspection.sql`.
