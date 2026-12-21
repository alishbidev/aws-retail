"""Run the shared seed-and-query pipeline for the CLI and the local API."""

import logging
import sqlite3
from contextlib import closing
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
LOGGER = logging.getLogger(__name__)


class ReportError(Exception):
    def __init__(self, stage: str):
        super().__init__(stage)
        self.stage = stage


def run_report(*, simulate_failed_load: bool = False, run_id: str = "cli") -> list[dict]:
    with closing(sqlite3.connect(":memory:")) as connection:
        connection.row_factory = sqlite3.Row
        try:
            seed_sql = (REPO_ROOT / "sql/seed.sql").read_text(encoding="utf-8")
            if simulate_failed_load:
                seed_sql += "\n" + (REPO_ROOT / "sql/failed_load.sql").read_text(encoding="utf-8")
            connection.execute("PRAGMA foreign_keys = ON")
            connection.executescript("BEGIN;\n" + seed_sql)
            connection.commit()
        except (OSError, sqlite3.Error) as error:
            connection.rollback()
            LOGGER.error("run=%s stage=seed_load status=failed error=%s", run_id, error)
            raise ReportError("seed_load") from error

        LOGGER.info("run=%s stage=seed_load status=ok", run_id)
        try:
            reference_sql = (REPO_ROOT / "sql/store_return_rates.sql").read_text(encoding="utf-8")
            connection.execute("PRAGMA query_only = ON")
            rows = [dict(row) for row in connection.execute(reference_sql)]
        except (OSError, sqlite3.Error) as error:
            LOGGER.error("run=%s stage=reference_query status=failed error=%s", run_id, error)
            raise ReportError("reference_query") from error

        LOGGER.info("run=%s stage=reference_query status=ok rows=%d", run_id, len(rows))
        return rows
