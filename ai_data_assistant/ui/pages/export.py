"""Export: download the data, keep it in the Library, or save it to a connected database (preview, then Approve)."""
import io

import pandas as pd
import streamlit as st

from ai_data_assistant.connectors.registry import CONNECTORS
from ai_data_assistant.data.save import commit_save, prepare_save
from ai_data_assistant.ui import components as ui
from ai_data_assistant.ui.state import get_ctx, ss


def _save_to_database(ctx, s):
    writable = {n: c for n, c in ss.connections.items() if CONNECTORS[c["kind"]]["writable"]}
    with st.container(border=True):
        ui.eyebrow("Save to a database")
        if not writable:
            st.caption("Connect a writable database on the Connections page first. "
                       "Use an account that can create one test table, nothing more.")
            return
        c1, c2, c3 = st.columns([2, 2, 1], vertical_alignment="bottom")
        target = c1.selectbox("Connection", list(writable))
        name = c2.text_input("Table name (a ds_ prefix is added)", "my_data")
        if c3.button("Preview", width="stretch"):
            ctx.pending_save = dict(prepare_save(s.df, name, writable[target]["engine"]), target=target)
    plan = ctx.pending_save
    if plan and plan["rows"] != len(s.df):
        ctx.pending_save = plan = None
        st.warning("The data changed after the preview, so please preview again.")
    if plan and plan.get("target") in writable:
        with st.container(border=True):
            ui.eyebrow("Review, then approve")
            ui.stat_cards([("Table", plan["table"], "will be created"), ("Rows", f"{plan['rows']:,}", "will be inserted"),
                           ("Columns", len(plan["columns"]), "with the types below")])
            st.table(pd.DataFrame(plan["columns"], columns=["column", "type"]))
            engine = writable[plan["target"]]["engine"]
            if plan["exists"]:
                st.error("That table already exists. Choose a new name and preview again.")
            elif st.button("Approve and save", type="primary", icon=":material/check_circle:"):
                # This button is the ONLY place that writes to a database; the AI model cannot press it.
                try:
                    res = commit_save(s.df, plan, engine, engine)
                    s.log.append(f"Saved {res['rows']} rows to table {res['table']} (approved by user)")
                    ctx.pending_save = None
                    st.success(f"Saved {res['rows']} rows to `{res['table']}`.")
                except ValueError as e:
                    st.error(str(e))
                except Exception:  # noqa: BLE001
                    st.error("The save failed. Check that this account is allowed to write a new table.")


def render():
    ctx = get_ctx()
    ui.page_header("Export", "Take your data with you. Nothing is written to a database until you approve.", "Export")
    s = ctx.session
    if s is None:
        ui.empty_state("No data yet", "Attach data on the Chat page.")
        return
    with st.container(border=True):
        ui.eyebrow("Download")
        c1, c2, c3 = st.columns(3)
        c1.download_button("CSV", s.df.to_csv(index=False), "data.csv", "text/csv", icon=":material/download:",
                           width="stretch")
        try:
            buf = io.BytesIO()
            s.df.to_excel(buf, index=False)
            c2.download_button("Excel", buf.getvalue(), "data.xlsx", icon=":material/download:", width="stretch")
        except ImportError:
            c2.caption("Install openpyxl for Excel export.")
        if c3.button("Save to Library", icon=":material/local_library:", width="stretch"):
            try:
                ss.lib.save_dataset(s.df, s.source, "exported")
                st.success("Saved to the Library.")
            except ValueError as e:
                st.error(str(e))
    _save_to_database(ctx, s)
