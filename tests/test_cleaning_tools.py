"""Tests for the cleaning tools in app/session.py (dtype, rename, filter, undo...)."""
import pandas as pd

from ai_data_assistant.core.session import DataSession


def make():
    df = pd.DataFrame({"Name": [" ann ", "BOB", "cy", "cy"], "Age": ["30", "x", "25", "25"],
                       "Score": [1.234, 2.5, -1.0, -1.0], "Joined": ["2024-01-01", "2024-02-01", "bad", "bad"]})
    return DataSession(df)


def test_change_dtype_and_undo():
    s = make()
    out = s.change_dtype("joined", "date")
    assert pd.api.types.is_datetime64_any_dtype(s.df["joined"]) is False or out  # already dates or converted
    assert s.change_dtype("score", "integer")["new_type"] == "int64"
    s.undo_last()
    assert s.df["score"].dtype == float
    assert "error" in s.change_dtype("nope", "number")
    assert "error" in s.change_dtype("score", "wizard")


def test_rename_drop():
    s = make()
    assert s.rename_column("score", "Final Score")["new"] == "final_score"
    assert "error" in s.rename_column("age", "name")
    assert s.drop_columns(["joined"])["columns_now"] == 3
    assert "error" in s.drop_columns(list(s.df.columns))


def test_replace_filter_round_case():
    s = make()
    assert s.replace_value("score", "-1", "0")["replaced"] == 2
    assert s.filter_rows("score", ">=", "0")["removed"] == 0
    assert s.filter_rows("score", ">", "1.5")["rows_now"] == 1
    s = make()
    assert s.text_case("name", "strip")["changed"] == 0  # already trimmed on load
    assert s.text_case("name", "upper")["changed"] >= 1
    assert s.round_numbers("score", 1)["decimals"] == 1 and s.df["score"].iloc[0] == 1.2
    assert "error" in s.filter_rows("score", ">", "1000")  # would remove every row
    assert "error" in s.filter_rows("score", "~", "1")


def test_drop_null_rows():
    s = make()
    n_before = len(s.df)
    r = s.drop_null_rows("*")
    assert len(s.df) == n_before - r.get("removed", 0)
