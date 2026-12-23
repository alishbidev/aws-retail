import pytest
from conftest import line

from retail_platform import quality, silver


def test_bronze_count_mismatch_fails(make_bronze):
    results = quality.bronze_checks(make_bronze([line()]), expected_rows=2)
    with pytest.raises(quality.QualityGateError, match="bronze_matches_published_count"):
        quality.enforce(results)


def test_silver_reconciliation_detects_lost_rows(make_bronze):
    s, q, r = silver.build_silver(make_bronze([line(), line(invoice="489435")]))
    results = quality.silver_checks(3, s, q, r)
    failed = [x.name for x in results if not x.passed]
    assert failed == ["silver_reconciles_to_bronze", "silver_quarantine_rate"] or \
        failed == ["silver_reconciles_to_bronze"]


def test_warn_does_not_stop_pipeline(make_bronze):
    s, q, r = silver.build_silver(make_bronze([line(qty="bad")]))
    results = quality.silver_checks(1, s, q, r)
    assert [x.name for x in results if not x.passed] == ["silver_quarantine_rate"]
    quality.enforce(results)  # warn only: must not raise


def two_lines(**second):
    """One invoice with two lines. `second` changes the second line."""
    return [line(), line(**{"stock": "22423", "desc": "CAKE STAND"} | second)]


@pytest.mark.parametrize(("rows", "warnings"), [
    (two_lines(), []),
    (two_lines(desc=None), ["silver_description_filled"]),
    (two_lines(qty="-3", price="0", desc=None), []),  # stock adjustments often have no description
    (two_lines(invoice="489435", customer="1308"), ["silver_customer_id_five_digits"]),
    (two_lines(invoice="489435", qty="-3", customer=None), ["silver_unsold_lines_have_no_price"]),
    (two_lines(customer="13086"), ["silver_one_customer_per_invoice"]),
    (two_lines(customer=None), ["silver_one_customer_per_invoice"]),
    (two_lines(customer=None, country="France"), ["silver_one_customer_per_invoice", "silver_one_country_per_invoice"]),
    (two_lines(invoice="489435", country="France"), ["silver_one_country_per_customer_day"]),
    (two_lines(invoice="489435", country=None), ["silver_country_filled", "silver_one_country_per_customer_day"]),
    ([line(customer=None)], ["silver_customer_id_mostly_filled"])])
def test_suggested_checks_warn_without_stopping(make_bronze, rows, warnings):
    results = quality.silver_warnings(silver.build_silver(make_bronze(rows))[0].cache())
    assert [r.name for r in results if not r.passed] == warnings
    assert len(results) == 8 and all(r.severity == "warn" for r in results)
    quality.enforce(results)


def test_an_empty_table_gives_no_warnings(make_bronze):
    results = quality.silver_warnings(silver.build_silver(make_bronze([line(qty="bad")]))[0])
    assert all(r.passed for r in results)
