"""Decision intelligence pages: questions about sales, sales drops, unusual days, failed runs, suggested data checks,
usage and cost, and the project's documents.

    streamlit run apps/decision_intelligence/app.py
"""

import streamlit as st

st.navigation([st.Page("ask.py", title="Ask your sales data", icon=":material/query_stats:", default=True),
               st.Page("sales_drops.py", title="Sales drops", icon=":material/trending_down:"),
               st.Page("unusual_days.py", title="Unusual days", icon=":material/notifications:"),
               st.Page("failed_runs.py", title="Failed runs", icon=":material/troubleshoot:"),
               st.Page("suggested_checks.py", title="Suggested checks", icon=":material/rule:"),
               st.Page("usage_cost.py", title="Usage and cost", icon=":material/payments:"),
               st.Page("documents.py", title="Project documents", icon=":material/menu_book:")]).run()
