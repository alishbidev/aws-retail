# 0007: Explain sales drops with contributions that add up exactly

**Status:** accepted, 2026-12-22

## Context
"Why did sales fall?" invites a plausible story. The data can show which part of sales changed, but not why. An AI asked the question directly tends to mix the two.

## Decision
- **Split the change with logarithmic mean weights (LMDI)** into trading days, orders per day and order value, plus cancellations. Changing one factor at a time gives answers that depend on the order chosen, or leaves a remainder. This method does neither.
- **Refuse to answer if the parts do not add up** or the total differs from `gold_daily_sales`.
- **Compare a part with everything else, not with its share of sales.** The first rule could never single out the UK, which is about 90% of sales, even if only the UK fell.
- **The AI gets finished facts and writes only the summary and ideas.** It cannot run queries here.
- **Check direction as well as numbers.** The first version had correct numbers in sentences that said the opposite of what happened. Number checks alone missed this.
- **Reasons may appear only under "Ideas to check".**

## Consequences and limits
- The direction checks look for known phrasings, so new ones can slip through.
- Stricter checks mean about half of the summaries need a second try, which adds about 2 seconds.
- The method needs sales above zero in both periods. If either has none, the whole gross change is assigned to trading days.
