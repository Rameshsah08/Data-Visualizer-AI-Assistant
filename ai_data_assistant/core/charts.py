"""Charts: ONE place that builds every chart in the app (Altair, interactive).

Used by:
  - the Explore step (the user picks the chart type and columns with dropdowns)
  - the Ask step     (the AI calls the make_chart tool, which ends up here)

Supported chart types: bar, line, pie, histogram, scatter.
"""
import pandas as pd

CHART_TYPES = ["bar", "line", "pie", "histogram", "scatter"]
AGGS = ["mean", "sum", "count", "median", "max", "min"]
# Friendly spellings the AI (or user) might use -> our real chart type
ALIASES = {"pi": "pie", "pie chart": "pie", "bar chart": "bar", "bargraph": "bar", "bar graph": "bar",
           "hist": "histogram", "line chart": "line", "scatterplot": "scatter"}
MAX_POINTS = 5000  # Altair gets slow with more points than this in one scatter plot


def make_chart(df, chart_type, x, y=None, agg="mean", title=None, color=None):
    """Validate the request, then return an Altair chart. Raises ValueError with a plain message."""
    import altair as alt  # imported here so the rest of the app (and its tests) work without Altair installed
    chart_type = ALIASES.get(str(chart_type).lower().strip(), str(chart_type).lower().strip())
    if chart_type not in CHART_TYPES:
        raise ValueError("Chart type must be histogram, bar, pie, line or scatter.")
    for c in (x, y, color):
        if c and c not in df.columns:
            raise ValueError(f"Column '{c}' not found. Available: {list(df.columns)}")
    agg = agg if agg in AGGS else "mean"
    if y and (chart_type == "scatter" or agg != "count") and not pd.api.types.is_numeric_dtype(df[y]):
        raise ValueError(f"Column '{y}' is not numeric, so it cannot be averaged or summed.")

    if chart_type == "histogram":
        if not pd.api.types.is_numeric_dtype(df[x]):
            raise ValueError(f"A histogram needs a numeric column, and '{x}' is not numeric.")
        chart = alt.Chart(df[[x]].dropna()).mark_bar().encode(
            alt.X(f"{x}:Q", bin=alt.Bin(maxbins=25)), alt.Y("count()", title="Count"), tooltip=[alt.Tooltip("count()")])

    elif chart_type == "scatter":
        if not y:
            raise ValueError("A scatter chart needs both x and y.")
        cols = [c for c in dict.fromkeys([x, y, color]) if c]
        data = df[cols].dropna()
        if len(data) > MAX_POINTS:
            data = data.sample(MAX_POINTS, random_state=0)
        enc = dict(x=alt.X(f"{x}:Q"), y=alt.Y(f"{y}:Q"), tooltip=cols)
        if color:
            enc["color"] = alt.Color(f"{color}:N")
        chart = alt.Chart(data).mark_circle(size=60, opacity=0.7).encode(**enc).interactive()

    else:  # bar, line, pie: first group the data, then draw the groups
        grouped, value_col, value_title, is_date = _group(df, x, y, agg)
        xtype = "T" if is_date else "N"
        if chart_type == "pie":
            grouped = grouped.sort_values(value_col, ascending=False).head(8)  # a pie is unreadable with many slices
            chart = alt.Chart(grouped).mark_arc(innerRadius=50).encode(
                theta=alt.Theta(f"{value_col}:Q"), color=alt.Color(f"{x}:N"), tooltip=[x, value_col])
        elif chart_type == "line":
            chart = alt.Chart(grouped).mark_line(point=True).encode(
                x=alt.X(f"{x}:{xtype}"), y=alt.Y(f"{value_col}:Q", title=value_title),
                tooltip=[x, value_col]).interactive()
        else:  # bar
            if not is_date:
                grouped = grouped.sort_values(value_col, ascending=False).head(20)  # keep the 20 biggest bars
            chart = alt.Chart(grouped).mark_bar(cornerRadiusEnd=4).encode(
                x=alt.X(f"{x}:{xtype}", sort="-y"), y=alt.Y(f"{value_col}:Q", title=value_title),
                tooltip=[x, value_col])

    return chart.properties(title=title or f"{chart_type.title()} of {y or x}", height=360)


def _group(df, x, y, agg):
    """Group by x. Returns (table, value column name, axis title, x_is_date)."""
    d = df.dropna(subset=[x])
    is_date = pd.api.types.is_datetime64_any_dtype(d[x])
    if is_date:  # dates are grouped by month so a line has a readable number of points
        d = d.assign(**{x: d[x].dt.to_period("M").dt.to_timestamp()})
    if y and agg != "count":
        return d.groupby(x)[y].agg(agg).reset_index(), y, f"{agg} of {y}", is_date
    return d.groupby(x).size().reset_index(name="count"), "count", "count", is_date
