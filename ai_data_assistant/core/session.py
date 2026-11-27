"""DataSession: holds the DataFrame and does ALL data cleaning.

Why this file matters
---------------------
The AI model never edits data itself. It only *asks* for one of the methods below
(through ai_data_assistant/ai/tools.py) and this code does the real work. That keeps every change
predictable, logged and undoable.

Every method that changes data follows the same pattern:
    1. validate the input   (return {"error": "..."} if something is wrong)
    2. self._snap()         (save a copy of the data so Undo works)
    3. change self.df
    4. self.log.append(...) (plain-English line shown in the Change log)
"""
import re
import warnings

import numpy as np
import pandas as pd

# Allowed values for the cleaning tools
DTYPES = {"number", "integer", "text", "date", "category", "boolean"}
OPERATORS = ["==", "!=", ">", ">=", "<", "<=", "contains"]
# Text values that really mean "missing"
NULL_MARKERS = {"", "na", "n/a", "null", "none", "nan", "-", "?"}


def text_columns(df):
    """Names of the text columns (works for pandas 2 'object' and pandas 3 'str')."""
    return [c for c in df.columns
            if not pd.api.types.is_numeric_dtype(df[c]) and not pd.api.types.is_datetime64_any_dtype(df[c])
            and not pd.api.types.is_bool_dtype(df[c])
            and (pd.api.types.is_object_dtype(df[c]) or pd.api.types.is_string_dtype(df[c]))]


def clean_name(c):
    """'Order Date!' -> 'order_date'. Lower case, safe for SQL, never starts with a digit."""
    s = re.sub(r"[^0-9a-zA-Z]+", "_", str(c).strip().lower()).strip("_") or "col"
    return "c_" + s if s[0].isdigit() else s


class DataSession:
    """One loaded dataset plus its change log and undo history."""

    def __init__(self, df, source="uploaded data"):
        self.source = source      # where the data came from (shown in the UI)
        self.df = df.copy()       # the working copy that all tools change
        self.history = []         # older versions of df, used by undo_last()
        self.log = []             # plain-English list of everything that happened
        self.version = 0          # goes up on every change (used to know if MySQL is out of date)
        self._prepare()

    # ------------------------------------------------------------------
    # First-time preparation (runs once when data is loaded)
    # ------------------------------------------------------------------
    def _prepare(self):
        """Automatic tidy-up: clean column names, turn 'N/A' into nulls, detect numbers and dates."""
        # 1. Standard column names (and make sure none are duplicated)
        names, seen = [], set()
        for c in self.df.columns:
            n = clean_name(c)
            base, i = n, 2
            while n in seen:
                n, i = f"{base}_{i}", i + 1
            seen.add(n)
            names.append(n)
        if names != [str(c) for c in self.df.columns]:
            self.df.columns = names
            self.log.append("Standardised column names (lower case, underscores)")

        # 2. Look at every text column
        for c in text_columns(self.df):
            s = self.df[c].map(lambda v: v.strip() if isinstance(v, str) else v)
            # placeholders such as "N/A" or "-" become real nulls
            marker = s.map(lambda v: isinstance(v, str) and v.lower() in NULL_MARKERS)
            if marker.any():
                s = s.mask(marker, np.nan)
                self.log.append(f"{c}: {int(marker.sum())} placeholder values (like N/A) turned into nulls")
            valid = int(s.notna().sum())
            if valid:
                # if >90% of values look like numbers, the column is numeric
                num = pd.to_numeric(s, errors="coerce")
                if num.notna().sum() / valid > 0.9:
                    self.df[c] = num
                    self.log.append(f"{c}: converted text to numbers")
                    continue
                # otherwise, if >90% look like dates, it is a date column
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    try:
                        dt = pd.to_datetime(s, errors="coerce", format="mixed")
                    except (TypeError, ValueError):
                        dt = pd.to_datetime(s, errors="coerce")
                if dt.notna().sum() / valid > 0.9:
                    self.df[c] = dt
                    self.log.append(f"{c}: converted text to dates")
                    continue
            self.df[c] = s

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _snap(self):
        """Save the current data so the next change can be undone."""
        self.history.append(self.df.copy())
        self.version += 1

    def _missing(self, cols):
        """Return an error dict if any column name does not exist, else None."""
        bad = [c for c in cols if c not in self.df.columns]
        if bad:
            return {"error": f"Columns not found: {bad}. Available: {list(self.df.columns)}"}
        return None

    def profile(self):
        """Quick facts about the data: size, column types, null counts, duplicates, date ranges."""
        d = self.df
        prof = {
            "rows": int(len(d)),
            "columns": {c: str(t) for c, t in d.dtypes.items()},
            "nulls": {c: int(n) for c, n in d.isna().sum().items() if n},
            "duplicates": int(d.duplicated().sum()),
        }
        periods = {}
        for c in d.select_dtypes(include="datetime").columns:
            if d[c].notna().any():
                periods[c] = f"{d[c].min():%Y-%m-%d} to {d[c].max():%Y-%m-%d}"
        if periods:
            prof["periods"] = periods
        return prof

    def schema_lines(self):
        """One line per column, e.g. '- sales (float64)'. Shown to the AI so it uses exact names."""
        return [f"- {c} ({t})" for c, t in self.profile()["columns"].items()]

    # ------------------------------------------------------------------
    # Cleaning tools
    # ------------------------------------------------------------------
    def remove_duplicates(self):
        """Delete rows that are exact copies of an earlier row."""
        n = int(self.df.duplicated().sum())
        if n == 0:
            return {"removed": 0, "rows_now": int(len(self.df)), "message": "No duplicate rows found."}
        self._snap()
        self.df = self.df.drop_duplicates().reset_index(drop=True)
        self.log.append(f"Removed {n} duplicate rows")
        return {"removed": n, "rows_now": int(len(self.df))}

    def fill_nulls(self, column="*", method="auto", value=None):
        """Fill missing values. column='*' means every column.

        method: mean / median / mode / constant, or 'auto' (median if the numbers are skewed,
        mean otherwise, and the most common value for text).
        """
        cols = list(self.df.columns) if column in ("*", "all", None) else [column]
        err = self._missing(cols)
        if err:
            return err
        if method not in ("auto", "mean", "median", "mode", "constant"):
            return {"error": "method must be auto, mean, median, mode or constant."}
        todo = [c for c in cols if self.df[c].isna().any()]
        if not todo:
            return {"message": "No nulls to fill."}
        self._snap()
        report = {}
        for c in todo:
            s = self.df[c]
            n = int(s.isna().sum())
            if pd.api.types.is_datetime64_any_dtype(s):
                report[c] = "skipped (dates are not filled automatically)"
                continue
            numeric = pd.api.types.is_numeric_dtype(s)
            m = method
            if m == "auto":
                m = ("median" if abs(float(s.skew())) > 1 else "mean") if numeric else "mode"
            if m in ("mean", "median") and not numeric:
                report[c] = f"skipped ({m} needs numbers)"
                continue
            if m == "constant":
                if value is None:
                    report[c] = "skipped (no value given)"
                    continue
                fill = pd.to_numeric(value, errors="coerce") if numeric else value
                if numeric and pd.isna(fill):
                    report[c] = "skipped (value is not a number)"
                    continue
            elif m == "mean":
                fill = float(s.mean())
            elif m == "median":
                fill = float(s.median())
            else:
                mode = s.mode()
                if mode.empty:
                    report[c] = "skipped (no common value)"
                    continue
                fill = mode.iloc[0]
            self.df[c] = s.fillna(fill)
            shown = round(fill, 2) if isinstance(fill, float) else fill
            report[c] = f"{n} nulls filled with {m} ({shown})"
            self.log.append(f"{c}: {report[c]}")
        return {"report": report}

    def change_dtype(self, column, dtype):
        """Convert one column to number / integer / text / date / category / boolean."""
        err = self._missing([column])
        if err:
            return err
        if dtype not in DTYPES:
            return {"error": f"dtype must be one of {sorted(DTYPES)}."}
        s = self.df[column]
        before_nulls = int(s.isna().sum())

        if dtype in ("number", "integer"):
            if pd.api.types.is_numeric_dtype(s):
                new = s
            else:  # remove thousands separators like "1,200" before converting
                new = pd.to_numeric(s.astype("string").str.replace(",", "", regex=False), errors="coerce")
            if dtype == "integer":
                if new.isna().any():
                    return {"error": f"'{column}' has missing or non-numeric values, so it cannot become whole "
                                     "numbers. Fill or remove the nulls first, or use dtype 'number'."}
                new = new.round().astype("int64")
        elif dtype == "date":
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                try:
                    new = pd.to_datetime(s, errors="coerce", format="mixed")
                except (TypeError, ValueError):
                    new = pd.to_datetime(s, errors="coerce")
        elif dtype == "boolean":
            truth = {"true": True, "yes": True, "y": True, "1": True,
                     "false": False, "no": False, "n": False, "0": False}
            new = s.map(lambda v: truth.get(str(v).strip().lower()) if pd.notna(v) else None)
            if new.isna().sum() > before_nulls:
                return {"error": f"Some values in '{column}' are not yes/no or true/false, so I left it unchanged."}
        else:  # text or category
            new = s.astype("string").astype(object).where(s.notna(), np.nan)
            if dtype == "category":
                new = new.astype("category")

        # Safety: refuse if most values could not be converted (the user probably picked the wrong type)
        lost = int(new.isna().sum()) - before_nulls
        if lost > len(s) * 0.5:
            return {"error": f"Most values in '{column}' could not be read as {dtype}, so I left it unchanged."}
        self._snap()
        self.df[column] = new
        self.log.append(f"{column}: changed type to {dtype}"
                        + (f" ({lost} values could not be read and became nulls)" if lost > 0 else ""))
        return {"column": column, "new_type": str(self.df[column].dtype), "unreadable_values_now_null": max(lost, 0)}

    def rename_column(self, old, new):
        """Rename one column (the new name is made SQL-safe)."""
        err = self._missing([old])
        if err:
            return err
        name = clean_name(new)
        if name in self.df.columns and name != old:
            return {"error": f"A column named '{name}' already exists."}
        self._snap()
        self.df = self.df.rename(columns={old: name})
        self.log.append(f"Renamed column {old} to {name}")
        return {"old": old, "new": name}

    def drop_columns(self, columns):
        """Remove one or more columns (never all of them)."""
        columns = [columns] if isinstance(columns, str) else list(columns or [])
        err = self._missing(columns)
        if err:
            return err
        if not columns:
            return {"error": "No columns given."}
        if len(columns) >= len(self.df.columns):
            return {"error": "That would remove every column."}
        self._snap()
        self.df = self.df.drop(columns=columns)
        self.log.append(f"Removed columns: {', '.join(columns)}")
        return {"removed_columns": columns, "columns_now": int(len(self.df.columns))}

    def drop_null_rows(self, column="*"):
        """Remove rows that have a missing value (in one column, or in any column if '*')."""
        cols = list(self.df.columns) if column in ("*", "all", None) else [column]
        err = self._missing(cols)
        if err:
            return err
        mask = self.df[cols].isna().any(axis=1)
        n = int(mask.sum())
        if n == 0:
            return {"removed": 0, "message": "No rows with missing values."}
        self._snap()
        self.df = self.df[~mask].reset_index(drop=True)
        self.log.append(f"Removed {n} rows with missing values" + ("" if len(cols) > 1 else f" in {cols[0]}"))
        return {"removed": n, "rows_now": int(len(self.df))}

    def replace_value(self, column, old, new):
        """Replace every cell equal to `old` with `new` in one column."""
        err = self._missing([column])
        if err:
            return err
        s = self.df[column]
        if pd.api.types.is_numeric_dtype(s):
            o, n = pd.to_numeric(old, errors="coerce"), pd.to_numeric(new, errors="coerce")
            if pd.isna(o) or pd.isna(n):
                return {"error": f"'{column}' is numeric, so both values must be numbers."}
            hit = s == o
        else:
            o, n = str(old), str(new)
            hit = s.astype("string") == o
        count = int(hit.sum())
        if count == 0:
            return {"replaced": 0, "message": f"No value '{old}' found in {column}."}
        self._snap()
        self.df[column] = s.mask(hit, n)
        self.log.append(f"{column}: replaced '{old}' with '{new}' in {count} rows")
        return {"replaced": count}

    def text_case(self, column, mode):
        """Change text to lower / upper / title case, or strip extra spaces."""
        err = self._missing([column])
        if err:
            return err
        if mode not in ("lower", "upper", "title", "strip"):
            return {"error": "mode must be lower, upper, title or strip."}
        if column not in text_columns(self.df):
            return {"error": f"'{column}' is not a text column."}
        fn = {"lower": str.lower, "upper": str.upper, "title": str.title, "strip": str.strip}[mode]
        new = self.df[column].map(lambda v: fn(v) if isinstance(v, str) else v)
        changed = int((new.fillna("") != self.df[column].fillna("")).sum())
        if changed == 0:
            return {"changed": 0, "message": "Nothing needed to change."}
        self._snap()
        self.df[column] = new
        self.log.append(f"{column}: removed extra spaces in {changed} rows" if mode == "strip"
                        else f"{column}: text set to {mode} case in {changed} rows")
        return {"changed": changed}

    def filter_rows(self, column, operator, value):
        """KEEP only the rows that match the condition; all other rows are removed."""
        err = self._missing([column])
        if err:
            return err
        if operator not in OPERATORS:
            return {"error": f"operator must be one of {OPERATORS}."}
        s = self.df[column]
        try:
            if operator == "contains":
                keep = s.astype("string").str.contains(str(value), case=False, na=False, regex=False)
            else:
                # convert the typed value to the same type as the column before comparing
                if pd.api.types.is_numeric_dtype(s):
                    v = pd.to_numeric(value, errors="raise")
                elif pd.api.types.is_datetime64_any_dtype(s):
                    v = pd.to_datetime(value)
                else:
                    v = str(value)
                keep = {"==": s == v, "!=": s != v, ">": s > v, ">=": s >= v, "<": s < v, "<=": s <= v}[operator]
        except (ValueError, TypeError):
            return {"error": f"Cannot compare '{column}' with '{value}'."}
        keep = keep.fillna(False)
        removed = int((~keep).sum())
        if keep.sum() == 0:
            return {"error": "That would remove every row, so I did nothing."}
        if removed == 0:
            return {"removed": 0, "message": "Every row already matches."}
        self._snap()
        self.df = self.df[keep].reset_index(drop=True)
        self.log.append(f"Kept rows where {column} {operator} {value}; removed {removed} rows")
        return {"removed": removed, "rows_now": int(len(self.df))}

    def round_numbers(self, column, decimals=0):
        """Round a numeric column to a number of decimal places."""
        err = self._missing([column])
        if err:
            return err
        if not pd.api.types.is_numeric_dtype(self.df[column]):
            return {"error": f"'{column}' is not numeric."}
        try:
            d = int(decimals)
        except (TypeError, ValueError):
            return {"error": "decimals must be a whole number."}
        self._snap()
        self.df[column] = self.df[column].round(d)
        self.log.append(f"{column}: rounded to {d} decimals")
        return {"column": column, "decimals": d}

    def undo_last(self):
        """Go back to the data as it was before the last change."""
        if not self.history:
            return {"message": "Nothing to undo."}
        self.df = self.history.pop()
        self.version += 1
        self.log.append("Undid the last change")
        return {"rows_now": int(len(self.df))}
