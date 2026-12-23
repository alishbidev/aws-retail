# 0010: Suggest data checks by counting, and let a person decide

**Status:** accepted, 2026-12-22

## Context
Every check in the pipeline exists because someone thought of it. Nothing looked for the ones that were missing, such as an invoice whose lines name two customers.

## Decision
- **Fixed kinds of rules, filled in by counting.** A language model could suggest more, but each idea would still need the same counting to prove it, and could differ from run to run.
- **A trial on the most recent days before suggesting.** A rule that describes the past perfectly can still be wrong next week. The list of countries showed this.
- **Every rule works on one day's data**, because the daily load brings one day at a time.
- **Approval is separate from adoption.** The page saves a decision and cannot change the pipeline. The app's login is read-only as well.
- **An approval belongs to one exact rule.** If the limit or list changes, it needs a new decision.

## Consequences and limits
- Rules that need knowledge of the business, such as which codes are test records, are not found.
- A check on every line cannot see a mistake that affects all lines in the same way, such as prices ten times too high.
- Decisions are stored on one computer, without a name.
- Adding an approved rule to the pipeline is a manual change with its own test. The first eight were added on 2026-12-23. They warn instead of stopping the load, because so far they have only been proven on past data.
