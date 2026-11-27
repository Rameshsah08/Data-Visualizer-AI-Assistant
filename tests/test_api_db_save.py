"""Tests for API loading, MySQL error messages and the save preview/commit."""
import pytest
import requests

from ai_data_assistant.data import api_sources
from ai_data_assistant.data.api_sources import ApiError, call_api, extract_records, to_dataframe
from ai_data_assistant.data.db import friendly_db_error, validate_form
from ai_data_assistant.data.save import mysql_type, prepare_save, safe_identifier

import pandas as pd


class FakeResp:
    def __init__(self, status=200, body=None, headers=None, bad_json=False):
        self.status_code, self._body, self.headers, self._bad = status, body, headers or {}, bad_json

    def json(self):
        if self._bad:
            raise ValueError("bad")
        return self._body


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(api_sources.time, "sleep", lambda s: None)


def patch_get(monkeypatch, resp=None, exc=None):
    def fake(*a, **k):
        if exc:
            raise exc
        return resp
    monkeypatch.setattr(api_sources.requests, "get", fake)


@pytest.mark.parametrize("status,needle", [(401, "key or token"), (403, "key or token"), (429, "rate limit"),
                                           (500, "reported an error"), (404, "could not find")])
def test_api_status_messages(monkeypatch, status, needle):
    patch_get(monkeypatch, FakeResp(status))
    with pytest.raises(ApiError, match=needle):
        call_api("https://x.test")


def test_api_timeout_and_connection(monkeypatch):
    patch_get(monkeypatch, exc=requests.Timeout())
    with pytest.raises(ApiError, match="did not respond"):
        call_api("https://x.test")
    patch_get(monkeypatch, exc=requests.ConnectionError("secret-url?api_key=SHOULD_NOT_LEAK"))
    with pytest.raises(ApiError) as e:
        call_api("https://x.test")
    assert "SHOULD_NOT_LEAK" not in str(e.value)


def test_api_bad_json_and_empty(monkeypatch):
    patch_get(monkeypatch, FakeResp(200, bad_json=True))
    with pytest.raises(ApiError, match="expected format"):
        call_api("https://x.test")
    with pytest.raises(ApiError, match="no data"):
        to_dataframe([])


def test_api_success_and_records():
    assert extract_records({"data": [{"a": 1}]}, "data") == [{"a": 1}]
    with pytest.raises(ApiError):
        extract_records({"x": 1}, "data")
    df = to_dataframe([{"a": 1, "tags": ["x", "y"]}, {"a": 1, "tags": ["x", "y"]}])
    assert df.duplicated().sum() == 1  # lists became text, so duplicates can be found


@pytest.mark.parametrize("code,needle", [(1045, "password"), (2003, "reach"), (1049, "does not exist"),
                                         (1044, "permission"), (2013, "timed out")])
def test_db_messages_have_no_secret(code, needle):
    class Orig(Exception):
        pass
    class Exc(Exception):
        orig = Orig(code, "Access denied for user 'u'@'h' (using password: YES) pw=TEST_PASSWORD_123")
    msg = friendly_db_error(Exc())
    assert needle in msg and "TEST_PASSWORD_123" not in msg


def test_validate_form():
    assert "host" in validate_form("", "3306", "u", "p", "d")
    assert "number" in validate_form("h", "abc", "u", "p", "d")
    assert validate_form("h", "3306", "u", "p", "d") is None


def test_safe_identifier_hostile_names():
    assert safe_identifier("Robert'); DROP TABLE users;--") == "robert_drop_table_users"
    assert safe_identifier("Revenue ($)") == "revenue"
    assert safe_identifier("2024 sales") == "c_2024_sales"
    assert safe_identifier("x", "ds_") == "ds_x"


def test_prepare_save_dedupes_and_never_writes():
    df = pd.DataFrame({"Name": ["a"], "name!": ["b"], "select": [1.5], "d": pd.to_datetime(["2024-01-01"])})
    plan = prepare_save(df, "My Table; DROP")
    assert plan["table"].startswith("ds_") and ";" not in plan["table"]
    assert len(set(plan["colnames"])) == 4
    # The hostile text is harmless: it only became part of a sanitised table name.
    assert plan["table"] == "ds_my_table_drop"
    assert all(c in "abcdefghijklmnopqrstuvwxyz0123456789_" for c in plan["table"])
    assert dict(plan["columns"])["d"] == "DATETIME"


def test_mysql_types():
    assert mysql_type(pd.Series([1, 2])) == "BIGINT"
    assert mysql_type(pd.Series([1.5])) == "DOUBLE"
    assert mysql_type(pd.Series(["x" * 300])) == "TEXT"
