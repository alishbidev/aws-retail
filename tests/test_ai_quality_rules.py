import re
from datetime import date, datetime, timedelta
from decimal import Decimal

import pyarrow as pa
import pytest

import retail_ai.quality_rules as qr
from retail_ai.clients import QueryResult
from retail_ai.quality_rules import Rule, Table, check, known, suggest
from retail_ai.rule_decisions import APPROVED, REJECTED, changed, decision, load, save
from retail_platform import quality, silver

START = date(2011, 1, 3)


class SparkWarehouse:
    """Runs the real SQL on a small local table."""

    def __init__(self, spark):
        self.spark = spark

    def run(self, sql):
        return QueryResult([], [list(row) for row in self.spark.sql(sql).collect()])


def sales(days=40, late_country=None):
    """Two-line invoices for ten customers a day; every fourth is a cancellation."""
    rows = []
    for d in range(days):
        day = START + timedelta(days=d)
        for i in range(10):
            sign, letter = (-1, "C") if i % 4 == 3 else (1, "")
            country = late_country if late_country and d == days - 1 and i == 0 else ["France", "Spain"][i % 2]
            for item in range(2):
                quantity, price = sign * (item + 1 + i), Decimal("2.500") + item
                rows.append({"invoice": f"{letter}{100000 + d * 10 + i}", "description": f"ITEM {item}",
                             "quantity": quantity, "unit_price": price, "line_value": quantity * price,
                             "invoice_ts": datetime(day.year, day.month, day.day, 10, i), "invoice_date": day,
                             "customer_id": None if i == 0 else str(12340 + i), "country": country,
                             "line_type": "cancellation" if letter else "sale", "_run_id": "x"})
    return rows


@pytest.fixture
def table(spark, monkeypatch):
    monkeypatch.setattr(qr, "MIN_ROWS", 50)
    monkeypatch.setattr(qr, "KEY_VALUES", 100)

    def _make(rows, name):
        fields = [("invoice", pa.string()), ("description", pa.string()), ("quantity", pa.int32()),
                  ("unit_price", pa.decimal128(12, 3)), ("line_value", pa.decimal128(18, 3)),
                  ("invoice_ts", pa.timestamp("us")), ("invoice_date", pa.date32()), ("customer_id", pa.string()),
                  ("country", pa.string()), ("line_type", pa.string()), ("_run_id", pa.string())]
        data = pa.table({n: pa.array([r[n] for r in rows], t) for n, t in fields})
        spark.createDataFrame(data).createOrReplaceTempView(name)
        return Table(name)
    return _make


def test_rules_are_learned_tried_and_catch_damage(spark, table):
    warehouse = SparkWarehouse(spark)
    report = suggest(warehouse, table(sales(), "clean"))
    rules = {r.id: r for r in report.rules}
    assert rules["sign:quantity:below"].text == "Quantity is always below zero for cancellation lines."
    assert rules["format:invoice"].text == "Invoice always looks like 999999 or C999999 (9 = any digit)."
    assert rules["relation:line_value"].text == "Line value equals quantity times unit price."
    assert rules["key:invoice:country"].text == "All lines with the same invoice on a day have the same country."
    assert rules["share:customer_id"].limit == 0.15
    assert rules["empty:customer_id"].text == "Customer ID is never empty for cancellation lines."
    assert {"empty:country", "values:country", "duplicate:all"} <= set(rules)
    assert all(r.broken == r.trial_alarms == 0 and r.trial_days == 8 for r in report.rules)
    assert not any("_run_id" in r.id for r in report.rules)

    rows = sales(days=1)
    rows[2]["country"] = None
    rows[4]["quantity"] = -5
    rows[6]["invoice"] = "X1"
    rows[8]["customer_id"] = "99999"
    rows.append(dict(rows[10]))
    broken, days = check(warehouse, table(rows, "damaged"), report.rules)
    alarms = {rule: sum(by_day.values()) for rule, by_day in broken.items() if by_day}
    assert days == [START]
    assert alarms["empty:country"] == alarms["sign:quantity:above"] == alarms["format:invoice"] == 1
    assert alarms["key:invoice:customer_id"] == alarms["key:invoice:country"] == alarms["duplicate:all"] == 1
    assert alarms["relation:line_value"] == 1 and "values:country" not in alarms


def test_a_rule_that_fails_on_recent_days_is_not_suggested(spark, table):
    report = suggest(SparkWarehouse(spark), table(sales(late_country="Peru"), "late"))
    assert "values:country" not in {r.id for r in report.rules}
    rejected = {r.id: r for r in report.rejected}["values:country"]
    assert (rejected.trial_alarms, rejected.trial_days, rejected.broken) == (1, 8, 0)


def test_too_little_data_is_refused(spark, table):
    with pytest.raises(ValueError, match="30 days"):
        suggest(SparkWarehouse(spark), table(sales(days=10), "short"))


def test_values_from_the_data_cannot_change_the_sql():
    assert qr.quote("O'Neil\\") == "'O\\'Neil\\\\'"
    assert re.fullmatch(qr._pattern("A.9999-99"), "A.2011-01") and not re.fullmatch(qr._pattern("A.99"), "AB11")


def test_rules_marked_as_covered_really_are_in_the_pipeline():
    source = "".join(open(module.__file__, encoding="utf-8").read() for module in (quality, silver))
    for status, where in qr._KNOWN.values():
        if status != "Calculated by the pipeline" and where != "exact duplicates are removed":
            assert all(name.removeprefix("quarantine: ") in source for name in where.split(", ")), where
    assert known(Rule("values:country", "values", "country", "", "")) is None


def test_decisions_are_saved_and_expire_when_the_rule_changes(tmp_path):
    file = tmp_path / "new" / "decisions.json"
    rule = Rule("limit:unit_price:sale", "limit", "unit_price", "Price is never above 5.", "", bad_row="unit_price > 5")
    save(file, rule, APPROVED)
    assert decision(load(file), rule) == APPROVED
    stricter = Rule(rule.id, "limit", "unit_price", "Price is never above 9.", "", bad_row="unit_price > 9")
    assert decision(load(file), stricter) is None and changed(load(file), stricter)
    save(file, stricter, REJECTED)
    assert decision(load(file), stricter) == REJECTED
    assert save(file, stricter, None) == {}
    with pytest.raises(ValueError):
        save(file, rule, "maybe")


def test_a_damaged_decision_file_is_never_overwritten(tmp_path):
    file = tmp_path / "decisions.json"
    file.write_text("{broken", encoding="utf-8")
    with pytest.raises(ValueError):
        save(file, Rule("a", "empty", "a", "", ""), APPROVED)
    assert file.read_text(encoding="utf-8") == "{broken"
