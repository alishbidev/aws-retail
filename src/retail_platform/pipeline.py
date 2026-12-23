"""Orchestrate land -> bronze -> silver -> gold with quality gates and a run log.

Each layer is published only after its quality checks pass, so a failure never
leaves a newer bronze next to an older, inconsistent silver or gold.
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime

from pyspark.sql import SparkSession

from retail_platform import bronze as bronze_layer
from retail_platform import config, gold, ingestion, quality, silver, storage
from retail_platform.config import Settings

LOGGER = logging.getLogger(__name__)
STAGES = ("land", "bronze", "silver", "gold")


@dataclass
class RunReport:
    run_id: str
    env: str
    started_at: str
    status: str = "running"
    failed_stage: str | None = None
    error: str | None = None
    stage_seconds: dict[str, float] = field(default_factory=dict)
    row_counts: dict[str, int] = field(default_factory=dict)
    checks: list[str] = field(default_factory=list)
    finished_at: str | None = None


def describe_error(error: BaseException) -> str:
    """One readable message. Spark's Java errors bury the reason under wrappers and stack frames."""
    text = str(error).split("\n\nJVM stacktrace:")[0]  # Databricks appends the Java trace to the message
    if "\tat " in text:
        lines = [line.strip() for line in text.splitlines()]
        causes = [line.removeprefix("Caused by: ") for line in lines if line.startswith("Caused by: ")]
        first = next((line.removeprefix(": ") for line in lines if line.startswith(": ")), lines[0])
        text = causes[-1] if causes else first
        if causes:  # keep the detail lines that follow the last cause, up to its stack frames
            start = max(i for i, line in enumerate(lines) if line.startswith("Caused by: ")) + 1
            for line in lines[start:]:
                if line.startswith("at "):
                    break
                text += "\n" + line
    return f"{type(error).__name__}: {text}"[:2000]


def new_run_id() -> str:
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:6]


def run_pipeline(spark: SparkSession, settings: Settings, *, stages: tuple[str, ...] = STAGES,
                 csv_paths: list[str] | None = None, expected_bronze_rows: int | None = config.SOURCE_PUBLISHED_ROWS,
                 run_id: str | None = None) -> RunReport:
    report = RunReport(run_id=run_id or new_run_id(), env=settings.env, started_at=datetime.now(UTC).isoformat())
    stage = "start"
    try:
        storage.ensure_namespace(spark, settings)
        if "land" in stages and csv_paths is None:
            stage = "land"
            with _timed(report, stage):
                csv_paths = list(ingestion.land_source(settings.landing_dir).csv_paths)
        if csv_paths is None:
            csv_paths = [f"{settings.landing_dir}/{name}" for name in config.SOURCE_SHEETS.values()]

        if "bronze" in stages:
            stage = "bronze"
            with _timed(report, stage):
                bronze_df = bronze_layer.to_bronze(bronze_layer.read_landing_csv(spark, csv_paths), report.run_id)
                _gate(report, quality.bronze_checks(bronze_df, expected_bronze_rows))
                report.row_counts["bronze"] = storage.write_table(bronze_df, settings, config.BRONZE_TABLE)

        if "silver" in stages:
            stage = "silver"
            with _timed(report, stage):
                bronze_df = storage.read_table(spark, settings, config.BRONZE_TABLE)
                bronze_rows = bronze_df.count()
                silver_df, quarantine_df, removed_df = silver.build_silver(bronze_df)
                silver_df, quarantine_df, removed_df = (storage.cache(df, settings)
                                                        for df in (silver_df, quarantine_df, removed_df))
                _gate(report, quality.silver_checks(bronze_rows, silver_df, quarantine_df, removed_df)
                      + quality.silver_warnings(silver_df))
                report.row_counts["silver"] = storage.write_table(silver_df, settings, config.SILVER_TABLE)
                report.row_counts["quarantine"] = storage.write_table(quarantine_df, settings,
                                                                      config.QUARANTINE_TABLE)
                report.row_counts["removed"] = removed_df.count()
                for df in (silver_df, quarantine_df, removed_df):
                    storage.release(df, settings)

        if "gold" in stages:
            stage = "gold"
            with _timed(report, stage):
                silver_df = storage.cache(storage.read_table(spark, settings, config.SILVER_TABLE), settings)
                daily = storage.cache(gold.daily_sales(silver_df), settings)
                monthly = storage.cache(gold.monthly_kpis(silver_df), settings)
                _gate(report, quality.gold_checks(silver_df, daily, monthly))
                outputs = {config.GOLD_DAILY_TABLE: daily,
                           config.GOLD_MONTHLY_TABLE: monthly,
                           config.GOLD_PRODUCT_RETURNS_TABLE: gold.product_return_rates(silver_df),
                           config.GOLD_COHORT_TABLE: gold.customer_cohorts(silver_df)}
                for name, df in outputs.items():
                    report.row_counts[name] = storage.write_table(df, settings, name)
                storage.release(silver_df, settings)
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


class _timed:
    def __init__(self, report: RunReport, stage: str):
        self.report, self.stage = report, stage

    def __enter__(self):
        self.start = time.perf_counter()
        LOGGER.info("run=%s stage=%s status=started", self.report.run_id, self.stage)

    def __exit__(self, exc_type, *_):
        seconds = round(time.perf_counter() - self.start, 2)
        self.report.stage_seconds[self.stage] = seconds
        if exc_type is None:
            LOGGER.info("run=%s stage=%s status=ok seconds=%.2f", self.report.run_id, self.stage, seconds)


def _gate(report: RunReport, results: list[quality.CheckResult]) -> None:
    for result in results:
        report.checks.append(result.line())
        log = LOGGER.info if result.passed else (LOGGER.error if result.severity == "error" else LOGGER.warning)
        log("run=%s %s", report.run_id, result.line())
    quality.enforce(results)


def _record_run(spark: SparkSession, settings: Settings, report: RunReport) -> None:
    """Append the run to the run log. A logging failure must not hide the pipeline's own result."""
    try:
        row = asdict(report)
        row["stage_seconds"] = json.dumps(row["stage_seconds"])
        row["row_counts"] = json.dumps(row["row_counts"])
        row["checks"] = json.dumps(row["checks"])
        schema = ("run_id string, env string, started_at string, status string, failed_stage string, error string, "
                  "stage_seconds string, row_counts string, checks string, finished_at string")
        storage.append_records(spark, settings, config.RUNS_TABLE, [row], schema)
    except Exception:  # noqa: BLE001
        LOGGER.exception("run=%s stage=run_log status=failed", report.run_id)
