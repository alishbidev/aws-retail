"""Decision intelligence pages: questions about sales, and explanations of failed runs.

    streamlit run apps/decision_intelligence/app.py
"""

import streamlit as st

st.navigation([st.Page("ask.py", title="Ask your sales data", icon=":material/query_stats:", default=True),
               st.Page("failed_runs.py", title="Failed runs", icon=":material/troubleshoot:")]).run()
