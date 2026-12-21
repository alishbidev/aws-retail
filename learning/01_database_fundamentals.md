# Module 1 · Database Fundamentals with the Retail Practice Database

**Goal:** understand what this database contains, how its tables relate, how the constraints protect the data, and how transactions let you undo mistakes.

## Learning objectives

- Explain the difference between the API's in-memory database and `retail-practice.sqlite`.
- Read an entity relationship diagram and name each table's primary and foreign keys.
- Predict which inserts a constraint will reject, and why.
- Use `BEGIN`, `COMMIT` and `ROLLBACK` safely.

## 1. Business context

A retailer wants to know which stores have unusually high return rates in March 2026, so that it can investigate them. Before trusting any number, an engineer has to know where the data lives and what rules it obeys.

## 2. Two databases, one set of fixtures

```mermaid
flowchart LR
    seed["sql/seed.sql<br/>(source of truth, in Git)"]
    subgraph API["Each API request (scripts/retail_demo.py)"]
        mem[(":memory: SQLite<br/>created → loaded → queried → discarded")]
    end
    practice[("retail-practice.sqlite<br/>persistent file, NOT in Git")]
    seed -->|"executescript in a transaction"| mem
    seed -->|"loaded once for practice"| practice
    mem -->|"store_return_rates.sql"| json["JSON → dashboard"]
    practice -->|"you, in DBeaver or run_sql.py"| you["manual SQL practice"]
```

| | API database | `retail-practice.sqlite` |
| --- | --- | --- |
| Where it lives | RAM only (`sqlite3.connect(":memory:")`) | A 20 KB file in the repo folder |
| Lifetime | One HTTP request, then destroyed | Until you delete it |
| Created by | `run_report()` in `scripts/retail_demo.py`, on every request | Loaded once from `sql/seed.sql` |
| Can you break it? | No. Every request starts clean. | **Yes.** Changes you commit persist. |
| In Git? | Not applicable | No. `.gitignore` excludes it, because generated databases are artifacts, not source. |
| Recovery | Automatic | Delete it and rebuild it from `sql/seed.sql` (see section 7) |

**Why this design?** The API is *idempotent*: the same request always gives the same answer, because it never depends on leftover state. The practice file is a sandbox where you are allowed to make mistakes. On 2026-12-20 its rows were verified to be identical to `sql/seed.sql`.

## 3. The data model

```mermaid
erDiagram
    stores ||--o{ sales_lines : "sells"
    sales_lines ||--o{ return_events : "may be returned in parts"
    stores {
        VARCHAR store_id PK "e.g. SEA"
        VARCHAR store_name "NOT NULL"
    }
    sales_lines {
        INTEGER sale_line_id PK
        VARCHAR store_id FK "→ stores"
        DATE sold_on "NOT NULL"
        INTEGER quantity "CHECK > 0"
        VARCHAR status "completed | canceled"
    }
    return_events {
        INTEGER return_id PK
        INTEGER sale_line_id FK "→ sales_lines"
        DATE returned_on "NOT NULL"
        INTEGER quantity "CHECK > 0"
        VARCHAR status "accepted | pending"
    }
```

Read the crow's-foot notation like this: **one** store has **zero or many** sales lines, and **one** sales line has **zero or many** return events. That last relationship is what makes partial returns possible, and it is also why careless joins double count (see Module 5 and `sql/troubleshooting/`).

**Grain** is what one row represents:

- `stores`: one row per store.
- `sales_lines`: one row per line sold (a store, a date and a quantity).
- `return_events`: one row per return transaction. A single sale line can have several.

## 4. Concepts

| Term | Plain meaning | Where it appears here |
| --- | --- | --- |
| **Table** | A grid of rows with fixed columns | `stores`, `sales_lines`, `return_events` |
| **Data type** | The kind of value a column holds | `INTEGER`, `VARCHAR(n)`, `DATE` |
| **Primary key (PK)** | The column that identifies each row uniquely | `store_id`, `sale_line_id`, `return_id` |
| **Foreign key (FK)** | A column that must match a PK in another table | `sales_lines.store_id → stores.store_id` |
| **NOT NULL** | The value is required | Every column here |
| **CHECK** | A rule each value must pass | `quantity > 0`, and `status IN (...)` |
| **UNIQUE** | No two rows may share the value | Implied by every primary key |
| **Referential integrity** | No child row points at a parent that doesn't exist | Enforced by the foreign keys |
| **Transaction** | A group of changes that succeed or fail together | `BEGIN … COMMIT` or `ROLLBACK` |

### Three SQLite quirks a professional should know

1. **Types are flexible.** `VARCHAR(3)` does not stop a 10-character value, and `DATE` is stored as text. SQLite uses *type affinity*, not strict types. PostgreSQL would reject both. That is why `sql/validation/01_data_quality_checks.sql` checks dates explicitly (DQ-13 and DQ-14).
2. **Foreign keys are OFF by default** on every new connection. The rule is defined in the file, but it is only enforced after `PRAGMA foreign_keys = ON;`. The API sets it, and `run_sql.py` sets it. Check whatever tool you use.
3. **`INTEGER PRIMARY KEY` is special.** It becomes the row's internal `rowid`, which makes key lookups very fast with no extra index.

## 5. Watch the constraints work

These results were run on a **disposable copy** of the practice database on 2026-12-20.

| Attempted insert | Result |
| --- | --- |
| `INSERT INTO return_events VALUES (100, 9999, '2026-03-30', 1, 'accepted');` | `FOREIGN KEY constraint failed`. Sale line 9999 does not exist. |
| `INSERT INTO sales_lines VALUES (999, 'SEA', '2026-03-10', -5, 'completed');` | `CHECK constraint failed: quantity > 0` |
| `INSERT INTO stores VALUES ('SEA', 'Dup');` | `UNIQUE constraint failed: stores.store_id`. A primary key is unique. |
| `INSERT INTO stores VALUES ('NYC', NULL);` | `NOT NULL constraint failed: stores.store_name` |
| The same orphan insert after `PRAGMA foreign_keys = OFF;` | **Succeeds silently.** `PRAGMA foreign_key_check;` then reports `return_events, 100, sales_lines`. |

The last row is the lesson: **a constraint you don't enforce is only a comment.** The failed-load drill in the API (`sql/failed_load.sql`) is exactly the first insert, and it fails because the API switches enforcement on.

## 6. Transactions: commit and rollback

A transaction is an "undo boundary". Nothing inside it is permanent until `COMMIT`. `ROLLBACK` throws all of it away.

```mermaid
sequenceDiagram
    participant You
    participant DB as SQLite
    You->>DB: BEGIN;
    You->>DB: UPDATE stores SET store_name='TEST NAME' WHERE store_id='DEN';
    You->>DB: SELECT store_name ... → 'TEST NAME' (visible only to you)
    You->>DB: ROLLBACK;
    You->>DB: SELECT store_name ... → 'Denver Union Station' (unchanged)
```

This exact sequence was verified on a copy. **Do it on a copy, not the practice file,** until you are comfortable. Make the copy in PowerShell from the repo folder:

```powershell
Copy-Item retail-practice.sqlite retail-sandbox.sqlite
```

`.gitignore` excludes it. In DBeaver, connect to `retail-sandbox.sqlite` and switch the toolbar from **Auto-Commit** to **Manual Commit**. In auto-commit mode every statement commits on its own, so `ROLLBACK` has nothing to undo.

In Manual Commit mode DBeaver opens the transaction for you, so start with the `UPDATE`. If you also type `BEGIN;` and get `cannot start a transaction within a transaction`, that is the reason, and it is harmless. In a plain SQL session with auto-commit, `BEGIN;` is required.

```sql
-- SQL editor, connected to retail-sandbox.sqlite, Manual Commit mode
-- (BEGIN; is implicit here)
UPDATE stores SET store_name = 'TEST NAME' WHERE store_id = 'DEN';
SELECT store_id, store_name FROM stores WHERE store_id = 'DEN';   -- TEST NAME
ROLLBACK;
SELECT store_id, store_name FROM stores WHERE store_id = 'DEN';   -- Denver Union Station
```

**How the API uses this:** `run_report()` runs `BEGIN;` followed by the whole seed and then commits. If any insert fails (such as the orphan return), it calls `rollback()` and logs `stage=seed_load status=failed`. The report never runs on half-loaded data. That is **atomicity**, the "A" in ACID.

## 7. Recovering the practice database

If you damage `retail-practice.sqlite`, rebuild it from the source of truth.

**PowerShell**, from the repo folder:

```powershell
Remove-Item retail-practice.sqlite
python -c "import sqlite3; c=sqlite3.connect('retail-practice.sqlite'); c.executescript(open('sql/seed.sql', encoding='utf-8').read()); c.commit()"
python scripts/run_sql.py --query "SELECT COUNT(*) AS stores FROM stores"
```

The last command should print a table showing `5`.

## 8. Production and AWS equivalents

| Here | Production | AWS |
| --- | --- | --- |
| SQLite file | A PostgreSQL or MySQL server with users and roles | Amazon RDS or Aurora PostgreSQL |
| `PRAGMA foreign_keys = ON` | Always enforced by the server | Same in RDS |
| Transaction around the seed | Load into a staging table, validate, then swap or merge in one transaction | Glue or Lambda job writes to staging, then `MERGE` |
| Delete the file and rebuild it | Restore from a backup or snapshot, or replay from the raw layer | RDS automated snapshots and point-in-time recovery; S3 raw zone for replay |

## Interview questions (try them before reading the answers)

1. Why does the API use an in-memory database for each request instead of the persistent file?
2. A sale line has two partial returns. What is the grain of `return_events`, and why does that matter for a join?
3. You inserted an orphan row and SQLite accepted it. What are the two possible reasons?
4. What is the difference between a primary key and a UNIQUE constraint?

<details><summary>Answers</summary>

1. Isolation and repeatability. Every request starts from identical fixtures, so the result is deterministic, and one request can't corrupt another. It is also cheap: 23 rows load in milliseconds.
2. One row per return event. Joining `sales_lines` to it produces one row per *return*, so a sale line's quantity repeats for each return and is over-counted when summed.
3. Foreign keys were off for that connection (`PRAGMA foreign_keys`), or the table has no foreign key declared on that column.
4. A primary key is UNIQUE and NOT NULL and identifies the row. A table has one primary key but may have many UNIQUE constraints. In SQLite a non-INTEGER primary key column can even hold NULL, a legacy quirk, which is one more reason to add NOT NULL as this schema does.

</details>

## Completion checklist

- [ ] I can explain the two databases in one sentence each.
- [ ] I can draw the ER diagram from memory.
- [ ] I made `retail-sandbox.sqlite` and ran the BEGIN / UPDATE / ROLLBACK sequence.
- [ ] I can say which constraint rejects each insert in section 5.
