# Module D1 · Databricks Free Edition: Workspace, Unity Catalog, First Notebook

**Goal:** get the retail data into Databricks and reproduce the exact return-rate result (SEA 30.00%, BOS 20.00%) with PySpark and Spark SQL. Then save it as your first Delta table.

**Your workspace:** Databricks **Free Edition**, confirmed from your screenshots on 2026-12-21. The Catalog shows `workspace`, `system` and `samples`, and compute is serverless. **Time:** about 1.5 hours.

## 1. Learning objectives

- Find your way around the workspace: Workspace, Catalog, Compute, Jobs & Pipelines, SQL Editor.
- Understand the Unity Catalog hierarchy and where files and tables live.
- Upload files to a **volume** and read them with an explicit schema.
- Write the same transformation in Spark SQL and in the DataFrame API, and prove the two agree.
- Save a Delta table and read its history.

## 2. Business context

The SQLite demo shows the logic is right on 23 rows. Real retailers have billions of sales lines arriving from hundreds of stores. Databricks runs the *same* logic on a distributed engine (Spark) over files in cloud storage (S3 on AWS), with governance (Unity Catalog) and reliable tables (Delta Lake). The first rule of any migration: **reproduce the known answer before you scale it.**

## 3. How the pieces fit

```mermaid
flowchart LR
    subgraph laptop["Your PC (aws-retail repo)"]
        csv["data/sample/*.csv"]
        nb["learning/databricks/<br/>D1_first_notebook.py"]
    end
    subgraph dbx["Databricks Free Edition"]
        subgraph uc["Unity Catalog"]
            cat["catalog: workspace"] --> sch["schema: retail"]
            sch --> vol["volume: raw<br/>(files)"]
            sch --> tbl["table: store_return_rates<br/>(Delta)"]
        end
        note["notebook on<br/>serverless compute"]
    end
    csv -->|"upload in the browser"| vol
    nb -->|"Workspace → Import"| note
    vol -->|"spark.read.csv"| note
    note -->|"saveAsTable"| tbl
```

### Unity Catalog in one table

| Level | Your example | Like in SQLite or Postgres | Holds |
| --- | --- | --- | --- |
| Metastore | (one per region, managed for you) | The database server | Catalogs |
| **Catalog** | `workspace` | A database | Schemas |
| **Schema** | `retail` | A schema | Tables, views, volumes, functions |
| **Table** | `retail.store_return_rates` | A table | Rows, stored as Delta files |
| **Volume** | `retail.raw` | A folder on disk | Any files (CSV, JSON, images) |

The full name of a table is `catalog.schema.table`, for example `workspace.retail.store_return_rates`. Files in a volume have a path: `/Volumes/workspace/retail/raw/stores.csv`.

`samples` (under *Shares received*) is read-only demo data shared with you. `system` holds Databricks' own logs, billing usage and audit tables, which is useful later for the FinOps work.

## 4. Steps (browser)

### Step 1: Tour the workspace (5 minutes)

Click each item in the left sidebar and note what it shows.

| Sidebar | What it is for |
| --- | --- |
| **Workspace** | Your notebooks and files (like a file explorer) |
| **Catalog** | Unity Catalog: browse catalogs, schemas, tables and volumes |
| **Compute** | Clusters and SQL warehouses. Free Edition notebooks use **serverless** compute, so you don't start a cluster. |
| **Jobs & Pipelines** | Scheduled workflows (Module D4) |
| **SQL Editor** | Plain SQL against tables, using the Serverless Starter Warehouse |

### Step 2: Create the schema and volume

Open **SQL Editor**. Make sure the warehouse dropdown shows *Serverless Starter Warehouse*. Paste the two statements below and click **Run all**.

```sql
CREATE SCHEMA IF NOT EXISTS workspace.retail
  COMMENT 'AWS retail learning project';

CREATE VOLUME IF NOT EXISTS workspace.retail.raw
  COMMENT 'Landing zone for source CSV files';
```

Expected result: both statements succeed. In **Catalog**, refresh and expand **workspace → retail**. You should see **Volumes → raw**.

`IF NOT EXISTS` makes the script **idempotent**: running it again changes nothing and doesn't fail.

### Step 3: Upload the three CSV files

1. In **Catalog**, open **workspace → retail → raw** (the volume).
2. Click **Upload to this volume**.
3. Choose these three files from `C:\Users\yunus\Desktop\Data Engineering\aws-retail\data\sample\`: `stores.csv`, `sales_lines.csv` and `return_events.csv`.
4. Click **Upload**.

Expected result: the volume lists the three files (about 100–300 bytes each).

### Step 4: Import the notebook

1. Go to **Workspace** and open your home folder (your user name).
2. Click the **⋮** menu (or right-click) → **Import**.
3. Choose **File** and browse to `C:\Users\yunus\Desktop\Data Engineering\aws-retail\learning\databricks\D1_first_notebook.py`.
4. Click **Import**. The notebook opens with Markdown headings and code cells.

At the top right, connect it to **Serverless** compute if it doesn't connect automatically.

### Step 5: Run the notebook cell by cell

Press **Shift+Enter** on each cell, in order. Don't use *Run all* the first time: the point is to read each result.

| Cell | Expected result |
| --- | --- |
| Step 1 | Spark version, catalog `workspace`, and the three file names |
| Check 2 | `{'stores': 5, 'sales_lines': 9, 'return_events': 9}` ✅ |
| B3 and B5 explorations | The same numbers as `learning/02_sql_exploration_solutions.md`; `left_anti` returns DEN ✅ |
| Check 4 (Spark SQL) | SEA 200 / 60 / 30.00 and BOS 100 / 20 / 20.00 ✅ |
| Step 5 (DataFrame API) | The same two rows ✅ |
| Step 6 `explain` | A physical plan. Look for the join and aggregate operators. |
| Step 7 Delta table | The table saved, with 2 rows ✅ |
| `DESCRIBE HISTORY` | Version 0 (`CREATE OR REPLACE TABLE AS SELECT` or similar). Run Step 7 again and a version 1 appears. |

## 5. Validation

The notebook checks itself: every `assert` compares against the reference result in `expected/store_return_rates.csv`. For an independent check, run this in the **SQL Editor**:

```sql
SELECT * FROM workspace.retail.store_return_rates ORDER BY return_rate_pct DESC;
```

Expected result: exactly two rows, SEA and BOS. Three engines agreeing on the same answer from the same fixtures is **cross-engine reconciliation**: SQLite (`scripts/run_demo.py`), Spark SQL and the DataFrame API.

**What was tested before you ran it (2026-12-21):** on your PC, Claude ran every Python cell except the Delta save with local PySpark 4.3.0 (ANSI SQL mode on), reading `data/sample/` instead of the volume and using a throwaway environment. Checks 2 and 4, the B5 check and the Step 5 check all printed ✅. The Delta save (Step 7) and `DESCRIBE HISTORY` need Databricks and are tested for the first time when you run them.

## 6. Troubleshooting

| Error | Cause | Fix |
| --- | --- | --- |
| `[PATH_NOT_FOUND]` or `FileNotFoundException` in Step 1 | The files are in a different place | In Catalog, open the volume and copy the path shown. Paste it into `DATA_PATH`. |
| `Unexpected counts` in Check 2 | A file was uploaded twice under another name, or is the wrong file | Look at the file list printed in Step 1. Delete the extras in the volume. |
| `[MALFORMED_RECORD_IN_PARSING]` | A CSV row doesn't match the schema (FAILFAST mode) | The file was edited. Upload a fresh copy from `data/sample/`. |
| `SCHEMA_NOT_FOUND: retail` | Step 2 was skipped, or ran in another catalog | Rerun the Step 2 SQL. Check that `spark.catalog.currentCatalog()` is `workspace`. |
| `[UNRESOLVED_COLUMN]` in Step 5 | A typo in a column name or alias | Spark lists the column names that exist. Compare with the schema printed by `printSchema()`. |
| The notebook won't attach to compute | Free Edition usage limits, or serverless is still starting | Wait a minute and retry. Free Edition has daily usage limits. |
| `AssertionError` in Check 4 | The logic changed, or the data differs | Compare with `sql/store_return_rates.sql` line by line, and with Check 2's counts. |

## 7. Databricks Free Edition vs production

| Free Edition (now) | Production on AWS |
| --- | --- |
| One serverless workspace, with limits | Workspaces per environment (dev, test, prod) in your own AWS account |
| A volume backed by Databricks-managed storage | An **external location** on your own **S3** bucket, accessed through an IAM role |
| Upload by hand in the browser | Files arrive automatically (Auto Loader, Lakeflow Connect, `COPY INTO`) |
| You own everything | Unity Catalog grants: engineers write to bronze/silver, analysts read gold, the AI service reads approved views only |
| A notebook run by hand | Code in Git, deployed with Asset Bundles and run by Jobs (Modules D4–D5) |

## 8. Interview questions

1. What is the difference between a Unity Catalog **volume** and a **table**?
2. Why declare a schema instead of using `inferSchema`?
3. Spark is "lazy". What does that mean, and which line in the notebook actually starts the work?
4. What does Delta Lake add on top of Parquet files?
5. How did you prove the Spark result is correct?

<details><summary>Answers</summary>

1. A volume governs **files** of any format, accessed by path. A table governs **structured rows** with a schema, accessed by SQL name. Both are secured by Unity Catalog grants.
2. Inference reads the data an extra time, can guess wrong types (IDs as numbers, dates as strings), and changes silently when the data changes. A declared schema is a **contract**: bad data fails loudly.
3. Transformations (`filter`, `join`, `groupBy`) only build a plan. Actions (`count`, `collect`, `display`, `write`) execute it, which lets Spark optimise the whole plan first. In the notebook, `stores.count()` in Check 2 is the first action.
4. A transaction log (`_delta_log`) gives ACID commits, versioned history (time travel), schema enforcement, `MERGE`, `UPDATE` and `DELETE`, and concurrent-writer safety.
5. The same fixtures and business rules give an identical result in three independent implementations (SQLite, Spark SQL, PySpark), checked automatically against a versioned expected file.

</details>

## 9. Completion checklist

- [ ] The schema `workspace.retail` and volume `raw` exist.
- [ ] The three CSVs are uploaded to the volume.
- [ ] Every notebook check printed ✅.
- [ ] `DESCRIBE HISTORY` shows at least 2 versions after running Step 7 twice.
- [ ] The SQL Editor query returns SEA and BOS.
- [ ] I shared the Step 1 output, my ✅ list or errors, and the history result.

**Next:** Module D2 ([D2_real_data_profiling.md](D2_real_data_profiling.md)) loads about 1.07M real transactions (UCI Online Retail II) into bronze and profiles them. D3 then builds silver and gold on that data.
