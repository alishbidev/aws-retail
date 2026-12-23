# Suggested checks

**Audience:** whoever looks after the data. The **Suggested checks** page studies the cleaned sales lines and proposes data checks the pipeline doesn't have yet. You approve or reject each one.

It counts; it uses no AI. The same data always gives the same suggestions. It only reads the data, and **approving a check does not add it to the pipeline**. Eight have since been [added by hand](#in-the-pipeline).

## Use it

Start the app as described in [Ask your sales data](ASK_YOUR_DATA.md#run-it) and open **Suggested checks**. The first load takes about half a minute.

Each suggestion shows how much data it was learned from, how much of today's data breaks it, and how many alarms it raised in the trial. For most, you can also see the SQL. Your decisions are saved in `data/quality_rules/` on this computer (not in Git). If a limit or list changes later, the page asks you again.

## How it works

1. Learn rules from the earlier 80% of days.
2. Try them on the most recent 20%. A rule that alarms on more than 1% of those days is not suggested.
3. Learn the limits again from all days, and mark the rules the pipeline already covers.

| Kind of rule | Example |
| --- | --- |
| Never empty | Country is never empty. |
| Above, below or exactly zero | Unit price is always zero for stock adjustments. |
| Format of a code | Customer ID is always five digits. |
| Known values | Country is one of 43 known values. |
| Lines that belong together agree | All lines of an invoice have the same customer. |
| Share of empty values in a day | At most 90% of a day's lines have no customer ID. |
| Highest value | Unit price is never above 5,000 for sales. |
| Calculated columns, identical lines | Line value equals quantity times unit price. |

A rule may already be broken by up to 0.05% of the lines, so a few old mistakes don't hide it.

## In the pipeline

These eight were approved on 2026-12-23 and added to `silver_warnings` in [`quality.py`](../src/retail_platform/quality.py). They run in the full and the daily load. **They only warn:** the result goes to the log and to `pipeline_runs`, and the data still loads.

| Check | Warns when |
| --- | --- |
| `silver_description_filled` | A sale or cancellation has no description |
| `silver_country_filled` | A line has no country |
| `silver_customer_id_five_digits` | A customer number is not five digits |
| `silver_unsold_lines_have_no_price` | A stock adjustment or zero-price line has a price |
| `silver_one_customer_per_invoice` | Lines of one invoice have different customers, or only some have one |
| `silver_one_country_per_invoice` | Lines of one invoice have different countries |
| `silver_one_country_per_customer_day` | A customer has two countries on one day |
| `silver_customer_id_mostly_filled` | More than 90% of a day's lines have no customer number |

The other nine suggestions were left out: seven distant limits, the list of countries, and a limit on missing descriptions that adds little to the first check.

The 90% limit comes from the evaluation below, which learned from data up to June 2011. With all the data the page suggests 95%, because 30 August 2011 reached 87.5%. A 90% limit is stricter and raised no alarm on the full history, but it leaves little room.

On the full history of 1,033,012 lines, the eight gave no warnings. On one day (12 October 2011) damaged in the 15 ways below, they caught the same nine problems as in the evaluation.

To see the warnings of recent runs:

```sql
SELECT started_at, line FROM workspace.retail_daily.pipeline_runs
LATERAL VIEW explode(from_json(checks, 'array<string>')) AS line
WHERE line LIKE '%status=WARN%' ORDER BY started_at DESC
```

## Measured results (2026-12-22)

**Would it have found the checks we already have?** It studied the raw data, which was never cleaned, without being told the pipeline's rules. It found **6 of 9**.

- It missed "no test records" and "service charges have no negative price", which need knowledge of this shop. It also dropped "no identical lines", because the raw data has 34,335 of them.
- Some of the six were easy: the split into sales, cancellations and so on already uses the sign of the quantity and the price.

**Does it raise false alarms?** Rules learned from data up to June 2011 were checked on all 138 later days. None of the 37 raised an alarm. The list of countries had been left out, because it alarmed on 4 of 93 trial days as new countries appeared.

**Does it catch damaged data?** Each of those 138 days was damaged in one way at a time, inside the queries only. The pipeline handled one of these 15 problems at the time. Of the other 14, the new rules caught 9 on every day.

| Problem | Days caught by the new rules |
| --- | ---: |
| Customer number missing, cut short or wrong on 1% of lines (3 tests) | 100% |
| Customer numbers missing on all lines | 100% |
| Country empty or misspelled on 1% of lines (2 tests) | 100% |
| Description missing on 1% of lines | 100% |
| Minus sign added to 1% of sales | 100% |
| Cancellations lose their letter C | 100% |
| All prices 100 times too high | 86% |
| **All prices ten times too high** | **4%** |
| **Customer numbers missing on half of the invoices** | **1%** |
| **Country misspelled the same way on all lines** | **0%** |
| **Price set to zero on 1% of sales** | **0%** |
| Cancellations lose their minus sign | 0%, but the pipeline already handles it |

[Full results](../evals/results/2026-12-22_quality_rules_run1.json)

```powershell
.venv\Scripts\python -m retail_ai.evaluate_quality_rules
```

## Limits

- **It learns what is usual, not what is right.** If something was always wrong, a rule may treat it as normal. That is why you decide.
- **Limits on size are weak.** They are at least twice the highest value ever seen, so they catch only extreme mistakes. The page marks them.
- **A list of known values also alarms on new, correct values.** With all the data, the country list passes the trial again, because no new country came in the last 121 days.
- It does not look for missing lines or unusual totals. [Unusual days](UNUSUAL_DAYS.md) does.
- The problems were chosen by the same AI assistant that wrote the code. Real mistakes may look different.
- There is no sign-in, so a saved decision does not say who made it.
