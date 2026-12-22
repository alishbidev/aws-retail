# 0008: Find unusual days with medians, not a trained model

**Status:** accepted, 2026-12-22

## Context
Large one-off events were found only when someone looked at the right week. A forecasting model could look for them, but there are two years of data, so each yearly event has been seen at most twice.

## Decision
- **Medians of recent days, adjusted for the weekday.** One odd day does not shift what counts as normal, and every flag can be explained with three numbers: actual, normal and usual range.
- **Percentage scale (logarithms).** Sales vary in proportion to their level, which doubles in autumn.
- **Only earlier days are used**, so the check works the same on live data as on history.
- **Watch orders as well as sales.** Orders vary less from day to day, so missing or repeated data shows there first.
- **Fixed limits for cancellations.** They are usually small with rare extreme values, so a statistical range would be too wide to be useful.
- **Settings chosen on the first year, tested on the second**, and left unchanged after the test.

## Consequences and limits
- Halved or doubled days are caught only about half of the time. The pipeline's own checks on row counts and duplicate files remain the main protection against bad loads.
- Public holidays are flagged as closures. A holiday calendar would fix that but was not added.
