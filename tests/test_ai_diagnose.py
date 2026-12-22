import json
from types import SimpleNamespace as NS

import pytest

from retail_ai.clients import ModelReply, ModelUnavailable, QueryResult
from retail_ai.diagnose import data_state, diagnose
from retail_ai.evaluate_diagnosis import load_cases
from retail_ai.evidence import RECORD_COLUMNS, Evidence, from_databricks, recent_failures, redact
from retail_ai.runbook import CAUSES, cause_for_checks


class FakeModel:
    name = "fake"

    def __init__(self, *replies):
        self.replies, self.seen = list(replies), []

    def complete(self, messages):
        self.seen.append(messages[-1]["content"])
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return ModelReply(reply, 10)


def says(cause, lines=(1,), explanation="The website did not answer."):
    return json.dumps({"cause": cause, "evidence": list(lines), "explanation": explanation})


def evidence(*lines, **changes):
    return Evidence("job", "task", list(lines), **changes)


def test_every_quality_check_has_exactly_one_cause():
    """A new check in the pipeline must be given a cause in the runbook."""
    import re
    from pathlib import Path

    import retail_platform
    folder = Path(retail_platform.__file__).parent
    source = "".join((folder / name).read_text(encoding="utf-8") for name in ("quality.py", "daily.py"))
    in_code = set(re.findall(r'CheckResult\("(\w+)"', source)) - {"silver_quarantine_rate"}  # only warns
    listed = [check for cause in CAUSES.values() for check in cause.checks]
    assert in_code == set(listed) and len(listed) == len(set(listed))
    assert cause_for_checks(["bronze_has_rows", "feed_every_file_has_rows"]) == "feed_file_empty"


def test_failed_check_decides_the_cause_even_if_the_model_disagrees():
    fail = "quality check: check=feed_rows_match_file_day status=FAIL observed=1 expected=0"
    result = diagnose(evidence("task: x", fail, failed_checks=["feed_rows_match_file_day"], has_run_record=True),
                      FakeModel(says("platform_error")))
    assert (result.cause, result.decided_by, result.evidence) == ("feed_file_wrong_day", "quality check", [fail])
    assert result.steps == list(CAUSES["feed_file_wrong_day"].steps)


def test_model_must_choose_a_known_cause_and_point_to_real_lines():
    model = FakeModel(says("solar_flare"), says("source_unreachable", [1, 99]))
    result = diagnose(evidence("pipeline error: URLError"), model)
    assert result.cause == "source_unreachable" and result.evidence == ["pipeline error: URLError"]
    assert "not one of the causes" in model.seen[1]
    uncited = says("source_unreachable", [])
    assert diagnose(evidence("a"), FakeModel(uncited, uncited)).cause == "unknown"


def test_falls_back_to_unknown_when_there_is_no_answer():
    result = diagnose(evidence("task message: SystemExit: 1"), FakeModel(ModelUnavailable("busy")))
    assert (result.cause, result.decided_by) == ("unknown", "none") and "Not known" in result.data_state
    assert diagnose(evidence(), FakeModel()).cause == "unknown"


def test_invented_number_is_dropped_from_the_explanation():
    result = diagnose(evidence("rows=3"), FakeModel(says("source_incomplete", explanation="About 5000 rows are missing.")))
    assert "5000" not in result.explanation


def test_data_state_says_what_was_already_updated():
    assert "last good run" in data_state(evidence(has_run_record=True))
    assert "bronze, silver" in data_state(evidence(has_run_record=True, written=["bronze", "silver"]))
    after_bronze = data_state(evidence(has_run_record=True, earlier_tasks=["land_and_bronze"]))
    assert "land_and_bronze" in after_bronze and "Everything still holds" not in after_bronze


@pytest.mark.parametrize(("text", "gone"), [
    ("owner ann.lee@example.com", "ann.lee"), ("https://dbc-1-2.cloud.databricks.com/?o=9#job/1", "dbc-1"),
    ("[dev ann_lee] retail-daily", "ann_lee"), (r"C:\Users\ann\data", "ann"), ("/Workspace/Users/ann/x", "ann"),
    ("token=abc123", "abc123"), ("key dapi0123456789abcdef", "dapi0123")])
def test_private_details_are_removed(text, gone):
    assert gone not in redact(text)


def _run(parameters, tasks=1):
    state = NS(result_state=NS(value="FAILED"), state_message="Workload failed")
    return NS(run_name="retail-daily", job_parameters=[], tasks=[
        NS(task_key="load", attempt_number=n, state=state, run_id=n, start_time=1797887158320, end_time=1797887189045,
           python_wheel_task=NS(parameters=parameters)) for n in range(tasks)])


def _collect(records, parameters=("run", "--schema", "retail", "--stages", "silver")):
    jobs = NS(get_run=lambda _: _run(list(parameters), 2),
              get_run_output=lambda _: NS(error="SystemExit: 1", error_trace="\x1b[31mat com.x.Y(Z.scala:1)\x1b[0m"))
    ran = []

    class Warehouse:
        def run(self, sql):
            ran.append(sql)
            return QueryResult(RECORD_COLUMNS, [[r.get(c) for c in RECORD_COLUMNS] for r in records])
    return from_databricks(NS(jobs=jobs), Warehouse(), 1), ran


def test_job_run_is_joined_with_the_right_run_record():
    silver = {"failed_stage": "silver", "error": "boom", "row_counts": "{}", "checks": "[]"}
    found, ran = _collect([silver, {**silver, "failed_stage": "bronze"}])      # the bronze one is another task's
    assert found.stage == "silver" and "pipeline error: boom" in found.lines and "workspace" in ran[0]
    assert not any("Z.scala" in line for line in found.lines)
    unclear, _ = _collect([silver, silver])                                    # cannot tell which: use neither
    assert not unclear.has_run_record and "run log: no entry for this run" in unclear.lines


def test_retries_are_listed_once():
    client = NS(jobs=NS(list_runs=lambda **_: [NS(**vars(_run([], 2)), run_id=7, start_time=1797887158320)]))
    assert [(f.run_id, f.task, f.started) for f in recent_failures(client)] == [(7, "load", "2026-12-21 21:05 UTC")]


def test_schema_name_from_job_parameters_cannot_inject_sql():
    _, ran = _collect([], ("run", "--schema", "x; DROP TABLE y", "--stages", "silver"))
    assert ran == []


def test_saved_failures_are_well_formed():
    cases = load_cases()
    assert len({c["id"] for c in cases}) == len(cases) and {c["cause"] for c in cases} <= set(CAUSES)
    for case in cases:
        Evidence(**case["evidence"])
