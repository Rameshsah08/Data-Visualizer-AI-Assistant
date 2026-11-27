"""Tests for the tool dispatcher, evidence registry and tool lists."""
import pandas as pd

from ai_data_assistant.core.security import SecretStore
from ai_data_assistant.ai.tool_schemas import ASK_SCHEMAS, CLEAN_SCHEMAS
from ai_data_assistant.ai.tools import AppContext


def make_ctx():
    secrets = SecretStore()
    secrets.set("pw", "TEST_PASSWORD_123")
    ctx = AppContext(secrets)
    ctx.set_data(pd.read_csv("sample_data/sample_sales.csv"), {"name": "sample"})
    return ctx


def test_no_data_loaded():
    out = AppContext(SecretStore()).call_tool("get_profile", {})
    assert "No data" in out["error"]


def test_unknown_tool_and_bad_args():
    ctx = make_ctx()
    assert "Unknown tool" in ctx.call_tool("drop_everything", {})["error"]
    assert "Wrong arguments" in ctx.call_tool("remove_duplicates", {"bogus": 1})["error"]


def test_tool_results_become_evidence():
    ctx = make_ctx()
    out = ctx.call_tool("remove_duplicates", {})
    assert out["removed"] == 12 and out["evidence_id"] == "E1"
    assert ctx.evidence[0]["numbers"]["removed"] == 12


def test_find_insights_registers_each_insight():
    ctx = make_ctx()
    out = ctx.call_tool("find_insights", {})
    assert len(out["insights"]) == len(ctx.evidence) >= 3


def test_error_messages_are_redacted():
    ctx = make_ctx()
    out = ctx.call_tool("run_python", {"code": "result = df['TEST_PASSWORD_123']"})
    assert "error" in out and "TEST_PASSWORD_123" not in out["error"]


def test_no_tool_takes_credentials_and_commit_is_not_a_tool():
    names = {t["name"] for t in ASK_SCHEMAS + CLEAN_SCHEMAS}
    assert "commit_save" not in names
    for t in ASK_SCHEMAS + CLEAN_SCHEMAS:
        props = " ".join(t["input_schema"]["properties"]).lower()
        assert not any(w in props for w in ("password", "token", "secret", "key"))


def test_prepare_save_only_plans():
    ctx = make_ctx()
    out = ctx.call_tool("prepare_save", {"table_name": "demo"})
    assert out["table"] == "ds_demo" and ctx.pending_save is not None and ctx.saved_table is None


def test_context_text_lists_columns():
    assert "order_date" in make_ctx().context_text()


def test_every_schema_has_a_registered_tool():
    """If a tool is described to the model but missing in AppContext, the model would call something that fails."""
    ctx = make_ctx()
    for t in ASK_SCHEMAS + CLEAN_SCHEMAS:
        assert t["name"] in ctx._tools, t["name"]


def test_ask_chat_has_python_tool_and_cannot_change_data():
    names = {t["name"] for t in ASK_SCHEMAS}
    assert "run_python" in names and "run_sql" not in names
    assert not names & {"remove_duplicates", "fill_nulls", "undo_last", "filter_rows", "drop_columns"}


def test_run_python_calculates_with_pandas_and_draws_a_chart():
    """'Total sales by region + bar chart' is done by Python code, and the numbers become evidence."""
    ctx = make_ctx()
    code = ("result = df.groupby('region')['sales'].sum().round(2).reset_index()\n"
            "plt.bar(result['region'], result['sales'])")
    out = ctx.call_tool("run_python", {"code": code})
    expected = ctx.session.df.groupby("region")["sales"].sum().round(2)
    rows = {r["region"]: r["sales"] for r in out["result"]["rows"]}
    assert rows == expected.to_dict()
    assert out["charts_created"] == 1 and len(ctx.figures) == 1 and ctx.figures[0][:4] == b"\x89PNG"
    assert out["evidence_id"] and ctx.code_log == [code]
    assert ctx.last_table is not None and list(ctx.last_table.columns) == ["region", "sales"]


def test_run_python_never_changes_the_real_data():
    ctx = make_ctx()
    before = ctx.session.df.copy()
    out = ctx.call_tool("run_python", {"code": "df['sales'] = 0\ndf.drop(df.index, inplace=True)\nresult = len(df)"})
    assert out["result"]["value"] == 0
    assert ctx.session.df.equals(before)


def test_run_python_errors_are_plain_messages():
    ctx = make_ctx()
    assert "KeyError" in ctx.call_tool("run_python", {"code": "result = df['nope'].sum()"})["error"]
    assert "not allowed" in ctx.call_tool("run_python", {"code": "import os"})["error"]
