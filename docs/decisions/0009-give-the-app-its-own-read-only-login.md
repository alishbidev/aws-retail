# 0009: Give the web app its own read-only login

**Status:** accepted, 2026-12-22. Closes the read-only gap noted in [0005](0005-ask-your-data-with-checked-sql.md).

## Context
The app ran with the owner's Databricks login, which can change or delete everything. Only the app's SQL checker stood between a bad query and the data.

## Decision
- **One separate login (a service principal) with `SELECT` on named tables only.** A new table is not readable until someone adds it to the list.
- **One login for all pages.** Separate logins per page would keep the customer numbers away from the question page, but mean several keys to look after. The SQL checker still blocks that table there.
- **No silent fallback to the owner's login.** A missing key stops the app.
- **The check needs a permission error.** Any other error counts as a failure, so a mistyped test cannot look like proof. The test statements would not change data even if they were allowed.
- **Set up by a script, key made by the owner.** The key goes straight into the Databricks settings file and is never printed.

## Consequences and limits
- Two layers now protect the data: the checker and Databricks' permissions.
- Databricks requires general workspace access for the AI model and job logs, which is wider than ideal. It opens no retail tables.
- The key is a long-lived secret on the owner's PC, stored unencrypted, and has to be replaced every year.
