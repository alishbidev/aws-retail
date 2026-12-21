"""Environment settings: one place for every path, table name and constant.

Two environments share the same transformation code:

* ``local``      - files under ``data/`` in the repo, tables stored as Parquet.
* ``databricks`` - files in a Unity Catalog volume, tables stored as Delta.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, replace
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

# --- Source dataset (pinned; see docs/DATA_SOURCES.md) ---------------------
SOURCE_URL = "https://archive.ics.uci.edu/static/public/502/online+retail+ii.zip"
SOURCE_SHA256 = "572e36277c2390fbfde10664750731e0a86f55e33470d91919085f0408e67bfb"
SOURCE_ZIP = "online_retail_ii.zip"
SOURCE_WORKBOOK = "online_retail_II.xlsx"
SOURCE_SHEETS = {
    "Year 2009-2010": "online_retail_ii_2009_2010.csv",
    "Year 2010-2011": "online_retail_ii_2010_2011.csv",
}
# Rows UCI publishes for the dataset; bronze must reconcile to it.
SOURCE_PUBLISHED_ROWS = 1_067_371

# Table names, independent of catalog or storage location.
BRONZE_TABLE = "bronze_online_retail_ii"
SILVER_TABLE = "silver_sales_lines"
QUARANTINE_TABLE = "silver_quarantine"
GOLD_DAILY_TABLE = "gold_daily_sales"
GOLD_MONTHLY_TABLE = "gold_monthly_kpis"
GOLD_PRODUCT_RETURNS_TABLE = "gold_product_return_rates"
GOLD_COHORT_TABLE = "gold_customer_cohorts"
RUNS_TABLE = "pipeline_runs"
FEED_FILES_TABLE = "feed_files"  # daily load: which file contents have been loaded


@dataclass(frozen=True)
class Settings:
    env: str
    landing_dir: str
    table_root: str  # local: folder for Parquet tables; databricks: "catalog.schema"

    @property
    def feed_dir(self) -> str:
        """Where daily sales files arrive: next to the full-extract landing folder."""
        return str(Path(self.landing_dir).parent / "daily_sales").replace("\\", "/")

    def table_ref(self, name: str) -> str:
        """Where a table lives: a folder path locally, a three-part name on Databricks."""
        if self.env == "local":
            return str(Path(self.table_root) / name)
        return f"{self.table_root}.{name}"


def local_settings(base: Path | None = None) -> Settings:
    base = base or REPO_ROOT / "data"
    return Settings(env="local",
                    landing_dir=str(base / "landing" / "online_retail_ii"),
                    table_root=str(base / "lakehouse"))


def local_daily_settings(base: Path | None = None) -> Settings:
    """Daily-load tables live apart from the full-load tables, so the two can be compared."""
    base = base or REPO_ROOT / "data"
    return replace(local_settings(base), table_root=str(base / "lakehouse_daily"))


def databricks_settings(catalog: str = "workspace", schema: str = "retail", volume: str = "raw") -> Settings:
    return Settings(env="databricks",
                    landing_dir=f"/Volumes/{catalog}/{schema}/{volume}/online_retail_ii",
                    table_root=f"{catalog}.{schema}")


def settings_from_env() -> Settings:
    """RETAIL_ENV=databricks selects Databricks; anything else is local."""
    if os.environ.get("RETAIL_ENV", "local") == "databricks":
        return databricks_settings(os.environ.get("RETAIL_CATALOG", "workspace"),
                                   os.environ.get("RETAIL_SCHEMA", "retail"),
                                   os.environ.get("RETAIL_VOLUME", "raw"))
    return local_settings()
