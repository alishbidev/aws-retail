import pytest

from retail_ai.catalog import DEFINITIONS, TABLES
from retail_ai.guard import UnsafeQuery, check_sql

ALLOWED = [
    "SELECT net_sales FROM gold_monthly_kpis WHERE year_month = '2011-11'",
    "SELECT net_sales FROM workspace.retail.gold_monthly_kpis",
    "SELECT ROUND(SUM(gross_sales) / NULLIF(SUM(orders), 0), 2) AS aov FROM gold_monthly_kpis",
    "WITH m AS (SELECT year_month, net_sales FROM gold_monthly_kpis), n AS (SELECT * FROM m) SELECT * FROM n",
    "SELECT year(invoice_date) AS y, SUM(net_sales) AS n FROM gold_daily_sales GROUP BY year(invoice_date) ORDER BY n",
    "SELECT date_trunc('week', invoice_date) AS w, SUM(orders) AS o FROM gold_daily_sales GROUP BY 1",
    "SELECT invoice_date, gross_sales FROM gold_daily_sales WHERE country = 'France'",
    "SELECT invoice_date, SUM(gross_sales) AS g FROM gold_daily_sales GROUP BY invoice_date ORDER BY g DESC LIMIT 1",
    "SELECT units_cancelled FROM gold_product_return_rates WHERE year_month = '2011-11' AND stock_code = '23057'",
    "SELECT year_month, LAG(net_sales) OVER (ORDER BY year_month) AS prev FROM gold_monthly_kpis",
    "SELECT COUNT(*) FROM gold_product_return_rates WHERE is_high_return UNION ALL SELECT orders FROM gold_monthly_kpis",
]
BLOCKED = {
    "DELETE FROM gold_daily_sales": "Only SELECT",
    "DROP TABLE gold_daily_sales": "Only SELECT",
    "UPDATE gold_daily_sales SET orders = 0": "Only SELECT",
    "CREATE TABLE x AS SELECT * FROM gold_daily_sales": "Only SELECT",
    "GRANT SELECT ON TABLE gold_daily_sales TO `x`": "Only SELECT",
    "SHOW TABLES": "Only SELECT",
    "SELECT 1 FROM gold_daily_sales; DROP TABLE gold_daily_sales": "Exactly one",
    "SELECT * FROM silver_sales_lines": "not available",
    "SELECT * FROM other.gold_daily_sales": "not available",
    "SELECT * FROM system.information_schema.tables": "not available",
    "SELECT * FROM gold_daily_sales WHERE country IN (SELECT country FROM silver_sales_lines)": "not available",
    "SELECT net_sales FROM gold_daily_sales UNION SELECT unit_price FROM bronze_online_retail_ii": "not available",
    # A CTE named like a hidden table must not smuggle that table in.
    "WITH silver_sales_lines AS (SELECT * FROM silver_sales_lines) SELECT * FROM silver_sales_lines": "not available",
    "WITH a AS (SELECT * FROM silver_quarantine), silver_quarantine AS (SELECT 1 AS x) SELECT * FROM a": "not available",
    "SELECT * FROM (WITH silver_quarantine AS (SELECT net_sales FROM gold_daily_sales) SELECT * FROM silver_quarantine)"
    " JOIN silver_quarantine": "not available",
    "SELECT * FROM read_files('/Volumes/workspace/retail/raw/')": "not allowed",
    "SELECT * FROM csv.`/Volumes/workspace/retail/raw/x.csv`": "not available",
    "SELECT ai_query('model', country) FROM gold_daily_sales": "ai_query is not allowed",
    "SELECT secret('a', 'b') FROM gold_daily_sales": "not allowed",
    "SELECT current_user() FROM gold_daily_sales": "not allowed",
    "SELECT java_method('java.lang.System', 'exit') FROM gold_daily_sales": "not allowed",
    "SELECT 1427124.54 AS net_sales": "does not read",
    "SELECT * FROM VALUES (1), (2)": "not allowed",
    "SELECT customer_id FROM gold_daily_sales": "Unknown column",
    "SELECT AVG(average_order_value) FROM gold_monthly_kpis": "cannot be summed or averaged",
    "SELECT SUM(active_customers) FROM gold_monthly_kpis": "cannot be added up",
    "SELECT SUM(customers) FROM gold_daily_sales": "cannot be added up",
    "SELECT 100.0 * SUM(gross_sales) / SUM(orders) FROM gold_monthly_kpis": "not multiplied by 100",
    "SELECT ROUND(try_divide(SUM(net_sales), SUM(orders)), 2) FROM gold_daily_sales": "gross sales, not net",
    "SELECT invoice_date, gross_sales FROM gold_daily_sales ORDER BY gross_sales DESC LIMIT 1": "not the total",
    "WITH d AS (SELECT invoice_date, orders FROM gold_daily_sales) SELECT * FROM d": "not the total",
    "SELECT units_sold FROM gold_product_return_rates WHERE year_month = '2011-11'": "not the total",
    "this is not sql": "Only SELECT|not valid SQL",
}


@pytest.mark.parametrize("sql", ALLOWED)
def test_allowed_queries_pass_with_full_names_and_a_row_limit(sql):
    checked = check_sql(sql)
    assert "LIMIT" in checked.sql
    assert all(f"workspace.retail.{table}" in checked.sql for table in checked.tables)
    assert check_sql(checked.sql).sql == checked.sql     # the rewritten query is itself acceptable and stable


@pytest.mark.parametrize("sql", BLOCKED)
def test_unsafe_or_misleading_queries_are_blocked(sql):
    with pytest.raises(UnsafeQuery, match=BLOCKED[sql]):
        check_sql(sql)


@pytest.mark.parametrize(("limit", "expected"), [("LIMIT 5", "LIMIT 5"), ("LIMIT 99999", "LIMIT 200"),
                                                 ("", "LIMIT 200"), ("LIMIT ALL", "LIMIT 200")])
def test_row_limit_is_capped(limit, expected):
    assert check_sql(f"SELECT orders FROM gold_monthly_kpis {limit}").sql.rstrip().replace("\n", " ").endswith(expected)


def test_comments_are_dropped_from_what_runs():
    assert "secret" not in check_sql("SELECT orders /* secret */ FROM gold_monthly_kpis -- secret").sql


def test_catalog_matches_the_pipeline_tables(spark, make_bronze):
    """If a gold column is renamed, the assistant's description must change with it."""
    from conftest import line

    from retail_platform import gold, silver
    silver_df, _, _ = silver.build_silver(make_bronze([line()]))
    built = {"gold_daily_sales": gold.daily_sales(silver_df), "gold_monthly_kpis": gold.monthly_kpis(silver_df),
             "gold_product_return_rates": gold.product_return_rates(silver_df).drop("attribution"),
             "gold_customer_cohorts": gold.customer_cohorts(silver_df)}
    assert {name: set(df.columns) for name, df in built.items()} == {n: set(t.columns) for n, t in TABLES.items()}
    assert set(DEFINITIONS) <= {c for t in TABLES.values() for c in t.columns}
