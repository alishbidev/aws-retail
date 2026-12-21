import csv

import pytest
from conftest import FILE_A, FILE_B

from retail_platform import feed

HEADER = ["Invoice", "StockCode", "Description", "Quantity", "InvoiceDate", "Price", "Customer ID", "Country"]


def row(invoice, ts, desc="LAMP"):
    return [invoice, "85048", desc, "1", ts, "2.50", "13085", "United Kingdom"]


def write(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        csv.writer(f, lineterminator="\n").writerows([HEADER, *rows])


def read(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.reader(f))


@pytest.fixture
def source(tmp_path):
    write(tmp_path / FILE_A, [row("489434", "2009-12-01 07:45:00", 'LAMP, "ROSE"\nLARGE'),
                              row("489500", "2009-12-03 09:00:00"),
                              row("536365", "2010-12-01 08:26:00")])          # repeated in the later sheet
    write(tmp_path / FILE_B, [row("536365", "2010-12-01 08:26:00"), row("536400", "2010-12-02 08:00:00")])
    return [str(tmp_path / FILE_A), str(tmp_path / FILE_B)], str(tmp_path / "daily_sales")


def test_delivers_next_trading_days_in_order(source):
    paths, feed_dir = source
    assert feed.deliver(paths, feed_dir) == ["2009-12-01"]
    assert feed.deliver(paths, feed_dir) == ["2009-12-03"]                    # the 2nd had no sales
    assert feed.deliver(paths, feed_dir, until="2010-12-31") == ["2010-12-01", "2010-12-02"]
    assert feed.deliver(paths, feed_dir) == []
    assert [p.name for p in feed.list_feed_files(feed_dir)][0] == "sales_2009-12-01.csv"


def test_overlap_day_is_delivered_once_and_text_survives(source, tmp_path):
    paths, feed_dir = source
    feed.deliver(paths, feed_dir, until="2010-12-31")
    assert len(read(tmp_path / "daily_sales" / "sales_2010-12-01.csv")) == 2  # header + one row, not two
    assert read(tmp_path / "daily_sales" / "sales_2009-12-01.csv")[1][2] == 'LAMP, "ROSE"\nLARGE'


def test_unfinished_and_unrelated_files_are_ignored(tmp_path):
    for name in ("sales_2010-01-01.csv.part", "notes.csv", "sales_2010-01-02.csv"):
        (tmp_path / name).write_text("x")
    assert [p.name for p in feed.list_feed_files(str(tmp_path))] == ["sales_2010-01-02.csv"]


def test_row_without_a_date_stops_the_delivery(tmp_path):
    write(tmp_path / FILE_B, [row("536365", "not a date")])
    with pytest.raises(ValueError, match="cannot assign a day"):
        feed.deliver([str(tmp_path / FILE_B)], str(tmp_path / "daily_sales"))
