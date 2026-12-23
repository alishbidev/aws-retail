# Usage and cost

**Audience:** whoever runs this project and wants to know what it uses, and what it could cost on a paid Databricks account. The free account costs nothing.

The **Usage and cost** page shows what the workspace used, where it could use less, and an estimate for a month. It counts and calculates; it uses no AI, and it **never changes a setting**.

## Use it

Make the summary first, and again whenever you want newer figures. It takes under a minute.

```powershell
.venv\Scripts\python -m retail_ai.usage refresh
```

Then start the app as described in [Ask your sales data](ASK_YOUR_DATA.md#run-it) and open **Usage and cost**.

The command uses your own Databricks login. The app's login is not allowed to read billing records, and this keeps it that way. The summary is saved in `data/usage/` on this computer (not in Git). It has no user names and no query text.

## What it shows

| Part | How it is worked out |
| --- | --- |
| Value so far | Each billing record of the last 60 days times the Databricks list price on that day, in US dollars. If a record is lost or counted twice, no summary is saved. |
| Day by day | A day is reported as a jump if it cost more than twice the median of up to 30 earlier days. This needs more than 7 days of records. |
| Where to save | Two rules: stop the database sooner, and look at failed job runs. Each shows its figures and its downside, and appears only if it would save at least 10%. |
| What a month might cost | Your planned use times the prices and speeds recorded so far. |

**Stopping the database sooner:** the database stays on for a while after its last query, and that time is billed. The page works out how long it would have been on with a 5-minute wait, using the real times of the queries.

**A free account can't make this change.** Tried on 2026-12-23, Databricks answered: "Editing warehouse is not available to free users." Set it when you move to a paid account.

## First results (2026-12-23)

These cover three days of building and testing, not normal use.

- **$14.02 at list prices**, of which the database was 86%, jobs 11% and the AI model 1%. A second query, grouped by price instead of by day, gave the same total.
- The database was on for 4.3 hours and worked for 8 minutes of that. A 5-minute wait would have cut its running time by about 27%.
- **Check of the method:** the same calculation with the real 10-minute wait gives 4.19 hours. Databricks recorded 4.31, a difference of 3%.
- With the page's starting plan (22 days, 4 visits of 10 minutes a day, 5 AI questions per visit, one daily load) a month comes to **about $87**, of which $82 is the database.

## Limits

- **The estimate is a rough guide, not a quote.** It leaves out tax and discounts, and it rests on a few days of records. Prices are those of this workspace's region.
- Bills arrive some hours late, so the newest day is usually incomplete.
- It covers the whole workspace, including tests and anything else you run there.
- Failed runs include failures caused on purpose. The records don't tell them apart.
- With more than one database, the running time and its suggestion are left out.
- The page does not set a spending limit. Before moving to a paid account, set a budget in Databricks. A budget sends a warning; it does not stop the spending.

The reasons for this design are in [decision 0012](decisions/0012-usage-from-billing-records.md).
