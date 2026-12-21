from decimal import Decimal

from conftest import line

from retail_platform import gold, quality, silver


def _silver(make_bronze, rows):
    return silver.build_silver(make_bronze(rows))[0]


ROWS = [
    # January: two orders, customer 1 buys twice; one cancellation of 2 units
    line(invoice="500001", stock="10001", qty="10", price="2.00", customer="1", ts="2010-01-05 10:00:00"),
    line(invoice="500001", stock="10002", qty="5", price="4.00", customer="1", ts="2010-01-05 10:00:00"),
    line(invoice="500002", stock="10001", qty="10", price="2.00", customer=None, ts="2010-01-20 10:00:00"),
    line(invoice="C500003", stock="10001", qty="-2", price="2.00", customer="1", ts="2010-01-21 10:00:00"),
    line(invoice="500004", stock="POST", qty="1", price="18.00", customer="1", ts="2010-01-21 10:00:00"),
    # February: customer 1 returns, customer 2 is new
    line(invoice="500010", stock="10001", qty="100", price="1.00", customer="1", ts="2010-02-02 10:00:00"),
    line(invoice="500011", stock="10002", qty="1", price="4.00", customer="2", ts="2010-02-03 10:00:00"),
    line(invoice="C500012", stock="10001", qty="-30", price="1.00", customer="1", ts="2010-02-04 10:00:00"),
]


def test_monthly_kpis(make_bronze):
    m = {r.year_month: r for r in gold.monthly_kpis(_silver(make_bronze, ROWS)).collect()}
    jan, feb = m["2010-01"], m["2010-02"]
    assert jan.gross_sales == Decimal("60.00")      # 20 + 20 + 20, POST excluded
    assert jan.cancelled_value == Decimal("4.00")
    assert jan.net_sales == Decimal("56.00")
    assert (jan.orders, jan.active_customers, jan.new_customers) == (2, 1, 1)
    assert jan.average_order_value == 30.0
    assert jan.unit_cancellation_rate_pct == 8.0     # 2 / 25
    assert feb.net_sales == Decimal("74.00")         # 104 - 30
    assert (feb.active_customers, feb.new_customers) == (2, 1)
    assert jan.net_sales_mom_pct is None
    assert feb.net_sales_mom_pct == round(100 * (74 - 56) / 56, 2)


def test_daily_sales_grain(make_bronze):
    d = gold.daily_sales(_silver(make_bronze, ROWS))
    assert d.count() == d.select("invoice_date", "country").distinct().count()


def test_product_return_rate_threshold(make_bronze):
    p = {(r.year_month, r.stock_code): r for r in gold.product_return_rates(_silver(make_bronze, ROWS)).collect()}
    feb = p[("2010-02", "10001")]
    assert (feb.units_sold, feb.units_cancelled, feb.return_rate_pct) == (100, 30, 30.0)
    assert feb.is_high_return and feb.rank_in_month == 1
    jan = p[("2010-01", "10001")]
    assert not jan.is_high_return and jan.rank_in_month is None   # under 100 units sold
    assert feb.attribution == "same_month_approximation"


def test_return_rate_exact_20_percent_is_flagged(make_bronze):
    rows = [line(invoice="600001", stock="20000", qty="100", price="1"),
            line(invoice="C600002", stock="20000", qty="-20", price="1")]
    r = gold.product_return_rates(_silver(make_bronze, rows)).first()
    assert r.is_high_return


def test_cohorts(make_bronze):
    c = {(r.cohort_month, r.months_since_first): r for r in gold.customer_cohorts(_silver(make_bronze, ROWS)).collect()}
    assert c[("2010-01", 0)].cohort_customers == 1
    assert c[("2010-01", 1)].retention_pct == 100.0
    assert c[("2010-02", 0)].active_customers == 1


def test_gold_checks_pass_on_consistent_tables(make_bronze):
    s = _silver(make_bronze, ROWS)
    results = quality.gold_checks(s, gold.daily_sales(s), gold.monthly_kpis(s))
    assert all(r.passed for r in results), [r.line() for r in results]


def test_partial_months_are_flagged(make_bronze):
    m = {r.year_month: r.is_partial_month for r in gold.monthly_kpis(_silver(make_bronze, ROWS)).collect()}
    assert m == {"2010-01": True, "2010-02": True}   # data starts on the 5th and ends on the 4th


def test_full_months_are_not_flagged(make_bronze):
    rows = [line(invoice="700001", ts="2010-03-01 09:00:00"), line(invoice="700002", ts="2010-03-31 18:00:00")]
    assert gold.monthly_kpis(_silver(make_bronze, rows)).first().is_partial_month is False
