# Compare test runs

**Audience:** anyone changing the AI pages who wants to know whether they got better or worse. Every scored test run is recorded in MLflow, a tool in Databricks for comparing runs side by side.

## See the runs

In Databricks, open **Experiments**, then **retail-evaluations**. Only you and the workspace admins can see it by default. Or print a short list:

```powershell
.venv\Scripts\python -m retail_ai.track list
```

| Column | Meaning |
| --- | --- |
| `page`, `measured`, `questions` | What was tested, and on which set. **Only compare runs where all three are the same.** |
| `first_saved_run` | `yes` for the first saved run on those questions. Later runs were made after fixes, so they show that the fixes work, not how the page does on new questions. |
| `passed`, `total`, `passed_pct` | The score |
| `missed` | The IDs of the failed cases |
| `code_commit`, `uncommitted_changes` | The version tested. Runs before 2026-12-23 11:14 UTC don't have this. |

Each run's description links to the full result file. The link works once that file is on GitHub.

## Record a new run

Nothing extra to do: a scorer that saves into `evals/results/` also records the run. Use a new file name each time.

```powershell
.venv\Scripts\python -m retail_ai.evaluate_docs --split test --out evals/results/my_run.json
```

If Databricks can't be reached, the file is still saved and the scorer says so. Add it later, and check that both agree:

```powershell
.venv\Scripts\python -m retail_ai.track sync
.venv\Scripts\python -m retail_ai.track check
```

## Good to know

- **The files are the original; MLflow is a copy of the scores.** Questions, answers and sales figures stay in the files.
- A recorded run is never changed. If its file changes later, `check` reports it.
- The runs made before this was built were added on 2026-12-23 with their original dates. All of them matched their files.
- Practice runs without `--out`, or saved in another folder, are not recorded.
- Sales-drop wording and unusual days have no single score, so the list shows "-". Their separate figures are in MLflow.
- It uses your own Databricks login, not the web app's.
- A better score on a few dozen questions can be chance. Look at which cases changed.
