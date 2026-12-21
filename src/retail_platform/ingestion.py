"""Land the Online Retail II source files: download, verify, convert.

Every step is idempotent (a verified result is reused) and atomic (files are
written under a temporary name and renamed only when complete).
"""

from __future__ import annotations

import hashlib
import logging
import os
import shutil
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

from retail_platform import config

LOGGER = logging.getLogger(__name__)


class SourceIntegrityError(Exception):
    """The source file does not match the pinned checksum or expected structure."""


@dataclass(frozen=True)
class LandingResult:
    zip_path: str
    downloaded: bool
    converted: bool
    csv_paths: tuple[str, ...]


def sha256_of(path: str | Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as file:
        for block in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def download_source(landing_dir: str, url: str = config.SOURCE_URL,
                    expected_sha256: str = config.SOURCE_SHA256, timeout: int = 120) -> tuple[str, bool]:
    """Download the archive unless a verified copy exists. Returns (path, downloaded)."""
    os.makedirs(landing_dir, exist_ok=True)
    zip_path = os.path.join(landing_dir, config.SOURCE_ZIP)
    if os.path.exists(zip_path) and sha256_of(zip_path) == expected_sha256:
        LOGGER.info("stage=download status=skipped reason=verified_copy_present path=%s", zip_path)
        return zip_path, False

    part = zip_path + ".part"
    LOGGER.info("stage=download status=started url=%s", url)
    with urllib.request.urlopen(url, timeout=timeout) as response, open(part, "wb") as out:
        shutil.copyfileobj(response, out)
    actual = sha256_of(part)
    if actual != expected_sha256:
        os.remove(part)
        raise SourceIntegrityError(f"checksum mismatch: expected {expected_sha256}, got {actual}")
    os.replace(part, zip_path)
    LOGGER.info("stage=download status=ok bytes=%d", os.path.getsize(zip_path))
    return zip_path, True


def convert_workbook(zip_path: str, landing_dir: str, force: bool = False) -> tuple[tuple[str, ...], bool]:
    """Convert each workbook sheet to a UTF-8 CSV with every value kept as text."""
    targets = tuple(os.path.join(landing_dir, name) for name in config.SOURCE_SHEETS.values())
    if not force and all(os.path.exists(path) for path in targets):
        LOGGER.info("stage=convert status=skipped reason=csv_present")
        return targets, False

    import pandas as pd  # imported here: only this step needs pandas and openpyxl

    with zipfile.ZipFile(zip_path) as archive, archive.open(config.SOURCE_WORKBOOK) as workbook:
        frames = pd.read_excel(workbook, sheet_name=None, dtype=str, engine="openpyxl")
    if set(frames) != set(config.SOURCE_SHEETS):
        raise SourceIntegrityError(f"unexpected sheets {sorted(frames)}")
    for sheet, file_name in config.SOURCE_SHEETS.items():
        target = os.path.join(landing_dir, file_name)
        frames[sheet].to_csv(target + ".part", index=False, encoding="utf-8", lineterminator="\n")
        os.replace(target + ".part", target)
        LOGGER.info("stage=convert status=ok sheet=%r rows=%d file=%s", sheet, len(frames[sheet]), file_name)
    return targets, True


def land_source(landing_dir: str) -> LandingResult:
    zip_path, downloaded = download_source(landing_dir)
    csv_paths, converted = convert_workbook(zip_path, landing_dir, force=downloaded)
    return LandingResult(zip_path, downloaded, converted, csv_paths)
