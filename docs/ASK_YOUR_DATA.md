# Ask your sales data

**Audience:** anyone running or reviewing the question-and-answer page. It answers plain-English questions about the gold tables and shows how each figure was obtained.

## Run it

You need the gold tables in Databricks ([deployment guide](DEPLOY_DATABRICKS.md)) and [the app's own login](APP_LOGIN.md), which you set up once. No key or token goes in this repo.

```powershell
.venv\Scripts\pip install -e ".[ai]"
.venv\Scripts\python -m streamlit run apps/decision_intelligence/app.py
```

Open <http://localhost:8501>. The first question can take up to a minute while the SQL warehouse starts; after that, answers usually take about 3 seconds.

| Setting (environment variable) | Default |
| --- | --- |
| `RETAIL_AI_MODEL` | `databricks-qwen3-next-80b-a3b-instruct` |
| `RETAIL_WAREHOUSE_ID` | the first SQL warehouse in the workspace |
| `RETAIL_SCHEMA` | `retail` (the full load). For another schema, add its tables to `READABLE` in `app_login.py` first. |
| `RETAIL_APP_PROFILE` | `retail-app` (the app's own login) |

## How an answer is made

1. The model receives the question, the descriptions of four tables and the KPI rules. It replies with SQL, a question back, or a refusal.
2. `guard.py` parses the SQL and decides whether it may run.
3. The SQL warehouse runs the checked query (45-second limit, 200 rows at most).
4. The model writes one or two sentences from the result. If a number in them is not in the result, they are replaced by a plain summary.

If the check or the query fails, the model gets one chance to correct it.

| Check before a query runs | Stops |
| --- | --- |
| One `SELECT` statement only | Deletes, updates, several statements in one |
| Only the four gold tables | Bronze, silver, system tables, files |
| Only listed functions and known columns | `ai_query`, `read_files`, secrets, invented columns |
| Rates are not summed or averaged; distinct customers are not added up | Plausible but wrong totals |
| Average order value uses gross sales ÷ orders | A figure that contradicts the KPI contract |
| Detail rows must show or filter their full key | One country's sales presented as the day's total |

The gold tables contain no customer IDs, so none can reach the model. Each request, refusals included, is logged to `data/ai_audit/requests.jsonl` (gitignored) with its ID, question, SQL, model, tokens and time.

## Measured results (2026-12-22)

Expected figures come from reference SQL run on the same tables. The pass mark was 90%. Cases: [`evals/analytics_cases.json`](../evals/analytics_cases.json). Every run is kept in [`evals/results/`](../evals/results/).

| Run | Questions | Passed |
| --- | --- | ---: |
| `test_run1` | 24, never used for tuning | **23 / 24 (96%)** |
| `test2_run1` | 10 new ones, written after the first fix | **9 / 10 (90%)** |
| `test_run3`, after the fixes | the same 24 | 24 / 24 |
| `test2_run3`, after the fixes | the same 10 | 10 / 10 |
| `test_run4` and `test2_run4`, after a wording fix | the same 34 | 34 / 34 |

**Use the first two rows to judge quality.** The others were measured after fixing the failures the first two revealed, so they show that the fixes work, not how the page does on new questions.

The two failures:

- *"On which single day were total gross sales highest?"* returned the UK's figure (£193,467) as if it were the total (£198,095). This was a confident wrong answer. Such queries are now blocked by the last check in the table above.
- *"How many orders came from France in October 2011?"* got a needless question back, because the model did not know which countries exist. It now receives the list.

The wording fix came from trying the page by hand. The answer to "Top 5 countries outside the UK" called the Netherlands the top country without saying "outside the UK". The figures were right, so the scorer had passed it. **The scorer checks figures, not whether a sentence is complete.**

Models were compared on 8 separate tuning questions. Qwen3-Next 80B, Llama 3.3 70B and Llama 4 Maverick each passed all 8 in the last round. Qwen3-Next was chosen for being slightly faster, with every sentence passing the number check. That is too few questions to call it the better model.

To score again (about two minutes):

```powershell
.venv\Scripts\python -m retail_ai.evaluate --split test --out evals/results/my_run.json
```

## Limits

- **It can still be wrong.** The checks catch unsafe queries and known mistakes, not every misreading of a question. Read "How I read your question" and the SQL before relying on a figure.
- **34 questions is a small test**, and one person wrote both the questions and the reference answers.
- **Read-only is enforced twice:** by the checks above, and by Databricks, because the app has [its own login](APP_LOGIN.md). That login can read the cleaned sales lines for other pages; on this page only the checks block them.
- **It runs on your PC only**, for one user, with no sign-in page.
- **Each question stands alone.** A follow-up such as "and in 2010?" needs the full question.
- **The free workspace limits model calls**, so the app sends at most one per second. If the limit is still hit, the page asks you to try again.
- The number check compares numbers, not meaning: it would not notice a sentence that swaps two real figures.
