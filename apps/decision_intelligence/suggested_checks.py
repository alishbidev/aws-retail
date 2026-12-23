"""Review data checks suggested from the data. Decisions are saved locally; the pipeline is never changed."""

import pandas as pd
import streamlit as st
from shared import AUDIT_FILE, SCHEMA, connection, connection_error

from retail_ai.quality_rules import Report, Rule, Table, known, suggest
from retail_ai.rule_decisions import APPROVED, REJECTED, changed, decision, load, save

FILE = AUDIT_FILE.parents[1] / "quality_rules" / f"{SCHEMA}.json"


@st.cache_data(ttl=3600, show_spinner=False)
def report() -> Report:
    return suggest(connection()[2], Table(f"workspace.{SCHEMA}.silver_sales_lines"))


def amount(count: int, one: str, many: str) -> str:
    return f"{count:,} {one if count == 1 else many}"


def broken(rule: Rule) -> str:
    if not rule.broken:
        return "Nothing in today's data breaks it."
    what = {"key": ("group", "groups"), "share": ("day", "days")}.get(rule.group, ("line", "lines"))
    return f"{amount(rule.broken, *what)} in today's data {'breaks' if rule.broken == 1 else 'break'} it."


def decide(rule: Rule, choice: str | None) -> None:
    save(FILE, rule, choice)


def show(rule: Rule, saved: dict) -> None:
    with st.container(border=True):
        st.markdown(f"**{rule.text}**")
        st.caption(f"{rule.evidence} {broken(rule)} Trial: {amount(rule.trial_alarms, 'alarm', 'alarms')} "
                   f"in {rule.trial_days} days.")
        if rule.group == "limit":
            st.caption("Weak check: the limit is far away, so it only catches extreme mistakes.")
        if rule.group == "values":
            st.caption("A new but correct value, such as a first customer from another country, also raises an alarm.")
        if changed(saved, rule):
            st.caption("You decided on an earlier version. The rule has changed since, so please look again.")
        if rule.bad_row:
            with st.expander("SQL that finds bad lines"):
                st.code(rule.bad_row, language="sql", wrap_lines=True)
        with st.container(horizontal=True):
            if decision(saved, rule):
                st.button("Undo", key=f"undo {rule.id}", on_click=decide, args=(rule, None))
            else:
                st.button("Approve", key=f"yes {rule.id}", on_click=decide, args=(rule, APPROVED), type="primary")
                st.button("Reject", key=f"no {rule.id}", on_click=decide, args=(rule, REJECTED))


st.title("Suggested checks")
st.caption("Data checks the pipeline doesn't have yet, worked out by counting, no AI. Approving saves your decision on this "
           "computer. It does not change the pipeline.")
try:
    with st.spinner("Studying two years of sales lines. This can take a minute."):
        found = report()
except Exception as error:  # signing in or a query failed
    connection_error(error)
    st.stop()
try:
    saved = load(FILE)
except (OSError, ValueError):
    st.error(f"Your saved decisions can't be read. Repair or move this file, then reload: {FILE}", icon=":material/error:")
    st.stop()

new = sorted((r for r in found.rules if not known(r)), key=lambda r: r.group == "limit")
groups = {"To review": [r for r in new if not decision(saved, r)],
          "Approved": [r for r in new if decision(saved, r) == APPROVED],
          "Rejected": [r for r in new if decision(saved, r) == REJECTED]}
chosen = st.segmented_control("Show", list(groups), format_func=lambda g: f"{g} ({len(groups[g])})", default="To review",
                              required=True)
if not groups[chosen]:
    st.info("Nothing left to review." if chosen == "To review" else f"No {chosen.lower()} checks yet.",
            icon=":material/info:")
for rule in groups[chosen]:
    show(rule, saved)

covered = [(r.text, *known(r)) for r in found.rules if known(r)]
with st.expander(f"Already covered by the pipeline ({len(covered)})"):
    st.table(pd.DataFrame(covered, columns=["Rule", "Status", "Where"]).set_index("Rule"))
if found.rejected:
    with st.expander(f"Looked at but not suggested ({len(found.rejected)})"):
        for rule in found.rejected:
            st.markdown(f"**{rule.text}** Learned from the earlier days, it raised an alarm on "
                        f"{rule.trial_alarms} of the {rule.trial_days} trial days." if rule.trial_days else
                        f"**{rule.text}** It was not true of the earlier days, so it could not be tried.")
st.caption(f"Based on {found.rows:,} lines from {found.first} to {found.last}. In the trial, rules learned from earlier "
           f"days were tried on the days from {found.trial_from}. If something was always wrong, a rule may treat it as "
           "normal.")
