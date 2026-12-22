from dataclasses import replace
from datetime import date, timedelta

import pytest

from retail_ai.clients import QueryResult
from retail_ai.unusual_days import MIN_HISTORY, Day, add_details, load_days, watch

START = date(2011, 1, 3)  # a Monday


@pytest.fixture
def days():
    """Twelve weeks, closed on Saturdays, Sundays at half the usual level, with a small regular wobble."""
    result = []
    for n in range(84):
        day = START + timedelta(days=n)
        if day.weekday() != 5:
            level = (0.5 if day.weekday() == 6 else 1.0) * (1.08 if n % 2 else 0.94)
            result.append(Day(day, 1000 * level, round(100 * level), 10.0))
    return result


def change(days, index, **values):
    return [replace(day, **values) if i == index % len(days) else day for i, day in enumerate(days)]


def kinds(found):
    return [(f.start, f.kind, f.direction) for f in found.findings]


def test_normal_days_quiet_sundays_and_closed_saturdays_are_not_flagged(days):
    assert watch(days).findings == []


@pytest.mark.parametrize(("values", "expected"), [
    ({"sales": 5000.0}, ("sales", "high")), ({"sales": 200.0}, ("sales", "low")),
    ({"orders": 10}, ("orders", "low")), ({"cancelled": 400.0}, ("cancellations", "high"))])
def test_unusual_values_are_flagged_on_that_day_only(days, values, expected):
    assert kinds(watch(change(days, -10, **values))) == [(days[-10].date, *expected)]


def test_later_data_never_changes_an_earlier_result(days):
    odd = change(days, 50, sales=6000.0)
    assert kinds(watch(odd[:51])) == [k for k in kinds(watch(change(odd, -1, sales=1.0))) if k[0] <= odd[50].date]


def test_a_day_without_sales_and_neighbouring_closures_are_one_finding(days):
    friday = START + timedelta(days=74)
    closed = {friday, friday + timedelta(days=2), friday + timedelta(days=3)}  # Friday, Sunday, Monday
    found = [f for f in watch([d for d in days if d.date not in closed]).findings if f.kind == "closed"]
    assert friday.weekday() == 4 and [(f.start, f.end) for f in found] == [(friday, friday + timedelta(days=3))]


def test_sensitivity_and_short_history(days):
    odd = change(days, -5, sales=days[-5].sales * 1.6)
    assert len(watch(odd, 2.5).findings) >= len(watch(odd, 9.0).findings) == 0
    assert watch(change(days, 5, sales=9e6)[:MIN_HISTORY]).findings == [] and watch([]).findings == []


def test_a_single_order_behind_a_high_day_is_named(days):
    class Warehouse:
        def run(self, sql):
            assert days[-10].date.isoformat() in sql
            return QueryResult([], [[days[-10].date.isoformat(), "sale", 4000.0, "Norway"]])
    found = watch(change(days, -10, sales=5000.0)).findings
    add_details(Warehouse(), found)
    assert found[0].detail == "One order from Norway makes up £4,000 of this." and "% above normal" in found[0].text


def test_a_cut_off_result_is_refused():
    class Warehouse:
        def run(self, sql):
            return QueryResult([], [["2011-01-01", 1.0, 1, 0.0]] * 1000)
    with pytest.raises(ValueError, match="1,000"):
        load_days(Warehouse())
