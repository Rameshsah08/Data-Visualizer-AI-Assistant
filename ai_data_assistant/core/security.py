"""Secret handling. Secrets live only in a SecretStore held in Streamlit session memory.

Rules used everywhere in the project:
- Secrets never appear in tool arguments, prompts, logs or error messages.
- redact() scrubs text before it leaves our code.
- assert_no_secrets() is a canary check that runs before EVERY LLM request.
"""
import json
import re


class SecretStore:
    """Holds secrets for ONE user session (never a global)."""

    def __init__(self):
        self._v = {}

    def set(self, name, value):
        """Remember a secret under a name (empty values are ignored)."""
        if value:
            self._v[name] = str(value)

    def clear(self, name):
        """Forget a secret (used by the Disconnect button)."""
        self._v.pop(name, None)

    def get(self, name):
        """Read a secret back (only app code does this, never the model)."""
        return self._v.get(name)

    def values(self):
        """All stored secret values, used by redact() and the canary check."""
        # Very short values would match everywhere, so ignore them.
        return [v for v in self._v.values() if len(v) >= 4]


# Patterns that look like secrets even when we do not know the exact value
_PATTERNS = [
    re.compile(r"(?i)bearer\s+[A-Za-z0-9._\-]+"),
    re.compile(r"(?i)(api[_-]?key|token|password|pwd)=[^&\s]+"),
]


def redact(text, store):
    """Replace every known secret (and anything that looks like a key/token) with ***."""
    text = str(text)
    if store is not None:
        # Longest first so a secret that contains another one is fully removed.
        for v in sorted(store.values(), key=len, reverse=True):
            text = text.replace(v, "***")
    for p in _PATTERNS:
        text = p.sub("***", text)
    return text


def assert_no_secrets(payload, store):
    """Canary check: raise if any stored secret is inside an outgoing payload."""
    if store is None:
        return
    blob = json.dumps(payload, default=str)
    if any(v in blob for v in store.values()):
        raise RuntimeError("A secret was found in an outgoing LLM request. The request was blocked.")
