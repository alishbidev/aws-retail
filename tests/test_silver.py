from conftest import FILE_A, FILE_B, line

from retail_platform import silver


def _run(make_bronze, rows):
    s, q, r = silver.build_silver(make_bronze(rows))
    return ({x.invoice + "|" + x.stock_code: x for x in s.collect()},
            {x.invoice + "|" + x.stock_code: x.reason for x in q.collect()},
            sorted(x._removal_reason for x in r.collect()))


def test_valid_sale_is_typed_and_classified(make_bronze):
    s, q, r = _run(make_bronze, [line()])
    row = s["489434|85048"]
    assert (row.quantity, str(row.unit_price), str(row.line_value)) == (12, "2.500", "30.000")
    assert row.line_type == "sale" and row.year_month == "2010-01" and row.has_customer
    assert q == {} and r == []


def test_overlap_rows_come_from_later_sheet_only(make_bronze):
    dec = dict(invoice="536365", ts="2010-12-01 08:26:00")
    s, q, r = _run(make_bronze, [line(source=FILE_A, **dec), line(source=FILE_B, **dec)])
    assert list(s.values())[0]._source_file == FILE_B
    assert r == ["sheet_overlap"]


def test_overlap_boundary_keeps_earlier_sheet_before_december(make_bronze):
    s, _, r = _run(make_bronze, [line(source=FILE_A, ts="2010-11-30 23:59:59")])
    assert len(s) == 1 and r == []


def test_exact_duplicates_keep_one_copy(make_bronze):
    s, _, r = _run(make_bronze, [line(), line(), line()])
    assert len(s) == 1 and r == ["exact_duplicate", "exact_duplicate"]


def test_lines_differing_in_any_column_are_not_duplicates(make_bronze):
    s, q, r = silver.build_silver(make_bronze([line(), line(qty="13")]))
    assert s.count() == 2 and r.count() == 0


def test_classification(make_bronze):
    rows = [line(invoice="C489449", qty="-12", stock="22087"),
            line(invoice="489500", qty="-5", stock="21000", price="0", customer=None),
            line(invoice="489501", stock="21001", price="0"),
            line(invoice="489502", stock="POST", price="18"),
            line(invoice="C489503", stock="M", qty="-1", price="0")]
    s, q, _ = _run(make_bronze, rows)
    assert {k: v.line_type for k, v in s.items()} == {
        "C489449|22087": "cancellation", "489500|21000": "stock_adjustment", "489501|21001": "zero_price",
        "489502|POST": "service_charge", "C489503|M": "service_charge"}
    assert q == {}
    assert s["489500|21000"].has_customer is False


def test_quarantine_reasons(make_bronze):
    rows = [line(invoice="A506401", stock="B", price="-53594.36", qty="1"),
            line(invoice="489600", qty="abc"),
            line(invoice="489601", ts="not a date"),
            line(invoice="489602", stock="TEST001"),
            line(invoice="C489603", qty="5", stock="21002"),
            line(invoice="489604", qty="0", stock="21003"),
            line(invoice="489605", stock="21004", price="-1")]
    s, q, _ = _run(make_bronze, rows)
    assert s == {}
    assert q == {"A506401|B": "unexpected_invoice_format", "489600|85048": "unparseable_value",
                 "489601|85048": "unparseable_value", "489602|TEST001": "test_record",
                 "C489603|21002": "cancellation_with_positive_quantity", "489604|21003": "zero_quantity",
                 "489605|21004": "negative_price"}


def test_every_row_is_accounted_for(make_bronze):
    dec = dict(invoice="536365", ts="2010-12-01 08:26:00")
    rows = [line(), line(), line(qty="x"), line(source=FILE_A, **dec), line(source=FILE_B, **dec)]
    s, q, r = silver.build_silver(make_bronze(rows))
    assert s.count() + q.count() + r.count() == len(rows)


def test_stock_code_normalised(make_bronze):
    s, _, _ = _run(make_bronze, [line(stock=" 85123a ")])
    assert "489434|85123A" in s
