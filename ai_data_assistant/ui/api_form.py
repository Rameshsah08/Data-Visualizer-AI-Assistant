"""The API request builder, shared by the APIs page and the Integrations tab of the data picker.

Everything secret (keys, tokens, passwords) is typed into password boxes and kept only in the session's
SecretStore under names like "api:api_key". The request itself (spec) holds no secrets.
"""

import pandas as pd
import streamlit as st

from ai_data_assistant.data import api_client as ac
from ai_data_assistant.data.api_sources import ApiError
from ai_data_assistant.ui.state import attach, get_ctx, ss

BODY_TYPES = {"none": "No body", "json": "JSON", "form": "Form fields", "text": "Plain text", "graphql": "GraphQL"}

PRESETS = {
    "Blank request": {},
    "Open-Meteo weather (no key)": {
        "url": "https://api.open-meteo.com/v1/forecast?latitude=51.5&longitude=-0.12&hourly=temperature_2m",
        "name": "Open-Meteo forecast"},
    "Art Institute of Chicago (no key)": {
        "url": "https://api.artic.edu/api/v1/artworks?limit=100", "name": "Art Institute artworks",
        "pagination": {"type": "page", "param": "page", "size": 100, "size_param": "limit"}, "max_pages": 3},
    "GitHub repositories (optional token)": {
        "url": "https://api.github.com/users/octocat/repos", "name": "GitHub repos",
        "auth": {"type": "bearer", "scheme": "Bearer"}},
    "TMDB popular movies (bearer token)": {
        "url": "https://api.themoviedb.org/3/movie/popular", "name": "TMDB popular",
        "auth": {"type": "bearer", "scheme": "Bearer"}, "records_path": "results",
        "pagination": {"type": "page", "param": "page"}, "max_pages": 3},
}


def _kv_editor(label, items, key):
    df = pd.DataFrame([{"name": i.get("name", ""), "value": i.get("value", "")} for i in items] or
                      [{"name": "", "value": ""}])
    out = st.data_editor(df, num_rows="dynamic", hide_index=True, width="stretch", key=key,
                         column_config={"name": "Name", "value": "Value"})
    return [{"name": str(r["name"]).strip(), "value": "" if pd.isna(r["value"]) else str(r["value"])}
            for _, r in out.iterrows() if str(r["name"]).strip() and str(r["name"]) != "nan"]


def _auth_inputs(prefix, auth):
    ctx = get_ctx()
    kinds = list(ac.AUTH_TYPES)
    cur = auth.get("type", "none") if auth.get("type", "none") in kinds else "none"
    typ = st.selectbox("Authentication", kinds, index=kinds.index(cur), key=f"{prefix}_auth",
                       format_func=lambda k: ac.AUTH_TYPES[k]["label"])
    out = {"type": typ}
    for f in ac.AUTH_TYPES[typ]["fields"]:
        key = f"{prefix}_{typ}_{f['key']}"
        if f.get("secret"):
            val = st.text_input(f["label"], type="password", key=key)
            ctx.secrets.set(f"api:{f['key']}", val)
        elif f.get("choices"):
            dflt = auth.get(f["key"], f.get("default"))
            out[f["key"]] = st.selectbox(f["label"], f["choices"], index=f["choices"].index(dflt)
                                         if dflt in f["choices"] else 0, key=key)
        else:
            out[f["key"]] = st.text_input(f["label"], value=auth.get(f["key"], f.get("default", "")), key=key)
    if typ == "none":
        st.caption("Many public APIs need no sign-in.")
    else:
        st.caption("Keys, tokens and passwords stay in this browser session. They are never saved, shown or sent to the AI model.")
    return out


def _secret_items(prefix, spec_items, prefix_kind, label):
    """One optional secret header / query parameter: name in the spec, value in the SecretStore."""
    ctx = get_ctx()
    c1, c2 = st.columns(2)
    name = c1.text_input(f"Secret {label} name (optional)", key=f"{prefix}_s{prefix_kind}n",
                         value=next((i["name"] for i in spec_items if i.get("secret")), ""))
    val = c2.text_input(f"Secret {label} value", type="password", key=f"{prefix}_s{prefix_kind}v")
    if name.strip():
        ctx.secrets.set(f"{prefix_kind}:{name.strip()}", val)
        return [{"name": name.strip(), "secret": True}]
    return []


def build(prefix, base=None):
    """Draw the builder and return the spec the user has described."""
    base = ac.new_spec(**(base or {}))
    spec = {}
    preset = st.selectbox("Start from", list(PRESETS), key=f"{prefix}_preset")
    if ss.get(f"{prefix}_last_preset") != preset:
        ss[f"{prefix}_last_preset"] = preset
        for k in list(ss.keys()):
            if str(k).startswith(f"{prefix}_") and k not in (f"{prefix}_preset", f"{prefix}_last_preset"):
                del ss[k]
        base = ac.new_spec(**{**(base or {}), **PRESETS[preset]})
        ss[f"{prefix}_base"] = base
    base = ss.get(f"{prefix}_base", base)

    spec["name"] = st.text_input("Name for this data", value=base["name"], key=f"{prefix}_name")
    c1, c2 = st.columns([1, 5])
    spec["method"] = c1.selectbox("Method", ["GET", "POST"], index=["GET", "POST"].index(base["method"]), key=f"{prefix}_m")
    url = c2.text_input("API address (URL)", value=base["url"], placeholder="https://api.example.com/v1/items",
                        key=f"{prefix}_url")
    clean, moved = ac.split_url_secrets(url)
    spec["url"] = clean
    if moved:
        st.warning("Your URL contains " + ", ".join(f"'{n}'" for n, _ in moved) +
                   ". I will keep it out of the saved address and send it as a secret instead.")
    spec["allow_private"] = st.checkbox("This API is on my own computer or network", value=base["allow_private"],
                                        key=f"{prefix}_priv", help="Addresses like localhost are blocked unless you tick this.")

    t_auth, t_req, t_resp, t_page = st.tabs(["Authentication", "Request", "Response", "Paging"])
    with t_auth:
        spec["auth"] = _auth_inputs(prefix, base["auth"])
    with t_req:
        st.caption("Query parameters (added to the address) and extra headers.")
        spec["query"] = _kv_editor("Query", base["query"], f"{prefix}_q")
        spec["headers"] = _kv_editor("Headers", base["headers"], f"{prefix}_h")
        spec["query"] += _secret_items(prefix, base["query"], "query", "query parameter")
        spec["headers"] += _secret_items(prefix, base["headers"], "header", "header")
        for n, v in moved:  # secrets that were pasted into the URL
            get_ctx().secrets.set(f"query:{n}", v)
            spec["query"].append({"name": n, "secret": True})
        if spec["method"] == "POST":
            bt = st.selectbox("Body", list(BODY_TYPES), format_func=BODY_TYPES.get, key=f"{prefix}_bt",
                              index=list(BODY_TYPES).index(base["body_type"]))
            spec["body_type"] = bt
            if bt in ("json", "text", "graphql"):
                spec["body"] = st.text_area("GraphQL query" if bt == "graphql" else "Body", value=base["body"],
                                            height=140, key=f"{prefix}_body")
            if bt == "graphql":
                spec["graphql_variables"] = st.text_area("Variables (JSON, optional)", value=base["graphql_variables"],
                                                         key=f"{prefix}_gv", height=70)
            if bt == "form":
                spec["form"] = _kv_editor("Form", base["form"], f"{prefix}_f")
                spec["form"] += _secret_items(prefix, base["form"], "form", "form field")
        else:
            spec["body_type"] = "none"
    with t_resp:
        fmts = ac.RESPONSE_FORMATS
        spec["response_format"] = st.selectbox("Response format", fmts, key=f"{prefix}_fmt",
                                               index=fmts.index(base["response_format"]),
                                               help="Auto detects JSON, NDJSON, CSV, XML and HTML tables.")
        spec["records_path"] = st.text_input("Where the records are (optional)", value=base["records_path"],
                                             key=f"{prefix}_rp", placeholder="data.items   or   results[0].rows",
                                             help="Leave empty to find them automatically. For HTML tables, a table number (0, 1, ...).")
        c1, c2 = st.columns(2)
        spec["timeout"] = c1.number_input("Timeout (seconds)", 1, 120, int(base["timeout"]), key=f"{prefix}_to")
        spec["max_rows"] = c2.number_input("Maximum rows", 1, 500_000, int(base["max_rows"]), 500, key=f"{prefix}_mr")
    with t_page:
        pg0 = base["pagination"]
        types = list(ac.PAGINATION_TYPES)
        ptype = st.selectbox("How does the API split results into pages?", types, key=f"{prefix}_pt",
                             index=types.index(pg0.get("type", "none")), format_func=ac.PAGINATION_TYPES.get)
        pg = {"type": ptype}
        if ptype in ("page", "offset", "cursor"):
            pg["param"] = st.text_input("Parameter name", value=pg0.get("param", {"page": "page", "offset": "offset", "cursor": "cursor"}[ptype]),
                                        key=f"{prefix}_pp")
        if ptype in ("page", "offset"):
            c1, c2 = st.columns(2)
            pg["size"] = c1.text_input("Page size (optional)", value=str(pg0.get("size", "")), key=f"{prefix}_ps")
            pg["size_param"] = c2.text_input("Page size parameter (optional)", value=pg0.get("size_param", ""), key=f"{prefix}_psp")
        if ptype == "page":
            pg["start"] = st.text_input("First page number", value=str(pg0.get("start", "1")), key=f"{prefix}_pstart")
        if ptype == "cursor":
            pg["cursor_path"] = st.text_input("Where the next cursor is in the reply", value=pg0.get("cursor_path", ""),
                                              key=f"{prefix}_cp", placeholder="meta.next_cursor")
        if ptype == "next_url":
            pg["next_path"] = st.text_input("Where the next-page link is in the reply", value=pg0.get("next_path", ""),
                                            key=f"{prefix}_np", placeholder="links.next")
        spec["pagination"] = pg
        if ptype != "none":
            c1, c2 = st.columns(2)
            spec["max_pages"] = c1.number_input("Maximum pages", 1, 500, int(base["max_pages"]), key=f"{prefix}_mp")
            spec["delay"] = c2.number_input("Pause between pages (seconds)", 0.0, 10.0, float(base["delay"]), 0.1, key=f"{prefix}_dl")
    return spec


def secrets_for(spec):
    """Collect the secret values of this request from the session's SecretStore."""
    store = get_ctx().secrets
    out = {f: store.get(f"api:{f}") for f in ac.secret_fields(spec["auth"]["type"])}
    for section, kind in (("query", "query"), ("headers", "header"), ("form", "form")):
        for it in spec.get(section, []):
            if it.get("secret"):
                out[f"{kind}:{it['name']}"] = store.get(f"{kind}:{it['name']}")
    return {k: v for k, v in out.items() if v}


def actions(prefix, spec, can_save=True):
    """Test / Load / Save buttons. Loading attaches the data to the workspace."""
    secrets = secrets_for(spec)
    problem = ac.validate_spec(spec, secrets)
    if problem:
        st.info(problem)
    with st.expander("What will be sent (secrets hidden)"):
        st.json(ac.describe_request(spec, secrets))
    c1, c2, c3 = st.columns(3)
    test = c1.button("Test (first page)", key=f"{prefix}_test", width="stretch", disabled=bool(problem))
    load = c2.button("Load as data", key=f"{prefix}_load", type="primary", width="stretch", disabled=bool(problem))
    save = can_save and c3.button("Save this API", key=f"{prefix}_save", width="stretch",
                                  help="Saves the address and settings, never keys, tokens or passwords.")
    if save:
        try:
            ss.apibook.save(spec)
            st.success("Saved. Enter the secrets again when you reuse it.")
        except ValueError as e:
            st.error(str(e))
    if test or load:
        try:
            with st.spinner("Contacting the API..."):
                df, info = ac.fetch(spec, secrets, max_rows=200 if test else None, max_pages=1 if test else None)
        except ApiError as e:  # these messages never contain a secret
            st.error(str(e))
            return
        except Exception:  # noqa: BLE001
            st.error("I could not read that data. Check the address and settings.")
            return
        if test:
            st.success(f"It works: {len(df):,} rows × {df.shape[1]} columns from the first page ({info['format'] or 'detected'}).")
            st.dataframe(df.head(20), width="stretch", hide_index=True)
        else:
            if info["truncated"]:
                st.toast("Stopped at the row or page limit.", icon="ℹ️")
            attach(df, {"name": f"{info['name']} ({info['rows']:,} rows, {info['pages']} page(s))"})
            st.toast(f"Loaded {info['name']}", icon="✅")
            st.rerun()
