"""Tests for the facts code finds (insights) and for chart building."""
import altair as alt
import pandas as pd
import pytest

from ai_data_assistant.core.charts import make_chart
from ai_data_assistant.core.insights import find_insights
from ai_data_assistant.core.session import DataSession


def sample():
    return DataSession(pd.read_csv("sample_data/sample_sales.csv")).df


def test_insights_on_sample_data():
    kinds = {k for k, _, _ in find_insights(sample())}
    assert {"overview", "top_group", "trend"} <= kinds


def test_insight_numbers_match_data():
    df = sample()
    overview = find_insights(df, measure="sales")[0]
    assert overview[2]["n"] == int(df["sales"].notna().sum())
    assert overview[2]["mean"] == round(float(df["sales"].mean()), 2)


def test_insights_bad_column():
    with pytest.raises(ValueError):
        find_insights(sample(), measure="nope")


@pytest.mark.parametrize("kind,x,y", [("histogram", "sales", None), ("bar", "region", "sales"),
                                      ("pie", "category", None), ("line", "order_date", "sales"),
                                      ("scatter", "sales", "profit"), ("pi", "category", None)])
def test_charts_build(kind, x, y):
    assert isinstance(make_chart(sample(), kind, x, y), alt.TopLevelMixin)


def test_chart_errors_are_plain():
    df = sample()
    with pytest.raises(ValueError, match="not found"):
        make_chart(df, "bar", "nope")
    with pytest.raises(ValueError, match="numeric"):
        make_chart(df, "histogram", "region")
    with pytest.raises(ValueError, match="Chart type"):
        make_chart(df, "donut", "region")
