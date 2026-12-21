-- =====================================================================
-- 02_source_data_analysis.sql
-- Purpose : Profile the source data (what is there, how much, what range)
--           before writing any business calculation.
-- Database: retail-practice.sqlite
-- Safety  : Read-only.
-- Run     : python scripts/run_sql.py sql/exploration/02_source_data_analysis.sql
-- Verified: SQLite 3.53.4 against a copy of retail-practice.sqlite, 2026-12-20.
-- =====================================================================


-- Q1. Sample records: look at the raw rows first.
-- Business purpose: you cannot trust a metric built on data you have never seen.
-- Expected: 5 stores; DEN (Denver Union Station) is the store with no sales.
SELECT * FROM stores ORDER BY store_id;


-- Q2. All sales lines, oldest first.
-- Expected (9 rows): from 103 SEA 2026-02-28 to 302 CHI 2026-04-01.
-- Note line 104 is 'canceled', 103 is in February, 302 is on April 1.
SELECT * FROM sales_lines ORDER BY sold_on, sale_line_id;


-- Q3. All return events, oldest first.
-- Expected (9 rows): return 4 is 'pending', return 5 is on 2026-04-01.
SELECT * FROM return_events ORDER BY returned_on, return_id;


-- Q4. Distinct status values and how often each appears.
-- Business purpose: confirm the status codes match the documented contract
-- (completed/canceled for sales, accepted/pending for returns). An unexpected
-- code such as 'COMPLETED' or 'refunded' would silently drop out of filters.
-- Expected: return_events accepted 8 / pending 1; sales_lines canceled 1 / completed 8
SELECT 'sales_lines' AS source_table, status, COUNT(*) AS row_count, SUM(quantity) AS units
FROM sales_lines
GROUP BY status
UNION ALL
SELECT 'return_events', status, COUNT(*), SUM(quantity)
FROM return_events
GROUP BY status
ORDER BY source_table, status;


-- Q5. Date ranges per table.
-- Business purpose: the report covers March 2026. Data outside that window
-- exists and must be excluded deliberately, not by accident.
-- Expected: sales 2026-02-28 .. 2026-04-01, returns 2026-03-01 .. 2026-04-01
SELECT 'sales_lines' AS source_table, MIN(sold_on) AS first_date, MAX(sold_on) AS last_date, COUNT(*) AS row_count
FROM sales_lines
UNION ALL
SELECT 'return_events', MIN(returned_on), MAX(returned_on), COUNT(*)
FROM return_events;


-- Q6. Rows inside vs outside the March 2026 reporting window.
-- The window is a half-open interval: >= '2026-03-01' AND < '2026-04-01'.
-- Expected: sales  before 1 (103), in_march 7, after 1 (302)
--           returns before 0, in_march 8, after 1 (return 5)
SELECT
    'sales_lines' AS source_table,
    SUM(sold_on <  '2026-03-01')                           AS before_march,
    SUM(sold_on >= '2026-03-01' AND sold_on < '2026-04-01') AS in_march,
    SUM(sold_on >= '2026-04-01')                           AS after_march
FROM sales_lines
UNION ALL
SELECT
    'return_events',
    SUM(returned_on <  '2026-03-01'),
    SUM(returned_on >= '2026-03-01' AND returned_on < '2026-04-01'),
    SUM(returned_on >= '2026-04-01')
FROM return_events;


-- Q7. Data freshness: how recent is the newest record?
-- Business purpose: a dashboard should say "data as of <date>". If the latest
-- record is older than expected, the load may have stopped.
-- Expected: latest_sale 2026-04-01, latest_return 2026-04-01.
-- days_since_latest is relative to today, so it grows every day you run it.
-- For a fixed fixture that is normal; in production it would trigger an alert.
SELECT
    MAX(sold_on)                                        AS latest_sale,
    (SELECT MAX(returned_on) FROM return_events)        AS latest_return,
    CAST(julianday('now') - julianday(MAX(sold_on)) AS INTEGER) AS days_since_latest_sale
FROM sales_lines;


-- Q8. Sales profile by store (all statuses, all dates).
-- Expected: SEA 4 lines / 400 units, BOS 2 / 100, CHI 2 / 200, AUS 1 / 40,
--           DEN 0 / 0 (kept by LEFT JOIN; an INNER JOIN would hide Denver).
SELECT
    stores.store_id,
    stores.store_name,
    COUNT(sales.sale_line_id)        AS sale_lines,
    COALESCE(SUM(sales.quantity), 0) AS total_units
FROM stores
LEFT JOIN sales_lines AS sales ON sales.store_id = stores.store_id
GROUP BY stores.store_id, stores.store_name
ORDER BY stores.store_id;


-- Q9. Quantity distribution: smallest, largest and average line sizes.
-- Expected: sales min 40 / max 100 / avg 82.22; returns min 10 / max 50 / avg 19.89
SELECT 'sales_lines' AS source_table, MIN(quantity) AS min_qty, MAX(quantity) AS max_qty,
       ROUND(AVG(quantity), 2) AS avg_qty, SUM(quantity) AS total_qty
FROM sales_lines
UNION ALL
SELECT 'return_events', MIN(quantity), MAX(quantity), ROUND(AVG(quantity), 2), SUM(quantity)
FROM return_events;


-- Q10. How many return events does each sale line have?
-- Business purpose: more than one return per sale line ("partial returns")
-- is exactly what causes double counting when tables are joined carelessly.
-- Expected: 101 has 2 events, 102 has 3 events, 103/201/301/401 have 1,
--           104/202/302 have 0.
SELECT
    sales.sale_line_id,
    sales.store_id,
    sales.quantity               AS sold_qty,
    COUNT(returns.return_id)     AS return_events,
    COALESCE(SUM(returns.quantity), 0) AS returned_qty_all_statuses
FROM sales_lines AS sales
LEFT JOIN return_events AS returns ON returns.sale_line_id = sales.sale_line_id
GROUP BY sales.sale_line_id, sales.store_id, sales.quantity
ORDER BY sales.sale_line_id;


-- Q11. Reconciliation: does every return unit trace back to a sale?
-- Business purpose: totals must add up across tables. Here we split all 179
-- returned units by the status of the sale they belong to.
-- Expected: completed 179 units across 9 returns; canceled 0; no sale (orphan) 0.
SELECT
    COALESCE(sales.status, 'NO MATCHING SALE') AS parent_sale_status,
    COUNT(returns.return_id)  AS return_events,
    SUM(returns.quantity)     AS returned_units
FROM return_events AS returns
LEFT JOIN sales_lines AS sales ON sales.sale_line_id = returns.sale_line_id
GROUP BY COALESCE(sales.status, 'NO MATCHING SALE');


-- Q12. Classify every return against the business rules.
-- Business purpose: before calculating, see which rule includes or excludes
-- each row. This is the single most useful query for explaining the result.
-- Expected: 6 'counted' rows (returns 1,2,3,7,8,9 = 15+25+20+20+19+10 = 109 units)
-- plus 4 excluded rows: 4 pending, 5 after window, 6 sale before window.
-- Of the 109 counted units, SEA 60 + BOS 20 qualify for the report;
-- CHI 19 (rate too low) and AUS 10 (too few units sold) do not.
SELECT
    returns.return_id,
    returns.sale_line_id,
    sales.store_id,
    sales.sold_on,
    returns.returned_on,
    returns.quantity,
    returns.status,
    CASE
        WHEN sales.sale_line_id IS NULL           THEN 'excluded: no matching sale'
        WHEN sales.status <> 'completed'          THEN 'excluded: sale not completed'
        WHEN sales.sold_on <  '2026-03-01'
          OR sales.sold_on >= '2026-04-01'        THEN 'excluded: sale outside March'
        WHEN returns.status <> 'accepted'         THEN 'excluded: return not accepted'
        WHEN returns.returned_on >= '2026-04-01'  THEN 'excluded: return after window'
        WHEN returns.returned_on <  sales.sold_on THEN 'excluded: return before sale'
        ELSE 'counted'
    END AS rule_outcome
FROM return_events AS returns
LEFT JOIN sales_lines AS sales ON sales.sale_line_id = returns.sale_line_id
ORDER BY returns.return_id;
