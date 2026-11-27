"""Library: everything you did, kept on your computer. Chats, datasets, charts and Python snippets."""
import datetime as dt

import streamlit as st

from ai_data_assistant.config import CHAT_PAGE
from ai_data_assistant.ui import components as ui
from ai_data_assistant.ui.shell import goto
from ai_data_assistant.ui.state import attach, get_ctx, ss, open_chat


def _when(ts):
    return dt.datetime.fromtimestamp(ts).strftime("%d %b %Y, %H:%M") if ts else ""


def _chats_tab(query):
    chats = ss.lib.list_chats(query)
    if not chats:
        ui.empty_state("No chats yet" if not query else "No match", "Your conversations are saved here automatically.")
        return
    for c in chats:
        with st.container(border=True):
            a, b = st.columns([5, 3], vertical_alignment="center")
            a.markdown(f"**{'📌 ' if c['pinned'] else ''}{c['title']}**")
            a.caption(f"{_when(c['updated'])} · {c['messages']} messages" +
                      (f" · {c['dataset_name']}" if c["dataset_name"] else ""))
            b1, b2, b3, b4 = b.columns(4)
            if b1.button("", key=f"open_{c['id']}", icon=":material/open_in_new:", help="Open", width="stretch"):
                if open_chat(c["id"]):
                    goto(CHAT_PAGE)
            if b2.button("", key=f"pin_{c['id']}", icon=":material/push_pin:", width="stretch",
                         help="Unpin" if c["pinned"] else "Pin"):
                ss.lib.pin_chat(c["id"], not c["pinned"])
                st.rerun()
            with b3.popover("", icon=":material/edit:", width="stretch"):
                new = st.text_input("Title", c["title"], key=f"rn_{c['id']}")
                if st.button("Rename", key=f"rnb_{c['id']}"):
                    ss.lib.rename_chat(c["id"], new)
                    st.rerun()
            with b4.popover("", icon=":material/more_horiz:", width="stretch"):
                st.download_button("Export Markdown", ss.lib.export_markdown(c["id"]), f"{c['title'][:40]}.md",
                                   key=f"md_{c['id']}", icon=":material/download:")
                if st.button("Delete chat", key=f"del_{c['id']}", icon=":material/delete:"):
                    ss.lib.delete_chat(c["id"])
                    if ss.chat.get("id") == c["id"]:
                        ss.chat["id"] = None
                        ss.chat["messages"] = []
                    st.rerun()


def _datasets_tab():
    items = ss.lib.list_datasets()
    if not items:
        ui.empty_state("No saved datasets", "Data you work on in a chat is saved here as a snapshot.")
        return
    for d in items:
        with st.container(border=True):
            a, b, c = st.columns([5, 1, 1], vertical_alignment="center")
            a.markdown(f"**{d['name']}**")
            a.caption(f"{d['rows']:,} rows × {d['columns']} columns · saved {_when(d['saved'])}")
            if b.button("Use", key=f"use_{d['id']}", type="primary", width="stretch"):
                try:
                    df, meta = ss.lib.load_dataset(d["id"])
                    attach(df, {"name": meta["name"]})
                    goto(CHAT_PAGE)
                except ValueError as e:
                    st.error(str(e))
            if c.button("", key=f"dd_{d['id']}", icon=":material/delete:", help="Delete", width="stretch"):
                ss.lib.delete_dataset(d["id"])
                st.rerun()


def _charts_tab():
    charts = ss.lib.list_charts()
    if not charts:
        ui.empty_state("No charts yet", "Every chart an answer draws is kept here.")
        return
    cols = st.columns(3)
    for i, ch in enumerate(charts):
        with cols[i % 3], st.container(border=True):
            st.image(ch["path"])
            st.caption(f"{ch['chat_title']} · {_when(ch['created'])}")
            with open(ch["path"], "rb") as f:
                st.download_button("Download", f.read(), f"chart_{i + 1}.png", "image/png", key=f"dl_{i}",
                                   icon=":material/download:")


def _code_tab():
    snippets = ss.lib.list_code()
    ctx = get_ctx()
    if not snippets:
        ui.empty_state("No code yet", "The Python behind each answer is kept here so you can reuse it.")
        return
    for i, s in enumerate(snippets[:60]):
        with st.expander(f"{s['question'][:80] or 'Python snippet'} · {s['chat_title'][:30]}"):
            st.code(s["code"], language="python")
            if st.button("Run on the current data", key=f"rerun_{i}", disabled=ctx.session is None,
                         icon=":material/play_arrow:"):
                out = ctx.call_tool("run_python", {"code": s["code"]})
                if "error" in out:
                    st.error(out["error"])
                else:
                    for png in ctx.figures[-out.get("charts_created", 0):] if out.get("charts_created") else []:
                        st.image(png)
                    if ctx.last_table is not None:
                        st.dataframe(ctx.last_table)
                    elif out.get("result"):
                        st.write(out["result"])


def render():
    ui.page_header("Library", "Your chats, datasets, charts and code. Stored on this computer.", "Library")
    query = st.text_input("Search", placeholder="Search chats...", label_visibility="collapsed",
                          icon=":material/search:")
    t1, t2, t3, t4 = st.tabs(["Chats", "Datasets", "Charts", "Code"])
    with t1:
        _chats_tab(query)
    with t2:
        _datasets_tab()
    with t3:
        _charts_tab()
    with t4:
        _code_tab()
