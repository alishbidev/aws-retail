# Exercise 1 · Worked Solutions

On 2026-12-21 you asked Claude to complete the SQL tool exercises, so that your hands-on time goes to Python and Databricks. These solutions were run read-only against `retail-practice.sqlite` with `scripts/run_sql.py` (SQLite 3.53.4). Each output below is the actual result. Read the reasoning: the same patterns come back in PySpark.

## Part A: Provided scripts

| Script | Result |
| --- | --- |
| `sql/exploration/01_database_inspection.sql`, Q8 | stores 5, sales_lines 9, return_events 9 |
| `sql/validation/01_data_quality_checks.sql`, DQ-GATE | error_checks_failed 0, warnings 1, load_decision `PROCEED` |

## Part B: Queries

### B1. Completed SEA units sold in March 2026

```sql
SELECT SUM(quantity) AS sea_completed_march_units
FROM sales_lines
WHERE store_id = 'SEA' AND status = 'completed'
  AND sold_on >= '2026-03-01' AND sold_on < '2026-04-01';
```

The result is **200**: lines 101 and 102. Line 103 is excluded because it is dated February 28. Line 104 is excluded because it is canceled.

### B2. Return events for sale line 102

```sql
SELECT r.return_id, r.returned_on, r.quantity, r.status,
       CASE WHEN r.status <> 'accepted'         THEN 'no: not accepted'
            WHEN r.returned_on >= '2026-04-01'  THEN 'no: after reporting window'
            WHEN r.returned_on < s.sold_on      THEN 'no: before sale'
            ELSE 'yes' END AS counts_in_march_report
FROM return_events AS r
JOIN sales_lines AS s ON s.sale_line_id = r.sale_line_id
WHERE r.sale_line_id = 102
ORDER BY r.returned_on;
```

| return_id | returned_on | quantity | status | counts |
| --- | --- | ---: | --- | --- |
| 4 | 2026-03-21 | 10 | pending | no: not accepted |
| 3 | 2026-03-31 | 20 | accepted | **yes** |
| 5 | 2026-04-01 | 10 | accepted | no: after reporting window |

### B3. Lines and units per store and status

```sql
SELECT store_id, status, COUNT(*) AS sale_lines, SUM(quantity) AS units
FROM sales_lines
GROUP BY store_id, status
ORDER BY store_id, status;
```

The result is AUS completed 1/40, BOS completed 2/100, CHI completed 2/200, SEA canceled 1/100 and SEA completed 3/300. Denver has no rows, because `GROUP BY` only produces groups that exist in the data.

### B4. Accepted return units per store, all dates

```sql
SELECT s.store_id, SUM(r.quantity) AS accepted_return_units
FROM return_events AS r
JOIN sales_lines AS s ON s.sale_line_id = r.sale_line_id
WHERE r.status = 'accepted'
GROUP BY s.store_id
ORDER BY s.store_id;
```

The result is AUS 10, BOS 20, CHI 19 and **SEA 120**. Seattle's 120 is larger than the report's 60 because it includes return 6, which is 50 units against the February sale 103, and return 5, which is 10 units dated April 1. Neither belongs to the March population. The point: **a number without its filters is a different metric.**

### B5. Stores with no sales, written two ways

```sql
-- Anti-join with LEFT JOIN
SELECT st.store_id, st.store_name
FROM stores AS st
LEFT JOIN sales_lines AS s ON s.store_id = st.store_id
WHERE s.sale_line_id IS NULL;

-- NOT EXISTS
SELECT st.store_id, st.store_name
FROM stores AS st
WHERE NOT EXISTS (SELECT 1 FROM sales_lines AS s WHERE s.store_id = st.store_id);
```

Both return **DEN, Denver Union Station**. `NOT EXISTS` states the intent more directly and cannot duplicate rows. In PySpark the same operation is `stores.join(sales, "store_id", "left_anti")`.

## Part C: Explanations

- **C1.** The API builds a fresh in-memory SQLite database from `sql/seed.sql` for every request and discards it afterwards, so every run starts from identical data. `retail-practice.sqlite` is a persistent file with the same rows, kept for manual practice. Changes to it persist and can be undone by rebuilding it from the seed.
- **C2.** A sale line can have several partial returns. Joining raw returns to sales repeats the sale's quantity once per return, which inflates the denominator: Seattle shows 300 units instead of 200 and 20% instead of 30% (debugging script, BUG 1). Summing returns per sale line first restores one row per sale line, so each sale is counted once.
