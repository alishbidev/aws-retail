# 0002: Medallion layers, each published only after its quality gate

**Status:** accepted, 2026-12-21

## Context
Downstream consumers must never see numbers that cannot be traced back to the source, or a gold table built from a half-updated silver table.

## Decision
- Stages run in order: land, bronze, silver, gold. Each stage computes its checks *before* writing, and an error-level failure stops the run with the previous tables untouched.
- Silver must reconcile: silver + quarantine + removed rows = bronze rows.
- Gold must reconcile to silver exactly, using 3-decimal money columns. The first full run failed this gate by 2 pence because of per-row rounding; the fix was to keep the source precision rather than loosen the check.
- Every run appends to `pipeline_runs`, including failures with the failed stage and error.

## Consequences
A failed run is visible and leaves consistent tables. Full refresh is simple and idempotent, but it reprocesses everything; the daily load (decision 0004) avoids that.
