# 0006: Explain failed runs from collected evidence and a fixed runbook

**Status:** accepted, 2026-12-22

## Context
A failed job sends an email that says only that it failed. The reason may be in the Databricks task output, in the pipeline's run log, or in neither. A confident wrong diagnosis can cost more time than none.

## Decision
- **Code decides what code can decide.** Each quality check has exactly one cause in the runbook, and a test enforces this. The AI is asked only about other errors.
- **The AI chooses from a list and cites log lines by number.** It cannot invent a cause or a quotation.
- **Steps come from the runbook.** A wrong explanation then cannot turn into an invented instruction.
- **"Which tables changed" is worked out from the logs**, including earlier tasks of the same job.
- **No match is better than a wrong match.** In testing, two tasks failed at the same time in one schema and the first version attached the wrong log entry. Unclear matches are now dropped.
- **No automatic fixes or reruns.** A person decides.

## Consequences and limits
- A new quality check must be added to the runbook, or the tests fail.
- The AI model sees log text with private details removed by pattern. Unusual formats could slip through; the model is in the same workspace as the logs.
- Test evidence from Databricks is stored in `evals/failures/databricks.json`, because those runs expire. The temporary schemas used to create it were deleted.
