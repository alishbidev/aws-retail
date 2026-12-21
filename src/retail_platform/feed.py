"""Simulate a daily sales feed by replaying the historical source one trading day at a time.

Online Retail II is a finished extract, so there is no live feed. This module plays the
part of the shop's system: it writes ``sales_YYYY-MM-DD.csv`` files, one per day that has
transactions, in the source's own column layout. The loader (``daily.py``) knows nothing
about the simulation and would treat real files the same way.

The 2009-2010 sheet repeats 1-9 December 2010. A real feed delivers a day once, so those
rows are taken from the 2010-2011 sheet only, as in the full load.
"""

from __future__ import annotations

import csv
import logging
import os
import re
from collections.abc import Iterator
from pathlib import Path

from retail_platform.silver import OVERLAP_SOURCE_FILE, OVERLAP_START

LOGGER = logging.getLogger(__name__)
FEED_FILE_PATTERN = re.compile(r"^sales_(\d{4}-\d{2}-\d{2})\.csv$")
_DAY_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_DATE_COLUMN = "InvoiceDate"


def feed_file_name(day: str) -> str:
    return f"sales_{day}.csv"


def feed_day(file_name: str) -> str:
    match = FEED_FILE_PATTERN.match(file_name)
    if not match:
        raise ValueError(f"not a daily feed file: {file_name!r}")
    return match.group(1)


def list_feed_files(feed_dir: str) -> list[Path]:
    """Delivered files, oldest day first. Files still being written (``.part``) are ignored."""
    folder = Path(feed_dir)
    if not folder.exists():
        return []
    return sorted(path for path in folder.iterdir() if FEED_FILE_PATTERN.match(path.name))


def _source_rows(csv_paths: list[str]) -> Iterator[tuple[str, list[str], list[str]]]:
    """Yield (day, header, row) for every source row the feed should deliver."""
    for path in csv_paths:
        overlap_from = OVERLAP_START[:10] if Path(path).name == OVERLAP_SOURCE_FILE else None
        with open(path, newline="", encoding="utf-8") as handle:
            reader = csv.reader(handle)
            header = next(reader)
            date_index = header.index(_DATE_COLUMN)
            for row in reader:
                day = row[date_index][:10]
                if not _DAY_PATTERN.match(day):
                    raise ValueError(f"{Path(path).name}: cannot assign a day to {_DATE_COLUMN}={row[date_index]!r}")
                if overlap_from is None or day < overlap_from:
                    yield day, header, row


def deliver(csv_paths: list[str], feed_dir: str, *, days: int = 1, until: str | None = None) -> list[str]:
    """Write the next undelivered days and return them.

    ``days`` limits how many trading days are delivered; ``until`` (inclusive date) replaces that limit.
    """
    if until and not _DAY_PATTERN.match(until):
        raise ValueError(f"until must be YYYY-MM-DD, got {until!r}")
    delivered = [feed_day(path.name) for path in list_feed_files(feed_dir)]
    last = max(delivered, default="")
    waiting = sorted({day for day, _, _ in _source_rows(csv_paths) if day > last})
    chosen = [day for day in waiting if day <= until] if until else waiting[:days]
    if not chosen:
        LOGGER.info("feed status=nothing_to_deliver last_delivered=%s", last or None)
        return []

    rows: dict[str, list[list[str]]] = {day: [] for day in chosen}
    header: list[str] = []
    for day, source_header, row in _source_rows(csv_paths):
        if day in rows:
            header = source_header
            rows[day].append(row)
    folder = Path(feed_dir)
    folder.mkdir(parents=True, exist_ok=True)
    for day in chosen:  # oldest first, so an interrupted delivery resumes at the right day
        target = folder / feed_file_name(day)
        part = target.with_name(target.name + ".part")
        with open(part, "w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle, lineterminator="\n")
            writer.writerow(header)
            writer.writerows(rows[day])
        os.replace(part, target)
    LOGGER.info("feed status=delivered days=%d first=%s last=%s rows=%d", len(chosen), chosen[0], chosen[-1],
                sum(len(r) for r in rows.values()))
    return chosen
