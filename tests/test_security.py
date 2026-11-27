"""Tests that secrets are redacted and never sent to the AI."""
import pytest

from ai_data_assistant.core.security import SecretStore, assert_no_secrets, redact


def make_store():
    s = SecretStore()
    s.set("pw", "TEST_PASSWORD_123")
    s.set("key", "TEST_KEY_abc")
    return s


def test_redact_removes_secrets_and_patterns():
    s = make_store()
    text = "failed for TEST_PASSWORD_123 at http://x?api_key=abc123 Bearer abc.def.ghi TEST_KEY_abc"
    out = redact(text, s)
    assert "TEST_PASSWORD_123" not in out and "TEST_KEY_abc" not in out
    assert "abc123" not in out and "abc.def.ghi" not in out


def test_canary_blocks_secret_in_payload():
    s = make_store()
    with pytest.raises(RuntimeError):
        assert_no_secrets({"messages": [{"role": "user", "content": "my password is TEST_PASSWORD_123"}]}, s)


def test_canary_allows_clean_payload():
    assert_no_secrets({"messages": [{"role": "user", "content": "hello"}]}, make_store())


def test_short_values_are_ignored():
    s = SecretStore()
    s.set("x", "ab")
    assert s.values() == []


def test_clear_forgets_a_secret():
    s = make_store()
    s.clear("pw")
    assert "TEST_PASSWORD_123" not in s.values() and s.get("pw") is None
    assert redact("TEST_PASSWORD_123", s) == "TEST_PASSWORD_123"  # nothing left to hide
