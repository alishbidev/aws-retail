"""One Databricks connection for all pages, using the app's own read-only login."""

import os
from pathlib import Path

import streamlit as st

from retail_ai.app_login import has_profile, settings_file
from retail_ai.clients import APP_PROFILE, DatabricksChat, DatabricksWarehouse, app_client

AUDIT_FILE = Path(__file__).resolve().parents[2] / "data" / "ai_audit" / "requests.jsonl"
SCHEMA = os.environ.get("RETAIL_SCHEMA", "retail")


@st.cache_resource(show_spinner=False)
def connection():
    client = app_client()
    return client, DatabricksChat(client), DatabricksWarehouse(client)


def connection_error(error: Exception) -> None:
    if not has_profile(settings_file(), APP_PROFILE):
        st.error("The app has no Databricks login yet. Set it up once with `python -m retail_ai.app_login setup`, "
                 "then `python -m retail_ai.app_login key`, and restart the app.", icon=":material/key:")
        return
    st.error(f"Can't connect to Databricks ({type(error).__name__}). Reload the page. If it keeps happening, the app's "
             "key may have expired: see docs/APP_LOGIN.md.", icon=":material/error:")
