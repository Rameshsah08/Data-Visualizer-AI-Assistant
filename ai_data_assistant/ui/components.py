"""Small reusable pieces of the interface: logo, page header, stat tiles, chips, empty state, footer.

All text passed in here is written by us (never typed by the user), so the HTML is safe to render.
"""
import html

import streamlit as st

from ai_data_assistant.config import APP_NAME

LOGO = ('<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2.4" '
        'stroke-linecap="round" stroke-linejoin="round"><path d="M4 20V10"/><path d="M10 20V4"/>'
        '<path d="M16 20v-7"/><path d="M22 20H2"/></svg>')


def brand():
    """Logo and product name (top of the sidebar)."""
    st.markdown(f'<div class="brand"><div class="brand-mark">{LOGO}</div><div>'
                f'<div class="brand-name">{APP_NAME}</div><div class="brand-sub">Local AI data analyst</div></div></div>',
                unsafe_allow_html=True)


def page_header(title, subtitle, crumb):
    """Breadcrumb, big title and one line of explanation."""
    st.markdown(f'<div class="page-head"><div class="crumb">{APP_NAME} &nbsp;/&nbsp; {html.escape(crumb)}</div>'
                f'<h1>{html.escape(title)}</h1><p>{html.escape(subtitle)}</p></div>', unsafe_allow_html=True)


def stat_cards(items):
    """A row of tiles. items = [(label, value, hint), ...]. Values are shown as text."""
    tiles = "".join(f'<div class="stat"><div class="stat-label">{html.escape(str(l))}</div>'
                    f'<div class="stat-value">{html.escape(str(v))}</div>'
                    f'<div class="stat-hint">{html.escape(str(h))}</div></div>' for l, v, h in items)
    st.markdown(f'<div class="stat-grid">{tiles}</div>', unsafe_allow_html=True)


def chip(text, kind="info"):
    """HTML for a small coloured label. kind: ok, warn, bad or info."""
    return f'<span class="chip {kind}">{html.escape(str(text))}</span>'


def eyebrow(text):
    """Small uppercase section label."""
    st.markdown(f'<div class="eyebrow">{html.escape(text)}</div>', unsafe_allow_html=True)


def empty_state(title, text):
    """A friendly 'nothing here yet' message."""
    st.markdown(f'<div class="empty"><b>{html.escape(title)}</b>{html.escape(text)}</div>', unsafe_allow_html=True)


def footer():
    """Small footer under every page."""
    st.markdown(f'<div class="app-foot">{APP_NAME} · runs on your own computer · '
                f'your passwords never reach the AI model</div>', unsafe_allow_html=True)
