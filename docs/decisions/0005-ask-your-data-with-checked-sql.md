# 0005: Answer questions with checked SQL, on Databricks

**Status:** accepted, 2026-12-22

## Context
The AI delivery plan starts with natural-language analytics on Amazon Bedrock and Snowflake, with FastAPI, LangGraph and MLflow. The data already lives in Databricks Free Edition, which includes hosted chat models. A wrong figure stated with confidence is worse than no answer.

## Decision
- **Use the models in the Databricks workspace.** Nothing new to pay for, no extra key, and results stay where the data is.
- **The model proposes; code decides.** Generated SQL is parsed with sqlglot and compared with lists of allowed tables, columns and functions. The query that runs is written back out from the checked parse tree, not taken from the model's text.
- **Allow lists, not block lists.** A function nobody thought about is refused by default.
- **KPI rules are checked in code as well as stated in the prompt.** In tuning, two models calculated average order value from net sales even though the prompt gave the formula.
- **Figures come from the query result.** A sentence containing any other number is discarded.
- **Plain Python for the flow.** It has four fixed steps and one retry, so LangGraph would add a dependency without simplifying anything. Streamlit calls the engine directly; an API is worth adding when a second client needs it.
- **Results are kept as JSON files in the repo.** MLflow becomes useful once there are many runs to compare. (Added on 2026-12-23, see [Compare test runs](../COMPARE_TEST_RUNS.md). The files remain the original. It uses the Databricks package the app already has, so MLflow itself is not installed.)

## Consequences and limits
- The assistant can only answer what the four gold tables hold. Return rates are by product, because the data has no stores.
- A renamed gold column must also be renamed in `catalog.py`; a test fails until it is.
- Read-only access relies on the checker, because queries use the owner's login. A separate login with `SELECT` on the gold tables is required before sharing the page. (Added on 2026-12-22, see [0009](0009-give-the-app-its-own-read-only-login.md).)
- The question, the table descriptions and up to 30 result rows are sent to the model.
