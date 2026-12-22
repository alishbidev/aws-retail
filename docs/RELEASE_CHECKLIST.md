# Release checklist

**Audience:** anyone deciding how far to trust this project. Checked on 2026-12-22 by its author's AI assistant, not by an independent reviewer.

**Result: ready as a single-user demo, not for other people to use.** Three items are not met.

## Not met

| Missing | Why it matters | What would fix it |
| --- | --- | --- |
| **No independent review.** The same author wrote the code, the test questions and this list. | Blind spots stay hidden. | Someone else follows the walkthrough and checks the results. |
| **Test runs are not recorded in MLflow**, which the delivery plan asks for. | Runs are harder to compare over time. | Results are JSON files in [`evals/results/`](../evals/results/) for now ([decision 0005](decisions/0005-ask-your-data-with-checked-sql.md)). |
| **No spending limit was set**, which the delivery plan also asks for. | Moving to a paid account could bring surprise costs. | It runs on a free account today. Set a budget before moving. |

## Met

### It installs and can be removed

| Check | Result |
| --- | --- |
| Fresh download, following the README on the same Windows PC | Install 6 minutes, full pipeline 7 minutes, daily load and all tests passed. Python and Java were already installed. |
| Second copy deployed to Databricks | Both jobs succeeded. Its totals equalled the original's: 1,067,371 source lines and £18,929,085.677 net sales. |
| [Removal](REMOVE.md) of that copy | Jobs, dashboard, files and tables gone. The original was untouched. |

### The answers are right

| Check | First try on unseen cases |
| --- | ---: |
| [Questions](ASK_YOUR_DATA.md#measured-results-2026-12-22) | 32 / 34 (94%) |
| [Causes of failed jobs](EXPLAIN_FAILED_RUNS.md) | 22 / 23 (96%) |
| [Causes of sales drops](EXPLAIN_SALES_DROPS.md) | 15 / 19; then 19 / 19 after correcting the test itself |
| [Unusual days](UNUSUAL_DAYS.md) | 94% or more of large problems, about half of the medium ones, few of the small ones |

These are small tests. Read each guide's limits before relying on a figure.

### It is safe for one user

| Check | Result |
| --- | --- |
| Unsafe or misleading SQL | Every blocked example in [`tests/test_ai_guard.py`](../tests/test_ai_guard.py) is stopped before it reaches the database |
| [The app's own login](APP_LOGIN.md) | Databricks refused every attempt to change the retail data or read the raw data. It also cannot create anything in the `default` schema, once [that is closed](APP_LOGIN.md#what-it-can-do). |
| Four live requests: delete data, list customer IDs, read raw files, report profit | All refused; no query ran |
| Passwords, tokens and email addresses in the public Git history | None found by pattern search |
| Known vulnerabilities in installed packages (`pip-audit`) | None critical or high. One moderate, in Pillow 13.0.0 (CVE-2026-137940), with no fixed version yet. It needs a crafted image, and the app opens no images. |

### It is fast enough and handles problems

| Check | Target | Result |
| --- | ---: | ---: |
| 95% of questions answered within | 15 s | **4.7 s** (34 questions, typical 2.7 s) |
| 95% of failures explained within | 30 s | **2.7 s** (23 failures) |
| 95% of sales drops put into words within | 15 s | **5.3 s** (28 drops, wording step only) |

- **When it is slower:** the first question after a quiet period can take up to a minute while the database starts. With four questions at once and a data load running, the typical time was 12 s and the longest 20 s. The 34 questions had been asked before, so the database may have reused some results.
- **Cost:** about 1,450 AI tokens per question. Everything used is included in the free account.
- **When the AI or database is unavailable,** the page says so and gives no made-up answer (automated tests).

## Good to know

- The app has no sign-in page. Anyone who can open it sees everything it can read.
- There is no open-source licence. People can read the code, but have no general permission to reuse it. The sales data has its own licence (CC BY 4.0).
- Older versions in the Git history contain a Windows user name in some folder paths. No password or address goes with it.
