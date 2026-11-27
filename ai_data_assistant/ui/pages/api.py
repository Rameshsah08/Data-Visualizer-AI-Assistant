"""APIs: fetch data from any web API (keys, tokens, OAuth, username/password, paging) and load it as a table."""
import streamlit as st

from ai_data_assistant.config import CHAT_PAGE
from ai_data_assistant.data import api_client as ac
from ai_data_assistant.ui import api_form
from ai_data_assistant.ui import components as ui
from ai_data_assistant.ui.shell import goto
from ai_data_assistant.ui.state import get_ctx, ss


def _saved():
    entries = ss.apibook.list()
    if not entries:
        return
    ui.eyebrow("Saved APIs")
    for e in entries:
        with st.container(border=True):
            a, b, c = st.columns([5, 2, 2], vertical_alignment="center")
            a.markdown(f"**{e['name']}**  \n{ui.chip(ac.AUTH_TYPES.get(e['auth']['type'], {'label': '?'})['label'])} "
                       f"`{ac.safe_label(e['url'])}`", unsafe_allow_html=True)
            if b.button("Use", key=f"use_{e['name']}", width="stretch"):
                ss.api_base = e
                for k in [k for k in ss.keys() if str(k).startswith("apipage_")]:
                    del ss[k]
                ss["apipage_last_preset"] = "Blank request"
                ss["apipage_base"] = ac.new_spec(**e)
                st.rerun()
            if c.button("Remove", key=f"rmapi_{e['name']}", width="stretch"):
                ss.apibook.remove(e["name"])
                st.rerun()


def render():
    ui.page_header("APIs", "Fetch data from any web API: keys, tokens, OAuth, username and password, paging.", "APIs")
    _saved()
    ui.eyebrow("Build a request")
    with st.container(border=True):
        spec = api_form.build("apipage")
        api_form.actions("apipage", spec)
    st.caption("Only reading is supported (GET and POST). Not supported: browser-based OAuth sign-in (paste the access token), "
               "AWS request signing and client certificates. Credentials stay in this session and never reach the AI model.")
    if get_ctx().session is not None and st.button("Go to chat", icon=":material/chat_bubble:"):
        goto(CHAT_PAGE)
