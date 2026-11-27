"""Settings: model status, custom instructions, Library location and clearing history."""
import streamlit as st

from ai_data_assistant.ai.llm_agent import MODEL, check_ollama
from ai_data_assistant.ui import components as ui
from ai_data_assistant.ui.state import blank_chat, get_ctx, ss


def render():
    ctx = get_ctx()
    ui.page_header("Settings", "Model, instructions and where your history is kept.", "Settings")
    with st.container(border=True):
        ui.eyebrow("AI model")
        st.markdown(f"Model: `{MODEL}` (runs on your computer through Ollama)")
        st.markdown(ui.chip("offline" if ss.llm_msg else "ready", "bad" if ss.llm_msg else "ok"), unsafe_allow_html=True)
        if ss.llm_msg:
            st.caption(ss.llm_msg)
        if st.button("Check again"):
            ss.llm_msg = check_ollama()
            st.rerun()
    with st.container(border=True):
        ui.eyebrow("Custom instructions")
        text = st.text_area("Rules for every answer (max 500 characters)", ctx.instructions, max_chars=500,
                            placeholder="e.g. Use British spelling. Show money with a £ sign.")
        st.caption("Do not put passwords or keys here. They are saved as plain text in your Library.")
        if st.button("Save instructions", type="primary"):
            ctx.instructions = text
            ss.lib.save_settings({**ss.lib.load_settings(), "instructions": text})
            st.success("Saved.")
    with st.container(border=True):
        ui.eyebrow("Library")
        st.markdown(f"Location: `{ss.lib.root}`")
        st.caption(f"{len(ss.lib.list_chats())} chats · {len(ss.lib.list_datasets())} datasets · "
                   f"{ss.lib.disk_usage_mb()} MB")
        confirm = st.checkbox("I understand this deletes all chats, charts and dataset snapshots")
        if st.button("Clear history", disabled=not confirm, icon=":material/delete_forever:"):
            ss.lib.clear_history()
            ss.chat = blank_chat()
            ss.history, ss.clean_hist = [], []
            st.success("History cleared. Settings and saved connection names were kept.")
            st.rerun()
