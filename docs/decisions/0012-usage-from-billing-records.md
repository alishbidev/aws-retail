# 0012: Usage and cost from billing records, saved by the owner

**Status:** accepted, 2026-12-23

## Context

The delivery plan asks for a report of what the project uses, with suggestions, the period covered and the assumptions. Databricks keeps billing records that the owner can read. The web app's read-only login can't.

## Decision

- **The owner makes a summary; the page reads the file.** The other choice was to let the app's login read billing records. They cover the whole workspace and include user names, which the page doesn't need.
- **Use list prices, and say so.** The free account pays nothing, so a price is the only way to compare a database hour with an AI request.
- **Fixed rules, no AI.** Every suggestion is arithmetic on the records and can be repeated.
- **Suggest, never change.** Settings stay with the owner.
- **Check the arithmetic against the records.** The number of priced records must equal the number of billing records, and the calculated running time can be compared with the recorded one.

## Consequences

- The page is only as new as the last refresh. It warns after two days.
- Leaving out what can't be worked out makes the page say "Not enough records" at first in a new workspace.
