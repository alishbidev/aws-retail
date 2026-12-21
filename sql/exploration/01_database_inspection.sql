-- =====================================================================
-- 01_database_inspection.sql
-- Purpose : Learn what is inside a SQLite database before querying data.
-- Database: retail-practice.sqlite (or any copy of it)
-- Safety  : Read-only. Every statement is a SELECT. Nothing is changed.
-- Run     : DBeaver  -> open this file, Alt+X runs the whole script,
--                       Ctrl+Enter runs only the statement under the cursor.
--           Python   -> python scripts/run_sql.py sql/exploration/01_database_inspection.sql
-- Verified: SQLite 3.53.4 against a copy of retail-practice.sqlite, 2026-12-20.
-- =====================================================================


-- Q1. Which tables exist?
-- Why : sqlite_master is SQLite's own catalog (other databases call it the
--       information schema). It lists every table, index, view and trigger.
-- Expected (3 rows): return_events, sales_lines, stores
SELECT name, type
FROM sqlite_master
WHERE type = 'table'
  AND name NOT LIKE 'sqlite_%'
ORDER BY name;


-- Q2. Which other objects exist (indexes, views, triggers)?
-- Expected (1 row): sqlite_autoindex_stores_1 | index | stores
-- Why only one? stores.store_id is VARCHAR, so SQLite builds a hidden index
-- to enforce its PRIMARY KEY. sale_line_id and return_id are INTEGER PRIMARY
-- KEY columns, which become the table's internal rowid and need no index.
-- There are NO indexes on the foreign key columns. Fine for 9 rows; at
-- millions of rows, joins on sale_line_id would need one (see Module 5).
SELECT name, type, tbl_name
FROM sqlite_master
WHERE type IN ('index', 'view', 'trigger')
ORDER BY type, name;


-- Q3. The exact CREATE TABLE statements (the schema as written).
-- Expected (3 rows): the DDL from sql/seed.sql, character for character.
SELECT name, sql
FROM sqlite_master
WHERE type = 'table'
ORDER BY name;


-- Q4. Columns, data types, NOT NULL and primary key flags for every table.
-- pragma_table_info() is a table-valued function, so it can be joined.
-- Columns: notnull = 1 means NOT NULL; pk = 1 means part of the primary key.
-- Expected (12 rows):
--   return_events : return_id (pk), sale_line_id, returned_on, quantity, status
--   sales_lines   : sale_line_id (pk), store_id, sold_on, quantity, status
--   stores        : store_id (pk), store_name
-- Every column has notnull = 1.
SELECT
    tables.name    AS table_name,
    columns.cid    AS column_position,
    columns.name   AS column_name,
    columns.type   AS declared_type,
    columns."notnull" AS is_not_null,
    columns.pk     AS is_primary_key
FROM sqlite_master AS tables
CROSS JOIN pragma_table_info(tables.name) AS columns
WHERE tables.type = 'table'
  AND tables.name NOT LIKE 'sqlite_%'
ORDER BY tables.name, columns.cid;


-- Q5. Foreign keys: how the tables relate to each other.
-- Expected (2 rows):
--   return_events.sale_line_id -> sales_lines.sale_line_id
--   sales_lines.store_id       -> stores.store_id
-- Read it as: "every return must point at a real sale line, and every sale
-- line must point at a real store".
SELECT
    tables.name      AS child_table,
    fks."from"       AS child_column,
    fks."table"      AS parent_table,
    fks."to"         AS parent_column,
    fks.on_delete    AS on_delete_rule
FROM sqlite_master AS tables
CROSS JOIN pragma_foreign_key_list(tables.name) AS fks
WHERE tables.type = 'table'
ORDER BY child_table;


-- Q6. Is foreign key enforcement switched ON for this connection?
-- Expected: 1 in scripts/run_sql.py (it switches enforcement on). In DBeaver
-- check the value you get: if it is 0, run PRAGMA foreign_keys = ON; first.
-- IMPORTANT: SQLite only enforces foreign keys when this is 1. It is a
-- per-connection setting, not stored in the file. This is a classic gotcha.
SELECT foreign_keys FROM pragma_foreign_keys;


-- Q7. Do any rows already break a foreign key?
-- Expected: 0 rows. Any row here is an orphan (a child with no parent).
SELECT * FROM pragma_foreign_key_check;


-- Q8. Row counts per table, in one result.
-- Expected: stores 5 | sales_lines 9 | return_events 9
SELECT 'stores' AS table_name, COUNT(*) AS row_count FROM stores
UNION ALL
SELECT 'sales_lines', COUNT(*) FROM sales_lines
UNION ALL
SELECT 'return_events', COUNT(*) FROM return_events;


-- Q9. File-level facts: SQLite version, page size, journal mode, integrity.
-- Expected: sqlite_version 3.53.4 (yours may differ), journal_mode delete,
-- integrity_check ok.
SELECT
    sqlite_version()                               AS sqlite_version,
    (SELECT page_size  FROM pragma_page_size)      AS page_size_bytes,
    (SELECT page_count FROM pragma_page_count)     AS page_count,
    (SELECT journal_mode FROM pragma_journal_mode) AS journal_mode,
    (SELECT integrity_check FROM pragma_integrity_check) AS integrity_check;
