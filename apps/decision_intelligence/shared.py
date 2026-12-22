"""One Databricks connection for all pages."""

import os
from pathlib import Path

import streamlit as st

from retail_ai.clients import DatabricksChat, DatabricksWarehouse, workspace_client

AUDIT_FILE = Path(__file__).resolve().parents[2] / "data" / "ai_audit" / "requests.jsonl"
SCHEMA = os.environ.get("RETAIL_SCHEMA", "retail")


@st.cache_resource(show_spinner=False)
def connection():
    client = workspace_client()
    return client, DatabricksChat(client), DatabricksWarehouse(client)


def connection_error(error: Exception) -> None:
    st.error(f"Can't connect to Databricks ({type(error).__name__}). Sign in with `databricks auth login` and "
             "reload this page.", icon=":material/error:")
