"""What the assistant may query, and what each column means (contract: docs/BUSINESS_KPIS.md)."""

from __future__ import annotations

from dataclasses import dataclass

DATA_START, DATA_END = "2009-12-01", "2011-12-09"
LATEST_COMPLETE_MONTH, PARTIAL_MONTH = "2011-11", "2011-12"

# Every country in the data, so the model does not have to guess the spelling.
COUNTRIES = (
    "Australia", "Austria", "Bahrain", "Belgium", "Bermuda", "Brazil", "Canada",
    "Channel Islands", "Cyprus", "Czech Republic", "Denmark", "EIRE", "European Community", "Finland",
    "France", "Germany", "Greece", "Hong Kong", "Iceland", "Israel", "Italy",
    "Japan", "Korea", "Lebanon", "Lithuania", "Malta", "Netherlands", "Nigeria",
    "Norway", "Poland", "Portugal", "RSA", "Saudi Arabia", "Singapore", "Spain",
    "Sweden", "Switzerland", "Thailand", "USA", "United Arab Emirates", "United Kingdom", "Unspecified",
    "West Indies",
)


@dataclass(frozen=True)
class Table:
    grain: str
    columns: dict[str, str]


TABLES: dict[str, Table] = {
    "gold_daily_sales": Table("one row per invoice_date and country", {
        "invoice_date": "DATE",
        "country": "STRING, customer's country, one of: " + ", ".join(COUNTRIES) + ". EIRE is Ireland",
        "gross_sales": "DECIMAL, GBP", "cancelled_value": "DECIMAL, GBP", "net_sales": "DECIMAL, GBP",
        "units_sold": "BIGINT", "units_cancelled": "BIGINT", "orders": "BIGINT",
        "customers": "BIGINT, distinct customers that day; never add up"}),
    "gold_monthly_kpis": Table("one row per month, all countries together", {
        "year_month": "STRING 'yyyy-MM'", "gross_sales": "DECIMAL, GBP", "cancelled_value": "DECIMAL, GBP",
        "net_sales": "DECIMAL, GBP", "units_sold": "BIGINT", "units_cancelled": "BIGINT", "orders": "BIGINT",
        "active_customers": "BIGINT, distinct customers that month; never add up across months",
        "new_customers": "BIGINT, can be added up across months", "is_partial_month": "BOOLEAN",
        "average_order_value": "DECIMAL, GBP", "unit_cancellation_rate_pct": "DOUBLE, percent",
        "net_sales_prev_month": "DECIMAL, GBP", "net_sales_mom_pct": "DOUBLE, percent change on the previous month"}),
    "gold_product_return_rates": Table("one row per month and product sold that month", {
        "year_month": "STRING 'yyyy-MM'", "stock_code": "STRING, upper case product code",
        "description": "STRING, product name", "units_sold": "BIGINT", "units_cancelled": "BIGINT",
        "return_rate_pct": "DOUBLE, percent", "is_high_return": "BOOLEAN",
        "rank_in_month": "INT, 1 = highest return rate among high-return products that month, NULL otherwise"}),
    "gold_customer_cohorts": Table("one row per cohort_month and months_since_first", {
        "cohort_month": "STRING 'yyyy-MM', month of first purchase", "months_since_first": "INT, 0 = first month",
        "cohort_customers": "BIGINT, customers in the cohort", "active_customers": "BIGINT, of those, active that month",
        "retention_pct": "DOUBLE, percent"}),
}

DEFINITIONS: dict[str, str] = {
    "gross_sales": "Gross sales: quantity × price of merchandise sold, in GBP. Postage, fees and free items are excluded.",
    "cancelled_value": "Cancelled value: value of cancelled lines, booked on the cancellation date.",
    "net_sales": "Net sales: gross sales minus cancelled value, in GBP.",
    "orders": "Orders: distinct invoices with at least one sale line.",
    "average_order_value": "Average order value: gross sales ÷ orders.",
    "units_cancelled": "Units cancelled: units on cancellation invoices, counted when cancelled.",
    "unit_cancellation_rate_pct": "Cancellation rate: units cancelled ÷ units sold in the same period.",
    "active_customers": "Active customers: distinct customers with a purchase in the period. "
                        "About 23% of lines have no customer ID and are not counted.",
    "customers": "Customers: distinct customers with a purchase that day. Lines without a customer ID are not counted.",
    "new_customers": "New customers: first purchase in this data falls in the month. The data starts in December 2009, "
                     "so early months include existing customers.",
    "net_sales_mom_pct": "Month-on-month change: net sales against the previous month.",
    "return_rate_pct": "Return rate: units cancelled ÷ units sold in the same month. An approximation, because the data "
                       "does not link a cancellation to its original sale.",
    "is_high_return": "High return: at least 100 units sold and a return rate of 20% or more in the month.",
    "retention_pct": "Retention: share of customers first seen in a month who bought again N months later.",
}
DEFINITIONS["rank_in_month"] = DEFINITIONS["is_high_return"]
DEFINITIONS["net_sales_prev_month"] = DEFINITIONS["net_sales"]


def describe_tables() -> str:
    parts = []
    for name, table in TABLES.items():
        columns = "\n".join(f"  - {column}: {meaning}" for column, meaning in table.columns.items())
        parts.append(f"{name} ({table.grain})\n{columns}")
    return "\n\n".join(parts)
