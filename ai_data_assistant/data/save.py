"""Saving the cleaned data to MySQL in two safe stages:
    1. prepare_save()  builds a preview (table name, column types). It writes NOTHING.
    2. commit_save()   creates the table and inserts the rows, only after the user presses Approve.

commit_save() is NOT an AI tool. Only the Approve button in the interface calls it.

No SQL is written by hand anywhere in this project. The table is described with Python objects
(SQLAlchemy Table / Column / insert) and the library builds the statements. Values always travel as
bound parameters, and table and column names are sanitised first.
"""
import re

import pandas as pd


def safe_identifier(name, prefix=""):
    """Make a table/column name safe: lower case, letters/digits/underscores only, max 60 characters."""
    s = re.sub(r"[^0-9a-zA-Z_]", "_", str(name).strip().lower())
    s = re.sub(r"_+", "_", s).strip("_") or "col"
    if s[0].isdigit():
        s = "c_" + s
    return (prefix + s)[:60]


def mysql_type(series):
    """Pick a column type name (shown in the preview) that fits the pandas column."""
    if pd.api.types.is_bool_dtype(series):
        return "TINYINT(1)"
    if pd.api.types.is_integer_dtype(series):
        return "BIGINT"
    if pd.api.types.is_float_dtype(series):
        return "DOUBLE"
    if pd.api.types.is_datetime64_any_dtype(series):
        return "DATETIME"
    longest = series.dropna().astype(str).str.len().max() if series.notna().any() else 0
    return "VARCHAR(255)" if longest <= 255 else "TEXT"


def _sqlalchemy_type(name):
    """Turn a type name from mysql_type() into a SQLAlchemy type object."""
    from sqlalchemy import BigInteger, Boolean, DateTime, Double, String, Text
    return {"TINYINT(1)": Boolean, "BIGINT": BigInteger, "DOUBLE": Double, "DATETIME": DateTime,
            "VARCHAR(255)": lambda: String(255), "TEXT": Text}[name]()


def table_exists(engine, table):
    """True if a table with this name is already in the database."""
    from sqlalchemy import inspect
    return inspect(engine).has_table(table)


def prepare_save(df, table_name, reader_engine=None):
    """Build the save preview. Writes nothing. Table names get a 'ds_' prefix so they are easy to spot."""
    table = safe_identifier(table_name, "ds_")
    names, seen = [], set()
    for c in df.columns:
        n = safe_identifier(c)
        base, i = n, 2
        while n in seen:
            n, i = f"{base}_{i}", i + 1
        seen.add(n)
        names.append(n)
    types = [mysql_type(df[c]) for c in df.columns]
    exists = table_exists(reader_engine, table) if reader_engine is not None else False
    return {"table": table, "columns": list(zip(names, types)), "rows": int(len(df)),
            "exists": exists, "colnames": names}


def _python_value(v):
    """Convert one pandas/NumPy value to a plain Python value the database driver understands."""
    if v is None:
        return None
    if isinstance(v, pd.Timestamp):
        return v.to_pydatetime()
    if hasattr(v, "item"):  # NumPy numbers and booleans
        return v.item()
    return v


def commit_save(df, plan, writer_engine, reader_engine=None):
    """Create the table and insert the rows. Called ONLY by the Approve button."""
    from sqlalchemy import Column, MetaData, Table, insert

    # Check the live database first (someone may have created the table since the preview)
    if reader_engine is not None and table_exists(reader_engine, plan["table"]):
        raise ValueError("That table already exists. Choose a new name.")
    if plan.get("exists"):
        raise ValueError("That table already exists. Choose a new name.")

    table = Table(plan["table"], MetaData(),
                  *[Column(name, _sqlalchemy_type(kind)) for name, kind in plan["columns"]])
    clean = df.astype(object).where(df.notna(), None)  # pandas NaN / NaT -> NULL
    cols = plan["colnames"]
    rows = [{c: _python_value(v) for c, v in zip(cols, r)} for r in clean.itertuples(index=False, name=None)]
    with writer_engine.begin() as conn:  # one transaction: all rows are saved, or none
        table.create(conn)
        if rows:
            conn.execute(insert(table), rows)  # values are bound parameters
    return {"table": plan["table"], "rows": len(rows)}
