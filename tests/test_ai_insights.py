import json
from datetime import date

import pytest

from retail_ai.clients import ModelReply, ModelUnavailable, QueryResult
from retail_ai.insights import (
    Analysis,
    NotReconciled,
    Part,
    Totals,
    _concentrated,
    analyse,
    list_drops,
    month,
    previous,
    split_gross,
    week,
    year_earlier,
)
from retail_ai.narrate import facts, headline, problems, tell

NOW, THEN = week(date(2011, 9, 26)), week(date(2011, 9, 19))


class FakeModel:
    name = "fake"

    def __init__(self, *replies):
        self.replies = list(replies)

    def complete(self, messages):
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return ModelReply(reply, 10)


class FakeWarehouse:
    """Answers each query by the text that is unique to it."""

    def __init__(self, gold=(600.0, 1000.0), country_total=-400.0):
        self.gold, self.country_total = gold, country_total

    def run(self, sql):
        if "gold_daily_sales" in sql:
            return QueryResult([], [list(self.gold)])
        if "COUNT(DISTINCT sale_invoice)" in sql:
            return QueryResult([], [["after", 620.0, 20.0, 6, 6, 150.0], ["before", 1010.0, 10.0, 10, 6, 200.0]])
        if "SELECT country AS code" in sql:
            return QueryResult([], [["France", "France", 500.0, 120.0, self.country_total],
                                    ["Spain", "Spain", 500.0, 480.0, self.country_total]])
        return QueryResult([], [["A", "RED MUG", 300.0, 200.0, -400.0], ["B", "CHRISTMAS TREE", 700.0, 400.0, -400.0]])


def says(summary, ideas=()):
    return json.dumps({"summary": summary, "ideas": list(ideas)})


@pytest.fixture
def analysis():
    return analyse(FakeWarehouse(), NOW, THEN)


def test_periods():
    assert (month(2011, 12).end, previous(month(2011, 3))) == (date(2011, 12, 31), month(2011, 2))
    assert previous(NOW) == THEN and not month(2011, 12).complete and month(2011, 11).complete
    assert year_earlier(NOW).start == date(2010, 9, 27) and year_earlier(month(2011, 2)) == month(2010, 2)
    assert (NOW.label, month(2011, 2).label) == ("the week of 26 September 2011", "February 2011")


@pytest.mark.parametrize(("before", "after", "driver"), [
    (Totals(600, 0, 60, 6), Totals(500, 0, 50, 5), "trading_days"),
    (Totals(600, 0, 60, 6), Totals(400, 0, 40, 6), "orders_per_day"),
    (Totals(600, 0, 60, 6), Totals(300, 0, 60, 6), "order_value")])
def test_a_single_cause_gets_the_whole_change(before, after, driver):
    parts = split_gross(before, after)
    assert parts[driver] == pytest.approx(after.gross - before.gross)
    assert sum(abs(v) for k, v in parts.items() if k != driver) == pytest.approx(0, abs=1e-9)


def test_mixed_causes_add_up_and_a_closed_period_is_handled():
    before, after = Totals(1000, 0, 50, 6), Totals(1100, 0, 40, 5)
    assert sum(split_gross(before, after).values()) == pytest.approx(100)
    assert split_gross(before, Totals()) == {"trading_days": -1000, "orders_per_day": 0.0, "order_value": 0.0}


def test_concentration_compares_a_part_with_everything_else():
    uk, france = Part("UK", 900, 450), Part("France", 100, 50)
    assert _concentrated([uk, france], -500, 1000) is None                                  # all fell by half
    assert _concentrated([uk, Part("France", 100, 100)], -450, 1000) == uk                  # only the UK fell
    assert _concentrated([Part("UK", 900, 890), Part("France", 100, 10)], -100, 1000).name == "France"
    assert _concentrated([Part("X", 100, 70), Part("Y", 900, 830)], -100, 1000) is None     # X explains only 30%


def test_analysis_reconciles_and_finds_the_driver(analysis):
    assert analysis.change == -400 and sum(analysis.drivers.values()) == pytest.approx(-400)
    assert (analysis.main_driver, analysis.main_country.name) == ("orders_per_day", "France")
    assert analysis.last_year_pct is None


@pytest.mark.parametrize("warehouse", [FakeWarehouse(gold=(600.0, 999.0)), FakeWarehouse(country_total=-390.0)])
def test_figures_that_do_not_add_up_are_never_shown(warehouse):
    with pytest.raises(NotReconciled):
        analyse(warehouse, NOW, THEN)


def test_list_drops_skips_incomplete_periods_and_rises():
    class Warehouse:
        def run(self, sql):
            months = {"2011-09-01": 100.0, "2011-10-01": 90.0, "2011-11-01": 120.0, "2011-12-01": 10.0}
            return QueryResult([], [list(row) for row in months.items()])
    assert [(p.label, change) for p, change, _ in list_drops(Warehouse(), "month")] == [("October 2011", -10.0)]


def test_headline_and_facts_come_from_code(analysis):
    assert headline(analysis) == ("Net sales fell by £400 (40.0%), from £1,000 in the week of 19 September 2011 "
                                  "to £600 in the week of 26 September 2011.")
    text = "\n".join(facts(analysis))
    assert "Largest driver. Orders per trading day: 1.7 orders per trading day before, 1.0 after" in text
    assert "concentrated in France, where net sales fell by £380" in text


@pytest.mark.parametrize(("summary", "word"), [
    ("Orders per day fell, taking away £999.", "999"),
    ("Net sales fell. Most of it was in France.", "largest driver"),
    ("France fell by £380. Fewer orders came in.", "largest driver"),
    ("Fewer orders came in because of weak demand.", "demand"),
    ("Fewer orders came in. Most of this was in Spain.", "Spain moved by £20"),
    ("", "empty")])
def test_unsafe_summaries_are_rejected(analysis, summary, word):
    assert word in " ".join(problems(summary, analysis, facts(analysis)))


def test_product_names_are_not_mistaken_for_reasons(analysis):
    assert problems("Fewer orders came in. CHRISTMAS TREE fell by £300.", analysis, facts(analysis)) == []


def test_tell_retries_then_falls_back_to_the_facts(analysis, tmp_path):
    good = "Fewer orders per day was the largest driver. Most of this was in France."
    log = tmp_path / "log.jsonl"
    story = tell(analysis, FakeModel("no json", says(good, ["Was a promotion running before?", "Did 5 shops close?"])), log)
    assert story.summary == good and story.ideas == ["Was a promotion running before?"] and story.rejected
    assert json.loads(log.read_text(encoding="utf-8"))["kind"] == "insight"
    for model in (FakeModel(says("Sales fell by £1."), says("Sales fell by £1.")), FakeModel(ModelUnavailable("busy"))):
        story = tell(analysis, model)
        assert story.summary == "" and story.ideas == [] and len(story.facts) > 4


def test_no_change_needs_no_model():
    same = Totals(100, 0, 5, 5)
    a = Analysis(NOW, THEN, same, same, split_gross(same, same) | {"cancellations": 0.0})
    assert tell(a, FakeModel()).headline == "Net sales did not change: £100 in both periods."


@pytest.mark.parametrize(("summary", "word"), [
    ("Fewer orders came in, partially offset by a change in cancellations, which took away £10.", "did not offset"),
    ("Fewer orders came in. Order value also contributed, adding £{aov}.", "worked the other way"),
    ("Fewer orders came in, with a smaller effect from an average order value of £{aov}.", "not the average order value")])
def test_effects_in_the_wrong_direction_are_rejected(analysis, summary, word):
    assert analysis.drivers["cancellations"] == -10 and analysis.drivers["order_value"] > 0
    summary = summary.format(aov=f"{analysis.drivers['order_value']:,.0f}")
    assert word in " ".join(problems(summary, analysis, facts(analysis)))


@pytest.mark.parametrize(("summary", "wrong"), [
    ("Fewer orders came in. Order value and cancellations had smaller offsetting effects.", ["Cancellations"]),
    ("Fewer orders came in, partially offset by higher order value.", []),
    ("Fewer orders came in, partially offset by larger orders, while cancellations also took money away.", []),
    ("Order value rose, but this was offset by fewer orders per trading day.", ["Orders per trading day"])])
def test_offsetting_is_checked_even_without_amounts(analysis, summary, wrong):
    found = [p for p in problems(summary, analysis, facts(analysis)) if "did not offset" in p]
    assert [p.split(" did not")[0] for p in found] == wrong


@pytest.mark.parametrize(("summary", "wrong"), [
    ("Fewer orders came in. Order value and cancellations also contributed slightly.", ["Average order value"]),
    ("Fewer orders came in. Cancellations also contributed, while order value rose.", [])])
def test_contributing_is_checked_even_without_amounts(analysis, summary, wrong):
    found = [p for p in problems(summary, analysis, facts(analysis)) if "did not contribute" in p]
    assert [p.split(" did not")[0] for p in found] == wrong


def test_a_part_larger_than_the_whole_change_is_stated_as_such(analysis):
    analysis.main_country = Part("France", 1000, 400)
    assert "France, where net sales fell by £600. That is more than the whole change; the rest together rose by £200." in (
        " ".join(facts(analysis)))
