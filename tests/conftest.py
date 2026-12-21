import os
import sys

import pyarrow as pa
import pytest

os.environ.setdefault("SPARK_MASTER", "local[2]")
os.environ.setdefault("SPARK_SHUFFLE_PARTITIONS", "2")
os.environ.setdefault("SPARK_DRIVER_MEMORY", "2g")

from pyspark.sql import Row  # noqa: E402

from retail_platform.spark import get_spark  # noqa: E402

BRONZE_SCHEMA = ("invoice string, stock_code string, description string, quantity string, invoice_date string, "
                 "price string, customer_id string, country string, _source_file string, _run_id string")
FILE_A = "online_retail_ii_2009_2010.csv"
FILE_B = "online_retail_ii_2010_2011.csv"


@pytest.fixture(scope="session")
def spark():
    session = get_spark("retail-platform-tests")
    yield session
    session.stop()


def line(invoice="489434", stock="85048", desc="ROSE LAMP", qty="12", ts="2010-01-05 10:00:00",
         price="2.50", customer="13085", country="United Kingdom", source=FILE_A):
    return Row(invoice=invoice, stock_code=stock, description=desc, quantity=qty, invoice_date=ts, price=price,
               customer_id=customer, country=country, _source_file=source, _run_id="test")


@pytest.fixture
def make_bronze(spark):
    """Build a bronze DataFrame through Arrow.

    A list of Rows would be shipped to a Spark Python worker process; on Windows those
    workers intermittently fail to connect back. An Arrow table goes straight to the JVM.
    """
    columns = [c.strip().split(" ")[0] for c in BRONZE_SCHEMA.split(",")]

    def _make(rows):
        table = pa.table({c: pa.array([getattr(r, c) for r in rows], pa.string()) for c in columns})
        return spark.createDataFrame(table)
    return _make


def pytest_report_header(config):
    return f"python {sys.version.split()[0]}"
