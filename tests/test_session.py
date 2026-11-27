"""Tests for loading/tidying data, duplicates, nulls and undo."""
import numpy as np
import pandas as pd

from ai_data_assistant.core.session import DataSession


def make():
    return DataSession(pd.DataFrame({"A Col": [1, 1, 2, None, 100], "B": ["x", "x", "y", None, "y"]}))


def test_column_names_standardised():
    assert list(make().df.columns) == ["a_col", "b"]


def test_placeholders_and_types():
    s = DataSession(pd.DataFrame({"v": ["1", "2", "N/A", "4"], "d": ["2024-01-01", "2024-02-01", "2024-03-01", "-"]}))
    assert pd.api.types.is_numeric_dtype(s.df["v"])
    assert pd.api.types.is_datetime64_any_dtype(s.df["d"])


def test_remove_duplicates_and_undo():
    s = make()
    assert s.remove_duplicates()["removed"] == 1
    assert len(s.df) == 4
    s.undo_last()
    assert len(s.df) == 5


def test_no_duplicates_makes_no_snapshot():
    s = DataSession(pd.DataFrame({"a": [1, 2]}))
    s.remove_duplicates()
    assert s.history == []


def test_fill_nulls_auto_and_undo():
    s = make()
    res = s.fill_nulls("*", "auto")
    assert s.df.isna().sum().sum() == 0 and "report" in res
    s.undo_last()
    assert s.df.isna().sum().sum() == 2


def test_fill_methods():
    s = DataSession(pd.DataFrame({"n": [1.0, 2.0, 9.0, None]}))
    s.fill_nulls("n", "median")
    assert s.df["n"].iloc[3] == 2.0
    s2 = DataSession(pd.DataFrame({"n": [1.0, None]}))
    s2.fill_nulls("n", "constant", "5")
    assert s2.df["n"].iloc[1] == 5.0


def test_unknown_column_lists_available():
    res = make().fill_nulls("nope")
    assert "error" in res and "a_col" in res["error"]


def test_mean_on_text_is_skipped():
    s = make()
    res = s.fill_nulls("b", "mean")
    assert "skipped" in res["report"]["b"]


def test_profile_has_period():
    s = DataSession(pd.DataFrame({"d": ["2024-01-01", "2024-06-01", "2024-07-01"]}))
    assert "2024-01-01" in s.profile()["periods"]["d"]
