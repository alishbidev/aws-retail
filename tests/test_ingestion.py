import hashlib
import io
import zipfile

import pandas as pd
import pytest

from retail_platform import bronze, config, ingestion


def _make_zip(path):
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        for sheet in config.SOURCE_SHEETS:
            pd.DataFrame({"Invoice": ["489434"], "Customer ID": ["13085.0"],
                          "Description": ['15CM "CHRISTMAS", GLASS']}).to_excel(writer, sheet_name=sheet, index=False)
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(config.SOURCE_WORKBOOK, buffer.getvalue())
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_download_verifies_checksum_and_is_idempotent(tmp_path):
    source = tmp_path / "src.zip"
    digest = _make_zip(source)
    landing = tmp_path / "landing"
    path, downloaded = ingestion.download_source(str(landing), source.as_uri(), digest)
    assert downloaded and ingestion.sha256_of(path) == digest
    _, downloaded_again = ingestion.download_source(str(landing), source.as_uri(), digest)
    assert not downloaded_again


def test_checksum_mismatch_leaves_nothing_behind(tmp_path):
    source = tmp_path / "src.zip"
    _make_zip(source)
    landing = tmp_path / "landing"
    with pytest.raises(ingestion.SourceIntegrityError):
        ingestion.download_source(str(landing), source.as_uri(), "0" * 64)
    assert list(landing.iterdir()) == []


def test_convert_keeps_values_as_text(tmp_path):
    source = tmp_path / "src.zip"
    _make_zip(source)
    paths, converted = ingestion.convert_workbook(str(source), str(tmp_path))
    assert converted and len(paths) == 2
    text = (tmp_path / "online_retail_ii_2009_2010.csv").read_text(encoding="utf-8")
    assert '"15CM ""CHRISTMAS"", GLASS"' in text and "13085.0" in text
    _, converted_again = ingestion.convert_workbook(str(source), str(tmp_path))
    assert not converted_again


@pytest.mark.parametrize("header", ["Invoice,StockCode,Description,Quantity,InvoiceDate,Unit Cost,Customer ID,Country",
                                    "Invoice,StockCode,Description,Price,InvoiceDate,Quantity,Customer ID,Country", ""])
def test_renamed_or_swapped_columns_are_rejected(tmp_path, header):
    path = tmp_path / "sales_2010-12-01.csv"
    path.write_text(header + "\n", encoding="utf-8")
    with pytest.raises(ingestion.SourceIntegrityError, match="unexpected columns in sales_2010-12-01.csv"):
        bronze.check_headers([str(path)])
