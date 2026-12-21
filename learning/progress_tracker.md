# Learning Progress Tracker

Personal hands-on record. Engineering evidence for reviewers belongs in `docs/`. This file records what *you* have executed and understood.

**Status legend:** ⬜ not started · 🟨 materials ready, waiting for you · ✅ completed by you · 🤖 completed by Claude as a reference

**Focus (changed 2026-12-21):** your hands-on time goes to **Python** and **Databricks / PySpark**. Claude handles SQL-tool setup and basic SQL exercises and records them as worked references. SQL is still taught, but inside Spark SQL on Databricks.

## Module status

| # | Module | Status | Notes |
| --- | --- | --- | --- |
| 0 | [Environment setup](00_environment_setup.md) | 🤖 | Python 3.15.2, SQLite 3.53.4, Git, VS Code and Java 17 verified. DBeaver Community 26.3.0 installed 2026-12-21. |
| 1 | [Database fundamentals](01_database_fundamentals.md) | 🤖 | Reference material for keys, constraints and transactions. |
| 2 | [SQL exploration](02_sql_exploration.md) | 🤖 | Exercise 1 completed by Claude: [worked solutions](02_sql_exploration_solutions.md). |
| P1 | [Python for data engineering](P1_python_for_data_engineering.md) | 🟨 | **Your checkpoint:** finish `learning/exercises/p1_csv_loader.py` until `check_p1.py` shows 12/12. The checker was tested against a private reference solution and four common mistakes. |
| P2 | Python ingestion pipeline | ⬜ | CSV/JSON to a raw (bronze) layer, run metadata (run ID, counts, status), deduplication, idempotent re-runs. |
| P3 | Testing pipelines with pytest | ⬜ | Unit, boundary and reconciliation tests for the return-rate rules. First third-party package. |
| D1 | [Databricks Free Edition setup](D1_databricks_setup.md) | 🟨 | Account created by you on 2026-12-21; Free Edition confirmed from screenshots (Unity Catalog `workspace`, serverless). **Your checkpoint:** run `learning/databricks/D1_first_notebook.py`. |
| D2 | [Real data: download, land and profile Online Retail II](D2_real_data_profiling.md) | 🟨 | About 1.07M real transactions (CC BY 4.0). Checksum-verified download, bronze Delta table, 8 profiling queries with asserted results. Fully run locally by Claude on 2026-12-21. Sources: [docs/DATA_SOURCES.md](../docs/DATA_SOURCES.md). |
| D3 | Silver and gold on real data | 🤖 | **Built by Claude** in `src/retail_platform/` (see docs/ARCHITECTURE.md). Original plan: Planned. **Silver:** typed columns; deduplicate the 22,202-row sheet overlap and repeated lines; separate sales, cancellations, adjustments and fee codes; quarantine anomalies with a reason column. **Gold:** daily and monthly net revenue, cancellation (return) rate by country and product, customer metrics on identified customers only. **Reconciliation:** bronze = silver + quarantine, row for row. The rules come from your D2 Step 5 answers. |
| D3b | The seed rules on real data | ⬜ | Apply the documented return-rate contract to Online Retail II cancellations and document the approximations (no link to the original sale, no pending status). The seed stays the correctness test. |
| D4 | Incremental and orchestrated pipelines | ⬜ | Auto Loader, watermarks, Lakeflow Jobs, data-quality expectations. |
| D5 | Engineering practice | ⬜ | Git-backed code, Databricks Connect with local pytest (needs Python 3.12), Asset Bundles, GitHub Actions. |
| 7+ | AWS integration and AI | Roadmap | Databricks on AWS with S3; AI features per the delivery plan. Not started by design. |

### Environment notes for the Databricks path (checked 2026-12-21)

- **Databricks Free Edition** runs in the browser on serverless compute and needs no local Spark. It is the recommended way to learn PySpark here. Usage limits apply, so check its current terms when you sign up.
- **Local PySpark is possible but not first.** Java 17 is installed (`JAVA_HOME` is set). PySpark 4.3.0 lists Python 3.11–3.14, not 3.15. Writing files with Spark on Windows also needs Hadoop `winutils`. A separate Python 3.12 or 3.14 virtual environment would be required.
- **Databricks Connect 19.4.0** (local IDE to Databricks) requires **Python 3.12 exactly**. That is a D5 task.

## Repository audit snapshot (2026-12-20)

| Area | Finding |
| --- | --- |
| Working | Seed fixtures, reference SQL, CLI verification (`run_demo.py`), loopback API with a failed-load drill, dashboard. All independently reproduced. |
| Git | Repository initialised on `main` with **no commits**. All work is untracked and so has no history or backup yet. |
| Testing | One golden-file check (`run_demo.py`). No unit tests, no boundary tests, no CI. |
| Data quality | Constraints exist in the schema. Explicit validation SQL was added in this session (`sql/validation/`). |
| Docs | README and QUICKSTART are accurate and well written. No architecture, data dictionary or contract docs yet. |
| Model | Three tables only. No products, customers, dates or dimensional model yet (expected at this stage). |

## Exercise 1: First hands-on SQL checkpoint (🤖 completed by Claude, see [solutions](02_sql_exploration_solutions.md))

**Tool:** DBeaver connected to `retail-practice.sqlite` (read-only connection), **or** PowerShell with `python scripts/run_sql.py --query "..."` from the `aws-retail` folder.

**Rules:** write each query yourself. *Predict* the answer before you run it, then compare. Don't open the debugging script until you have finished.

### Part A: Run the provided scripts

1. Run `sql/exploration/01_database_inspection.sql` in full.
2. Run `sql/validation/01_data_quality_checks.sql` in full.

Report the row counts from Q8 and the DQ-GATE result.

### Part B: Write your own queries

| # | Question | Hint |
| --- | --- | --- |
| B1 | How many **completed** units did Seattle (SEA) sell **in March 2026**? | `WHERE` with three conditions; use `>= '2026-03-01'` and `< '2026-04-01'`. |
| B2 | List every return event for sale line **102**. For each one, say whether it counts toward the March report and why. | Compare `status` and `returned_on` with the rules in `docs/QUICKSTART.md`. |
| B3 | For each store and status, how many sales lines and how many units are there? | `GROUP BY store_id, status`. |
| B4 | What is the total of **accepted** return units per store, over **all dates**? Why is Seattle's figure bigger than the 60 in the report? | `JOIN` returns to sales to get `store_id`. |
| B5 | Which store has **no** sales lines? Write it two ways: once with `LEFT JOIN … IS NULL` and once with `NOT EXISTS`. | |

### Part C: Explain in your own words (2–3 sentences each)

- C1. What is the difference between `retail-practice.sqlite` and the database the API uses?
- C2. Why does the reference query sum returns per sale line *before* joining them to sales?

### What to send back

Paste your SQL and its output for B1–B5, and your answers to Part A and Part C. Mistakes are useful, so include them. They show what to focus on in Module 3.

## Session log

| Date | What happened |
| --- | --- |
| 2026-12-20 | Audited the repo; verified Python 3.15.2, SQLite 3.53.4, Git 2.56.1 and VS Code. Reproduced the CLI, API, failed-load and bad-request behaviour. Added `scripts/run_sql.py`, 4 SQL scripts and learning modules 0–2. All SQL validated on disposable copies, including a negative test of the data-quality checks. Issued Exercise 1. |
| 2026-12-21 | Installed DBeaver Community 26.3.0 (per-user, winget). The SQLite driver downloads on the first connection. |
| 2026-12-21 | Focus changed to Python and Databricks. Claude completed Exercise 1 ([solutions](02_sql_exploration_solutions.md)) and checked Java, PySpark and Databricks Connect requirements. |
| 2026-12-21 | Built Module P1 (walkthrough, CSV loader exercise, 12-check checker) and exported `data/sample/*.csv` from the seed. You created a Databricks Free Edition account. Built Module D1. |
| 2026-12-21 | You chose to have Claude build the platform end to end (learning continues on DataCamp). Built `src/retail_platform` (bronze, silver and gold with quality gates and a run log), tests, a Databricks bundle and CI. Full local run on 1,067,371 rows passed every gate. The learning modules below are paused. |
| 2026-12-21 | Decided to add a real dataset alongside the synthetic fixtures. Verified the Online Retail II license (CC BY 4.0) and checksum, profiled it locally, built Module D2, and wrote `docs/DATA_SOURCES.md`. |
