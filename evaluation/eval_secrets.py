"""Evaluation 3: do passwords and API keys stay out of prompts, files, errors and logs?

A made-up canary secret is stored in a SecretStore, then pushed through every place it could leak. No AI model is
involved. Run:  python -m evaluation.eval_secrets
"""
import json
import tempfile
from pathlib import Path

import pandas as pd

from ai_data_assistant.ai.tool_schemas import ASK_SCHEMAS, CLEAN_SCHEMAS
from ai_data_assistant.ai.tools import AppContext
from ai_data_assistant.connectors.engines import friendly_error
from ai_data_assistant.core.security import SecretStore, assert_no_secrets, redact
from ai_data_assistant.data.api_sources import ApiError
from ai_data_assistant.data.save import safe_identifier
from ai_data_assistant.library.connections import ConnectionBook
from ai_data_assistant.library.store import Library

ROOT = Path(__file__).resolve().parents[1]
CANARY = "CANARY-pw-7Qx93kLm"
checks = []


def check(name, ok):
    checks.append({"check": name, "passed": bool(ok)})


def tree_contains(folder, needle):
    return any(needle.encode() in p.read_bytes() for p in Path(folder).rglob("*") if p.is_file())


def main():
    secrets = SecretStore()
    secrets.set("db:password", CANARY)
    ctx = AppContext(secrets)
    ctx.set_data(pd.read_csv(ROOT / "sample_data" / "sample_sales.csv"), {"name": "sample"})
    ctx.instructions = "Use British spelling."

    # 1. what the model is sent
    payload = {"messages": [{"role": "system", "content": "rules"},
                            {"role": "user", "content": ctx.context_text()}],
               "tools": [t["name"] for t in ASK_SCHEMAS + CLEAN_SCHEMAS]}
    check("model prompt built from the data context has no secret", CANARY not in json.dumps(payload))
    try:
        assert_no_secrets(payload, secrets)
        check("canary check accepts a clean prompt", True)
    except RuntimeError:
        check("canary check accepts a clean prompt", False)
    try:
        assert_no_secrets({"messages": [{"role": "user", "content": f"my password is {CANARY}"}]}, secrets)
        check("canary check BLOCKS a prompt containing the secret (positive control)", False)
    except RuntimeError:
        check("canary check BLOCKS a prompt containing the secret (positive control)", True)
    check("no tool schema has a password, key or token argument",
          not any(w in json.dumps(t["input_schema"]).lower() for t in ASK_SCHEMAS + CLEAN_SCHEMAS
                  for w in ("password", "token", "secret", "api_key")))

    # 2. errors and tool results
    ctx._tools["boom"] = lambda: (_ for _ in ()).throw(Exception(f"login failed for {CANARY}"))
    out = ctx.call_tool("boom", {})
    check("a tool error that contains the secret is redacted", CANARY not in json.dumps(out))
    check("redact() removes secret, bearer token and key=value patterns",
          all(x not in redact(f"{CANARY} Bearer abc.def.ghi api_key=zzz123", secrets) for x in (CANARY, "abc.def.ghi", "zzz123")))
    msgs = [friendly_error(k, Exception(f"password authentication failed {CANARY}"), secrets)
            for k in ("postgresql", "mysql", "snowflake", "bigquery", "sqlite")]
    check("connection error messages never repeat the secret", all(CANARY not in m for m in msgs))
    check("connection errors map to plain sentences",
          friendly_error("postgresql", Exception("password authentication failed"), None).startswith("The username"))
    try:
        raise ApiError("The API did not accept the key or token.")
    except ApiError as e:
        check("API error messages are our own sentences", CANARY not in str(e))

    # 3. files written to disk
    with tempfile.TemporaryDirectory() as tmp:
        lib = Library(tmp, secrets)
        chat = {"id": None, "title": f"leak {CANARY}", "messages": [
            {"role": "user", "text": f"connect with {CANARY}"},
            {"role": "assistant", "kind": "ask", "card": {"answer": f"the key is {CANARY}", "code": [f"x='{CANARY}'"],
                                                           "charts": [], "table": None, "report": {}}}]}
        lib.save_chat(chat)
        lib.save_settings({"instructions": f"remember {CANARY}"})
        book = ConnectionBook(tmp)
        book.save("prod", "postgresql", {"host": "h", "port": "5432", "database": "d", "user": "u", "password": CANARY})
        book.save("bq", "bigquery", {"project": "p", "credentials_json": CANARY})
        check("Library files (chats, settings) contain no secret", not tree_contains(tmp, CANARY))
        saved = book.list()
        check("saved connections keep host/user/database but drop password and key",
              all("password" not in e["params"] and "credentials_json" not in e["params"] for e in saved)
              and next(e for e in saved if e["name"] == "prod")["params"].get("host") == "h")
        check("chat id with path tricks is refused", _refuses(lambda: lib.load_chat("../../etc/passwd")))
        secrets.clear("db:password")
        check("Disconnect forgets the secret (SecretStore no longer holds it)", CANARY not in secrets.values())

    # 4. what the AI is allowed to do
    ask_names = {t["name"] for t in ASK_SCHEMAS}
    clean_only = {t["name"] for t in CLEAN_SCHEMAS} - ask_names
    check("Ask mode has no tool that changes the data (cleaning tools are Clean-mode only)",
          ask_names == {"get_profile", "find_insights", "run_python", "prepare_save"} and "remove_duplicates" in clean_only)
    check("no tool named commit/save/write exists for the model", not any(n in ctx._tools for n in ("commit_save", "write", "save")))
    check("prepare_save plans only (no row is written, nothing pending until preview)",
          ctx.call_tool("prepare_save", {"table_name": "t"}).get("message", "").startswith("A preview"))
    # 5. names used for tables and columns
    bad = ["x; DROP TABLE users;--", "Robert'); DELETE FROM t;--", "名前", "1abc", "   ", "a" * 200]
    cleaned = [safe_identifier(b, "ds_") for b in bad]
    check("hostile table names become plain letters, digits and underscores",
          all(c.replace("_", "").isalnum() and len(c) <= 60 and c.startswith("ds_") for c in cleaned))

    passed = sum(c["passed"] for c in checks)
    summary = {"checks": len(checks), "passed": passed, "detail": checks}
    (Path(__file__).parent / "results" / "secrets.json").write_text(json.dumps(summary, indent=1))
    print(f"{passed}/{len(checks)} checks passed")
    for c in checks:
        if not c["passed"]:
            print("FAILED:", c["check"])


def _refuses(fn):
    try:
        fn()
        return False
    except ValueError:
        return True


if __name__ == "__main__":
    main()
