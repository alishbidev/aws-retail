-- =====================================================================
-- 01_data_quality_checks.sql
-- Purpose : Automated-style data-quality checks. Each check returns ONE row:
--             check_id | check_name | severity | failing_rows | result
--           result = 'PASS' when failing_rows = 0, otherwise 'FAIL'
--           (or 'WARN' for checks that are informational).
-- Database: retail-practice.sqlite
-- Safety  : Read-only.
-- Run     : python scripts/run_sql.py sql/validation/01_data_quality_checks.sql
-- Verified: SQLite 3.53.4 against a copy of retail-practice.sqlite, 2026-12-20.
--           19 checks PASS and DQ-19 shows WARN (expected; Denver has no sales).
--
-- The final query (DQ-ALL) runs every check in one result, which is how a
-- pipeline would gate a load: if any 'error' check FAILs, stop the pipeline.
-- The individual queries after it return the offending ROWS, so you can see
-- what failed, not just that something failed.
-- =====================================================================


-- DQ-ALL. Summary of every check in one result set.
-- Expected: 20 rows; DQ-19 shows WARN with 1 failing row (Denver has no sales).
WITH checks (check_id, check_name, severity, failing_rows) AS (
    -- Completeness: required values present
    SELECT 'DQ-01', 'stores: null or blank key/name', 'error',
           (SELECT COUNT(*) FROM stores WHERE store_id IS NULL OR TRIM(store_id) = ''
                                           OR store_name IS NULL OR TRIM(store_name) = '')
    UNION ALL
    SELECT 'DQ-02', 'sales_lines: null required column', 'error',
           (SELECT COUNT(*) FROM sales_lines WHERE store_id IS NULL OR sold_on IS NULL
                                                OR quantity IS NULL OR status IS NULL)
    UNION ALL
    SELECT 'DQ-03', 'return_events: null required column', 'error',
           (SELECT COUNT(*) FROM return_events WHERE sale_line_id IS NULL OR returned_on IS NULL
                                                  OR quantity IS NULL OR status IS NULL)
    -- Uniqueness: no duplicate keys or duplicate business events
    UNION ALL
    SELECT 'DQ-04', 'stores: duplicate store_id', 'error',
           (SELECT COUNT(*) FROM (SELECT store_id FROM stores GROUP BY store_id HAVING COUNT(*) > 1))
    UNION ALL
    SELECT 'DQ-05', 'stores: duplicate store_name', 'error',
           (SELECT COUNT(*) FROM (SELECT LOWER(TRIM(store_name)) FROM stores
                                  GROUP BY LOWER(TRIM(store_name)) HAVING COUNT(*) > 1))
    UNION ALL
    SELECT 'DQ-06', 'sales_lines: duplicate sale_line_id', 'error',
           (SELECT COUNT(*) FROM (SELECT sale_line_id FROM sales_lines GROUP BY sale_line_id HAVING COUNT(*) > 1))
    UNION ALL
    SELECT 'DQ-07', 'return_events: duplicate return_id', 'error',
           (SELECT COUNT(*) FROM (SELECT return_id FROM return_events GROUP BY return_id HAVING COUNT(*) > 1))
    UNION ALL
    SELECT 'DQ-08', 'return_events: same event loaded twice under new IDs', 'error',
           (SELECT COUNT(*) FROM (SELECT sale_line_id, returned_on, quantity, status FROM return_events
                                  GROUP BY sale_line_id, returned_on, quantity, status HAVING COUNT(*) > 1))
    -- Validity: values within allowed domains
    UNION ALL
    SELECT 'DQ-09', 'sales_lines: quantity not a positive integer', 'error',
           (SELECT COUNT(*) FROM sales_lines WHERE typeof(quantity) <> 'integer' OR quantity <= 0)
    UNION ALL
    SELECT 'DQ-10', 'return_events: quantity not a positive integer', 'error',
           (SELECT COUNT(*) FROM return_events WHERE typeof(quantity) <> 'integer' OR quantity <= 0)
    UNION ALL
    SELECT 'DQ-11', 'sales_lines: unknown status code', 'error',
           (SELECT COUNT(*) FROM sales_lines WHERE status NOT IN ('completed', 'canceled'))
    UNION ALL
    SELECT 'DQ-12', 'return_events: unknown status code', 'error',
           (SELECT COUNT(*) FROM return_events WHERE status NOT IN ('accepted', 'pending'))
    UNION ALL
    SELECT 'DQ-13', 'sales_lines: sold_on not a valid YYYY-MM-DD date', 'error',
           (SELECT COUNT(*) FROM sales_lines WHERE date(sold_on) IS NULL OR date(sold_on) <> sold_on)
    UNION ALL
    SELECT 'DQ-14', 'return_events: returned_on not a valid YYYY-MM-DD date', 'error',
           (SELECT COUNT(*) FROM return_events WHERE date(returned_on) IS NULL OR date(returned_on) <> returned_on)
    -- Referential integrity: every child has a parent
    UNION ALL
    SELECT 'DQ-15', 'sales_lines: store_id not in stores (orphan)', 'error',
           (SELECT COUNT(*) FROM sales_lines AS s LEFT JOIN stores AS st ON st.store_id = s.store_id
            WHERE st.store_id IS NULL)
    UNION ALL
    SELECT 'DQ-16', 'return_events: sale_line_id not in sales_lines (orphan)', 'error',
           (SELECT COUNT(*) FROM return_events AS r LEFT JOIN sales_lines AS s ON s.sale_line_id = r.sale_line_id
            WHERE s.sale_line_id IS NULL)
    -- Business consistency: rows make sense together
    UNION ALL
    SELECT 'DQ-17', 'return_events: returned before the sale date', 'error',
           (SELECT COUNT(*) FROM return_events AS r JOIN sales_lines AS s ON s.sale_line_id = r.sale_line_id
            WHERE r.returned_on < s.sold_on)
    UNION ALL
    SELECT 'DQ-18', 'sale lines: accepted returns exceed quantity sold', 'error',
           (SELECT COUNT(*) FROM (
                SELECT s.sale_line_id FROM sales_lines AS s
                JOIN return_events AS r ON r.sale_line_id = s.sale_line_id AND r.status = 'accepted'
                GROUP BY s.sale_line_id, s.quantity
                HAVING SUM(r.quantity) > s.quantity))
    UNION ALL
    SELECT 'DQ-19', 'stores: no sales at all (informational)', 'warn',
           (SELECT COUNT(*) FROM stores AS st
            WHERE NOT EXISTS (SELECT 1 FROM sales_lines AS s WHERE s.store_id = st.store_id))
    UNION ALL
    SELECT 'DQ-20', 'return_events: returns against canceled sales', 'error',
           (SELECT COUNT(*) FROM return_events AS r JOIN sales_lines AS s ON s.sale_line_id = r.sale_line_id
            WHERE s.status = 'canceled')
)
SELECT
    check_id,
    check_name,
    severity,
    failing_rows,
    CASE WHEN failing_rows = 0 THEN 'PASS'
         WHEN severity = 'warn' THEN 'WARN'
         ELSE 'FAIL' END AS result
FROM checks
ORDER BY check_id;


-- DQ-GATE. One-line pipeline gate: is the data safe to report on?
-- Expected: error_checks_failed 0, warnings 1, load_decision 'PROCEED'
WITH results AS (
    SELECT
        (SELECT COUNT(*) FROM return_events AS r LEFT JOIN sales_lines AS s ON s.sale_line_id = r.sale_line_id WHERE s.sale_line_id IS NULL)
      + (SELECT COUNT(*) FROM sales_lines AS s LEFT JOIN stores AS st ON st.store_id = s.store_id WHERE st.store_id IS NULL)
      + (SELECT COUNT(*) FROM sales_lines WHERE status NOT IN ('completed', 'canceled'))
      + (SELECT COUNT(*) FROM return_events WHERE status NOT IN ('accepted', 'pending'))
      + (SELECT COUNT(*) FROM return_events AS r JOIN sales_lines AS s ON s.sale_line_id = r.sale_line_id WHERE r.returned_on < s.sold_on)
        AS error_checks_failed,
        (SELECT COUNT(*) FROM stores AS st WHERE NOT EXISTS (SELECT 1 FROM sales_lines AS s WHERE s.store_id = st.store_id))
        AS warnings
)
SELECT error_checks_failed, warnings,
       CASE WHEN error_checks_failed = 0 THEN 'PROCEED' ELSE 'STOP: investigate before reporting' END AS load_decision
FROM results;


-- ---------------------------------------------------------------------
-- Row-level detail: run the one matching a FAILED check to see the rows.
-- Expected on the clean practice data: every query below returns 0 rows,
-- except DQ-19 detail, which returns DEN.
-- ---------------------------------------------------------------------

-- DQ-08 detail. Possible duplicate return events (same sale, date, qty, status).
SELECT sale_line_id, returned_on, quantity, status, COUNT(*) AS copies, GROUP_CONCAT(return_id) AS return_ids
FROM return_events
GROUP BY sale_line_id, returned_on, quantity, status
HAVING COUNT(*) > 1;


-- DQ-16 detail. Orphan returns (no parent sale line).
SELECT r.*
FROM return_events AS r
LEFT JOIN sales_lines AS s ON s.sale_line_id = r.sale_line_id
WHERE s.sale_line_id IS NULL;


-- DQ-17 detail. Returns dated before their sale.
SELECT r.return_id, r.sale_line_id, s.sold_on, r.returned_on
FROM return_events AS r
JOIN sales_lines AS s ON s.sale_line_id = r.sale_line_id
WHERE r.returned_on < s.sold_on;


-- DQ-18 detail. Sale lines with more accepted returns than units sold.
SELECT s.sale_line_id, s.quantity AS sold_qty, SUM(r.quantity) AS accepted_returned_qty
FROM sales_lines AS s
JOIN return_events AS r ON r.sale_line_id = s.sale_line_id AND r.status = 'accepted'
GROUP BY s.sale_line_id, s.quantity
HAVING SUM(r.quantity) > s.quantity;


-- DQ-19 detail. Stores with no sales. Expected: 1 row, DEN.
SELECT st.*
FROM stores AS st
WHERE NOT EXISTS (SELECT 1 FROM sales_lines AS s WHERE s.store_id = st.store_id);
