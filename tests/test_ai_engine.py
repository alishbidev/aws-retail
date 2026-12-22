import json

import pytest

from retail_ai.clients import ModelReply, ModelUnavailable, QueryFailed, QueryResult
from retail_ai.engine import SalesAssistant, unsupported_numbers
from retail_ai.evaluate import CASES, matches

GOOD_SQL = "SELECT year_month, net_sales FROM gold_monthly_kpis WHERE year_month = '2011-11'"
NOVEMBER = QueryResult(["year_month", "net_sales"], [["2011-11", 1427124.54]], "stmt-1")


def plan(sql=GOOD_SQL, **extra):
    return json.dumps({"status": "sql", "sql": sql, "interpretation": "Net sales in November 2011", **extra})


class FakeModel:
    name = "fake"

    def __init__(self, *replies):
        self.replies, self.seen = list(replies), []

    def complete(self, messages):
        self.seen.append([dict(m) for m in messages])
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return ModelReply(reply, 10)


class FakeWarehouse:
    def __init__(self, *results):
        self.results, self.ran = list(results), []

    def run(self, sql):
        self.ran.append(sql)
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


def test_answer_carries_its_evidence():
    warehouse = FakeWarehouse(NOVEMBER)
    answer = SalesAssistant(FakeModel(plan(), "Net sales were £1.43M in November 2011."), warehouse).ask("Net sales?")
    assert (answer.status, answer.summary_checked) == ("answered", True)
    assert answer.sql == warehouse.ran[0] and "workspace.retail.gold_monthly_kpis" in answer.sql
    assert answer.sources == ["workspace.retail.gold_monthly_kpis"]
    assert any(d.startswith("Net sales") for d in answer.definitions)
    assert answer.tokens == 20 and answer.statement_id == "stmt-1"


def test_invented_number_is_replaced_by_the_real_result():
    answer = SalesAssistant(FakeModel(plan(), "Net sales were £1,500,000, up 12%."), FakeWarehouse(NOVEMBER)).ask("Sales?")
    assert answer.status == "answered" and not answer.summary_checked
    assert "1,427,124.54" in answer.text and "12%" not in answer.text


def test_blocked_query_never_reaches_the_warehouse_and_is_audited(tmp_path):
    bad = plan("SELECT customer_id FROM silver_sales_lines")
    warehouse, audit = FakeWarehouse(), tmp_path / "audit" / "requests.jsonl"
    answer = SalesAssistant(FakeModel(bad, bad), warehouse, audit_file=audit).ask("List customer IDs")
    assert answer.status == "blocked" and warehouse.ran == [] and answer.rows == []
    record = json.loads(audit.read_text(encoding="utf-8"))
    assert record["status"] == "blocked" and record["question"] == "List customer IDs" and "silver" in record["message"]


def test_failed_query_gets_one_correction():
    model = FakeModel(plan("SELECT nope FROM gold_monthly_kpis"), plan(), "Net sales were £1,427,124.54.")
    answer = SalesAssistant(model, FakeWarehouse(NOVEMBER)).ask("Net sales?")
    assert answer.status == "answered" and answer.attempts == 2
    assert "Unknown column: nope" in model.seen[1][-1]["content"]
    model = FakeModel(plan(), plan())
    answer = SalesAssistant(model, FakeWarehouse(QueryFailed("boom"), QueryFailed("boom"))).ask("Net sales?")
    assert answer.status == "error" and answer.rows == []


@pytest.mark.parametrize("status", ["clarify", "unsupported"])
def test_question_back_or_refusal(status):
    reply = json.dumps({"status": status, "message": "Which figure do you mean?"})
    warehouse = FakeWarehouse()
    answer = SalesAssistant(FakeModel(reply), warehouse).ask("Is it good?")
    assert answer.status == status and answer.text == "Which figure do you mean?" and warehouse.ran == []


def test_clear_states_when_things_go_wrong():
    assert SalesAssistant(FakeModel(TimeoutError("x")), FakeWarehouse()).ask("Sales?").status == "error"
    busy = SalesAssistant(FakeModel(ModelUnavailable("limit")), FakeWarehouse()).ask("Sales?")
    assert busy.status == "error" and "busy" in busy.text
    assert SalesAssistant(FakeModel(), FakeWarehouse()).ask("  ").status == "clarify"
    assert SalesAssistant(FakeModel(), FakeWarehouse()).ask("x" * 501).status == "unsupported"
    empty = QueryResult(["net_sales"], [[None]])
    assert SalesAssistant(FakeModel(plan()), FakeWarehouse(empty)).ask("Sales in 1999?").status == "no_data"
    # The summary is optional: if the model fails there, the figures are still shown.
    answer = SalesAssistant(FakeModel(plan(), TimeoutError("x")), FakeWarehouse(NOVEMBER)).ask("Sales?")
    assert answer.status == "answered" and "1,427,124.54" in answer.text


def test_incomplete_month_is_flagged():
    december = QueryResult(["year_month", "net_sales"], [["2011-12", 440407.89]])
    answer = SalesAssistant(FakeModel(plan(), "£440,407.89."), FakeWarehouse(december)).ask("All months")
    assert any("incomplete" in w for w in answer.warnings)


@pytest.mark.parametrize(("text", "bad"), [
    ("£1,427,124.54 in 2011-11", []), ("about £1.43 million", []), ("about £1.4M", []), ("£1,427,125", []),
    ("£1.5M", ["1.5M"]), ("up 12%", ["12"]), ("£1,427,124.99", ["1,427,124.99"])])
def test_number_check(text, bad):
    assert unsupported_numbers(text, "Net sales in November 2011?", NOVEMBER) == bad


def test_scoring_rules():
    assert matches([["EIRE", 10.0]], [["EIRE", 1, 10.004]], "rows")
    assert not matches([["EIRE", 10.0]], [["EIRE", 10.0], ["France", 9.0]], "rows")      # extra rows are wrong
    assert not matches([["EIRE", 10.0]], [["EIRE", 9.0]], "rows")
    assert matches([[1.0], [2.0]], [[2.0, 1.0]], "values")
    cases = json.loads(CASES.read_text(encoding="utf-8"))["cases"]
    assert len({c["id"] for c in cases}) == len(cases)
    assert all(("reference_sql" in c) == (c["expect"] == "answered") for c in cases)
