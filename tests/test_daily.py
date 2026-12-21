"""The daily load must end in the same state as a full load, however the days arrive."""
from decimal import Decimal
from pathlib import Path

import pytest
from conftest import FILE_A, FILE_B
from test_feed import write

from retail_platform import config, daily, feed, pipeline, quality, storage


def row(invoice, ts, qty="10", price="2.50", customer="13085", stock="85048", country="United Kingdom"):
    return [invoice, stock, "ROSE LAMP", qty, ts, price, customer, country]


ROWS_A = [row("489434", "2009-12-01 07:45:00"),
          row("489434", "2009-12-01 07:45:00"),                                  # exact duplicate
          row("489435", "2009-12-01 09:00:00", qty="200", stock="22087"),
          row("C489449", "2009-12-02 10:33:00", qty="-50", stock="22087"),       # same-month return, next day
          row("490000", "2010-01-04 10:00:00", customer="17850", country="France"),
          row("490001", "2010-01-04 11:00:00", customer=""),
          row("490002", "2010-01-05 11:00:00", stock="TEST001"),                 # quarantined
          row("490003", "2010-01-05 12:00:00"),
          row("536365", "2010-12-01 08:26:00")]                                  # repeated in the later sheet
ROWS_B = [row("536365", "2010-12-01 08:26:00"), row("536400", "2010-12-02 08:00:00", customer="99999")]


@pytest.fixture
def env(tmp_path):
    full, incremental = config.local_settings(tmp_path), config.local_daily_settings(tmp_path)
    landing = Path(full.landing_dir)
    landing.mkdir(parents=True)
    write(landing / FILE_A, ROWS_A)
    write(landing / FILE_B, ROWS_B)
    return full, incremental, [str(landing / FILE_A), str(landing / FILE_B)]


def failures(results):
    return [r.line() for r in results if not r.passed]


def test_replay_equals_full_load(spark, env):
    full, incremental, paths = env
    pipeline.run_pipeline(spark, full, csv_paths=paths, expected_bronze_rows=11)

    feed.deliver(paths, incremental.feed_dir, until="2009-12-01")
    daily.run_daily(spark, incremental)
    feed.deliver(paths, incremental.feed_dir, until="2010-01-04")
    report = daily.run_daily(spark, incremental)
    assert report.row_counts["feed_files"] == 2 and report.row_counts["bronze"] == 3
    assert failures(daily.compare_with_full(spark, incremental, full))           # not complete yet: must differ
    feed.deliver(paths, incremental.feed_dir, until="2010-12-31")
    daily.run_daily(spark, incremental)

    assert failures(daily.compare_with_full(spark, incremental, full)) == []
    assert daily.run_daily(spark, incremental).row_counts == {"feed_files": 0}   # nothing left to load


def test_corrected_file_replaces_only_its_day(spark, env):
    _, incremental, paths = env
    feed.deliver(paths, incremental.feed_dir, until="2010-01-05")
    daily.run_daily(spark, incremental)
    corrected = Path(incremental.feed_dir) / "sales_2010-01-04.csv"
    write(corrected, [row("490000", "2010-01-04 10:00:00", qty="4", customer="17850", country="France")])
    report = daily.run_daily(spark, incremental)

    assert report.row_counts["feed_files"] == 1
    sales = {(str(r.invoice_date), r.country): r.gross_sales
             for r in storage.read_table(spark, incremental, config.GOLD_DAILY_TABLE).collect()}
    assert sales == {("2009-12-01", "United Kingdom"): Decimal("525.000"),
                     ("2009-12-02", "United Kingdom"): Decimal("0.000"),
                     ("2010-01-04", "France"): Decimal("10.000"),                # was 25.000
                     ("2010-01-05", "United Kingdom"): Decimal("25.000")}        # the UK row on the 4th is gone
    assert storage.read_table(spark, incremental, config.BRONZE_TABLE).count() == 7


def test_bad_file_changes_nothing_and_stays_pending(spark, env):
    _, incremental, paths = env
    feed.deliver(paths, incremental.feed_dir, until="2009-12-02")
    daily.run_daily(spark, incremental)
    bad = Path(incremental.feed_dir) / "sales_2010-01-04.csv"
    write(bad, [row("490000", "2010-01-05 10:00:00")])                           # row from another day
    with pytest.raises(quality.QualityGateError, match="feed_rows_match_file_day"):
        daily.run_daily(spark, incremental)
    assert storage.read_table(spark, incremental, config.BRONZE_TABLE).count() == 4
    assert list(daily.pending_files(spark, incremental)) == ["sales_2010-01-04.csv"]
