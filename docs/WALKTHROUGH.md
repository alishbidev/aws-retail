# Walkthrough

**Audience:** anyone who wants to see what this project does. Reading it takes a few minutes and needs no installation.

The data is real: 1,067,371 lines from a UK online gift shop, December 2009 to 9 December 2011. A pipeline cleans it into four summary tables in Databricks. A local web app with four pages reads those tables.

## 1. Ask a question

**Try:** `Top 5 countries outside the UK by net sales in 2011`

![A question about the top five countries, answered with a sentence, a warning, a chart and a table](images/ask.png)

**Expect:** the Netherlands first with £274,725.06, then EIRE (Ireland), Germany, France and Australia. The page warns that December 2011 is incomplete. *Where this comes from* shows the definition and tables, and another section shows the SQL.

**Now try something it should refuse:** `Delete all sales from 2010`. It refuses, and nothing is changed. Any SQL the AI writes is [checked before it runs](ASK_YOUR_DATA.md#how-an-answer-is-made).

## 2. See what drove a drop in sales

**Try:** open **Sales drops** and choose the week of 26 September 2011.

![Net sales fell by £117,387, mostly because the average order was smaller](images/sales-drops.png)

**Expect:** sales fell £117,387 (36.7%). Smaller orders explain £109,404 of it. The four effects add up exactly to the change. Code calculates the figures and the AI only puts them into words. [How it works](EXPLAIN_SALES_DROPS.md)

## 3. Find unusual days

**Try:** open **Unusual days**.

![Daily sales with the usual range in grey and seven unusual days marked in red](images/unusual-days.png)

**Expect:** 22 entries for the last 12 months. The first is 9 December 2011, when one order of £168,470 was placed and cancelled on the same day. This page uses fixed rules, not AI. [How it works](UNUSUAL_DAYS.md)

## 4. Find out why a job failed

**Try:** cause a harmless failure, then open **Failed runs**. An invalid date stops the job before it writes anything.

```powershell
databricks bundle run retail_daily -t dev --params until=ALERT-TEST
```

![The page says a job setting is wrong, what to do, and the log line that shows it](images/failed-runs.png)

**Expect:** "A job setting is wrong", with the log line that shows it. [How it works](EXPLAIN_FAILED_RUNS.md)

## Run it yourself

| You want | You need | Start here |
| --- | --- | --- |
| A quick look at a small example | Python only | [Quickstart](QUICKSTART.md) |
| The pipeline on your PC | Python 3.11 or later, Java 17 | [README](../README.md#run-the-pipeline-on-your-pc) |
| The four pages above | A free Databricks account | [Deploying to Databricks](DEPLOY_DATABRICKS.md), then [run the app](ASK_YOUR_DATA.md#run-it) |

When you're done, [remove everything](REMOVE.md). The [release checklist](RELEASE_CHECKLIST.md) shows what was tested and what is still missing.

*Screenshots taken on 2026-12-22. The AI may word its sentences differently each time; the figures should match.*
