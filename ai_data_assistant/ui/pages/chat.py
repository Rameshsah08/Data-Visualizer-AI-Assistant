"""Chat: the main workspace. Ask questions, get answers with charts and the Python code, clean data in the same thread."""
import time

import streamlit as st

from ai_data_assistant.ai.cleaner import clean
from ai_data_assistant.ai.llm_agent import MODEL, check_ollama
from ai_data_assistant.ai.story import ask
from ai_data_assistant.config import APP_NAME, TAGLINE
from ai_data_assistant.data.files import SUPPORTED, read_upload
from ai_data_assistant.ui import data_sources
from ai_data_assistant.ui.messages import render_message
from ai_data_assistant.ui.state import attach, get_ctx, persist, ss

SUGGESTIONS = ["Calculate total sales by region and draw a bar chart", "What is the trend in sales over time?",
               "Which category has the lowest profit?", "Show the average profit by category as a pie chart"]
CLEAN_EXAMPLES = ["Remove duplicate rows", "Fill missing values in profit with the median",
                  "Change order_date to a date type", "Remove rows where sales is below 0"]


def _chat_input():
    """The message box with a paperclip for files. Older Streamlit versions only get plain text."""
    placeholder = "Ask about your data..." if ss.mode == "Analyze" else "Tell me what to clean or change..."
    try:
        value = st.chat_input(placeholder, accept_file=True, file_type=SUPPORTED)
    except TypeError:
        value = st.chat_input(placeholder)
    if value is None:
        return None, []
    if isinstance(value, str):
        return value, []
    return (getattr(value, "text", "") or "").strip(), list(getattr(value, "files", []) or [])


def _error_card(text):
    return {"summary": "", "answer": text, "report": {"total_numbers": 0}, "retries": 0,
            "charts": [], "code": [], "table": None, "log": []}


def _run(ctx, text):
    """Send one message to the assistant in the chosen mode and store the reply."""
    ss.chat["messages"].append({"role": "user", "text": text, "time": time.time()})
    try:
        if ss.mode == "Analyze":
            card = ask(ctx, ss.history, text)
            ss.chat["messages"].append({"role": "assistant", "kind": "ask", "card": card, "time": time.time()})
        else:
            result = clean(ctx, ss.clean_hist, text)
            ss.chat["messages"].append({"role": "assistant", "kind": "clean", "result": result, "time": time.time()})
    except RuntimeError as e:  # e.g. the secret-leak safety check blocked the request
        ss.chat["messages"].append({"role": "assistant", "kind": "ask", "card": _error_card(str(e)),
                                    "time": time.time()})
    persist()


def _welcome(ctx):
    st.markdown(f'<div class="welcome"><h1>What would you like to know?</h1><p>{TAGLINE}</p></div>',
                unsafe_allow_html=True)
    if ctx.session is None:
        with st.container(border=True):
            st.markdown("**Start by adding data**")
            data_sources.picker("welcome")
        return None
    examples = SUGGESTIONS if ss.mode == "Analyze" else CLEAN_EXAMPLES
    cols = st.columns(2)
    for i, text in enumerate(examples):
        if cols[i % 2].button(text, key=f"sg{i}", width="stretch", icon=":material/north_east:"):
            return text
    return None


def render():
    ctx = get_ctx()
    if ss.llm_msg:
        st.error(ss.llm_msg)
        if st.button("Check the model again"):
            ss.llm_msg = check_ollama()
            st.rerun()

    # Data bar: what the chat is working on, plus a way to change it
    bar1, bar2, bar3 = st.columns([5, 2, 2], vertical_alignment="center")
    if ctx.session is not None:
        rows, cols = ctx.session.df.shape
        bar1.markdown(f'<span class="databadge">📎 {ctx.session.source} · {rows:,} × {cols}</span>',
                      unsafe_allow_html=True)
    else:
        bar1.caption("No data attached yet")
    ss.mode = bar2.radio("Mode", ["Analyze", "Clean"], horizontal=True, label_visibility="collapsed",
                         index=0 if ss.mode == "Analyze" else 1, disabled=ctx.session is None,
                         help="Analyze: ask questions. Clean: change the data (every change is logged and can be undone).")
    with bar3.popover("Change data", icon=":material/attach_file:", width="stretch"):
        data_sources.picker("bar")

    clicked = None
    if not ss.chat["messages"] or all(m.get("kind") == "note" for m in ss.chat["messages"]):
        clicked = _welcome(ctx)
    show_evidence = True
    for m in ss.chat["messages"]:
        render_message(m, show_evidence)

    if ctx.session is not None and ss.mode == "Clean" and ctx.session.history:
        if st.button("Undo last change", icon=":material/undo:"):
            s = ctx.session
            before = (len(s.df), len(s.df.columns))
            s.undo_last()
            ss.chat["messages"].append({"role": "assistant", "kind": "clean", "time": time.time(), "result": {
                "reply": "Done. I undid the last change.", "changes": [s.log[-1]], "rows_before": before[0],
                "rows_after": len(s.df), "cols_before": before[1], "cols_after": len(s.df.columns)}})
            persist()
            st.rerun()

    text, files = _chat_input()
    text = clicked or text
    for f in files:  # a file dropped on the paperclip becomes the data of this chat
        try:
            attach(read_upload(f.name, f.getvalue()), {"name": f"the file {f.name}"})
        except ValueError as e:
            st.error(str(e))
    if files and not text:
        st.rerun()
    if text:
        if ctx.session is None:
            st.warning("Add some data first (use the paperclip, or pick a source above).")
        else:
            with st.spinner(f"Working... (model {MODEL}; a small local model can take a while)"):
                _run(ctx, text)
            st.rerun()
