"""Tests for the Library: chats, datasets, charts, code, search, export and secret scrubbing."""
import json

import pandas as pd
import pytest

from ai_data_assistant.core.security import SecretStore
from ai_data_assistant.library.connections import ConnectionBook
from ai_data_assistant.library.store import Library, title_from

PNG = b"\x89PNG\r\n\x1a\n-fake-chart-bytes"


def make_chat(text="total sales by region", answer="East leads with 40 [E1]."):
    table = pd.DataFrame({"region": ["East", "West"], "sales": [40.0, 60.0]})
    return {"id": None, "title": title_from(text), "dataset_name": "sample",
            "messages": [
                {"role": "user", "text": text, "mode": "ask", "time": 1.0},
                {"role": "assistant", "kind": "ask", "time": 2.0, "card": {
                    "summary": "s", "answer": answer, "report": {"total_numbers": 1, "verified": 1, "mismatched": [],
                                                                   "untagged": []},
                    "retries": 0, "code": ["result = df.groupby('region')['sales'].sum()"],
                    "charts": [PNG], "table": table, "log": []}}]}


def test_chat_round_trip_keeps_charts_tables_and_code(tmp_path):
    lib = Library(tmp_path)
    chat_id = lib.save_chat(make_chat())
    back = lib.load_chat(chat_id)
    card = back["messages"][1]["card"]
    assert card["charts"] == [PNG]
    assert list(card["table"].columns) == ["region", "sales"] and len(card["table"]) == 2
    assert card["code"][0].startswith("result = df.groupby")
    # the file on disk holds a chart file name, not the image bytes
    raw = json.loads((tmp_path / "chats" / f"{chat_id}.json").read_text())
    assert raw["messages"][1]["card"]["charts"][0].endswith(".png")


def test_list_search_pin_rename_delete(tmp_path):
    lib = Library(tmp_path)
    a = lib.save_chat(make_chat("sales by region"))
    b = lib.save_chat(make_chat("profit by category", answer="Furniture lowest"))
    assert {c["id"] for c in lib.list_chats()} == {a, b}
    assert [c["id"] for c in lib.list_chats("furniture")] == [b]     # search looks inside answers
    lib.pin_chat(a)
    assert lib.list_chats()[0]["id"] == a and lib.list_chats()[0]["pinned"]
    lib.rename_chat(b, "My profit chat")
    assert [c for c in lib.list_chats() if c["id"] == b][0]["title"] == "My profit chat"
    lib.delete_chat(a)
    assert [c["id"] for c in lib.list_chats()] == [b]
    assert not (tmp_path / "charts" / a).exists()


def test_chat_ids_cannot_escape_the_folder(tmp_path):
    lib = Library(tmp_path)
    with pytest.raises(ValueError):
        lib.load_chat("../../etc/passwd")
    with pytest.raises(ValueError):
        lib.delete_chat("..")


def test_export_markdown_includes_question_answer_and_code(tmp_path):
    lib = Library(tmp_path)
    md = lib.export_markdown(lib.save_chat(make_chat()))
    assert "**You:** total sales by region" in md and "East leads" in md and "```python" in md
    assert "1 of 1 numbers verified" in md


def test_dataset_snapshots(tmp_path):
    lib = Library(tmp_path)
    df = pd.DataFrame({"a": [1, 2, 3], "b": ["x", "y", None]})
    ds_id = lib.save_dataset(df, "demo", "test")
    back, meta = lib.load_dataset(ds_id)
    assert back.shape == (3, 2) and meta["name"] == "demo" and meta["rows"] == 3
    assert lib.list_datasets()[0]["id"] == ds_id
    lib.delete_dataset(ds_id)
    with pytest.raises(ValueError):
        lib.load_dataset(ds_id)


def test_gallery_lists_charts_and_code(tmp_path):
    lib = Library(tmp_path)
    chat_id = lib.save_chat(make_chat())
    charts, code = lib.list_charts(), lib.list_code()
    assert len(charts) == 1 and charts[0]["chat_id"] == chat_id and charts[0]["chat_title"].startswith("total sales")
    assert code[0]["question"] == "total sales by region" and "groupby" in code[0]["code"]


def test_secrets_never_reach_the_disk(tmp_path):
    secrets = SecretStore()
    secrets.set("pw", "TEST_PASSWORD_123")
    lib = Library(tmp_path, secrets)
    chat_id = lib.save_chat(make_chat(answer="the password is TEST_PASSWORD_123 [E1]"))
    assert "TEST_PASSWORD_123" not in (tmp_path / "chats" / f"{chat_id}.json").read_text()


def test_clear_history_keeps_settings(tmp_path):
    lib = Library(tmp_path)
    lib.save_chat(make_chat())
    lib.save_settings({"instructions": "Be brief"})
    lib.clear_history()
    assert lib.list_chats() == [] and lib.load_settings() == {"instructions": "Be brief"}


def test_connection_book_never_stores_passwords(tmp_path):
    book = ConnectionBook(tmp_path)
    book.save("Prod", "postgresql", {"host": "db", "port": "5432", "database": "x", "user": "u", "password": "SECRET_PW"})
    book.save("BQ", "bigquery", {"project": "p", "credentials_json": '{"private_key": "KEY"}'})
    text = (tmp_path / "connections.json").read_text()
    assert "SECRET_PW" not in text and "private_key" not in text
    assert [e["name"] for e in book.list()] == ["BQ", "Prod"]
    book.remove("BQ")
    assert [e["name"] for e in book.list()] == ["Prod"]
    with pytest.raises(ValueError):
        book.save("", "postgresql", {})
