# Module P1 · Python for Data Engineering

**Goal:** read the repo's existing pipeline code with full understanding, then write your own CSV-to-database loader that is atomic, idempotent and observable, the three properties every production loader needs.

**Time:** about 2–3 hours. **New installs:** none (standard library only).

## 1. Learning objectives

By the end you can:

- Explain every line of `scripts/retail_demo.py`.
- Use `pathlib`, `csv`, `sqlite3`, `logging` and exceptions the way data engineers use them.
- Load files into a database inside one transaction, and prove that a failure leaves nothing half-loaded.
- Make a load safe to re-run (idempotent) and traceable (run ID and row-count logs).
- Explain why SQL values must use `?` placeholders.

## 2. Business context

The retailer's sales and returns arrive as files from store systems. Before anyone can calculate a return rate, the files must be loaded correctly:

- **All or nothing.** A dashboard computed from half a load is worse than no dashboard.
- **Safe to re-run.** When a job fails at 2 a.m., the on-call engineer just runs it again.
- **Traceable.** "How many rows did Tuesday's run load?" must have an answer.

Today the API loads its data from a SQL file. In this module you build the first piece of the real ingestion layer: loading **CSV files** like the ones store systems export. The same design carries straight into Databricks (Module D3), where the files land in a volume and the tables are Delta.

## 3. Architecture

```mermaid
flowchart LR
    subgraph sources["data/sample/ (CSV files, in Git)"]
        s1[stores.csv]
        s2[sales_lines.csv]
        s3[return_events.csv]
    end
    subgraph loader["learning/exercises/p1_csv_loader.py (you write this)"]
        r["read_csv()<br/>text rows"] --> p["to_row_tuple()<br/>parse_positive_int()<br/>typed rows"]
        p --> t["run_load()<br/>ONE transaction"]
    end
    schema["sql/seed.sql<br/>CREATE TABLE only"] --> t
    s1 & s2 & s3 --> r
    t --> db[("output/p1_loaded.sqlite<br/>not in Git")]
    t --> log["log lines<br/>run=… stage=… rows=…"]
    db --> q["sql/store_return_rates.sql"] --> exp["matches expected/<br/>store_return_rates.csv"]
```

The pipeline has three stages, and each one has its own failure type:

| Stage | Can fail because | Error you raise |
| --- | --- | --- |
| **read** | The file is missing or unreadable | `LoadError("read", …)` |
| **parse** | A value is wrong, such as quantity `abc` or `-5` | `LoadError("parse", …)` |
| **insert** | The database rejects a row: orphan foreign key, duplicate key or a failed CHECK | `LoadError("insert", …)` |

Naming the stage is exactly what the existing API does with `stage=seed_load` and `stage=reference_query`. The first question in any incident is "*where* did it fail?"

## 4. Understand the existing code first

Open `scripts/retail_demo.py` in VS Code: run `code scripts/retail_demo.py` in PowerShell from the `aws-retail` folder. It is 44 lines. Here is what each part does.

```python
REPO_ROOT = Path(__file__).resolve().parents[1]
```

- `__file__` is this script's path.
- `.resolve()` makes it absolute.
- `.parents[1]` goes up two levels: from `scripts/retail_demo.py` to `aws-retail`.

**Why:** the script finds `sql/seed.sql` no matter which folder you run it from. Hard-coded paths like `C:\Users\...` break on every other machine.

```python
LOGGER = logging.getLogger(__name__)
```

This creates a named logger instead of using `print`. Logs carry a level (INFO, ERROR), a timestamp, and a name that production tools can filter on.

```python
class ReportError(Exception):
    def __init__(self, stage: str):
        super().__init__(stage)
        self.stage = stage
```

A **custom exception** carries the failed stage. The API reads `error.stage` to choose the HTTP 500 message. Callers catch *one* clear error type instead of every possible `sqlite3` or `OSError` subtype.

```python
def run_report(*, simulate_failed_load: bool = False, run_id: str = "cli") -> list[dict]:
```

- The `*` makes every argument **keyword-only**. A caller must write `run_report(simulate_failed_load=True)`, never `run_report(True)`. A bare `True` is unreadable at the call site.
- `-> list[dict]` is a **type hint**. Python doesn't enforce it, but VS Code (Pylance) and readers use it.

```python
    with closing(sqlite3.connect(":memory:")) as connection:
```

- `closing(...)` guarantees `connection.close()` runs, even when an exception escapes.
- `":memory:"` creates a database in RAM.

**Watch out:** `with connection:` on its own does **not** close the connection. It only commits or rolls back. That is a common mistake.

```python
        connection.row_factory = sqlite3.Row
```

Rows come back as dictionary-like objects, so `row["store_id"]` works. That is how `dict(row)` later turns rows into the JSON the API returns.

```python
            connection.execute("PRAGMA foreign_keys = ON")
            connection.executescript("BEGIN;\n" + seed_sql)
            connection.commit()
        except (OSError, sqlite3.Error) as error:
            connection.rollback()
            LOGGER.error("run=%s stage=seed_load status=failed error=%s", run_id, error)
            raise ReportError("seed_load") from error
```

- Foreign keys are **off by default** in SQLite (Module 1), so the code switches them on.
- `BEGIN;` opens one transaction around the whole seed. If any insert fails, `rollback()` discards everything.
- `raise ... from error` **chains** the exceptions: the original `IntegrityError` survives as `error.__cause__` for debugging.

```python
        connection.execute("PRAGMA query_only = ON")
```

From this point on the connection cannot change data. This is defence in depth: even a bad reference query can't modify anything. Read-only access is also how the AI text-to-SQL feature will be secured later.

```python
        LOGGER.info("run=%s stage=reference_query status=ok rows=%d", run_id, len(rows))
```

- The log uses `key=value` pairs, a lightweight **structured log**. You can search for `run=<id>` to see a whole run.
- `%s` with arguments, rather than an f-string, means the text is only built if the log level is enabled.

## 5. Try it in the Python shell

**Environment: Python shell.** In PowerShell, from the `aws-retail` folder, type `python`. The prompt changes to `>>>`. Type each line after `>>>`; the line below it is the output to expect. These outputs were verified on 2026-12-21 with Python 3.15.2.

```python
>>> import sqlite3, csv
>>> from pathlib import Path
>>> Path("scripts/retail_demo.py").resolve().parents[1]
WindowsPath('C:/Users/yunus/Desktop/Data Engineering/aws-retail')

>>> connection = sqlite3.connect(":memory:")
>>> connection.execute("SELECT 1 + 1").fetchone()
(2,)

>>> with open("data/sample/stores.csv", encoding="utf-8", newline="") as file:
...     rows = list(csv.DictReader(file))
...
>>> len(rows), rows[0]
(5, {'store_id': 'AUS', 'store_name': 'Austin Central'})
```

On the line starting `...`, press Enter once more to finish the block.

**Every CSV value is text.** `rows[0]` holds strings, so `"100"` is not `100`. Converting types is the loader's job.

```python
>>> int("abc")
Traceback (most recent call last):
  ...
ValueError: invalid literal for int() with base 10: 'abc'
```

Python's own error message doesn't say *which column* or *which file*. That is why you will wrap it in your own message.

**A transaction rolls back as a unit.** This is the most important demo.

```python
>>> db = sqlite3.connect(":memory:")
>>> db.execute("CREATE TABLE t (x INTEGER CHECK (x > 0))")
<sqlite3.Cursor object at 0x...>          # normal: execute() returns a cursor
>>> try:
...     with db:                                # BEGIN ... COMMIT, or ROLLBACK on error
...         db.execute("INSERT INTO t VALUES (1)")
...         db.execute("INSERT INTO t VALUES (-1)")   # fails the CHECK
... except sqlite3.IntegrityError as error:
...     print("IntegrityError:", error)
...
IntegrityError: CHECK constraint failed: x > 0
>>> db.execute("SELECT COUNT(*) FROM t").fetchone()
(0,)
```

The good row `1` was rolled back too. That is **atomicity**.

**Run the real pipeline from the shell.**

```python
>>> import sys; sys.path.insert(0, "scripts")
>>> import retail_demo
>>> retail_demo.run_report()[0]
{'store_id': 'SEA', 'store_name': 'Seattle Downtown', 'sold_units': 200, 'returned_units': 60, 'return_rate_pct': 30.0}
>>> try:
...     retail_demo.run_report(simulate_failed_load=True)
... except retail_demo.ReportError as error:
...     print(error.stage, repr(error.__cause__))
...
run=cli stage=seed_load status=failed error=FOREIGN KEY constraint failed
seed_load IntegrityError('FOREIGN KEY constraint failed')
```

Notice that the ERROR line printed but no INFO lines did. Without `logging.basicConfig(level=logging.INFO)`, Python shows only WARNING and above. A pipeline with "missing logs" is often just one with no logging configuration.

Type `exit()` to leave the shell.

## 6. Concepts you will use

| Concept | One-line meaning | Used in |
| --- | --- | --- |
| `pathlib.Path` | File paths as objects: `/` joins them, and `.exists()`, `.unlink()` and `.mkdir()` work on them | All four TODOs |
| `csv.DictReader` | Reads a CSV file into one dictionary per row, keyed by the header | TODO 1 |
| `with` block | Guarantees clean-up (closing a file, committing or rolling back a transaction) | TODOs 1 and 4 |
| Exceptions | `raise` signals a problem; `try/except` handles it; `from error` keeps the cause | TODOs 2 and 4 |
| Type conversion | Text from files must become `int`, `date` and so on, with validation | TODOs 2 and 3 |
| `executemany` | Inserts many rows with one prepared statement, which is faster and safe | TODO 4 |
| `?` placeholders | The database receives values separately from the SQL text | TODO 4 |
| Idempotency | Running twice gives the same end state as running once | TODO 4 |
| Logging | Levelled, timestamped, searchable messages instead of `print` | TODO 4 |

### Why `?` placeholders matter

```python
# WRONG: builds SQL from data
connection.execute(f"INSERT INTO stores VALUES ('{store_id}', '{store_name}')")

# RIGHT: SQL and data travel separately
connection.execute("INSERT INTO stores VALUES (?, ?)", (store_id, store_name))
```

With the wrong version, a store named `O'Hare` breaks the SQL. A value like `x'); DROP TABLE stores; --` becomes **SQL injection**. Check 4f tests exactly this.

## 7. Exercise P1: write the loader

**Files**

| File | Role |
| --- | --- |
| `learning/exercises/p1_csv_loader.py` | **Your file.** Four functions marked `TODO`. Each docstring states its requirements, with examples and a hint. |
| `learning/exercises/check_p1.py` | The automatic checker: 12 checks, each printing PASS or FAIL with a hint. Don't edit it. |
| `data/sample/*.csv` | Source data, exported from `sql/seed.sql`. Don't edit it, because the checker compares against it. |

**Environment: VS Code + PowerShell** (the VS Code terminal works: Terminal → New Terminal), from the `aws-retail` folder.

1. Open the exercise:

   ```powershell
   code learning/exercises/p1_csv_loader.py
   ```

2. Run the checker before writing anything:

   ```powershell
   python learning/exercises/check_p1.py
   ```

   Expected output: every line shows `TODO` (or `FAIL ... skipped: check 4a must pass first`), then `0/12 checks passed.`
3. Do **TODO 1**, save the file, and rerun the checker. Check 1 turns `PASS`.
4. Repeat for TODOs 2, 3 and 4, in that order. TODO 4 is the main work: read its lettered requirements a–h carefully.
5. When you see `12/12 checks passed.`, run the loader for real:

   ```powershell
   python learning/exercises/p1_csv_loader.py
   ```

   Expected output: three INFO lines (`stage=load table=... status=ok rows=5/9/9`), then `Loaded {'stores': 5, 'sales_lines': 9, 'return_events': 9} into ...p1_loaded.sqlite`.
6. Prove your database is right with the SQL runner, which is independent of your code:

   ```powershell
   python scripts/run_sql.py sql/store_return_rates.sql --db learning/exercises/output/p1_loaded.sqlite
   ```

   Expected output: SEA 200 / 60 / 30.0 and BOS 100 / 20 / 20.0.

**Rules:** standard library only, no AI-generated code, and don't look at other solutions. Getting stuck is the point. Read the FAIL hint, add a `print()` to see a value, then try again.

### What the checks prove

| Check | Property it proves |
| --- | --- |
| 1–3 | The building blocks read, convert and validate correctly |
| 4a–4c | The loaded data equals the source, and the business query still gives the reference answer (**reconciliation**) |
| 4d | Re-running doesn't double the data (**idempotency**) |
| 4e | Every run leaves a traceable log (**observability**) |
| 4f | Values can't break the SQL (**injection safety**) |
| 4g | A bad row leaves *nothing* loaded (**atomicity**) |
| 4h–4i | Bad data and missing files fail early with the right stage (**fail fast, clear errors**) |

## 8. Troubleshooting

| You see | Likely cause | Fix |
| --- | --- | --- |
| `FAIL 1 ... first row was {'\ufeffstore_id': ...}` | The CSV was re-saved with a byte-order mark (BOM), typically by Excel | Don't edit `data/sample/` in Excel. Undo the change, or regenerate the files by exporting the tables from `sql/seed.sql` again. Reading with `encoding="utf-8-sig"` also tolerates a BOM. |
| `4d ... Rows were added twice` | The file isn't deleted before loading | `db_path.unlink(missing_ok=True)` |
| `4g ... The transaction did not roll back` | One `with connection:` per table, or foreign keys off | Put every insert inside a **single** `with connection:` block, after the PRAGMA |
| `4g ... loaded without error` | `PRAGMA foreign_keys = ON` is missing or comes after the inserts | Run it right after `connect()` |
| `sqlite3.OperationalError: unable to open database file` | The output folder doesn't exist | `db_path.parent.mkdir(parents=True, exist_ok=True)` |
| `sqlite3.OperationalError: table stores already exists` | `create_schema` ran on an old file | Delete the file first (idempotency again) |
| `PermissionError` on `unlink` | DBeaver or another program has the file open | Disconnect DBeaver from `p1_loaded.sqlite` |
| No INFO lines when you run the loader | Logging isn't configured | `main()` configures it. Run the file directly, not via the shell. |

**Debugging technique:** when a check fails, reproduce it in the Python shell.

```python
>>> import sys; sys.path.insert(0, "learning/exercises")
>>> import p1_csv_loader as m
>>> m.parse_positive_int("abc", "quantity")
```

You see the actual behaviour immediately. After you edit the file, restart the shell, or run `import importlib; importlib.reload(m)`.

## 9. Production equivalent

| This exercise | Production |
| --- | --- |
| Delete the file and rebuild it | Write to a **staging** table, validate, then swap it in or `MERGE` in one transaction. Never delete the live table first. |
| A local log line per table | Structured JSON logs plus a **run metadata table** (run_id, start and end time, counts, status, error). That table is Module P2. |
| Reject the whole file on one bad row | Often: move bad rows to a **quarantine** table with the reason, load the good rows, and alert if the reject rate exceeds a threshold. That is a business decision. |
| CSV files in `data/sample` | Files landing in object storage, with schemas enforced and versioned |
| `check_p1.py` | `pytest` tests run in CI on every pull request (Module P3) |

## 10. Databricks and AWS equivalent

| This exercise | Databricks on AWS |
| --- | --- |
| `data/sample/*.csv` | Files in a Unity Catalog **volume** backed by **S3** |
| `csv.DictReader` and type parsing | `spark.read.option("header", True).schema(schema).csv(path)`, with an explicit schema rather than inferred types |
| Rejecting bad values | `mode="FAILFAST"`, or `badRecordsPath` and the `_rescued_data` column for quarantine |
| SQLite transaction | **Delta Lake** ACID writes: a failed write commits nothing |
| Delete and reload | `CREATE OR REPLACE TABLE`, or an idempotent `MERGE INTO` |
| Foreign key enforcement | Unity Catalog FK constraints are **informational only** (not enforced), so pipelines check orphans themselves, as DQ-16 does |
| Run ID and log lines | Job run ID, the event log, and a custom audit table |

## 11. Interview questions (answer before you check)

1. What does "idempotent pipeline" mean, and how did you make this loader idempotent?
2. Why validate and parse *every* row before inserting *any*?
3. What is the difference between `with connection:` and `with closing(connection):` in `sqlite3`?
4. Why are f-strings dangerous for SQL values but fine for table names in this loader?
5. A load fails at 3 a.m. What do your log lines let the on-call engineer answer?

<details><summary>Answers</summary>

1. Running it once or many times gives the same end state. The loader deletes and rebuilds its output, so a re-run can never double rows. In production, `MERGE` on a natural key gives the same guarantee without deleting.
2. Fail fast and cheaply: a parse error is found before any database work. The transaction is then purely about database rules, so the stage in the error tells you exactly which kind of problem occurred.
3. `with connection:` manages a **transaction**: it commits on success and rolls back on an exception, but leaves the connection open. `closing()` **closes** the connection. You usually need both.
4. Values come from outside (the files) and are untrusted. Table and column names here come from the code's own `TABLES` constant, so they are trusted. Placeholders can't be used for identifiers anyway, only for values.
5. Which run (the run ID), which stage failed, which table loaded before it, how many rows, and the database's error message. In other words: where to look, and whether anything was left half-loaded. Thanks to atomicity, nothing was.

</details>

## 12. Completion checklist

- [ ] I can explain each section of `scripts/retail_demo.py` without notes.
- [ ] I ran the shell demos in section 5 and saw the rollback leave 0 rows.
- [ ] `python learning/exercises/check_p1.py` shows `12/12 checks passed.`
- [ ] `run_sql.py` on my `p1_loaded.sqlite` shows SEA 30.0 and BOS 20.0.
- [ ] I answered the five interview questions in my own words.
- [ ] I shared my checker output, my `run_load` function, and anything that confused me.

**Next:** Module P2 turns this loader into a pipeline with a run metadata table, quarantined bad rows, deduplication, and incremental loads.
