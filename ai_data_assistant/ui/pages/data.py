"""Data: a closer look at the loaded data (table, quality by column, change log)."""
import pandas as pd
import streamlit as st

from ai_data_assistant.ui import components as ui
from ai_data_assistant.ui.state import get_ctx, persist, ss


def render():
    ctx = get_ctx()
    ui.page_header("Data", "The table behind your chat, how clean it is, and every change made to it.", "Data")
    s = ctx.session
    if s is None:
        ui.empty_state("No data yet", "Attach data on the Chat page.")
        return
    p = s.profile()
    ui.stat_cards([("Rows", f"{p['rows']:,}", "in the current data"), ("Columns", len(p["columns"]), "fields"),
                   ("Missing values", f"{sum(p['nulls'].values()):,}", "cells with no value"),
                   ("Duplicate rows", f"{p['duplicates']:,}", "exact copies")])
    t_data, t_quality, t_log = st.tabs(["Data", "Quality by column", "Change log"])
    with t_data, st.container(border=True):
        whole = st.toggle("Show whole data", value=False, help="Off: first 100 rows.")
        view = s.df if whole else s.df.head(100)
        st.dataframe(view, height=430, width="stretch")
        st.caption(f"Showing {len(view):,} of {len(s.df):,} rows.")
    with t_quality, st.container(border=True):
        q = pd.DataFrame({"column": list(p["columns"]), "type": [str(t) for t in p["columns"].values()]})
        q["missing %"] = [round(p["nulls"].get(c, 0) / max(p["rows"], 1) * 100, 1) for c in q["column"]]
        st.dataframe(q, hide_index=True, width="stretch",
                     column_config={"missing %": st.column_config.ProgressColumn(
                         "missing %", min_value=0, max_value=100, format="%.1f%%")})
        b1, b2 = st.columns(2)
        if b1.button("Remove duplicates", disabled=p["duplicates"] == 0, width="stretch"):
            ctx.call_tool("remove_duplicates", {})
            persist()
            st.rerun()
        if b2.button("Fill missing values (auto)", disabled=not p["nulls"], width="stretch"):
            ctx.call_tool("fill_nulls", {"column": "*", "method": "auto"})
            persist()
            st.rerun()
    with t_log, st.container(border=True):
        if s.log:
            for line in s.log:
                st.markdown(f"- {line}")
            if st.button("Undo last change", icon=":material/undo:", disabled=not s.history):
                s.undo_last()
                persist()
                st.rerun()
        else:
            ui.empty_state("No changes yet", "Everything you clean is listed here and can be undone.")
