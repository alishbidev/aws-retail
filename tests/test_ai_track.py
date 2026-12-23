import json
from types import SimpleNamespace as Obj

import pytest

from retail_ai import track
from retail_ai.track import RESULTS, Tracker, differences, load_files, read_scores, save_report, sync


class FakeMlflow:
    """Keeps runs in memory, with the calls Tracker uses."""

    def __init__(self, fail_on=None):
        self.saved, self.created, self.fail_on = [], 0, fail_on

    def get_by_name(self, path):
        from databricks.sdk.errors import NotFound
        if not self.created:
            raise NotFound("no experiment")
        return Obj(experiment=Obj(experiment_id="1"))

    def create_experiment(self, path):
        self.created += 1
        return Obj(experiment_id="1")

    def create_run(self, experiment_id, run_name, start_time, tags):
        run = Obj(info=Obj(run_id=str(len(self.saved)), status="RUNNING", start_time=start_time),
                  data=Obj(params=[], metrics=[], tags=list(tags)))
        self.saved.append(run)
        return Obj(run=run)

    def log_batch(self, run_id, params, metrics, tags):
        if self.fail_on == "log_batch":
            raise ConnectionError
        data = self.saved[int(run_id)].data
        data.params, data.metrics = params, metrics
        data.tags = [t for t in data.tags if t.key not in {new.key for new in tags}] + tags

    def update_run(self, run_id, status, end_time):
        self.saved[int(run_id)].info.status = status

    def search_runs(self, experiment_ids, max_results):
        return iter(self.saved)


def tracker(**options):
    return Tracker(Obj(experiments=FakeMlflow(**options), current_user=Obj(me=lambda: Obj(user_name="someone"))))


def docs_report(at="2026-12-23T10:00:00+00:00", passed="1/2"):
    return {"at": at, "split": "test", "model": "m", "passed": passed, "search_found_the_document": "2/2",
            "median_seconds": 1.5, "results": [{"id": "a", "passed": True, "answer": "private text"},
                                               {"id": "b", "passed": False, "answer": "private text"}]}


@pytest.fixture
def folder(tmp_path):
    (tmp_path / "run1.json").write_text(json.dumps(docs_report()), encoding="utf-8")
    (tmp_path / "run2.json").write_text(json.dumps(docs_report("2026-12-23T11:00:00+00:00", "2/2")), encoding="utf-8")
    return tmp_path


@pytest.mark.parametrize("name, passed, total", [
    ("2026-12-22_test_run1", 23, 24), ("2026-12-22_test2_run1", 9, 10), ("2026-12-22_failures_run1", 22, 23),
    ("2026-12-22_planted_run1", 15, 19), ("2026-12-22_latency_run1", 34, 34), ("2026-12-22_quality_rules_run1", 9, 14),
    ("2026-12-23_docs_test_run1", 28, 30), ("2026-12-23_docs_test_run3", 29, 30)])
def test_saved_results_give_the_published_scores(name, passed, total):
    scores = load_files()[f"{name}.json"][1].metrics
    assert (scores["passed"], scores["total"]) == (passed, total)


def test_every_saved_result_can_be_read_and_the_first_run_is_marked():
    files = load_files()
    assert len(files) == len(list(RESULTS.glob("*.json")))
    assert all(scores.metrics and scores.at.tzinfo for _, scores in files.values())
    first = [name for name, (_, scores) in files.items() if scores.params["first_saved_run"] == "yes"]
    assert "2026-12-22_test_run1.json" in first and "2026-12-22_test_run2.json" not in first
    assert files["2026-12-22_unusual_days_run1.json"][1].metrics["normal/caught_pct/half_of_the_orders_missing"] == 48.1


def test_unknown_format_is_refused():
    with pytest.raises(ValueError, match="doesn't know"):
        read_scores({"at": "2026-12-23T10:00:00+00:00"})


def test_sync_records_each_file_once_with_its_own_date(folder):
    mlflow = tracker()
    assert sync(mlflow, folder) == ["run1.json", "run2.json"] and sync(mlflow, folder) == []
    assert mlflow.api.created == 1 and differences(mlflow, folder) == []
    run = mlflow.runs()["run1.json"]
    assert run.info.start_time == 1798020000000
    tags = {t.key: t.value for t in run.data.tags}
    assert tags["missed"] == "b" and "private text" not in str(run)


def test_an_interrupted_run_is_completed_not_repeated(folder):
    mlflow = tracker(fail_on="log_batch")
    with pytest.raises(ConnectionError):
        sync(mlflow, folder)
    assert differences(mlflow, folder) == ["run1.json: not recorded", "run2.json: not recorded"]
    mlflow.api.fail_on = None
    assert len(sync(mlflow, folder)) == 2 and len(mlflow.api.saved) == 2


def test_a_changed_or_missing_file_is_reported_and_history_is_kept(folder):
    mlflow = tracker()
    sync(mlflow, folder)
    (folder / "run1.json").write_text(json.dumps(docs_report(passed="2/2")), encoding="utf-8")
    (folder / "run2.json").unlink()
    assert sync(mlflow, folder) == []
    assert differences(mlflow, folder) == ["run1.json: the file changed after it was recorded",
                                           "run1.json: different scores",
                                           "run2.json: recorded, but the file is gone"]


def test_a_new_result_is_saved_even_if_mlflow_fails(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(track, "RESULTS", tmp_path)
    monkeypatch.setattr(track, "sync", lambda tracker: 1 / 0)
    save_report(docs_report(), tmp_path / "new.json", tracker())
    saved = json.loads((tmp_path / "new.json").read_text(encoding="utf-8"))
    assert saved["passed"] == "1/2" and "track sync" in caplog.text


def test_only_the_results_folder_is_recorded(tmp_path, monkeypatch):
    monkeypatch.setattr(track, "sync", lambda tracker: pytest.fail("must not be recorded"))
    monkeypatch.setattr(track, "code_version", lambda: {"commit": "abc", "uncommitted_changes": True})
    save_report(report := docs_report(), tmp_path / "trial" / "new.json", tracker())
    assert (tmp_path / "trial" / "new.json").exists()
    assert read_scores(report).tags == {"missed": "b", "code_commit": "abc", "uncommitted_changes": "true"}
