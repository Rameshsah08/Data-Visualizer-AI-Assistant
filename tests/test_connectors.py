"""Tests for connectors, file uploads and web integrations (no database server or network needed)."""
import io
import json

import pandas as pd
import pytest

from ai_data_assistant.connectors import engines
from ai_data_assistant.connectors.registry import CONNECTORS, public_params, secret_keys
from ai_data_assistant.data import api_sources
from ai_data_assistant.data.api_sources import ApiError, fetch_csv_url, google_sheet_csv_url
from ai_data_assistant.data.files import read_upload

PG = {"host": "h", "port": "5432", "database": "d", "user": "u", "password": "pw"}


def test_registry_covers_databases_and_warehouses():
    assert {"postgresql", "mysql", "sqlite", "snowflake", "bigquery"} <= set(CONNECTORS)
    assert {c["group"] for c in CONNECTORS.values()} == {"Database", "Warehouse"}
    assert secret_keys("postgresql") == ["password"] and secret_keys("bigquery") == ["credentials_json"]
    assert "password" not in public_params("postgresql", PG)


def test_validate_params():
    assert "Password" in engines.validate_params("postgresql", {**PG, "password": ""})
    assert "number" in engines.validate_params("postgresql", {**PG, "port": "abc"})
    assert engines.validate_params("postgresql", PG) is None
    assert engines.validate_params("snowflake", {"account": "a", "user": "u", "password": "p", "warehouse": "w",
                                                 "database": "d"}) is None      # schema and role are optional
    assert "JSON" in engines.validate_params("bigquery", {"project": "p", "credentials_json": "nope"})


def test_driver_settings_per_connector():
    url, args, _ = engines.driver_settings("postgresql", PG)
    assert url["drivername"] == "postgresql+psycopg2" and url["port"] == 5432 and args["connect_timeout"] == 5
    assert engines.driver_settings("mysql", PG)[0]["drivername"] == "mysql+pymysql"
    assert engines.driver_settings("sqlite", {"path": "/tmp/x.db"})[0] == {"drivername": "sqlite", "database": "/tmp/x.db"}
    sf, _, _ = engines.driver_settings("snowflake", {"account": "ab1", "user": "u", "password": "p", "warehouse": "WH",
                                                     "database": "DB", "schema": "PUBLIC", "role": "R"})
    assert sf["host"] == "ab1" and sf["database"] == "DB/PUBLIC" and sf["query"] == {"warehouse": "WH", "role": "R"}
    key = json.dumps({"private_key": "k", "client_email": "e"})
    bq, _, opts = engines.driver_settings("bigquery", {"project": "proj", "dataset": "", "credentials_json": key})
    assert bq["host"] == "proj" and bq["database"] is None and opts["credentials_info"]["client_email"] == "e"


@pytest.mark.parametrize("message,needle", [
    ('FATAL: password authentication failed for user "u"', "not accepted"),
    ("could not connect to server: Connection refused", "reach the server"),
    ('database "x" does not exist', "not found"),
    ("permission denied for table t", "permission"),
    ("something weird", "unexpected"),
])
def test_friendly_errors_never_echo_the_original_text(message, needle):
    from ai_data_assistant.core.security import SecretStore
    store = SecretStore()
    store.set("pw", "TEST_PASSWORD_123")
    out = engines.friendly_error("postgresql", Exception(message + " pw=TEST_PASSWORD_123"), store)
    assert needle in out and "TEST_PASSWORD_123" not in out and message not in out


def test_missing_driver_gives_install_hint(monkeypatch):
    def boom(name):
        raise ImportError(name)
    monkeypatch.setattr(engines.importlib, "import_module", boom)
    engine, err = engines.build_engine("snowflake", {"account": "a", "user": "u", "password": "p", "warehouse": "w",
                                                     "database": "d"})
    assert engine is None and "pip install snowflake-sqlalchemy" in err


# ---------- files ----------
def test_read_upload_formats():
    assert read_upload("a.csv", b"x,y\n1,2\n3,4\n").shape == (2, 2)
    assert read_upload("a.tsv", b"x\ty\n1\t2\n").shape == (1, 2)
    assert read_upload("a.csv", b"x;y\n1;2\n").shape == (1, 2)               # semicolons are detected
    buf = io.BytesIO()
    pd.DataFrame({"x": [1, 2], "y": ["a", "b"]}).to_excel(buf, index=False)
    assert read_upload("book.xlsx", buf.getvalue()).shape == (2, 2)
    assert read_upload("d.json", b'{"items": [{"a": 1}, {"a": 2}]}').shape == (2, 1)


def test_read_upload_errors_are_plain():
    with pytest.raises(ValueError, match="not one of them"):
        read_upload("virus.exe", b"x")
    with pytest.raises(ValueError, match="could not read"):
        read_upload("bad.xlsx", b"not an excel file")
    with pytest.raises(ValueError, match="no rows"):
        read_upload("empty.csv", b"x,y\n")


# ---------- web integrations ----------
def test_google_sheet_link_becomes_csv_export_link():
    url = google_sheet_csv_url("https://docs.google.com/spreadsheets/d/ABC-123_x/edit#gid=456")
    assert url == "https://docs.google.com/spreadsheets/d/ABC-123_x/export?format=csv&gid=456"
    assert google_sheet_csv_url("https://docs.google.com/spreadsheets/d/ABC/edit").endswith("gid=0")
    with pytest.raises(ApiError, match="Google Sheets"):
        google_sheet_csv_url("https://example.com/x")


def test_fetch_csv_url(monkeypatch):
    monkeypatch.setattr(api_sources, "call_api", lambda url, **k: "a,b\n1,2\n3,4\n")
    df, info = fetch_csv_url("https://x.test/data.csv?key=SECRET")
    assert df.shape == (2, 2) and "SECRET" not in info["url"]
    with pytest.raises(ApiError, match="http"):
        fetch_csv_url("ftp://x")
