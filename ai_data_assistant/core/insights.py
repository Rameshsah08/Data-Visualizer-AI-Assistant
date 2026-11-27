"""Insights: CODE (not the AI) finds facts in the data.

Each insight is a tuple (kind, summary sentence, {numbers}). The numbers are stored as evidence so the
verifier can check any sentence the AI writes about them. Kinds: overview, top_group, bottom_group,
share, trend, correlation, outliers.
"""
import pandas as pd

from ai_data_assistant.core.session import text_columns

PREFERRED = ("sales", "revenue", "amount", "price", "profit", "total", "popularity", "vote_average", "count")


def _numeric_candidates(df):
    """Numeric columns worth analysing (skips ids and columns with one value)."""
    out = []
    for c in df.select_dtypes(include="number").columns:
        lc = c.lower()
        if lc == "id" or lc.endswith("_id") or df[c].nunique() <= 1 or df[c].nunique() == len(df):
            continue
        out.append(c)
    return out


def pick_columns(df):
    """Guess the main number (e.g. sales), a grouping column (e.g. region) and a date column."""
    nums = _numeric_candidates(df)
    measure = next((c for p in PREFERRED for c in nums if p in c.lower()), nums[0] if nums else None)
    groups = [c for c in text_columns(df) if 2 <= df[c].nunique() <= 30]
    dates = list(df.select_dtypes(include="datetime").columns)
    return measure, (groups[0] if groups else None), (dates[0] if dates else None)


def find_insights(df, measure=None, group=None, date=None, max_insights=8):
    """Return up to `max_insights` facts. Any of measure/group/date can be forced; otherwise they are guessed."""
    auto_m, auto_g, auto_d = pick_columns(df)
    measure, group, date = measure or auto_m, group or auto_g, date or auto_d
    for name, col in (("measure", measure), ("group", group), ("date", date)):
        if col and col not in df.columns:
            raise ValueError(f"Column '{col}' not found. Available: {list(df.columns)}")
    if measure is None:
        raise ValueError("I could not find a numeric column to analyse.")
    if not pd.api.types.is_numeric_dtype(df[measure]):
        raise ValueError(f"'{measure}' is not a numeric column.")

    out = []
    s = df[measure].dropna()  # the values of the main measure
    if s.empty:
        raise ValueError(f"'{measure}' has no values.")

    def add(kind, summary, **numbers):
        out.append((kind, summary, {k: (round(float(v), 2) if isinstance(v, float) else v) for k, v in numbers.items()}))

    add("overview", f"{measure}: mean {s.mean():.2f}, median {s.median():.2f}, min {s.min():.2f}, max {s.max():.2f} "
        f"across {len(s)} rows", mean=float(s.mean()), median=float(s.median()),
        min=float(s.min()), max=float(s.max()), n=int(len(s)))

    # Facts about groups: best, worst and biggest share
    if group:
        g = df.groupby(group)[measure].mean().dropna().sort_values(ascending=False)
        if len(g) >= 2:
            add("top_group", f"Highest average {measure} is in {group} '{g.index[0]}' ({g.iloc[0]:.2f})",
                value=float(g.iloc[0]))
            add("bottom_group", f"Lowest average {measure} is in {group} '{g.index[-1]}' ({g.iloc[-1]:.2f})",
                value=float(g.iloc[-1]))
            totals = df.groupby(group)[measure].sum()
            if totals.sum() > 0 and (totals >= 0).all():
                top = totals.idxmax()
                share = totals.max() / totals.sum() * 100
                add("share", f"'{top}' makes up {share:.1f}% of total {measure}", share_pct=float(share))

    # Trend over time: compare the first and last month (or year if there are fewer than 3 months)
    if date:
        d = df.dropna(subset=[date, measure])
        for freq, label in (("M", "month"), ("Y", "year")):
            m = d.groupby(d[date].dt.to_period(freq))[measure].mean()
            if len(m) >= 3:
                first, last = float(m.iloc[0]), float(m.iloc[-1])
                if first != 0:
                    change = (last - first) / abs(first) * 100
                    add("trend", f"Average {measure} changed {change:.1f}% from {m.index[0]} to {m.index[-1]} "
                        f"(by {label})", pct_change=float(change), periods=int(len(m)))
                break

    # Strongest correlation with another numeric column (only reported if |r| >= 0.5)
    others = [c for c in _numeric_candidates(df) if c != measure]
    best = None
    for c in others:
        r = df[[measure, c]].dropna().corr().iloc[0, 1]
        if pd.notna(r) and (best is None or abs(r) > abs(best[1])):
            best = (c, float(r))
    if best and abs(best[1]) >= 0.5:
        add("correlation", f"{measure} and {best[0]} are correlated (r = {best[1]:.2f})", r=best[1])

    # Outliers by the standard IQR rule
    q1, q3 = s.quantile(0.25), s.quantile(0.75)
    iqr = q3 - q1
    if iqr > 0:
        n_out = int(((s < q1 - 1.5 * iqr) | (s > q3 + 1.5 * iqr)).sum())
        if n_out:
            add("outliers", f"{n_out} unusually high or low {measure} values (IQR rule)", outliers=n_out)
    return out[:max_insights]
