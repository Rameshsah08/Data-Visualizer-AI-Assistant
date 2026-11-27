"""The app frame: sidebar (New chat, navigation, recent chats, status) and page switching."""
import streamlit as st

from ai_data_assistant.config import APP_NAME, CHAT_PAGE, PAGES
from ai_data_assistant.ui import components as ui
from ai_data_assistant.ui.state import get_ctx, new_chat, open_chat, ss


def goto(index):
    """Open page `index` and redraw."""
    ss.page = index
    st.rerun()


def _status_row(label, text, state):
    return (f'<div class="status-row"><span><span class="dot {state}"></span>{label}</span>'
            f'<span style="color:#94A3B8">{text}</span></div>')


def sidebar():
    """Logo, New chat button, navigation, recent chats and a live status panel."""
    ctx = get_ctx()
    with st.sidebar:
        ui.brand()
        if st.button("New chat", key="new_chat", icon=":material/add:", type="primary", width="stretch"):
            new_chat()
            goto(CHAT_PAGE)

        st.markdown('<div class="nav-label">WORKSPACE</div>', unsafe_allow_html=True)
        for i, (key, label, icon) in enumerate(PAGES):
            if st.button(label, key=f"nav_{key}", icon=f":material/{icon}:", width="stretch",
                         type="secondary" if i != ss.page else "tertiary"):
                goto(i)

        recent = ss.lib.list_chats()[:6]
        if recent:
            st.markdown('<div class="nav-label">RECENT CHATS</div>', unsafe_allow_html=True)
            for c in recent:
                label = ("📌 " if c["pinned"] else "") + c["title"]
                if st.button(label[:34], key=f"recent_{c['id']}", width="stretch", help=c["title"]):
                    if open_chat(c["id"]):
                        goto(CHAT_PAGE)

        st.markdown('<div class="nav-label">STATUS</div>', unsafe_allow_html=True)
        n = len(ss.connections)
        db = _status_row("Connections", f"{n} active" if n else "none", "on" if n else "off")
        if ctx.session is not None:
            rows, cols = ctx.session.df.shape
            data = _status_row("Data", f"{rows:,} × {cols}", "on")
        else:
            data = _status_row("Data", "none loaded", "off")
        model = _status_row("AI model", "offline" if ss.llm_msg else "ready", "off" if ss.llm_msg else "on")
        st.markdown(db + data + model, unsafe_allow_html=True)
        st.markdown(f'<div class="side-foot">{APP_NAME}<br>Python · pandas · matplotlib<br>'
                    f'Local model via Ollama</div>', unsafe_allow_html=True)
