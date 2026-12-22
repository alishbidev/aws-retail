"""Known causes of failed runs and what to do about each. The steps shown to the user come from here, not from the AI."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Cause:
    title: str
    meaning: str  # tells the model when this cause applies
    steps: tuple[str, ...]
    checks: tuple[str, ...] = ()  # a failure of one of these quality checks always means this cause


RERUN = "Run the job again. Loading the same data twice is safe: it replaces rows, it doesn't add them."

CAUSES: dict[str, Cause] = {
    "feed_file_empty": Cause(
        "A daily sales file has no rows",
        "a daily sales file arrived empty or with only a header",
        ("Find the empty file in the daily_sales folder.", "Ask for it to be delivered again, or remove it if the shop "
         "was closed that day.", RERUN), ("feed_every_file_has_rows",)),
    "feed_file_wrong_day": Cause(
        "A daily sales file contains rows from another day",
        "rows in a daily sales file have a different date from the one in the file name",
        ("Open the newest daily file and compare the InvoiceDate column with the date in its name.",
         "Get a corrected file under the same name.", RERUN), ("feed_rows_match_file_day",)),
    "source_incomplete": Cause(
        "The source data is incomplete",
        "the file was readable but rows are missing, so the row count is wrong",
        ("Compare the row count in the evidence with the expected one.",
         "Delete the two CSV files in the landing folder, so they are rebuilt from the verified download.", RERUN),
        ("bronze_matches_published_count", "bronze_has_rows")),
    "source_bad_values": Cause(
        "The source has rows without an invoice number",
        "required values are missing or invalid in the source rows",
        ("Look for rows with an empty Invoice column in the file named in the evidence.",
         "Get a corrected file. Don't remove the check: these rows can't be counted correctly.", RERUN),
        ("bronze_null_invoice",)),
    "code_error": Cause(
        "A bug in the pipeline code",
        "the code itself is wrong: a programming error such as AttributeError or TypeError, or totals that disagree "
        "between tables",
        ("Look at the most recent code change to the stage that failed.",
         "Run the tests: `python -m pytest -q`.", "Fix the code, deploy it, then run the job again."),
        ("silver_reconciles_to_bronze", "silver_no_null_typed_values", "silver_sales_positive",
         "silver_cancellations_negative", "gold_daily_gross_equals_silver", "gold_monthly_gross_equals_silver",
         "gold_monthly_orders_equal_silver", "gold_net_equals_gross_minus_cancelled")),
    "source_unreachable": Cause(
        "The source website could not be reached",
        "the download failed: no connection, unknown host, or an HTTP error from the website",
        ("Open the source page (docs/DATA_SOURCES.md) in a browser to see whether it is up.",
         "If it is up, run the job again. If it is down, wait: a verified copy that is already landed keeps working.")),
    "source_changed": Cause(
        "The source file has changed",
        "the source was downloaded or read, but it is not what was agreed: different checksum, sheets, columns or layout",
        ("Don't bypass the check. Find out what changed in the source.",
         "If the change is legitimate, update the pinned values in config.py, then check the results.", RERUN)),
    "missing_input": Cause(
        "An earlier step has not produced its table or file",
        "a table or file that the stage reads does not exist, usually because an earlier stage has not run",
        ("Check that the earlier stages ran for the same schema.",
         "Run the full job from the start instead of a single stage.")),
    "wrong_setting": Cause(
        "A job setting is wrong",
        "a parameter, stage name, date or catalog name given to the job is invalid or does not exist",
        ("Compare the job's parameters with the examples in docs/DEPLOY_DATABRICKS.md.",
         "Correct the value and run the job again.")),
    "access_denied": Cause(
        "The job is not allowed to use something",
        "permission denied on a catalog, schema, table or file, or the target is read-only",
        ("Find the object named in the evidence.",
         "Ask its owner for access, or correct the catalog or schema if the job should not be using it.")),
    "package_problem": Cause(
        "The pipeline package could not be installed or imported",
        "the Python wheel or a library could not be installed or imported",
        ("Rebuild and deploy: `databricks bundle deploy -t dev`.",
         "Check that the libraries in databricks/resources match what the code imports.",
         "Compare the serverless environment version with docs/DEPLOY_DATABRICKS.md.")),
    "out_of_resources": Cause(
        "The job ran out of disk space or memory",
        "no space left on a disk, or not enough memory",
        ("On your PC: free some disk space, or close other programs.",
         "On Databricks: run the job again; if it fails the same way, load fewer days at a time.")),
    "platform_error": Cause(
        "Databricks had an internal problem",
        "the evidence names an internal error, lost connection or time-out inside Databricks itself",
        ("Run the job again.", "If it fails the same way twice, check https://status.databricks.com.")),
    "unknown": Cause(
        "The cause is not clear from the logs",
        "none of the other causes fits, or the evidence does not say why the run failed",
        ("Open the run in Databricks and read the full log of the task that failed.",
         "Run the same stage on your PC to see the full error: `python -m retail_platform run --env local`.")),
}


def cause_for_checks(failed_checks: list[str]) -> str | None:
    """The cause a failed quality check points to. Earlier entries are more specific, so they win."""
    return next((name for name, cause in CAUSES.items() if set(cause.checks) & set(failed_checks)), None)
