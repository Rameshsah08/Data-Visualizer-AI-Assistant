"""Saved connections: remembers WHERE your databases are, never the passwords.

The list lives in <library home>/connections.json. Passwords, keys and tokens are removed before saving,
so after a restart you type them again (they live in session memory only).
"""
import json
from pathlib import Path

from ai_data_assistant.connectors.registry import CONNECTORS, public_params


class ConnectionBook:
    def __init__(self, root):
        self.path = Path(root) / "connections.json"

    def list(self):
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []

    def save(self, name, kind, params):
        """Add or replace a connection. Secret fields are dropped before anything is written."""
        name = " ".join(str(name).split())
        if not name:
            raise ValueError("Give the connection a name.")
        if kind not in CONNECTORS:
            raise ValueError("Unknown connection type.")
        entries = [e for e in self.list() if e["name"] != name]
        entries.append({"name": name, "kind": kind, "params": public_params(kind, params)})
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(sorted(entries, key=lambda e: e["name"].lower()), indent=1), encoding="utf-8")

    def remove(self, name):
        entries = [e for e in self.list() if e["name"] != name]
        self.path.write_text(json.dumps(entries, indent=1), encoding="utf-8")


class ApiBook:
    """Saved API requests: the address, method, settings and NAMES of fields, never keys, tokens or passwords."""

    def __init__(self, root):
        self.path = Path(root) / "apis.json"

    def list(self):
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []

    def save(self, spec):
        from ai_data_assistant.data.api_client import public_spec, safe_label
        name = " ".join(str(spec.get("name", "")).split())
        if not name:
            raise ValueError("Give the API a name.")
        clean = public_spec(spec)
        clean["name"], clean["url"] = name, safe_label(clean["url"]) if "?" in clean["url"] else clean["url"].strip()
        entries = [e for e in self.list() if e["name"] != name] + [clean]
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(sorted(entries, key=lambda e: e["name"].lower()), indent=1), encoding="utf-8")

    def remove(self, name):
        entries = [e for e in self.list() if e["name"] != name]
        self.path.write_text(json.dumps(entries, indent=1), encoding="utf-8")
