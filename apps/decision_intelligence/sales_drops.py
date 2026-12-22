"""Show what drove a drop in net sales."""

import altair as alt
import pandas as pd
import streamlit as st
from shared import AUDIT_FILE, SCHEMA, connection, connection_error

from retail_ai.insights import DRIVERS, Analysis, NotReconciled, analyse, list_drops, previous
from retail_ai.narrate import Story, tell

TABLES = f"workspace.{SCHEMA}"
FELL, ROSE = "#e34948", "#2a78d6"


@st.cache_data(ttl=600, show_spinner=False)
def drops(by: str):
    return list_drops(connection()[2], by, TABLES)


def signed(value: float) -> str:
    return f"{'+' if value > 0 else '−' if value < 0 else ''}£{abs(value):,.0f}"


def driver_chart(a: Analysis) -> alt.LayerChart:
    frame = pd.DataFrame([(DRIVERS[name], value, signed(value)) for name, value in a.drivers.items()],
                         columns=["driver", "effect", "text"])
    reach = max(frame["effect"].abs().max(), 1) * 1.35  # room for the labels
    base = alt.Chart(frame).encode(
        y=alt.Y("driver:N", sort=None, title=None, axis=alt.Axis(labelLimit=220, ticks=False, domain=False)),
        x=alt.X("effect:Q", title="Effect on net sales (£)", scale=alt.Scale(domain=[-reach, reach]),
                axis=alt.Axis(format=",.0f", tickCount=5)),
        tooltip=[alt.Tooltip("driver:N", title="Driver"), alt.Tooltip("text:N", title="Effect")])
    bars = base.mark_bar(size=18, cornerRadiusEnd=4).encode(
        color=alt.condition("datum.effect < 0", alt.value(FELL), alt.value(ROSE)))
    left = base.transform_filter("datum.effect < 0").mark_text(align="right", dx=-6).encode(text="text:N")
    right = base.transform_filter("datum.effect >= 0").mark_text(align="left", dx=6).encode(text="text:N")
    return (bars + left + right).properties(height=170)


def moves(parts, what: str) -> None:
    amounts = ["Before (£)", "After (£)", "Change (£)"]
    frame = pd.DataFrame([(p.name, p.before, p.after, p.change) for p in parts], columns=[what, *amounts])
    st.dataframe(frame, hide_index=True, width="stretch",
                 column_config={c: st.column_config.NumberColumn(format="%,.0f") for c in amounts})


def show(a: Analysis, story: Story) -> None:
    st.subheader(story.headline.replace("$", r"\$"))
    if story.summary:
        st.markdown(story.summary.replace("$", r"\$"))
    else:
        st.info("The AI gave no usable summary, so only the calculated figures are shown.", icon=":material/info:")
    st.markdown("**What changed the total**")
    st.altair_chart(driver_chart(a), width="stretch")
    st.caption("These four effects add up exactly to the change. A cancellation counts on the day it was made, "
               "so it may belong to an earlier order.")
    countries, products = st.tabs(["By country", "By product"])
    with countries:
        moves(a.countries, "Country")
    with products:
        moves(a.products, "Product")
    st.caption("The largest moves in either direction, not the full list. Each is another view of the same change.")
    if story.ideas:
        st.markdown("**Ideas to check**\n" + "".join(f"\n- {idea}" for idea in story.ideas))
        st.caption("Guesses from the AI, not findings. The sales data shows what changed, not why customers bought less.")
    with st.expander("All calculated facts"):
        st.markdown("\n".join(f"- {fact}" for fact in story.facts).replace("$", r"\$"))
        st.caption(f"From {TABLES}, checked against the daily sales table · Request {story.request_id} · "
                   f"{story.tokens:,} tokens · {story.model}")


st.title("Sales drops")
st.caption("Pick a week or month when net sales fell to see what drove it. The figures are calculated by code; an AI only "
           "puts them into words.")
by = st.segmented_control("Compare", ["Weeks", "Months"], default="Weeks", required=True)
try:
    with st.spinner("Looking for drops. This can take a minute while the database starts."):
        found = drops("week" if by == "Weeks" else "month")
except Exception as error:  # signing in or the first query failed
    connection_error(error)
    st.stop()
if not found:
    st.success("Net sales never fell from one period to the next.", icon=":material/check_circle:")
    st.stop()

period, _, _ = st.selectbox("Drop, largest first", found, format_func=lambda d: (
    f"{d[0].label[0].upper()}{d[0].label[1:]}: {signed(d[1])} ({d[2]:.0f}%)".replace("-", "−")))
if st.button("Explain", type="primary"):
    st.session_state.insight = None
    with st.spinner("Calculating"):
        try:
            _, model, warehouse = connection()
            analysis = analyse(warehouse, period, previous(period), schema=TABLES)
            st.session_state.insight = (period, analysis, tell(analysis, model, AUDIT_FILE))
        except NotReconciled:
            st.error("The parts don't add up to the total change, so nothing is shown. The tables may be updating; "
                     "try again in a few minutes.", icon=":material/error:")
        except Exception as error:
            st.error(f"Couldn't analyse that period ({type(error).__name__}). Please try again.", icon=":material/error:")
if st.session_state.get("insight") and st.session_state.insight[0] == period:
    st.divider()
    show(*st.session_state.insight[1:])
