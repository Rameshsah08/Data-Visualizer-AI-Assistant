"""The Library: everything you did is kept on your own computer, as plain files you can open.

    <library home>/
        chats/<id>.json            one file per conversation (questions, answers, Python code, verification)
        charts/<chat id>/<hash>.png  every chart an answer produced
        datasets/<id>/data.csv.gz    snapshots of the data you worked on (+ meta.json)
        settings.json              your custom instructions and preferences
        connections.json           saved connection details WITHOUT passwords (see connections.py)

The home folder is ~/.ai_data_assistant unless the AI_DATA_ASSISTANT_HOME environment variable says otherwise.
No database is needed, and every file is scrubbed of known secrets before it is written.
"""
import hashlib
import json
import os
import shutil
import time
import uuid
from pathlib import Path

import pandas as pd

from ai_data_assistant.core.security import redact

MAX_DATASET_ROWS = 300_000   # larger data is not snapshotted (the library would grow too fast)
TABLE_PREVIEW_ROWS = 100     # rows of a result table kept inside a saved answer


def library_home():
    """Folder where the Library lives."""
    return Path(os.environ.get("AI_DATA_ASSISTANT_HOME") or Path.home() / ".ai_data_assistant")


def _now():
    return time.time()


def title_from(text, limit=60):
    """A short chat title made from the first question."""
    line = " ".join(str(text).split())
    return (line[: limit - 1] + "…") if len(line) > limit else (line or "New chat")


class Library:
    """Reads and writes the Library folder. `secrets` (a SecretStore) is used to scrub files before saving."""

    def __init__(self, root=None, secrets=None):
        self.root = Path(root) if root else library_home()
        self.secrets = secrets
        for sub in ("chats", "charts", "datasets"):
            (self.root / sub).mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------ helpers
    def _write_json(self, path, obj):
        text = redact(json.dumps(obj, ensure_ascii=False, default=str, indent=1), self.secrets)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(path)  # replace in one step so a crash never leaves half a file

    def _read_json(self, path, default=None):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return default

    @staticmethod
    def new_id():
        return uuid.uuid4().hex[:12]

    # ------------------------------------------------------------------ chats
    def _chat_path(self, chat_id):
        if not chat_id or not str(chat_id).isalnum():  # ids are hex, so this also blocks path tricks
            raise ValueError("Invalid chat id.")
        return self.root / "chats" / f"{chat_id}.json"

    def _chart_dir(self, chat_id):
        return self.root / "charts" / str(chat_id)

    def save_chat(self, chat):
        """Save a chat. `chat` is the in-memory form: charts are PNG bytes and tables are DataFrames."""
        chat_id = chat.get("id") or self.new_id()
        chat["id"] = chat_id
        chat["updated"] = _now()
        chat.setdefault("created", chat["updated"])
        stored = {k: v for k, v in chat.items() if k != "messages"}
        stored["messages"] = [self._pack_message(chat_id, m) for m in chat.get("messages", [])]
        self._write_json(self._chat_path(chat_id), stored)
        return chat_id

    def _pack_message(self, chat_id, msg):
        msg = dict(msg)
        card = msg.get("card")
        if card:
            card = dict(card)
            names = []
            for png in card.get("charts", []):
                if isinstance(png, str):  # already a saved file name
                    names.append(png)
                    continue
                name = hashlib.sha1(png).hexdigest()[:16] + ".png"
                folder = self._chart_dir(chat_id)
                folder.mkdir(parents=True, exist_ok=True)
                if not (folder / name).exists():
                    (folder / name).write_bytes(png)
                names.append(name)
            card["charts"] = names
            table = card.get("table")
            if isinstance(table, pd.DataFrame):
                head = table.head(TABLE_PREVIEW_ROWS)
                card["table"] = {"columns": [str(c) for c in head.columns],
                                 "rows": json.loads(head.to_json(orient="records", date_format="iso"))}
            msg["card"] = card
        return msg

    def load_chat(self, chat_id):
        """Load a chat in the in-memory form (chart bytes and DataFrames). Returns None if it does not exist."""
        data = self._read_json(self._chat_path(chat_id))
        if data is None:
            return None
        for m in data.get("messages", []):
            card = m.get("card")
            if card:
                charts = []
                for name in card.get("charts", []):
                    path = self._chart_dir(chat_id) / name
                    if path.exists():
                        charts.append(path.read_bytes())
                card["charts"] = charts
                if isinstance(card.get("table"), dict):
                    t = card["table"]
                    card["table"] = pd.DataFrame(t["rows"], columns=t["columns"])
        return data

    def list_chats(self, query=""):
        """Summaries of all chats, pinned first and then most recently used. `query` searches titles and text."""
        q = query.strip().lower()
        out = []
        for path in (self.root / "chats").glob("*.json"):
            data = self._read_json(path)
            if not data:
                continue
            if q and q not in self._searchable(data):
                continue
            out.append({"id": data["id"], "title": data.get("title", "New chat"), "updated": data.get("updated", 0),
                        "pinned": bool(data.get("pinned")), "messages": len(data.get("messages", [])),
                        "dataset_name": data.get("dataset_name", "")})
        out.sort(key=lambda c: (not c["pinned"], -c["updated"]))
        return out

    @staticmethod
    def _searchable(data):
        parts = [data.get("title", ""), data.get("dataset_name", "")]
        for m in data.get("messages", []):
            parts.append(str(m.get("text", "")))
            parts.append(str((m.get("card") or {}).get("answer", "")))
        return " ".join(parts).lower()

    def _update_chat(self, chat_id, **changes):
        data = self._read_json(self._chat_path(chat_id))
        if data is None:
            raise ValueError("That chat no longer exists.")
        data.update(changes)
        self._write_json(self._chat_path(chat_id), data)

    def rename_chat(self, chat_id, title):
        self._update_chat(chat_id, title=title_from(title, 80))

    def pin_chat(self, chat_id, pinned=True):
        self._update_chat(chat_id, pinned=bool(pinned))

    def delete_chat(self, chat_id):
        self._chat_path(chat_id).unlink(missing_ok=True)
        shutil.rmtree(self._chart_dir(chat_id), ignore_errors=True)

    def export_markdown(self, chat_id):
        """The whole conversation as Markdown text (questions, answers and the Python code that was run)."""
        chat = self._read_json(self._chat_path(chat_id))
        if chat is None:
            raise ValueError("That chat no longer exists.")
        lines = [f"# {chat.get('title', 'Chat')}", ""]
        if chat.get("dataset_name"):
            lines += [f"*Data: {chat['dataset_name']}*", ""]
        for m in chat.get("messages", []):
            if m.get("role") == "user":
                lines += [f"**You:** {m.get('text', '')}", ""]
                continue
            card, result = m.get("card"), m.get("result")
            if card:
                lines += [f"**Assistant:** {card.get('answer', '')}", ""]
                for code in card.get("code", []):
                    lines += ["```python", code, "```", ""]
                if card.get("charts"):
                    lines += [f"*({len(card['charts'])} chart(s) saved in the Library)*", ""]
                rep = card.get("report") or {}
                if rep.get("total_numbers"):
                    lines += [f"*{rep.get('verified', 0)} of {rep['total_numbers']} numbers verified*", ""]
            elif result:
                lines += [f"**Assistant:** {result.get('reply', '')}", ""]
                lines += [f"- {c}" for c in result.get("changes", [])] + [""]
            elif m.get("text"):
                lines += [f"*{m['text']}*", ""]
        return "\n".join(lines)

    # ------------------------------------------------------------------ datasets
    def save_dataset(self, df, name, source="", dataset_id=None):
        """Save a snapshot of a DataFrame. Returns its id. Raises ValueError if the data is too large."""
        if len(df) > MAX_DATASET_ROWS:
            raise ValueError(f"This data has more than {MAX_DATASET_ROWS:,} rows, so it was not saved to the Library.")
        dataset_id = dataset_id or self.new_id()
        folder = self.root / "datasets" / dataset_id
        folder.mkdir(parents=True, exist_ok=True)
        df.to_csv(folder / "data.csv.gz", index=False, compression="gzip")
        self._write_json(folder / "meta.json", {"id": dataset_id, "name": name, "source": source,
                                                "rows": int(len(df)), "columns": int(len(df.columns)),
                                                "saved": _now()})
        return dataset_id

    def load_dataset(self, dataset_id):
        """Returns (DataFrame, meta). Raises ValueError if the snapshot is missing."""
        if not str(dataset_id).isalnum():
            raise ValueError("Invalid dataset id.")
        folder = self.root / "datasets" / dataset_id
        meta = self._read_json(folder / "meta.json")
        if meta is None or not (folder / "data.csv.gz").exists():
            raise ValueError("That saved dataset no longer exists.")
        return pd.read_csv(folder / "data.csv.gz"), meta

    def list_datasets(self):
        out = [m for m in (self._read_json(p) for p in (self.root / "datasets").glob("*/meta.json")) if m]
        return sorted(out, key=lambda m: -m.get("saved", 0))

    def delete_dataset(self, dataset_id):
        if str(dataset_id).isalnum():
            shutil.rmtree(self.root / "datasets" / dataset_id, ignore_errors=True)

    # ------------------------------------------------------------------ charts and code gallery
    def list_charts(self):
        """Every saved chart, newest first: {chat_id, chat_title, path, created}."""
        titles = {c["id"]: c["title"] for c in self.list_chats()}
        out = []
        for path in (self.root / "charts").glob("*/*.png"):
            out.append({"chat_id": path.parent.name, "chat_title": titles.get(path.parent.name, "Deleted chat"),
                        "path": str(path), "created": path.stat().st_mtime})
        return sorted(out, key=lambda c: -c["created"])

    def list_code(self):
        """Every Python snippet the assistant ran: {chat_id, chat_title, question, code, time}, newest first."""
        out = []
        for path in (self.root / "chats").glob("*.json"):
            data = self._read_json(path)
            if not data:
                continue
            question = ""
            for m in data.get("messages", []):
                if m.get("role") == "user":
                    question = m.get("text", "")
                for code in (m.get("card") or {}).get("code", []):
                    out.append({"chat_id": data["id"], "chat_title": data.get("title", ""), "question": question,
                                "code": code, "time": m.get("time", data.get("updated", 0))})
        return sorted(out, key=lambda c: -c["time"])

    # ------------------------------------------------------------------ settings
    def load_settings(self):
        return self._read_json(self.root / "settings.json", {}) or {}

    def save_settings(self, settings):
        self._write_json(self.root / "settings.json", settings)

    # ------------------------------------------------------------------ housekeeping
    def clear_history(self):
        """Delete all chats, charts and datasets. Settings and saved connections are kept."""
        for sub in ("chats", "charts", "datasets"):
            shutil.rmtree(self.root / sub, ignore_errors=True)
            (self.root / sub).mkdir(parents=True, exist_ok=True)

    def disk_usage_mb(self):
        total = sum(p.stat().st_size for p in self.root.rglob("*") if p.is_file())
        return round(total / 1_000_000, 2)
