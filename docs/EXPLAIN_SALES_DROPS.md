# Explain sales drops

**Audience:** anyone who sees sales fall and wants to know where to look. The **Sales drops** page shows what drove a weekly or monthly fall in net sales.

## Use it

Start the app as described in [Ask your sales data](ASK_YOUR_DATA.md#run-it) and open **Sales drops**. Choose weeks or months, pick a drop and select **Explain**. Each period is compared with the one before it. Incomplete periods, such as December 2011, are left out.

## What it shows

1. **The change**, in pounds and percent.
2. **Four effects that add up exactly to it:** trading days, orders per trading day, average order value and cancellations.
3. **The countries and products that moved most.** These are other views of the same change, not extra causes.
4. **Ideas to check.** Guesses from the AI, labelled as guesses.

It shows **what** changed, not **why** customers bought less. The sales data does not contain reasons.

**Example:** in the week of 26 September 2011, net sales fell by £117,387. Smaller orders account for £109,404 of that, and fewer orders for £12,798. Fewer cancellations gave back £4,815.

## How it is kept correct

- **Code calculates every figure.** The four effects, the country view, the product view and the published daily sales table must all agree on the change within 5 pence. If they do not, the page shows an error instead of figures.
- **"Concentrated in" has a fixed meaning:** one country or product explains at least half of the change and moved at least twice as fast, in percent, as everything else.
- **The AI only writes the summary.** Code rejects it if a number is not in the calculated facts, the largest driver is missing from the first sentence, an effect is described in the wrong direction, "most" is not true, or it gives a reason from outside the data. After two rejections the page shows only the calculated figures.

## Measured results (2026-12-22)

**Calculations: 19 of 19 planted changes found, with the right cause and the exact amount.** A real week was copied and changed in one known way, such as a closed day, missing orders, smaller orders or one lost country. The first run scored 15 of 19. One miss was a bug in the test script. In the other three the expected answer was wrong, which a separate query confirmed, so it was corrected ([cases](../evals/planted_drops.json), [first run](../evals/results/2026-12-22_planted_run1.json)).

**Wording:** every summary was also read by hand, by the same AI assistant that wrote this code. Nobody else has reviewed them.

| Drops the AI had not seen | Passed the automatic checks | Wrong or misleading when read |
| --- | ---: | ---: |
| First version, 49 drops | 49 | 5 |
| After adding checks for those mistakes, 28 other drops | 27 (1 showed figures only) | 0 wrong, 3 imprecise |

- **The five:** two said an effect softened the drop when it deepened it, one did the reverse, one confused an effect with the average order value, and one said "most" of a £304 drop was in a country that fell by £6,989.
- **The three:** they say "partially" or "mostly offset" where the opposite effect was larger. This is not fixed.
- **Found later:** while trying the page by hand, two summaries of the week of 21 December 2009 gave a small effect the wrong direction without naming an amount, which the check had missed. It now looks for the effect's name as well. Run again over all 77 earlier summaries, it rejects no correct one. So the 0 above does not mean the wording is always right.
- **The second set** compares periods with one year earlier. The page itself compares with the previous period.
- **Speed:** in the second set, half of the answers took under 4.3 seconds and 95% under 5.3 seconds, with the database already awake.

```powershell
.venv\Scripts\python -m retail_ai.evaluate_insights planted
.venv\Scripts\python -m retail_ai.evaluate_insights wording --split year
```

## Limits

- A summary can pass every check and still be badly worded. The headline, chart and tables come from code; trust those first.
- Cancellations count on the day they were made, so they can belong to an earlier order. A large order cancelled the same week raises the average order value and cancellations together, as in the week of 17 January 2011.
- When large effects cancel out and the total barely moves, the "largest driver" says little. Look at the chart.
- Weeks run Monday to Sunday. Easter and Christmas closures appear as fewer trading days.
- Only net sales can be explained, and the page lists only drops.
