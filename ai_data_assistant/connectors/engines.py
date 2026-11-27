"""Turn connection details into a SQLAlchemy engine, browse tables and load one into a pandas DataFrame.

Everything here is Python: the engine is described with objects (URL, Table, select) and the data comes
back as a DataFrame that the rest of the app analyses with pandas. No SQL text is written by hand.
"""
import importlib
import json

import pandas as pd

from ai_data_assistant.connectors.registry import CONNECTORS
from ai_data_assistant.core.security import redact
from ai_data_assistant.data.db import friendly_db_error

DEFAULT_LIMIT = 5000


def validate_params(kind, params):
    """Return a plain-English problem with the form, or None if it is complete."""
    missing = [f["label"] for f in CONNECTORS[kind]["fields"]
               if not f.get("optional") and not str(params.get(f["key"], "")).strip()]
    if missing:
        return "Please fill in: " + ", ".join(missing) + "."
    if "port" in params and not str(params["port"]).strip().isdigit():
        return "The port must be a number."
    if kind == "bigquery":
        try:
            info = json.loads(params["credentials_json"])
            if not isinstance(info, dict) or "private_key" not in info:
                raise ValueError
        except ValueError:
            return "The BigQuery key must be the JSON file of a service account."
    return None


def driver_settings(kind, params):
    """Describe the connection as plain data: (URL fields, connect_args, extra engine options).

    This is a pure function (no network, no libraries needed), so it can be tested on its own."""
    p = {k: (v.strip() if isinstance(v, str) else v) for k, v in params.items()}
    if kind == "postgresql":
        return ({"drivername": "postgresql+psycopg2", "username": p["user"], "password": p["password"],
                 "host": p["host"], "port": int(p["port"]), "database": p["database"]},
                {"connect_timeout": 5}, {})
    if kind == "mysql":
        return ({"drivername": "mysql+pymysql", "username": p["user"], "password": p["password"],
                 "host": p["host"], "port": int(p["port"]), "database": p["database"]},
                {"connect_timeout": 5}, {})
    if kind == "sqlite":
        return {"drivername": "sqlite", "database": p["path"]}, {}, {}
    if kind == "snowflake":
        database = p["database"] + (f"/{p['schema']}" if p.get("schema") else "")
        query = {"warehouse": p["warehouse"]}
        if p.get("role"):
            query["role"] = p["role"]
        return ({"drivername": "snowflake", "username": p["user"], "password": p["password"],
                 "host": p["account"], "database": database, "query": query}, {}, {})
    if kind == "bigquery":
        return ({"drivername": "bigquery", "host": p["project"], "database": p.get("dataset") or None},
                {}, {"credentials_info": json.loads(p["credentials_json"])})
    raise ValueError(f"Unknown connector: {kind}")


def friendly_error(kind, exc, secrets=None):
    """A plain sentence for a connection failure. Never repeats the original text (it may hold a password)."""
    if getattr(exc, "orig", None) is not None and kind == "mysql":
        return friendly_db_error(exc)
    text = redact(str(exc), secrets).lower()
    if any(w in text for w in ("password authentication failed", "incorrect username or password", "access denied",
                               "authentication failed", "invalid credentials", "invalid_grant", "unauthenticated")):
        return "The username, password or key was not accepted. Check them and try again."
    if any(w in text for w in ("could not connect", "connection refused", "could not translate host", "name or service",
                               "timed out", "timeout", "unreachable", "no route to host", "can't connect")):
        return "I could not reach the server. Check the host and port, your network, and that the server allows your IP address."
    if any(w in text for w in ("does not exist", "unknown database", "not found", "no such")):
        return "That database, project, warehouse or file was not found. Check the name."
    if any(w in text for w in ("permission denied", "not authorized", "insufficient privileges", "forbidden")):
        return "This account does not have permission for that. Ask the administrator for read access."
    return "The connection failed for an unexpected reason. Check the details and try again."


def build_engine(kind, params, secrets=None):
    """Create and test an engine. Returns (engine, None) on success or (None, plain-English message)."""
    problem = validate_params(kind, params)
    if problem:
        return None, problem
    spec = CONNECTORS[kind]
    if spec["module"]:
        try:
            importlib.import_module(spec["module"])
        except ImportError:
            return None, f"The {spec['label']} driver is not installed. Run: pip install {spec['package']}"
    from sqlalchemy import create_engine
    from sqlalchemy.engine import URL

    url_fields, connect_args, options = driver_settings(kind, params)
    try:
        engine = create_engine(URL.create(**url_fields), connect_args=connect_args, pool_pre_ping=True, **options)
        with engine.connect():  # opening a connection proves the login works
            pass
        return engine, None
    except Exception as e:  # noqa: BLE001 - every failure becomes a plain message
        return None, friendly_error(kind, e, secrets)


def list_tables(engine, kind, limit=300):
    """Tables you can read: [{'schema': ..., 'table': ..., 'label': 'schema.table'}]. Uses SQLAlchemy's inspector."""
    from sqlalchemy import inspect

    insp = inspect(engine)
    schemas = [None]
    if kind in ("postgresql", "bigquery", "snowflake"):
        hidden = {"information_schema", "pg_catalog", "pg_toast"}
        schemas = [s for s in insp.get_schema_names() if s.lower() not in hidden]
        if kind == "bigquery" and getattr(engine.url, "database", None):
            schemas = [None]  # a dataset was given, so use it directly
    out = []
    for schema in schemas:
        for table in insp.get_table_names(schema=schema):
            out.append({"schema": schema, "table": table, "label": f"{schema}.{table}" if schema else table})
            if len(out) >= limit:
                return out
    return out


def load_table(engine, table, schema=None, limit=DEFAULT_LIMIT):
    """Read up to `limit` rows of one table into a DataFrame (a Table object and select(), not SQL text)."""
    from sqlalchemy import MetaData, Table, select

    t = Table(table, MetaData(), schema=schema, autoload_with=engine)
    with engine.connect() as conn:
        return pd.read_sql(select(t).limit(int(limit)), conn)
