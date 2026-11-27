"""Connections: databases and warehouses. Passwords stay in session memory; only host/user/database names are saved."""
import streamlit as st

from ai_data_assistant.config import CHAT_PAGE
from ai_data_assistant.connectors.engines import build_engine, friendly_error, list_tables
from ai_data_assistant.connectors.registry import CONNECTORS, secret_keys
from ai_data_assistant.ui import components as ui
from ai_data_assistant.ui.shell import goto
from ai_data_assistant.ui.state import get_ctx, ss


def _secret_name(conn_name, key):
    return f"{conn_name}:{key}"


def _connect(name, kind, params):
    """Test the login and keep the engine in this session. Secrets go to the SecretStore only."""
    ctx = get_ctx()
    for key in secret_keys(kind):
        if params.get(key):
            ctx.secrets.set(_secret_name(name, key), params[key])
    engine, problem = build_engine(kind, params, ctx.secrets)
    if problem:
        return problem
    ss.connections[name] = {"kind": kind, "engine": engine}
    ss.tables.pop(name, None)
    return None


def _disconnect(name):
    conn = ss.connections.pop(name, None)
    if conn:
        conn["engine"].dispose()
        for key in secret_keys(conn["kind"]):
            get_ctx().secrets.clear(_secret_name(name, key))  # the password is forgotten, not just hidden
    ss.tables.pop(name, None)


def _field_inputs(kind, prefix, saved=None):
    saved = saved or {}
    params = {}
    for f in CONNECTORS[kind]["fields"]:
        key = f"{prefix}_{kind}_{f['key']}"
        if f.get("file"):
            up = st.file_uploader(f["label"], type=["json"], key=key)
            params[f["key"]] = up.getvalue().decode("utf-8", "ignore") if up else ""
        elif f.get("secret"):
            params[f["key"]] = st.text_input(f["label"], type="password", key=key)
        else:
            params[f["key"]] = st.text_input(f["label"], value=saved.get(f["key"], f.get("default", "")), key=key)
    return params


def _active():
    if not ss.connections:
        return
    ui.eyebrow("Connected now")
    for name, conn in list(ss.connections.items()):
        with st.container(border=True):
            a, b, c = st.columns([4, 2, 2], vertical_alignment="center")
            a.markdown(f"**{name}**  \n{ui.chip(CONNECTORS[conn['kind']]['label'], 'ok')}", unsafe_allow_html=True)
            if b.button("Browse tables", key=f"br_{name}", width="stretch"):
                ss.browse = name
            if c.button("Disconnect", key=f"dc_{name}", width="stretch"):
                _disconnect(name)
                st.rerun()
            if ss.get("browse") == name:
                try:
                    tables = ss.tables.get(name) or list_tables(conn["engine"], conn["kind"])
                    ss.tables[name] = tables
                except Exception as e:  # noqa: BLE001
                    st.error(friendly_error(conn["kind"], e, get_ctx().secrets))
                    continue
                st.caption(f"{len(tables)} tables. Open the Chat page and use Change data → Databases to load one.")
                st.dataframe([{"table": t["label"]} for t in tables], hide_index=True, width="stretch", height=200)


def _saved():
    entries = [e for e in ss.book.list() if e["name"] not in ss.connections]
    if not entries:
        return
    ui.eyebrow("Saved connections")
    for e in entries:
        with st.container(border=True):
            st.markdown(f"**{e['name']}** · {CONNECTORS[e['kind']]['label']}")
            st.caption("Passwords are never saved. Enter them again to reconnect.")
            params = _field_inputs(e["kind"], f"re_{e['name']}", e["params"])
            c1, c2 = st.columns(2)
            if c1.button("Connect", key=f"rc_{e['name']}", type="primary", width="stretch"):
                with st.spinner("Connecting..."):
                    problem = _connect(e["name"], e["kind"], params)
                st.error(problem) if problem else st.rerun()
            if c2.button("Remove", key=f"rm_{e['name']}", width="stretch"):
                ss.book.remove(e["name"])
                st.rerun()


def _add():
    ui.eyebrow("Add a connection")
    groups = {}
    for kind, spec in CONNECTORS.items():
        groups.setdefault(spec["group"], []).append(kind)
    with st.container(border=True):
        kind = st.selectbox("Type", [k for ks in groups.values() for k in ks],
                            format_func=lambda k: f"{CONNECTORS[k]['group']} · {CONNECTORS[k]['label']}")
        with st.form("add_conn", border=False):
            name = st.text_input("Connection name", value=CONNECTORS[kind]["label"])
            params = _field_inputs(kind, "new")
            remember = st.checkbox("Remember these details (never the password)", value=True)
            go = st.form_submit_button("Connect", type="primary")
        if go:
            with st.spinner("Connecting..."):
                problem = _connect(name.strip() or kind, kind, params)
            if problem:
                st.error(problem)
            else:
                if remember:
                    ss.book.save(name.strip() or kind, kind, params)
                st.success("Connected. The tables are ready to load.")
                st.rerun()
        st.caption("Use a dedicated account that can only read the data you need. "
                   "Credentials stay in this browser session and are never sent to the AI model.")


def render():
    ui.page_header("Connections", "Connect databases and warehouses. The assistant reads tables into pandas.",
                   "Connections")
    _active()
    _saved()
    _add()
    if ss.connections and st.button("Go to chat", icon=":material/chat_bubble:"):
        goto(CHAT_PAGE)
