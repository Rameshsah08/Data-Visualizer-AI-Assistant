"""Draw chat messages: your questions, answer cards (with chart, badge and Python code), cleaning results, notes."""
import streamlit as st

from ai_data_assistant.ui import components as ui


def story_card(card, show_evidence=True):
    """One answer: what the data is, the AI's text, charts, the 'numbers verified' badge, the Python code."""
    if card.get("summary"):
        ui.eyebrow("What this data is")
        st.markdown(card["summary"])
        ui.eyebrow("Answer")
    st.markdown(card["answer"])
    for png in card.get("charts", []):  # matplotlib charts, drawn by Python code (PNG images)
        st.image(png)

    r = card.get("report") or {}
    if r.get("total_numbers"):
        ok = r.get("verified") == r["total_numbers"]
        text = f"{r.get('verified', 0)} of {r['total_numbers']} numbers verified"
        if card.get("retries"):
            text += f" (after {card['retries']} rewrite{'s' if card['retries'] > 1 else ''})"
        st.markdown(ui.chip(text, "ok" if ok else "warn"), unsafe_allow_html=True)
        for m in r.get("mismatched", []):
            st.caption(f"Does not match the evidence: {m['sentence']}")
        for s in r.get("untagged", []):
            st.caption(f"Number without an evidence tag: {s}")

    if show_evidence and (card.get("code") or card.get("table") is not None):
        with st.expander("Evidence and Python code"):
            for code in card.get("code", []):
                st.caption("Python code that produced this answer")
                st.code(code, language="python")
            if card.get("table") is not None:
                st.caption("Result table")
                st.dataframe(card["table"])
            st.caption("Cleaning steps so far: " + ("; ".join(card.get("log", [])) or "none"))


def clean_result(r):
    """A cleaning reply plus the REAL list of changes (read from the change log, not from the model)."""
    st.markdown(r["reply"])
    if r["changes"]:
        st.markdown("**What changed**")
        for line in r["changes"]:
            st.markdown(f"- {line}")
        st.caption(f"Rows: {r['rows_before']} → {r['rows_after']}  ·  Columns: {r['cols_before']} → {r['cols_after']}")
    else:
        st.caption("No changes were made to your data.")


def render_message(m, show_evidence=True):
    """Draw one stored message of any kind."""
    if m["role"] == "user":
        with st.chat_message("user"):
            st.write(m["text"])
        return
    kind = m.get("kind", "ask")
    if kind == "note":
        st.caption(m["text"])
        return
    with st.chat_message("assistant"):
        if kind == "clean":
            clean_result(m["result"])
        else:
            story_card(m["card"], show_evidence)
