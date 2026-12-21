WITH report_settings AS (
    SELECT
        '2026-03-01' AS start_date,
        '2026-04-01' AS end_date,
        50 AS minimum_sold_units,
        20 AS high_return_rate_pct
),
eligible_sales AS (
    SELECT sale_line_id, store_id, sold_on, quantity
    FROM sales_lines
    CROSS JOIN report_settings
    WHERE status = 'completed'
      AND sold_on >= start_date
      AND sold_on < end_date
),
returns_by_sale_line AS (
    -- Collapse partial returns before joining so each sale contributes its units once.
    SELECT returns.sale_line_id, SUM(returns.quantity) AS returned_units
    FROM return_events AS returns
    INNER JOIN eligible_sales AS sales ON returns.sale_line_id = sales.sale_line_id
    CROSS JOIN report_settings
    WHERE returns.status = 'accepted'
      AND returns.returned_on >= sales.sold_on
      AND returns.returned_on < end_date
    GROUP BY returns.sale_line_id
),
store_totals AS (
    SELECT
        sales.store_id,
        SUM(sales.quantity) AS sold_units,
        SUM(COALESCE(returns.returned_units, 0)) AS returned_units
    FROM eligible_sales AS sales
    LEFT JOIN returns_by_sale_line AS returns ON sales.sale_line_id = returns.sale_line_id
    GROUP BY sales.store_id
)
SELECT
    stores.store_id,
    stores.store_name,
    totals.sold_units,
    totals.returned_units,
    ROUND(100.0 * totals.returned_units / totals.sold_units, 2) AS return_rate_pct
FROM store_totals AS totals
INNER JOIN stores ON totals.store_id = stores.store_id
CROSS JOIN report_settings
WHERE totals.sold_units >= minimum_sold_units
  AND 100 * totals.returned_units >= high_return_rate_pct * totals.sold_units
ORDER BY 100.0 * totals.returned_units / totals.sold_units DESC, stores.store_id;
