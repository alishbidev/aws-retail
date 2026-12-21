# Module 2 · Running SQL Yourself: Exploration and Validation

**Goal:** connect to the practice database with a real SQL tool, run queries independently of the Python pipeline, and understand what each result means.

## Learning objectives

- Connect DBeaver (or `run_sql.py`) to `retail-practice.sqlite`.
- Inspect tables, columns, keys and relationships.
- Run single statements and whole scripts.
- Profile source data and run data-quality checks.
- Export a result to CSV.

## 1. Business context

Before an analyst trusts "Seattle's return rate is 30%", someone has to confirm that the source data is complete, valid and consistent. Exploration and validation queries are that "someone". Pipelines in production run exactly these checks automatically before they publish a number.

## 2. Where SQL fits in the flow

```mermaid
flowchart LR
    db[("retail-practice.sqlite")]
    subgraph scripts["sql/ (in Git)"]
        a["exploration/01_database_inspection.sql<br/>what exists?"]
        b["exploration/02_source_data_analysis.sql<br/>what does the data look like?"]
        c["validation/01_data_quality_checks.sql<br/>is it trustworthy?"]
        d["troubleshooting/01_return_rate_debugging.sql<br/>why would a number be wrong?"]
        e["store_return_rates.sql<br/>the business answer"]
    end
    tool["DBeaver or scripts/run_sql.py"]
    a & b & c & d & e --> tool --> db
```

| File | Statements | What it proves | Verified result on 2026-12-20 |
| --- | ---: | --- | --- |
| `sql/exploration/01_database_inspection.sql` | 9 | Tables, columns, keys, indexes, row counts, integrity | 3 tables; 5 / 9 / 9 rows; 2 foreign keys; integrity `ok` |
| `sql/exploration/02_source_data_analysis.sql` | 12 | Samples, statuses, date ranges, freshness, partial returns, reconciliation | 12 results, each matching the `Expected:` comment above its query |
| `sql/validation/01_data_quality_checks.sql` | 7 | 20 checks and a load gate | 19 PASS, 1 WARN (Denver has no sales), gate `PROCEED` |
| `sql/troubleshooting/01_return_rate_debugging.sql` | 12 | Eight realistic bugs and their wrong outputs | Each bug reproduces its documented wrong number |

The validation script was also run against a deliberately corrupted copy. It flagged 11 FAIL results and the gate returned `STOP`, which shows that the checks detect real problems rather than always passing. Every script was run on the real practice file in read-only mode, and the file's SHA-256 hash was identical before and after.

## 3. Manual execution guide (DBeaver)

### Step 1: Open the tool

**Start menu → DBeaver.** On first launch it may offer a sample database. Decline it.

### Step 2: Connect to the practice database

1. Click the **New Database Connection** button, the plug icon with a `+` at the top left. Or use the menu **Database → New Database Connection**.
2. Choose **SQLite** and click **Next**.
3. In **Path**, click **Open…** and pick `C:\Users\yunus\Desktop\Data Engineering\aws-retail\retail-practice.sqlite`.
4. Click **Test Connection**. If DBeaver offers to **download driver files**, accept. This is the SQLite JDBC driver, downloaded once from Maven Central. Expect a **Connected** message.
5. Click **Finish**. A connection named `retail-practice.sqlite` appears in **Database Navigator** on the left.

> **Safety tip:** right-click the connection → **Edit Connection** → **General** → tick **Read-only connection**. You can't damage the file by accident. Use `retail-sandbox.sqlite` (Module 1) for anything that writes.

### Step 3: View the tables

In Database Navigator, expand **retail-practice.sqlite → Tables**. You should see `return_events`, `sales_lines` and `stores`.

Double-click `sales_lines`. The tabs show the following.

| Tab | What you learn |
| --- | --- |
| **Properties → Columns** | Names, data types, NOT NULL |
| **Properties → Constraints** | The primary key |
| **Properties → Foreign Keys** | `store_id → stores` |
| **Properties → DDL** | The exact `CREATE TABLE` |
| **Data** | The rows themselves (browse, filter, sort) |
| **ER Diagram** | The relationship lines, drawn for you |

### Step 4: Run your first SELECT

Open an editor: right-click the connection → **SQL Editor → Open SQL script** (or press **Ctrl+]**). Type:

```sql
SELECT * FROM stores ORDER BY store_id;
```

Put the cursor on the line and press **Ctrl+Enter**, which runs the current statement. Expected result: 5 rows, from AUS Austin Central to SEA Seattle Downtown.

### Step 5: Count records

```sql
SELECT COUNT(*) AS row_count FROM sales_lines;
```

Expected result: `9`.

### Step 6: Inspect the relationships

```sql
SELECT * FROM pragma_foreign_key_list('return_events');
SELECT * FROM pragma_foreign_key_list('sales_lines');
```

Expected result: `return_events.sale_line_id → sales_lines.sale_line_id` and `sales_lines.store_id → stores.store_id`. Compare this with the **ER Diagram** tab: the lines are the same relationships.

### Step 7: Run a whole script

**File → Open File…** and open `sql\exploration\01_database_inspection.sql`. Make sure the editor's active connection (toolbar dropdown) is `retail-practice.sqlite`. Press **Alt+X**, which runs the script. DBeaver opens one result tab per statement. Compare each one with the `Expected:` comment above its query.

| Shortcut | Action |
| --- | --- |
| Ctrl+Enter | Run the statement under the cursor |
| Alt+X | Run the whole script |
| Ctrl+Shift+E | Show the execution plan |
| Ctrl+Space | Autocomplete |

### Step 8: Export a result

In a result grid, right-click → **Export data… → CSV**, choose a folder **outside** the repo (for example your Documents), then **Proceed**.

## 4. The same steps without DBeaver

**Environment: PowerShell** in the `aws-retail` folder. `run_sql.py` opens the database **read-only** unless you pass `--write`.

```powershell
python scripts/run_sql.py --query "SELECT * FROM stores ORDER BY store_id"
```

```powershell
python scripts/run_sql.py --query "SELECT COUNT(*) AS row_count FROM sales_lines"
```

```powershell
python scripts/run_sql.py sql/exploration/01_database_inspection.sql
```

```powershell
python scripts/run_sql.py sql/validation/01_data_quality_checks.sql
```

Each result set starts with `=== [n] Qn. title`, so you can match it to the explanation in the file. The exit code is `0` when every statement ran, and `1` if any statement raised an error.

## 5. Understanding the results

| You see | It means |
| --- | --- |
| `sales_lines` has dates from 2026-02-28 to 2026-04-01 | The source holds more than March. The report must filter deliberately. |
| Sale line 102 has 3 return events | Partial returns exist, so joins must aggregate returns first. |
| Return 4 is `pending` | It is not yet a confirmed return, so it is excluded. |
| DQ-19 WARN: Denver has no sales | Not an error. Denver correctly produces no return rate. |
| `rule_outcome` in source analysis Q12 | Exactly which rule includes or excludes each return. This explains the final report row by row. |

## 6. Troubleshooting

| Problem | Cause | Fix |
| --- | --- | --- |
| `no such table: stores` | You connected to the wrong file, or a new empty one. SQLite **creates** a blank file when the path is wrong. | Check the connection path. Delete any stray empty `.sqlite` file. |
| `attempt to write a readonly database` | Read-only mode is working as intended | Use `retail-sandbox.sqlite` for changes. |
| `database is locked` | Another program (a DBeaver transaction, another script) holds a write lock | Commit or roll back in DBeaver, or disconnect it. |
| Foreign key check finds nothing, yet an orphan exists | Enforcement is off on that connection | Run `PRAGMA foreign_keys;`. If it returns 0, run `PRAGMA foreign_keys = ON;` |
| Alt+X runs only part of the script | A statement has a syntax error | Read the error tab and fix the statement it names. |

## 7. Production and AWS equivalents

- **Exploration** becomes data profiling in a notebook or tools such as dbt's `dbt docs` and the catalogs. On AWS, Athena queries over S3 data and the Glue Data Catalog for schemas.
- **Validation** becomes `dbt test`, Great Expectations or Soda, run by the orchestrator before publishing. On AWS, Glue Data Quality rules (DQDL) with CloudWatch alarms. The `DQ-GATE` query here is the same idea as a failing test that blocks a DAG task.
- **The SQL tool** stays DBeaver: it connects to RDS, Athena and Snowflake with the same workflow.

## Interview questions

1. Why should a data-quality check return the *failing rows*, not just PASS or FAIL?
2. What does `LEFT JOIN ... WHERE right_table.id IS NULL` find?
3. A check passes on clean data. How do you prove it actually works?
4. Why compare `return_rate >= 20` on the unrounded value?

<details><summary>Answers</summary>

1. A count tells you *that* something is wrong. The rows tell you *what* to fix and where it came from. Pipelines usually log the count and quarantine the rows.
2. Rows in the left table with no match on the right, which are orphans. It is the standard anti-join pattern.
3. Run it against data with known, planted defects (a negative test) and confirm that it fails. That was done here with a corrupted copy.
4. Rounding can push 19.996% to 20.00% and create a false flag. Debugging script BUG 8 shows the case.

</details>

## Practical assignment: your first checkpoint

See [progress_tracker.md](progress_tracker.md), **Exercise 1**.

## Completion checklist

- [ ] Connected DBeaver (or used `run_sql.py`) to `retail-practice.sqlite`.
- [ ] Ran a single statement with Ctrl+Enter and a whole script with Alt+X.
- [ ] Found the primary and foreign keys in the GUI **and** with SQL.
- [ ] Ran the data-quality script and can explain why DQ-19 is a WARN.
- [ ] Exported one result to CSV.
- [ ] Completed Exercise 1 and shared the results.
