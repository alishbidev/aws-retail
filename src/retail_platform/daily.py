"""Incremental load: process only daily feed files that are new or have changed.

The unit of work is a whole day. Each file replaces that day's rows in bronze, silver and
quarantine, so loading a file twice, or loading a corrected version, gives the same result
as loading the right file once (docs/decisions/0004-daily-load-replaces-whole-days.md).

Gold is refreshed as narrowly as is correct:

* daily sales: only the days in the batch;
* product return rates: only the months in the batch;
* monthly KPIs and cohorts: rebuilt from silver. New customers, month-on-month change and
  retention depend on earlier history, so a correction can change other months.

The file register is written last. If a run fails part-way, its files stay pending and the
next run replaces the same days again.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from retail_platform import bronze as bronze_layer
from retail_platform import config, feed, gold, quality, silver, storage
from retail_platform.config import Settings
from retail_platform.ingestion import sha256_of
from retail_platform.pipeline import RunReport, _gate, _record_run, _timed, describe_error, new_run_id

LOGGER = logging.getLogger(__name__)
FEED_FILES_SCHEMA = "file_name string, sha256 string, run_id string, loaded_at string"
LINEAGE_COLUMNS = ("_source_file", "_run_id")


def pending_files(spark: SparkSession, settings: Settings) -> dict[str, tuple[str, str]]:
    """Files whose content was never loaded: {file name: (path, sha256)}, oldest day first."""
    loaded: dict[str, str] = {}
    if storage.table_exists(spark, settings, config.FEED_FILES_TABLE):
        for row in storage.read_table(spark, settings, config.FEED_FILES_TABLE).orderBy("loaded_at").collect():
            loaded[row.file_name] = row.sha256
    found = {path.name: (str(path), sha256_of(path)) for path in feed.list_feed_files(settings.feed_dir)}
    return {name: entry for name, entry in found.items() if loaded.get(name) != entry[1]}


def feed_checks(batch: DataFrame, files: list[str]) -> list[quality.CheckResult]:
    """Every file has rows, and every row belongs to the day its file is named after."""
    file_day = F.regexp_extract("_source_file", r"(\d{4}-\d{2}-\d{2})", 1)
    row_day = F.to_date(F.expr("try_to_timestamp(invoice_date, 'yyyy-MM-dd HH:mm:ss')")).cast("string")
    stats = batch.agg(F.countDistinct("_source_file").alias("files"),
                      F.sum(F.coalesce(row_day != file_day, F.lit(False)).cast("int")).alias("wrong_day")).first()
    return [quality.CheckResult("feed_every_file_has_rows", stats.files == len(files), "error",
                                str(stats.files), str(len(files))),
            quality.CheckResult("feed_rows_match_file_day", (stats.wrong_day or 0) == 0, "error",
                                str(stats.wrong_day or 0), "0")]


def _slice(spark: SparkSession, settings: Settings, table: str, column: str, values: list[str]) -> DataFrame:
    return storage.read_table(spark, settings, table).where(F.col(column).cast("string").isin(values))


def run_daily(spark: SparkSession, settings: Settings, *, run_id: str | None = None) -> RunReport:
    report = RunReport(run_id=run_id or new_run_id(), env=settings.env, started_at=datetime.now(UTC).isoformat())
    stage = "start"
    try:
        storage.ensure_namespace(spark, settings)
        pending = pending_files(spark, settings)
        files = list(pending)
        report.row_counts["feed_files"] = len(files)
        if not files:
            LOGGER.info("run=%s stage=daily status=nothing_to_load", report.run_id)
            report.status = "succeeded"
            return report
        days = [feed.feed_day(name) for name in files]
        months = sorted({day[:7] for day in days})
        LOGGER.info("run=%s stage=daily files=%d first=%s last=%s", report.run_id, len(files), days[0], days[-1])

        stage = "bronze"
        with _timed(report, stage):
            raw = bronze_layer.read_landing_csv(spark, [path for path, _ in pending.values()])
            batch = storage.cache(bronze_layer.to_bronze(raw, report.run_id), settings)
            _gate(report, quality.bronze_checks(batch, expected_rows=None) + feed_checks(batch, files))
            report.row_counts["bronze"] = storage.replace_rows(batch, settings, config.BRONZE_TABLE,
                                                               "_source_file", files)
            storage.release(batch, settings)

        stage = "silver"
        with _timed(report, stage):
            batch = _slice(spark, settings, config.BRONZE_TABLE, "_source_file", files)
            silver_df, quarantine_df, removed_df = (storage.cache(df, settings) for df in silver.build_silver(batch))
            _gate(report, quality.silver_checks(batch.count(), silver_df, quarantine_df, removed_df)
                  + quality.silver_warnings(silver_df))
            report.row_counts["silver"] = storage.replace_rows(silver_df, settings, config.SILVER_TABLE,
                                                               "_source_file", files)
            report.row_counts["quarantine"] = storage.replace_rows(quarantine_df, settings, config.QUARANTINE_TABLE,
                                                                   "_source_file", files)
            report.row_counts["removed"] = removed_df.count()
            for df in (silver_df, quarantine_df, removed_df):
                storage.release(df, settings)

        stage = "gold"
        with _timed(report, stage):
            all_silver = storage.cache(storage.read_table(spark, settings, config.SILVER_TABLE), settings)
            new_daily = storage.cache(
                gold.daily_sales(all_silver.where(F.col("invoice_date").cast("string").isin(days))), settings)
            monthly = storage.cache(gold.monthly_kpis(all_silver), settings)
            full_daily = new_daily
            if storage.table_exists(spark, settings, config.GOLD_DAILY_TABLE):
                kept = (storage.read_table(spark, settings, config.GOLD_DAILY_TABLE)
                        .where(~F.col("invoice_date").cast("string").isin(days)))
                full_daily = kept.unionByName(new_daily)
            # Checks the whole table as it will look after the write, not just the new days.
            _gate(report, quality.gold_checks(all_silver, full_daily, monthly))
            returns = gold.product_return_rates(all_silver.where(F.col("year_month").isin(months)))
            report.row_counts[config.GOLD_DAILY_TABLE] = storage.replace_rows(
                new_daily, settings, config.GOLD_DAILY_TABLE, "invoice_date", days)
            report.row_counts[config.GOLD_PRODUCT_RETURNS_TABLE] = storage.replace_rows(
                returns, settings, config.GOLD_PRODUCT_RETURNS_TABLE, "year_month", months)
            report.row_counts[config.GOLD_MONTHLY_TABLE] = storage.write_table(
                monthly, settings, config.GOLD_MONTHLY_TABLE)
            report.row_counts[config.GOLD_COHORT_TABLE] = storage.write_table(
                gold.customer_cohorts(all_silver), settings, config.GOLD_COHORT_TABLE)
            for df in (all_silver, new_daily, monthly):
                storage.release(df, settings)

        stage = "register"
        loaded_at = datetime.now(UTC).isoformat()
        storage.append_records(spark, settings, config.FEED_FILES_TABLE,
                               [{"file_name": name, "sha256": digest, "run_id": report.run_id, "loaded_at": loaded_at}
                                for name, (_, digest) in pending.items()], FEED_FILES_SCHEMA)
        report.status = "succeeded"
    except Exception as error:  # recorded, logged, then re-raised to fail the job
        report.status = "failed"
        report.failed_stage = stage
        report.error = describe_error(error)
        LOGGER.error("run=%s stage=%s status=failed error=%s", report.run_id, stage, report.error)
        raise
    finally:
        report.finished_at = datetime.now(UTC).isoformat()
        _record_run(spark, settings, report)
        LOGGER.info("run=%s status=%s rows=%s", report.run_id, report.status, json.dumps(report.row_counts))
    return report


def compare_with_full(spark: SparkSession, daily: Settings, full: Settings) -> list[quality.CheckResult]:
    """After a complete replay, every table must equal the full load (ignoring which file and run wrote it)."""
    results = []
    for table in (config.SILVER_TABLE, config.QUARANTINE_TABLE, config.GOLD_DAILY_TABLE, config.GOLD_MONTHLY_TABLE,
                  config.GOLD_PRODUCT_RETURNS_TABLE, config.GOLD_COHORT_TABLE):
        left = storage.read_table(spark, daily, table).drop(*LINEAGE_COLUMNS)
        right = storage.read_table(spark, full, table).drop(*LINEAGE_COLUMNS).select(*left.columns)
        only_daily, only_full = left.exceptAll(right).count(), right.exceptAll(left).count()
        results.append(quality.CheckResult(f"{table}_equals_full_load", only_daily == only_full == 0, "error",
                                           f"{only_daily} only in daily, {only_full} only in full", "0 and 0"))
    return results
