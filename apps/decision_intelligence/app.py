"""Ask your sales data: a local web page over the gold tables.

    streamlit run apps/decision_intelligence/app.py
"""

import os
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from retail_ai import catalog
from retail_ai.charts import choose_chart, label
from retail_ai.clients import DatabricksChat, DatabricksWarehouse, last_refreshed, workspace_client
from retail_ai.engine import MAX_QUESTION_CHARS, Answer, SalesAssistant

BLUE = "#257de0"
AUDIT_FILE = Path(__file__).resolve().parents[2] / "data" / "ai_audit" / "requests.jsonl"
EXAMPLES = ["Which 5 products had unusually high return rates in November 2011?",
            "How did monthly net sales develop in 2011?",
            "Top 5 countries outside the UK by net sales in 2011"]
POUNDS = {"gross_sales", "cancelled_value", "net_sales", "net_sales_prev_month", "average_order_value"}

st.set_page_config(page_title="Ask your sales data", page_icon=":material/query_stats:")


@st.cache_resource(show_spinner=False)
def assistant() -> SalesAssistant:
    client = workspace_client()
    return SalesAssistant(DatabricksChat(client), DatabricksWarehouse(client), audit_file=AUDIT_FILE,
                          schema=os.environ.get("RETAIL_SCHEMA", "retail"))


@st.cache_data(ttl=600, show_spinner=False)
def refreshed() -> str:
    try:
        return last_refreshed(assistant().warehouse, schema=assistant().schema) or "unknown"
    except Exception:  # a missing run log must not hide the answer
        return "unknown"


def show_chart(frame: pd.DataFrame) -> None:
    choice = choose_chart(frame)
    if choice is None:
        return
    value = alt.X if choice.kind == "bar" else alt.Y
    measure = value(f"{choice.value}:Q", title=label(choice.value) + (" (£)" if choice.value in POUNDS else ""))
    tips = [alt.Tooltip(f"{choice.label}:N", title=label(choice.label)),
            alt.Tooltip(f"{choice.value}:Q", title=label(choice.value), format=",.2f")]
    if choice.kind == "bar":
        chart = alt.Chart(frame).mark_bar(cornerRadiusEnd=4).encode(
            color=alt.value(BLUE),
            y=alt.Y(f"{choice.label}:N", sort=None, title=None, axis=alt.Axis(labelLimit=260)), x=measure, tooltip=tips)
    else:
        chart = alt.Chart(frame).mark_line(strokeWidth=2, point=alt.OverlayMarkDef(size=50)).encode(
            color=alt.value(BLUE),
            x=alt.X(f"{choice.label}:O", title=None, axis=alt.Axis(labelAngle=0, labelOverlap=True)),
            y=measure, tooltip=tips)
    st.altair_chart(chart, width="stretch")


def show_answer(answer: Answer) -> None:
    text = answer.text.replace("$", r"\$")
    if answer.status == "answered":
        st.markdown(f"##### {text}")
    elif answer.status in ("clarify", "no_data"):
        st.info(text, icon=":material/help:")
    elif answer.status in ("unsupported", "blocked"):
        st.warning(f"I can't answer that. {text}", icon=":material/block:")
    else:
        st.error(text, icon=":material/error:")
    for warning in answer.warnings:
        st.warning(warning, icon=":material/warning:")
    if not answer.rows or answer.status != "answered":
        return

    frame = pd.DataFrame(answer.rows, columns=answer.columns)
    show_chart(frame)
    st.dataframe(frame, hide_index=True, width="stretch", column_config={
        c: st.column_config.NumberColumn(label(c), format="£%,.2f") if c in POUNDS else st.column_config.Column(label(c))
        for c in frame.columns})
    st.caption(f"**How I read your question:** {answer.interpretation}")
    with st.expander("Where this comes from"):
        for definition in answer.definitions:
            st.markdown(f"- {definition}")
        st.markdown(f"**Tables:** {', '.join(f'`{s}`' for s in answer.sources)}  \n"
                    f"**Data covers:** {catalog.DATA_START} to {catalog.DATA_END}  \n"
                    f"**Tables last rebuilt:** {refreshed()}  \n"
                    f"**Request:** `{answer.request_id}` · {answer.seconds:.1f} s · {answer.tokens:,} tokens · "
                    f"`{answer.model}`")
        if not answer.summary_checked:
            st.markdown("The AI's sentence didn't match the figures, so a plain summary is shown instead.")
    with st.expander("SQL that was run"):
        st.code(answer.sql, language="sql")


st.title("Ask your sales data")
st.caption(f"Online retail sales, {catalog.DATA_START} to {catalog.DATA_END}. An AI writes the query; it is checked and "
           "read-only. Check the definition and SQL before relying on an answer.")

if "question" not in st.session_state:
    st.session_state.question = ""
for example in EXAMPLES:
    if st.button(example, type="tertiary"):
        st.session_state.question, st.session_state.submitted = example, True
with st.form("ask", border=False):
    st.text_input("Your question", key="question", max_chars=MAX_QUESTION_CHARS,
                  placeholder="For example: What were net sales in October 2011?")
    if st.form_submit_button("Ask", type="primary"):
        st.session_state.submitted = True

if st.session_state.pop("submitted", False):
    with st.spinner("Working on it. The first question can take a minute while the database starts."):
        try:
            st.session_state.answer = assistant().ask(st.session_state.question)
        except Exception as error:  # signing in or finding the warehouse failed
            st.session_state.answer = None
            st.error(f"Can't connect to Databricks ({type(error).__name__}). Sign in with `databricks auth login` and "
                     "reload this page.", icon=":material/error:")
if st.session_state.get("answer"):
    st.divider()
    show_answer(st.session_state.answer)
