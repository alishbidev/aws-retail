"""List days whose sales, orders or cancellations are far from normal."""

import altair as alt
import pandas as pd
import streamlit as st
from shared import SCHEMA, connection, connection_error

from retail_ai.unusual_days import MEASURES, SENSITIVITY, Watch, add_details, load_days, watch

TABLES = f"workspace.{SCHEMA}"
LINE, FLAG = "#2a78d6", "#e34948"
PERIODS = {"Last 3 months": 92, "Last 12 months": 365, "All": 10_000}


@st.cache_data(ttl=600, show_spinner=False)
def days():
    return load_days(connection()[2], TABLES)


@st.cache_data(ttl=600, show_spinner=False)
def result(sensitivity: float) -> Watch:
    found = watch(days(), sensitivity)
    add_details(connection()[2], found.findings, TABLES)
    return found


def dates(finding) -> str:
    start = f"{finding.start:%a} {finding.start.day} {finding.start:%b %Y}"
    return start if finding.end in (None, finding.start) else f"{start} to {finding.end.day} {finding.end:%b %Y}"


def chart(found: Watch, measure: str, since) -> alt.LayerChart:
    flagged = {f.start for f in found.findings if f.kind == measure}
    rows = [(pd.Timestamp(d.date), getattr(d, measure), n.low, n.high, n.expected, d.date in flagged)
            for d in found.days if d.date >= since and (n := found.normal[measure].get(d.date))]
    frame = pd.DataFrame(rows, columns=["date", "actual", "low", "high", "normal", "flagged"])
    number = "£,.0f" if measure == "sales" else ",.0f"
    base = alt.Chart(frame).encode(x=alt.X("date:T", title=None))
    axis = alt.Y("low:Q", title=f"{MEASURES[measure]} per day" + (" (£)" if measure == "sales" else ""),
                 scale=alt.Scale(type="log", nice=False), axis=alt.Axis(format=",.0f", tickCount=5))
    band = base.mark_area(color="#898781", opacity=0.2).encode(y=axis, y2="high:Q")
    line = base.mark_line(color=LINE, strokeWidth=1.5).encode(y="actual:Q")
    dots = base.mark_point(filled=True, size=90, color=FLAG, opacity=1, stroke="white", strokeWidth=1.5).encode(
        y="actual:Q").transform_filter("datum.flagged")
    tips = [alt.Tooltip("date:T", title="Day", format="%a %d %b %Y"), alt.Tooltip("actual:Q", title="Actual", format=number),
            alt.Tooltip("normal:Q", title="Normal", format=number), alt.Tooltip("low:Q", title="Usual from", format=number),
            alt.Tooltip("high:Q", title="Usual to", format=number)]
    hover = base.mark_rule(opacity=0, strokeWidth=8).encode(tooltip=tips)
    return (band + line + dots + hover).properties(height=280)


st.title("Unusual days")
st.caption("Days when sales, orders or cancellations were far from normal for that weekday and time. Calculated with fixed "
           "rules, no AI. A flagged day may have a harmless reason.")
left, right = st.columns(2)
period = left.segmented_control("Show", list(PERIODS), default="Last 12 months", required=True)
level = right.segmented_control("Sensitivity", list(SENSITIVITY), default="Normal", required=True)
try:
    with st.spinner("Checking each day. This can take a minute while the database starts."):
        found = result(SENSITIVITY[level])
except Exception as error:  # signing in or a query failed
    connection_error(error)
    st.stop()
if not found.normal["sales"]:
    st.info("There isn't enough history yet to say what is normal.", icon=":material/info:")
    st.stop()

since = max(found.days[0].date, (pd.Timestamp(found.days[-1].date) - pd.Timedelta(days=PERIODS[period])).date())
measure = st.segmented_control("Chart", list(MEASURES), format_func=MEASURES.get, default="sales", required=True)
st.altair_chart(chart(found, measure, since), width="stretch")
st.caption(f"Line: actual. Grey band: usual range. Red dot: {MEASURES[measure].lower()} outside the range. "
           "Equal steps up the scale are equal percentage changes.")

by_day: dict = {}
for finding in reversed(found.findings):  # newest first; one entry per day or closure
    if (finding.end or finding.start) >= since:
        by_day.setdefault(finding.start, []).append(finding)
count = len(by_day)
st.subheader(f"{count} {'entry' if count == 1 else 'entries'} to look at" if by_day else "Nothing unusual in this period")
if by_day:
    rows = [(dates(group[0]), " ".join(f"{f.text} {f.detail}".strip() for f in reversed(group)))
            for group in by_day.values()]
    st.table(pd.DataFrame(rows, columns=["When", "What was unusual"]).set_index("When"))
st.caption("Small problems are hard to see: a day with half its orders missing is caught about half of the time.")
