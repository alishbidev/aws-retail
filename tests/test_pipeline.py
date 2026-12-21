import csv
import json
from decimal import Decimal

import pytest
from conftest import FILE_A, FILE_B

from retail_platform import config, pipeline, quality, storage

HEADER = ["Invoice", "StockCode", "Description", "Quantity", "InvoiceDate", "Price", "Customer ID", "Country"]
ROWS_A = [["489434", "85048", 'LAMP, "ROSE"\nLARGE', "12", "2009-12-01 07:45:00", "6.95", "13085", "United Kingdom"],
          ["489434", "85048", 'LAMP, "ROSE"\nLARGE', "12", "2009-12-01 07:45:00", "6.95", "13085", "United Kingdom"],
          ["C489449", "22087", "PAPER BUNTING", "-12", "2009-12-01 10:33:00", "2.95", "16321", "Australia"],
          ["536365", "85123A", "HEART", "6", "2010-12-01 08:26:00", "2.55", "17850", "United Kingdom"]]
ROWS_B = [["536365", "85123A", "HEART", "6", "2010-12-01 08:26:00", "2.55", "17850", "United Kingdom"],
          ["536366", "22633", "HAND WARMER", "6", "2010-12-01 08:28:00", "1.85", "", "United Kingdom"],
          ["536367", "TEST001", "This is a test product.", "5", "2010-12-01 09:00:00", "4.5", "12346", "United Kingdom"]]


def _write(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(HEADER)
        w.writerows(rows)


@pytest.fixture
def local_env(tmp_path):
    settings = config.local_settings(tmp_path)
    landing = tmp_path / "landing" / "online_retail_ii"
    landing.mkdir(parents=True)
    _write(landing / FILE_A, ROWS_A)
    _write(landing / FILE_B, ROWS_B)
    return settings, [str(landing / FILE_A), str(landing / FILE_B)]


def test_end_to_end_local(spark, local_env):
    settings, paths = local_env
    report = pipeline.run_pipeline(spark, settings, csv_paths=paths, expected_bronze_rows=7)
    assert report.status == "succeeded"
    assert report.row_counts["bronze"] == 7
    assert (report.row_counts["silver"], report.row_counts["quarantine"], report.row_counts["removed"]) == (4, 1, 2)
    silver = storage.read_table(spark, settings, config.SILVER_TABLE)
    assert silver.where("description = 'LAMP, \"ROSE\"\nLARGE'").count() == 1
    monthly = {r.year_month: r for r in storage.read_table(spark, settings, config.GOLD_MONTHLY_TABLE).collect()}
    assert monthly["2009-12"].net_sales == Decimal("48.00")   # 83.40 - 35.40
    runs = storage.read_table(spark, settings, config.RUNS_TABLE).collect()
    assert len(runs) == 1 and runs[0].status == "succeeded"
    assert "silver" in json.loads(runs[0].row_counts)


def test_rerun_is_idempotent(spark, local_env):
    settings, paths = local_env
    first = pipeline.run_pipeline(spark, settings, csv_paths=paths, expected_bronze_rows=7)
    second = pipeline.run_pipeline(spark, settings, csv_paths=paths, expected_bronze_rows=7)
    assert first.row_counts == second.row_counts
    assert storage.read_table(spark, settings, config.RUNS_TABLE).count() == 2


def test_failed_gate_keeps_previous_tables_and_logs_failure(spark, local_env):
    settings, paths = local_env
    pipeline.run_pipeline(spark, settings, csv_paths=paths, expected_bronze_rows=7)
    with pytest.raises(quality.QualityGateError):
        pipeline.run_pipeline(spark, settings, csv_paths=paths, expected_bronze_rows=999)
    assert storage.read_table(spark, settings, config.BRONZE_TABLE).count() == 7
    runs = {r.status: r for r in storage.read_table(spark, settings, config.RUNS_TABLE).collect()}
    assert runs["failed"].failed_stage == "bronze"
    assert "bronze_matches_published_count" in runs["failed"].error
