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
