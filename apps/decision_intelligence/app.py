"""Decision intelligence pages: questions about sales, explanations of sales drops, and explanations of failed runs.

    streamlit run apps/decision_intelligence/app.py
"""

import streamlit as st

st.navigation([st.Page("ask.py", title="Ask your sales data", icon=":material/query_stats:", default=True),
               st.Page("sales_drops.py", title="Sales drops", icon=":material/trending_down:"),
               st.Page("failed_runs.py", title="Failed runs", icon=":material/troubleshoot:")]).run()
