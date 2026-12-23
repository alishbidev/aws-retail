"""Record the scored test runs in MLflow on Databricks, so they can be compared side by side.

    python -m retail_ai.track sync     # record every result file that is not there yet
    python -m retail_ai.track check    # compare what MLflow holds with the files
    python -m retail_ai.track list     # print the runs

The JSON files in evals/results stay the source of truth. MLflow holds a copy of their scores and nothing else: no
questions, answers or sales figures. The scorers call `save_report`, which writes the file and then records it.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import re
import subprocess
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

LOGGER = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "evals" / "results"
RESULTS_URL = "https://github.com/alishbidev/aws-retail/blob/main/evals/results"
EXPERIMENT = "retail-evaluations"
_FRACTION = re.compile(r"(\d+)/(\d+)")
_IGNORED = ("results", "flagged_days", "at", "run_at", "test_from", "kind", "split", "model", "conditions", "code")


@dataclass
class Scores:
    params: dict[str, str]
    metrics: dict[str, float]
    tags: dict[str, str] = field(default_factory=dict)
    at: datetime | None = None


def _kind(report: dict) -> tuple[str, str, str]:
    """Which page a result file belongs to, what was measured, and on which questions or data."""
    split = report.get("split", "")
    if report.get("kind") == "latency":
        return "Ask your sales data", "speed", "test and test2"
    if report.get("kind") == "planted":
        return "Sales drops", "planted changes", "planted"
    if report.get("kind") == "wording":
        return "Sales drops", "wording", split
    if "by_expected" in report:
        return "Ask your sales data", "answers", split
    if "decided_by_ai" in report:
        return "Failed runs", "causes", split
    if "search_found_the_document" in report:
        return "Project documents", "answers", split
    if "by_sensitivity" in report:
        return "Unusual days", "planted problems", "second year"
    if "hidden" in report and "later" in report:
        return "Suggested checks", "planted problems", "later days"
    raise ValueError("This result file has a format that track.py doesn't know. Add it to _kind.")


def _name(text: str) -> str:
    return re.sub(r"[^\w.\-/ ]+", "", text.replace("%", " percent")).strip().replace(" ", "_").lower()


def _flatten(values: dict[str, Any], prefix: str = "") -> dict[str, float]:
    """Numbers and "22/23" scores as metrics. Lists and text are left out."""
    metrics: dict[str, float] = {}
    for key, value in values.items():
        name = prefix + _name(key)
        if not prefix and key in _IGNORED or isinstance(value, bool):
            continue
        if isinstance(value, dict):
            metrics |= _flatten(value, f"{name}/")
        elif isinstance(value, int | float):
            metrics[name] = float(value)
        elif isinstance(value, str) and (score := _FRACTION.fullmatch(value)):
            right, total = map(int, score.groups())
            metrics |= {name: float(right), f"{name}_of": float(total)}
    return metrics


def read_scores(report: dict) -> Scores:
    page, measured, questions = _kind(report)
    if page == "Suggested checks":
        found = report["hidden"]["found"].values()
        later = report["later"]
        # As published: only problems the pipeline missed count, and a problem is caught if it was caught on every day.
        caught = [p["caught_by_new_rules"] == p["days"] for p in later["planted"].values()
                  if p["caught_by_pipeline_today"] < p["days"]]
        metrics = {"passed": sum(caught), "total": len(caught), "false_alarms": len(later["false_alarms"]),
                   "suggested": later["suggested"], "existing_checks_found_again": sum(f["found"] for f in found),
                   "existing_checks_found_again_of": len(found)}
        metrics = {k: float(v) for k, v in metrics.items()}
    else:
        inner = report.get("by_sensitivity") or report.get("by_expected") or {}
        metrics = _flatten({k: v for k, v in report.items() if v is not inner} | inner)
    for total in ("passed_of", "requests"):
        if total in metrics:
            metrics["total"] = metrics.pop(total)
    if metrics.get("total"):
        metrics["passed_pct"] = round(100 * metrics["passed"] / metrics["total"], 1)
    missed = [str(r["id"]) for r in report.get("results", []) if r.get("passed") is False]
    code = report.get("code") or {}
    params = {"page": page, "measured": measured, "questions": questions, "model": report.get("model", "none")}
    tags = {"missed": ", ".join(missed)} if missed else {}
    if code:
        tags |= {"code_commit": code["commit"], "uncommitted_changes": str(code["uncommitted_changes"]).lower()}
    return Scores(params, metrics, tags, datetime.fromisoformat(report.get("at") or report["run_at"]))


def fingerprint(report: dict) -> str:
    return hashlib.sha256(json.dumps(report, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def load_files(folder: Path = RESULTS) -> dict[str, tuple[dict, Scores]]:
    """Every result file with its scores, oldest first. Marks the first saved run for the same questions."""
    files = {p.name: json.loads(p.read_text(encoding="utf-8")) for p in folder.glob("*.json")}
    scored = sorted(((name, report, read_scores(report)) for name, report in files.items()), key=lambda f: f[2].at)
    seen: set[tuple] = set()
    for _, _, scores in scored:
        key = (scores.params["page"], scores.params["measured"], scores.params["questions"])
        scores.params["first_saved_run"] = "no" if key in seen else "yes"
        seen.add(key)
    return {name: (report, scores) for name, report, scores in scored}


class Tracker:
    def __init__(self, client):
        self.client, self.api = client, client.experiments
        self.path = f"/Users/{client.current_user.me().user_name}/{EXPERIMENT}"
        self._id: str | None = None

    def experiment(self, create: bool = False) -> str | None:
        from databricks.sdk.errors import NotFound
        if self._id is None:
            try:
                self._id = self.api.get_by_name(self.path).experiment.experiment_id
            except NotFound:
                self._id = self.api.create_experiment(self.path).experiment_id if create else None
        return self._id

    def runs(self) -> dict[str, Any]:
        """The recorded runs by the result file they came from."""
        if not self.experiment():
            return {}
        found = {}
        for run in self.api.search_runs(experiment_ids=[self.experiment()], max_results=1000):
            tags = {t.key: t.value for t in run.data.tags or []}
            if "result_file" in tags:
                found[tags["result_file"]] = run
        return found

    def record(self, name: str, report: dict, scores: Scores, unfinished=None) -> None:
        from databricks.sdk.service.ml import Metric, Param, RunTag, UpdateRunStatus
        at = int(scores.at.timestamp() * 1000)
        tags = {**scores.tags, "result_file": name, "fingerprint": fingerprint(report),
                "mlflow.note.content": f"[Full results]({RESULTS_URL}/{name})"}
        if unfinished:
            run_id = unfinished.info.run_id
        else:
            run_id = self.api.create_run(experiment_id=self.experiment(create=True), run_name=name.removesuffix(".json"),
                                         start_time=at, tags=[RunTag("result_file", name)]).run.info.run_id
        self.api.log_batch(run_id=run_id, params=[Param(k, v) for k, v in scores.params.items()],
                           metrics=[Metric(key=k, value=v, timestamp=at, step=0) for k, v in scores.metrics.items()],
                           tags=[RunTag(k, v) for k, v in tags.items()])
        # Finished only now: a run interrupted before this line is completed by the next sync.
        self.api.update_run(run_id=run_id, status=UpdateRunStatus.FINISHED, end_time=at)


def _finished(run) -> bool:
    return getattr(run.info.status, "value", run.info.status) == "FINISHED"


def sync(tracker: Tracker, folder: Path = RESULTS) -> list[str]:
    """Record the files that MLflow doesn't have yet. Never changes a finished run."""
    known, added = tracker.runs(), []
    for name, (report, scores) in load_files(folder).items():
        run = known.get(name)
        if run is None or not _finished(run):
            tracker.record(name, report, scores, run)
            added.append(name)
    return added


def differences(tracker: Tracker, folder: Path = RESULTS) -> list[str]:
    """Every way in which MLflow and the files disagree."""
    known, files, problems = tracker.runs(), load_files(folder), []
    for name, (report, scores) in files.items():
        if name not in known or not _finished(known[name]):
            problems.append(f"{name}: not recorded")
            continue
        data = known[name].data
        tags = {t.key: t.value for t in data.tags or []}
        if tags.get("fingerprint") != fingerprint(report):
            problems.append(f"{name}: the file changed after it was recorded")
        if {m.key: m.value for m in data.metrics or []} != scores.metrics:
            problems.append(f"{name}: different scores")
        if {p.key: p.value for p in data.params or []} != scores.params:
            problems.append(f"{name}: different settings")
        if known[name].info.start_time != int(scores.at.timestamp() * 1000):
            problems.append(f"{name}: different date")
    return problems + [f"{name}: recorded, but the file is gone" for name in known if name not in files]


def _git(*command: str) -> str:
    return subprocess.run(["git", *command], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()


def code_version() -> dict | None:
    """The commit the scores belong to, and whether the code differed from it."""
    try:
        changed = _git("status", "--porcelain", "--", "src", ":(glob)evals/*.json", "docs", "README.md")
        return {"commit": _git("rev-parse", "--short", "HEAD"), "uncommitted_changes": bool(changed)}
    except (OSError, subprocess.CalledProcessError):  # a download without Git
        return None


def save_report(report: dict, path: Path, tracker: Tracker | None = None) -> None:
    """Write a scorer's results, then record them. A problem with MLflow never loses the file."""
    if code := code_version():
        report["code"] = code
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    if path.resolve().parent != RESULTS:  # a trial saved elsewhere is not part of the history
        return
    try:
        if tracker is None:
            from retail_ai.clients import workspace_client
            tracker = Tracker(workspace_client())
        sync(tracker)
    except Exception as error:
        LOGGER.warning("The results are saved in %s but not recorded in MLflow (%s). Later, run: "
                       "python -m retail_ai.track sync", path.name, type(error).__name__)


def main() -> int:
    from retail_ai.clients import workspace_client
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("what", choices=["sync", "check", "list"])
    what = parser.parse_args().what
    tracker = Tracker(workspace_client())
    if what == "sync":
        added = sync(tracker)
        print(f"{len(added)} recorded, {len(tracker.runs())} in total. In Databricks: Experiments, {EXPERIMENT}")
    elif what == "check":
        problems = differences(tracker)
        print("\n".join(problems) or f"OK: {len(tracker.runs())} runs in MLflow match the files.")
        return 1 if problems else 0
    else:
        for name, run in sorted(tracker.runs().items(), key=lambda r: r[1].info.start_time):
            scores = {m.key: m.value for m in run.data.metrics or []}
            settings = {p.key: p.value for p in run.data.params or []}
            result = f"{scores['passed']:.0f}/{scores['total']:.0f}" if "total" in scores else "-"
            print(f"{settings['page']:<20} {settings['measured']:<17} {settings['questions']:<15} {result:>6}  {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
