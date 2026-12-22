# Unusual days

**Audience:** anyone who wants to be shown odd days instead of searching for them. The **Unusual days** page lists days whose sales, orders or cancellations were far from normal, and days without any sales that are normally open.

It uses fixed statistical rules, not AI. The same data always gives the same list.

## Use it

Start the app as described in [Ask your sales data](ASK_YOUR_DATA.md#run-it) and open **Unusual days**. Choose a period and a sensitivity. "More alerts" catches smaller problems and raises more false alarms.

A flagged day is a question, not a verdict. To see what drove a whole week, use [Sales drops](EXPLAIN_SALES_DROPS.md).

## The rules

| Check | A day is flagged when |
| --- | --- |
| Sales, orders | It is outside the usual range. Normal is the middle value of the last 10 trading days, adjusted for the weekday. The range is 3 times the usual day-to-day error either way (3.5 for fewer alerts, 2.5 for more). |
| Cancellations | They are worth at least 25% of a normal day's sales. |
| No sales | A weekday that traded in at least 6 of the last 8 weeks has none. Neighbouring closed days are one entry. |

Each day is compared only with earlier days, so later data never changes an old result. The first 30 trading days are not judged. If one order or cancellation makes up at least 40% of a high day, the page says so.

## Measured results (2026-12-22)

The settings were chosen on the first year (December 2009 to November 2010). The test used the second year: each of 289 days that were not already flagged got each problem in turn. The settings were not changed afterwards.

| Problem planted on one day | Caught (Normal) | Caught (More alerts) |
| --- | ---: | ---: |
| Day missing completely | 99% | 99% |
| 90% of orders missing | 100% | 100% |
| Two thirds of orders missing | 94% | 99% |
| **Half of orders missing** | **48%** | **70%** |
| Day loaded three times | 94% | 98% |
| **Day loaded twice** | **54%** | **73%** |
| Prices ten times too high | 99.7% | 100% |
| **All prices halved** | **12%** | **29%** |
| Cancellations worth half a normal day | 100% | 100% |
| Cancellations worth 20% of a normal day | 8% | 9% |

**Without planting anything**, Normal flagged 16 days in the second year, a little over one a month, plus 6 closed periods. More alerts flagged 23.

- **Clear oddities:** on 18 January and 9 December 2011, orders of £77,184 and £168,470 were placed and cancelled the same day. On 18 April 2011, one cancellation was worth £22,998.
- **Expected events:** all 6 closed periods fall on UK public holidays or the Christmas break. Four flagged days are the quiet ones just before and after that break.
- **The other nine** may be real or false alarms; the data cannot tell. For one of them, 11 October 2011, a single cancellation of £9,467 explains most of it.

[Full results](../evals/results/2026-12-22_unusual_days_run1.json)

```powershell
.venv\Scripts\python -m retail_ai.evaluate_unusual_days
```

## Limits

- **Small problems are hidden by normal variation.** Daily sales here swing widely, so a drop has to be large to stand out.
- It does not know public holidays or Christmas. Two years are too few to learn yearly patterns.
- It judges single days. A slow decline over weeks becomes the new normal; use Sales drops for that.
- It checks the whole shop, not single countries or products.
- You open the page yourself; it sends no alerts.
