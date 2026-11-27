"""Read an uploaded file (CSV, TSV, Excel or JSON) into a pandas DataFrame, with plain-English errors."""
import io
import json
from pathlib import Path

import pandas as pd

SUPPORTED = ["csv", "tsv", "txt", "xlsx", "json"]
MAX_BYTES = 200 * 1024 * 1024


def read_upload(name, data):
    """Return a DataFrame for the uploaded file `name` with content `data` (bytes). Raises ValueError with a safe message."""
    ext = Path(str(name)).suffix.lower().lstrip(".")
    if ext not in SUPPORTED:
        raise ValueError(f"I can read {', '.join('.' + e for e in SUPPORTED)} files. '{name}' is not one of them.")
    if len(data) > MAX_BYTES:
        raise ValueError("That file is larger than 200 MB. Please use a smaller file.")
    try:
        if ext in ("csv", "tsv", "txt"):
            df = pd.read_csv(io.BytesIO(data), sep=None, engine="python")  # sep=None guesses , ; or tab
        elif ext == "xlsx":
            df = pd.read_excel(io.BytesIO(data), engine="openpyxl")
        else:
            payload = json.loads(data.decode("utf-8"))
            if isinstance(payload, dict):  # use the first list of records inside the object
                payload = next((v for v in payload.values() if isinstance(v, list)), [payload])
            df = pd.json_normalize(payload)
    except Exception:
        raise ValueError(f"I could not read '{name}'. Check that it is a valid {ext.upper()} file.")
    if df.empty or len(df.columns) == 0:
        raise ValueError(f"'{name}' has no rows to analyse.")
    return df
