"""AI_Data_assistant: the entry point. Start it with:  python -m streamlit run streamlit_app.py

This file only builds the frame (theme, sidebar) and draws the page the user selected.
The pages live in ai_data_assistant/ui/pages/, the logic in ai_data_assistant/core, ai, engine and data.
"""
import streamlit as st

from ai_data_assistant.config import APP_NAME

st.set_page_config(page_title=APP_NAME, page_icon="📊", layout="wide", initial_sidebar_state="expanded")

from ai_data_assistant.ui import components, shell, state, theme  # noqa: E402 (must come after set_page_config)
from ai_data_assistant.ui.pages import api, chat, connections, data, explore, export, library, settings  # noqa: E402

PAGE_MODULES = [chat, library, connections, api, data, explore, export, settings]  # same order as config.PAGES

theme.inject()
state.init_state()
shell.sidebar()
PAGE_MODULES[state.ss.page].render()
components.footer()
