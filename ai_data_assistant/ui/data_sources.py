"""The data picker: every way to bring data into the workspace, in one tabbed widget.

Tabs: Upload (CSV, TSV, Excel, JSON) · Sample · Library (saved datasets) · Databases (your connections)
· Integrations (Google Sheets, CSV link, public APIs). Each one ends in the same call: attach(df, info).
"""
from pathlib import Path

import streamlit as st

from ai_data_assistant.config import CONNECTIONS_PAGE
from ai_data_assistant.connectors.engines import DEFAULT_LIMIT, friendly_error, list_tables, load_table
from ai_data_assistant.connectors.registry import CONNECTORS
from ai_data_assistant.data import api_sources
from ai_data_assistant.data.api_sources import ApiError
from ai_data_assistant.data.files import SUPPORTED, read_upload
from ai_data_assistant.ui import api_form
from ai_data_assistant.ui.shell import goto
from ai_data_assistant.ui.state import attach, get_ctx, ss

SAMPLE = Path(__file__).resolve().parents[2] / "sample_data" / "sample_sales.csv"


def _finish(df, info):
    """Common ending: attach the data, confirm, and redraw."""
    attach(df, info)
    st.toast(f"Loaded {info['name']}", icon="✅")
    st.rerun()


def _upload_tab(prefix):
    f = st.file_uploader("CSV, TSV, Excel (.xlsx) or JSON", type=SUPPORTED, key=f"{prefix}_file")
    if f is not None and st.button("Load file", type="primary", key=f"{prefix}_loadfile"):
        try:
            import pandas as pd  # noqa: F401
            _finish(read_upload(f.name, f.getvalue()), {"name": f"the file {f.name}"})
        except ValueError as e:
            st.error(str(e))


def _sample_tab(prefix):
    import pandas as pd
    st.caption("312 rows of sales data with duplicates and missing values, made for practising.")
    if st.button("Load sample data", type="primary", key=f"{prefix}_sample"):
        _finish(pd.read_csv(SAMPLE), {"name": "the sample sales CSV"})


def _library_tab(prefix):
    datasets = ss.lib.list_datasets()
    if not datasets:
        st.caption("No saved datasets yet. Data you work on is saved here automatically.")
        return
    labels = {f"{d['name']} · {d['rows']:,} rows": d["id"] for d in datasets}
    choice = st.selectbox("Saved dataset", list(labels), key=f"{prefix}_lib")
    if st.button("Load dataset", type="primary", key=f"{prefix}_libload"):
        try:
            df, meta = ss.lib.load_dataset(labels[choice])
            _finish(df, {"name": meta["name"]})
        except ValueError as e:
            st.error(str(e))


def _databases_tab(prefix):
    if not ss.connections:
        st.caption("No active connection. Add or reconnect one on the Connections page.")
        if st.button("Open Connections", key=f"{prefix}_openconn"):
            goto(CONNECTIONS_PAGE)
        return
    name = st.selectbox("Connection", list(ss.connections), key=f"{prefix}_conn")
    conn = ss.connections[name]
    if name not in ss.tables or st.button("Refresh table list", key=f"{prefix}_refresh"):
        try:
            with st.spinner("Reading the table list..."):
                ss.tables[name] = list_tables(conn["engine"], conn["kind"])
        except Exception as e:  # noqa: BLE001
            st.error(friendly_error(conn["kind"], e, get_ctx().secrets))
            return
    tables = ss.tables[name]
    if not tables:
        st.info("No tables were found. Check that this account can read tables.")
        return
    label = st.selectbox("Table", [t["label"] for t in tables], key=f"{prefix}_table")
    limit = st.number_input("Maximum rows to load", 100, 200_000, DEFAULT_LIMIT, 500, key=f"{prefix}_limit")
    if st.button("Load table", type="primary", key=f"{prefix}_loadtable"):
        t = next(t for t in tables if t["label"] == label)
        try:
            with st.spinner("Loading..."):
                df = load_table(conn["engine"], t["table"], t["schema"], limit)
            _finish(df, {"name": f"{name} · {label}"})
        except Exception as e:  # noqa: BLE001
            st.error(friendly_error(conn["kind"], e, get_ctx().secrets))


def _integrations_tab(prefix):
    ctx = get_ctx()
    choice = st.selectbox("Integration", ["Google Sheet (shared link)", "CSV file from a web address",
                                          "Any web API (key, token, login, OAuth, paging)"], key=f"{prefix}_integration")
    df, info = None, None
    try:
        if choice.startswith("Google"):
            url = st.text_input("Sheet link", placeholder="https://docs.google.com/spreadsheets/d/...", key=f"{prefix}_gs")
            st.caption("Share the sheet as 'Anyone with the link can view'.")
            if st.button("Load sheet", type="primary", key=f"{prefix}_gsgo"):
                df, info = api_sources.fetch_google_sheet(url)
        elif choice.startswith("CSV file"):
            url = st.text_input("CSV address (https://...)", key=f"{prefix}_csvurl")
            if st.button("Download", type="primary", key=f"{prefix}_csvgo"):
                df, info = api_sources.fetch_csv_url(url)
        else:  # any web API: full builder
            spec = api_form.build(f"{prefix}_api")
            api_form.actions(f"{prefix}_api", spec, can_save=False)
    except ApiError as e:  # messages from ApiError are safe to show
        st.error(str(e))
    except Exception:  # noqa: BLE001
        st.error("I could not read that data. Check the link and try again.")
    if df is not None:
        _finish(df, info)


def picker(prefix="pick"):
    """Draw the tabbed picker. `prefix` keeps widget keys unique if it appears in two places."""
    tabs = st.tabs(["Upload", "Sample", "Library", "Databases", "Integrations"])
    for tab, fn in zip(tabs, (_upload_tab, _sample_tab, _library_tab, _databases_tab, _integrations_tab)):
        with tab:
            fn(prefix)
