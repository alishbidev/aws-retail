# Business KPI Contract (gold layer)

**Audience:** analysts and stakeholders who read the gold tables. Each metric is defined once here and implemented in `src/retail_platform/gold.py`; tests in `tests/test_gold.py` check every rule below with hand-computed examples.

## Line types (from silver)

| `line_type` | Meaning | In sales? |
| --- | --- | --- |
| `sale` | Merchandise sold: positive quantity, positive price, ordinary invoice | **Yes** |
| `cancellation` | Invoice starting with `C`, negative quantity. The dataset's returns and cancellations. | Subtracted, as cancelled value |
| `stock_adjustment` | Negative quantity on an ordinary invoice (damages, write-offs, corrections) | No |
| `zero_price` | Positive quantity at price 0 (samples, free items, corrections) | No |
| `service_charge` | Postage, carriage, manual, bank and marketplace fees, discounts, bad debt (`POST`, `DOT`, `M`, `C2`, `D`, `S`, `BANK CHARGES`, `AMAZONFEE`, `CRUK`, `ADJUST`, `ADJUST2`, `B`) | No |

## Metrics

| Metric | Definition |
| --- | --- |
| `gross_sales` | Sum of `quantity × unit_price` over `sale` lines. GBP, 3 decimals (the source precision), so totals reconcile exactly. |
| `cancelled_value` | Absolute value of `cancellation` lines, booked in the period of the **cancellation date** |
| `net_sales` | `gross_sales − cancelled_value` |
| `orders` | Distinct invoices with at least one `sale` line |
| `average_order_value` | `gross_sales / orders`, 2 decimals |
| `units_sold`, `units_cancelled` | Sum of quantity on `sale` lines; absolute quantity on `cancellation` lines |
| `unit_cancellation_rate_pct` | `100 × units_cancelled / units_sold` |
| `active_customers` | Distinct identified customers with a `sale` line in the period |
| `new_customers` | Identified customers whose first `sale` falls in the month |
| `net_sales_mom_pct` | Change in net sales against the previous month |
| `is_partial_month` | The data does not cover the whole month (December 2011 ends on the 9th). **Don't compare a partial month with full ones.** |

## Product return rates (`gold_product_return_rates`)

Grain: month × stock code, for products with at least one unit sold that month.

- `return_rate_pct = 100 × units_cancelled / units_sold` (same month)
- `is_high_return`: at least **100 units sold** and a return rate of at least **20%**. The comparison is in integers, so exactly 20% counts.
- `rank_in_month`: 1 = highest rate among flagged products; ties are broken by stock code; NULL when not flagged.
- `attribution = 'same_month_approximation'`. The source does not link a cancellation to its original invoice, so a cancellation is compared with the same month's sales. Rates above 100% are possible when a cancellation follows a sale in an earlier month.

## Customer cohorts (`gold_customer_cohorts`)

Grain: cohort month × months since first purchase. Identified customers only.

- `retention_pct = 100 × active_customers / cohort_customers`
- **Left-censoring:** the data starts in December 2009. Customers who bought before then are counted as "new" in 2009-12, so that cohort (951 customers) mixes new and existing customers.

## Known limits

- 22.8% of lines have no customer ID. They count in sales and orders but in no customer metric, so customer metrics cover about 77% of lines.
- Country is the customer's country, not a store. There is no store dimension in this dataset.
- Prices are in GBP with no currency conversion. No cost data, so there is no margin.
