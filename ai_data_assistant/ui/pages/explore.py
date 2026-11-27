"""Explore: a live dashboard. Every control redraws the charts instantly (no AI involved)."""
import streamlit as st

from ai_data_assistant.core.charts import AGGS, make_chart
from ai_data_assistant.core.insights import find_insights, pick_columns
from ai_data_assistant.core.session import text_columns
from ai_data_assistant.ui import components as ui
from ai_data_assistant.ui.state import get_ctx


def _filters(df, cats, dates):
    """Optional filters. Returns the filtered DataFrame (the real data is never changed)."""
    out = df
    with st.expander("Filters (apply to this dashboard only)"):
        f1, f2 = st.columns(2)
        if cats:
            col = f1.selectbox("Filter by", ["(none)"] + cats)
            if col != "(none)":
                values = sorted(df[col].dropna().unique().tolist())
                keep = f1.multiselect("Keep values", values, default=values)
                out = out[out[col].isin(keep)]
        if dates:
            dc = dates[0]
            lo, hi = df[dc].min().date(), df[dc].max().date()
            if lo < hi:
                a, b = f2.slider(f"{dc} range", lo, hi, (lo, hi))
                out = out[(out[dc].dt.date >= a) & (out[dc].dt.date <= b)]
    return out


def _auto_tab(fdf, measure, auto_group, dates):
    """Facts found by code (left) and ready-made charts (right)."""
    try:
        insights = find_insights(fdf, measure=measure, group=auto_group)
    except ValueError as e:
        insights = []
        st.info(str(e))
    c1, c2 = st.columns([2, 3], gap="large")
    with c1:
        ui.eyebrow("What the code found")
        for kind, summary, _ in insights:
            st.markdown(f'<div class="insight">{ui.chip(kind.replace("_", " "))}<br>{summary}</div>', unsafe_allow_html=True)
        if not insights:
            st.caption("No insights available for these filters.")
    with c2:
        if dates:
            st.altair_chart(make_chart(fdf, "line", dates[0], measure, "sum", f"{measure} over time"), width="stretch")
        if auto_group:
            st.altair_chart(make_chart(fdf, "bar", auto_group, measure, "sum", f"Total {measure} by {auto_group}"),
                            width="stretch")
        if not dates and not auto_group:
            st.altair_chart(make_chart(fdf, "histogram", measure, title=f"Distribution of {measure}"), width="stretch")


def _builder_tab(df, fdf, nums, cats, dates, measure):
    """The user picks chart type, columns and aggregate with dropdowns."""
    c1, c2, c3, c4 = st.columns(4)
    kind = c1.selectbox("Chart type", ["bar", "line", "pie", "histogram", "scatter"], format_func=str.title)
    if kind in ("histogram", "scatter"):
        x_options = nums
    else:  # grouping charts: categories, dates, or numbers with only a few distinct values
        x_options = cats + dates + [c for c in nums if df[c].nunique() <= 30]
    if not x_options:
        st.info("No suitable column for this chart type.")
        return
    x = c2.selectbox("X column" if kind in ("histogram", "scatter") else "X (group by)", x_options)
    y, agg, color = None, "count", None
    if kind == "scatter":
        y = c3.selectbox("Y column", [c for c in nums if c != x] or nums)
        pick = c4.selectbox("Colour by", ["(none)"] + cats)
        color = None if pick == "(none)" else pick
    elif kind != "histogram":
        y = c3.selectbox("Measure", nums, index=nums.index(measure))
        agg = c4.selectbox("Aggregate", AGGS)
    try:
        st.altair_chart(make_chart(fdf, kind, x, y, agg, color=color), width="stretch")
    except ValueError as e:  # plain-English reason from make_chart
        st.error(str(e))


def render():
    ctx = get_ctx()
    ui.page_header("Explore your data", "A live dashboard. Change any control and the charts update instantly.", "Explore")
    if ctx.session is None:
        ui.empty_state("No data yet", "Attach data on the Chat page.")
        return
    df = ctx.session.df

    nums = list(df.select_dtypes(include="number").columns)
    cats = [c for c in text_columns(df) if df[c].nunique() <= 50]
    dates = list(df.select_dtypes(include="datetime").columns)
    if not nums:
        st.warning("This data has no numeric column, so there is nothing to chart yet. Ask questions on the Chat page.")
        return

    auto_measure, auto_group, _ = pick_columns(df)
    fdf = _filters(df, cats, dates)
    if fdf.empty:
        st.warning("The filters remove every row.")
        return

    measure = st.selectbox("Main measure", nums, index=nums.index(auto_measure) if auto_measure in nums else 0)
    k = fdf[measure]
    ui.stat_cards([("Rows shown", f"{len(fdf):,}", f"of {len(df):,}"), (f"Total {measure}", f"{k.sum():,.2f}", "sum"),
                   (f"Average {measure}", f"{k.mean():,.2f}", "mean"), (f"Max {measure}", f"{k.max():,.2f}", "highest value")])
    tab_auto, tab_build = st.tabs(["Auto insights", "Chart builder"])
    with tab_auto, st.container(border=True):
        _auto_tab(fdf, measure, auto_group, dates)
    with tab_build, st.container(border=True):
        _builder_tab(df, fdf, nums, cats, dates, measure)
