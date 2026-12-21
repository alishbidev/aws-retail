-- =====================================================================
-- 01_return_rate_debugging.sql
-- Purpose : Show, with real numbers, how small SQL mistakes produce wrong
--           business results, and how to prove which number is right.
--           Each "BUG" query is a realistic mistake. Compare its output to
--           the CORRECT baseline and to expected/store_return_rates.csv.
-- Database: retail-practice.sqlite
-- Safety  : Read-only. Every statement is a SELECT.
-- Run     : python scripts/run_sql.py sql/troubleshooting/01_return_rate_debugging.sql
-- Verified: SQLite 3.53.4 against a copy of retail-practice.sqlite, 2026-12-20.
--
-- Reference answer (rate before thresholds are applied, all stores with sales):
--   SEA 200 sold / 60 returned = 30.00%   <- flagged
--   BOS 100 / 20 = 20.00%                 <- flagged (exactly on threshold)
--   CHI 100 / 19 = 19.00%                 <- below 20%
--   AUS  40 / 10 = 25.00%                 <- below 50 units
-- =====================================================================


-- STEP 0. CORRECT baseline: unfiltered store totals using the reference logic.
-- Expected: AUS 40/10/25.00, BOS 100/20/20.00, CHI 100/19/19.00, SEA 200/60/30.00
-- Display note: SQLite prints ROUND(30.0, 2) as 30.0. The value is the same;
-- scripts/run_demo.py formats it with two decimals (30.00) for the CSV.
WITH eligible_sales AS (
    SELECT sale_line_id, store_id, sold_on, quantity
    FROM sales_lines
    WHERE status = 'completed'
      AND sold_on >= '2026-03-01' AND sold_on < '2026-04-01'
),
returns_by_sale_line AS (
    SELECT r.sale_line_id, SUM(r.quantity) AS returned_units
    FROM return_events AS r
    JOIN eligible_sales AS s ON s.sale_line_id = r.sale_line_id
    WHERE r.status = 'accepted'
      AND r.returned_on >= s.sold_on
      AND r.returned_on < '2026-04-01'
    GROUP BY r.sale_line_id
)
SELECT s.store_id,
       SUM(s.quantity) AS sold_units,
       SUM(COALESCE(r.returned_units, 0)) AS returned_units,
       ROUND(100.0 * SUM(COALESCE(r.returned_units, 0)) / SUM(s.quantity), 2) AS return_rate_pct
FROM eligible_sales AS s
LEFT JOIN returns_by_sale_line AS r ON r.sale_line_id = s.sale_line_id
GROUP BY s.store_id
ORDER BY s.store_id;


-- BUG 1. Join duplication (fan-out): joining sales to returns BEFORE aggregating.
-- Symptom : SEA sold_units jumps from 200 to 300.
-- Cause   : sale line 101 has two partial returns, so its row appears twice
--           and its 100 units are summed twice. The denominator is inflated
--           and the rate looks LOWER than it is (20.00% instead of 30.00%).
-- Expected: SEA 300 / 60 / 20.00   (BOS, CHI, AUS unchanged: one return each)
SELECT s.store_id,
       SUM(s.quantity) AS sold_units,
       SUM(COALESCE(r.quantity, 0)) AS returned_units,
       ROUND(100.0 * SUM(COALESCE(r.quantity, 0)) / SUM(s.quantity), 2) AS return_rate_pct
FROM sales_lines AS s
LEFT JOIN return_events AS r
       ON r.sale_line_id = s.sale_line_id
      AND r.status = 'accepted'
      AND r.returned_on >= s.sold_on
      AND r.returned_on < '2026-04-01'
WHERE s.status = 'completed'
  AND s.sold_on >= '2026-03-01' AND s.sold_on < '2026-04-01'
GROUP BY s.store_id
ORDER BY s.store_id;


-- BUG 1 diagnosis. Find the grain violation: count rows per sale line after the join.
-- Rule: after a join, the result should still have ONE row per sale line.
-- Expected: 1 row -> sale_line_id 101 appears 2 times.
SELECT s.sale_line_id, COUNT(*) AS rows_after_join
FROM sales_lines AS s
JOIN return_events AS r
  ON r.sale_line_id = s.sale_line_id
 AND r.status = 'accepted'
 AND r.returned_on >= s.sold_on
 AND r.returned_on < '2026-04-01'
WHERE s.status = 'completed'
  AND s.sold_on >= '2026-03-01' AND s.sold_on < '2026-04-01'
GROUP BY s.sale_line_id
HAVING COUNT(*) > 1;


-- BUG 2. Return filters in WHERE instead of ON (LEFT JOIN turns into INNER JOIN).
-- Symptom : stores or sale lines with no qualifying return disappear, and the
--           denominator shrinks. BOS drops to 50 sold (line 202 vanished) so its
--           rate doubles to 40.00%. SEA, CHI and AUS look correct only
--           because every one of their March sale lines happens to have a return.
-- Cause   : WHERE r.status = 'accepted' is false for the NULLs a LEFT JOIN
--           produces, so unmatched sales rows are filtered out.
-- Expected: AUS 40/10/25.00, BOS 50/20/40.00, CHI 100/19/19.00, SEA 200/60/30.00
SELECT s.store_id,
       SUM(s.quantity) AS sold_units,
       SUM(r.quantity) AS returned_units,
       ROUND(100.0 * SUM(r.quantity) / SUM(s.quantity), 2) AS return_rate_pct
FROM sales_lines AS s
LEFT JOIN (
    SELECT sale_line_id, SUM(quantity) AS quantity, MIN(status) AS status, MAX(returned_on) AS returned_on
    FROM return_events
    WHERE status = 'accepted' AND returned_on < '2026-04-01'
    GROUP BY sale_line_id
) AS r ON r.sale_line_id = s.sale_line_id
WHERE s.status = 'completed'
  AND s.sold_on >= '2026-03-01' AND s.sold_on < '2026-04-01'
  AND r.status = 'accepted'          -- <- the bug: this belongs in ON, or use COALESCE
GROUP BY s.store_id
ORDER BY s.store_id;


-- BUG 3. Forgetting to exclude canceled sales.
-- Symptom : SEA sold_units 300 instead of 200 (canceled line 104 counted),
--           rate falls from 30.00% to 20.00%.
-- Expected: AUS 40/10/25.00, BOS 100/20/20.00, CHI 100/19/19.00, SEA 300/60/20.00
WITH eligible_sales AS (
    SELECT sale_line_id, store_id, sold_on, quantity
    FROM sales_lines
    WHERE sold_on >= '2026-03-01' AND sold_on < '2026-04-01'   -- status filter missing
),
returns_by_sale_line AS (
    SELECT r.sale_line_id, SUM(r.quantity) AS returned_units
    FROM return_events AS r
    JOIN eligible_sales AS s ON s.sale_line_id = r.sale_line_id
    WHERE r.status = 'accepted' AND r.returned_on >= s.sold_on AND r.returned_on < '2026-04-01'
    GROUP BY r.sale_line_id
)
SELECT s.store_id, SUM(s.quantity) AS sold_units, SUM(COALESCE(r.returned_units, 0)) AS returned_units,
       ROUND(100.0 * SUM(COALESCE(r.returned_units, 0)) / SUM(s.quantity), 2) AS return_rate_pct
FROM eligible_sales AS s
LEFT JOIN returns_by_sale_line AS r ON r.sale_line_id = s.sale_line_id
GROUP BY s.store_id
ORDER BY s.store_id;


-- BUG 4. Counting pending returns.
-- Symptom : SEA returned_units 70 instead of 60 (pending return 4 counted).
-- Expected: AUS 40/10/25.00, BOS 100/20/20.00, CHI 100/19/19.00, SEA 200/70/35.00
WITH eligible_sales AS (
    SELECT sale_line_id, store_id, sold_on, quantity FROM sales_lines
    WHERE status = 'completed' AND sold_on >= '2026-03-01' AND sold_on < '2026-04-01'
),
returns_by_sale_line AS (
    SELECT r.sale_line_id, SUM(r.quantity) AS returned_units
    FROM return_events AS r
    JOIN eligible_sales AS s ON s.sale_line_id = r.sale_line_id
    WHERE r.returned_on >= s.sold_on AND r.returned_on < '2026-04-01'   -- status filter missing
    GROUP BY r.sale_line_id
)
SELECT s.store_id, SUM(s.quantity) AS sold_units, SUM(COALESCE(r.returned_units, 0)) AS returned_units,
       ROUND(100.0 * SUM(COALESCE(r.returned_units, 0)) / SUM(s.quantity), 2) AS return_rate_pct
FROM eligible_sales AS s
LEFT JOIN returns_by_sale_line AS r ON r.sale_line_id = s.sale_line_id
GROUP BY s.store_id
ORDER BY s.store_id;


-- BUG 5. Inclusive end date: <= '2026-04-01' instead of < '2026-04-01'.
-- Symptom : CHI gains its April 1 sale (200 sold, rate 9.50%) and SEA gains the
--           April 1 return 5 (70 returned, 35.00%). Off-by-one-day errors are
--           the most common date bug in reporting.
-- Expected: AUS 40/10/25.00, BOS 100/20/20.00, CHI 200/19/9.50, SEA 200/70/35.00
WITH eligible_sales AS (
    SELECT sale_line_id, store_id, sold_on, quantity FROM sales_lines
    WHERE status = 'completed' AND sold_on >= '2026-03-01' AND sold_on <= '2026-04-01'
),
returns_by_sale_line AS (
    SELECT r.sale_line_id, SUM(r.quantity) AS returned_units
    FROM return_events AS r
    JOIN eligible_sales AS s ON s.sale_line_id = r.sale_line_id
    WHERE r.status = 'accepted' AND r.returned_on >= s.sold_on AND r.returned_on <= '2026-04-01'
    GROUP BY r.sale_line_id
)
SELECT s.store_id, SUM(s.quantity) AS sold_units, SUM(COALESCE(r.returned_units, 0)) AS returned_units,
       ROUND(100.0 * SUM(COALESCE(r.returned_units, 0)) / SUM(s.quantity), 2) AS return_rate_pct
FROM eligible_sales AS s
LEFT JOIN returns_by_sale_line AS r ON r.sale_line_id = s.sale_line_id
GROUP BY s.store_id
ORDER BY s.store_id;


-- BUG 6. Filtering returns by the return date only, ignoring the sale date.
-- Symptom : SEA returned_units 110 (return 6, for February sale 103, counted)
--           against only 200 March units sold: 55.00%. Numerator and
--           denominator no longer describe the same population.
-- Expected: AUS 40/10/25.00, BOS 100/20/20.00, CHI 100/19/19.00, SEA 200/110/55.00
WITH eligible_sales AS (
    SELECT store_id, SUM(quantity) AS sold_units FROM sales_lines
    WHERE status = 'completed' AND sold_on >= '2026-03-01' AND sold_on < '2026-04-01'
    GROUP BY store_id
),
march_returns AS (
    SELECT s.store_id, SUM(r.quantity) AS returned_units
    FROM return_events AS r
    JOIN sales_lines AS s ON s.sale_line_id = r.sale_line_id
    WHERE r.status = 'accepted' AND r.returned_on >= '2026-03-01' AND r.returned_on < '2026-04-01'
    GROUP BY s.store_id
)
SELECT e.store_id, e.sold_units, COALESCE(m.returned_units, 0) AS returned_units,
       ROUND(100.0 * COALESCE(m.returned_units, 0) / e.sold_units, 2) AS return_rate_pct
FROM eligible_sales AS e
LEFT JOIN march_returns AS m ON m.store_id = e.store_id
ORDER BY e.store_id;


-- BUG 7. Integer division.
-- Symptom : every rate is 0. In SQLite (and PostgreSQL, SQL Server) an integer
--           divided by an integer is an integer: 60 / 200 = 0.
-- Fix     : multiply by 100.0 (a real number) first, as the reference SQL does.
-- Expected: four rows, integer_division 0 for every store, correct_pct as in STEP 0.
SELECT store_id,
       returned_units / sold_units                     AS integer_division,
       ROUND(100.0 * returned_units / sold_units, 2)   AS correct_pct
FROM (SELECT 'SEA' AS store_id, 200 AS sold_units, 60 AS returned_units
      UNION ALL SELECT 'BOS', 100, 20
      UNION ALL SELECT 'CHI', 100, 19
      UNION ALL SELECT 'AUS', 40, 10)
ORDER BY store_id;


-- BUG 8. Comparing the ROUNDED rate to the threshold.
-- Why it matters: a store at 19.996% rounds to 20.00 and would be flagged
-- wrongly. The reference SQL compares 100 * returned >= 20 * sold, using
-- integers only, so there is no rounding at all.
-- Expected: one row: rounded_pct 20.0, flagged_by_rounded 1, flagged_by_exact 0
SELECT 4999 AS returned_units, 25000 AS sold_units,
       ROUND(100.0 * 4999 / 25000, 2)                  AS rounded_pct,
       (ROUND(100.0 * 4999 / 25000, 2) >= 20)          AS flagged_by_rounded,
       (100 * 4999 >= 20 * 25000)                      AS flagged_by_exact;


-- RECONCILE. Prove the reference result from first principles.
-- Units: start with every return unit (179) and subtract each exclusion.
-- Expected: one row: 179 - 10 pending - 10 after window - 50 feb sale = 109 counted;
--           109 - 19 CHI - 10 AUS = 80 = SEA 60 + BOS 20 (the report's numerator).
SELECT
    (SELECT SUM(quantity) FROM return_events)                                         AS all_return_units,
    (SELECT SUM(quantity) FROM return_events WHERE status = 'pending')                AS minus_pending,
    (SELECT SUM(quantity) FROM return_events WHERE status = 'accepted' AND returned_on >= '2026-04-01') AS minus_after_window,
    (SELECT SUM(r.quantity) FROM return_events AS r JOIN sales_lines AS s USING (sale_line_id)
      WHERE r.status = 'accepted' AND r.returned_on < '2026-04-01' AND s.sold_on < '2026-03-01')       AS minus_sale_before_window,
    (SELECT SUM(r.quantity) FROM return_events AS r JOIN sales_lines AS s USING (sale_line_id)
      WHERE r.status = 'accepted' AND r.returned_on < '2026-04-01'
        AND s.status = 'completed' AND s.sold_on >= '2026-03-01' AND s.sold_on < '2026-04-01'
        AND r.returned_on >= s.sold_on)                                               AS counted_units;


-- EXPLAIN. How SQLite executes the reference query's core join.
-- Expected: a plan mentioning SCAN and SEARCH ... USING INTEGER PRIMARY KEY.
-- Read it as: SQLite scans return_events and looks up each sale by its key.
-- Exact wording varies between SQLite versions; the shape is what matters.
EXPLAIN QUERY PLAN
SELECT r.sale_line_id, SUM(r.quantity)
FROM return_events AS r
JOIN sales_lines AS s ON s.sale_line_id = r.sale_line_id
WHERE r.status = 'accepted' AND s.status = 'completed'
GROUP BY r.sale_line_id;
