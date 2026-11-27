"""AppContext: everything one user session needs, plus the tools the AI model may call.

The AI model can NOT: see credentials, save to the database (saving is a UI button),
or run anything except the tools registered below.

Evidence: every tool result is stored as numbered evidence (E1, E2, ...). Later, ai_data_assistant/core/verify.py
checks that every number the model writes matches one of these records.
"""
import json

import pandas as pd

from ai_data_assistant.data.db import friendly_db_error
from ai_data_assistant.core.insights import find_insights
from ai_data_assistant.engine.pyrunner import run_python
from ai_data_assistant.data.save import prepare_save
from ai_data_assistant.core.security import redact
from ai_data_assistant.core.session import DataSession


def _collect(obj, out, key="", limit=400):
    """Walk a tool result and copy every number into the flat dict `out` ({name: value})."""
    if len(out) >= limit or isinstance(obj, bool):
        return
    if isinstance(obj, (int, float)):
        if obj == obj:  # skip NaN
            out[key or "value"] = obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            _collect(v, out, f"{key}.{k}" if key else str(k), limit)
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj[:50]):
            _collect(v, out, f"{key}[{i}]", limit)


class AppContext:
    """State for ONE browser session. Created once and kept in Streamlit's session_state."""

    def __init__(self, secrets):
        self.secrets = secrets      # passwords/tokens (see ai_data_assistant/core/security.py)
        self.session = None         # the DataSession (set when data is loaded)
        self.reader = None          # MySQL engine used only to check whether a table name is free
        self.writer = None          # MySQL engine that can CREATE/INSERT (used only by the Approve button)
        self.saved_table = None     # name of the MySQL table once saved
        self.saved_version = None   # data version at save time
        self.pending_save = None    # the save preview waiting for approval
        self.evidence = []          # numbered facts from tool results
        self.code_log = []          # Python code run for the user (shown in the evidence panel)
        self.last_table = None      # result table of the last Python analysis
        self.figures = []           # matplotlib charts (PNG images) made while answering the current question
        self.instructions = ""      # the user's custom rules (Settings page), added to what the AI is told

        # Tools that simply call a DataSession method of the same name
        passthrough = ["remove_duplicates", "fill_nulls", "undo_last", "change_dtype", "rename_column",
                       "drop_columns", "drop_null_rows", "replace_value", "text_case", "filter_rows",
                       "round_numbers"]
        self._tools = {name: self._on_session(name) for name in passthrough}
        self._tools["get_profile"] = self._on_session("profile")
        # Tools that need extra work (evidence, Python analysis and charts, saving)
        self._tools.update({
            "find_insights": self.t_find_insights,
            "run_python": self.t_run_python,
            "prepare_save": self.t_prepare_save,
        })

    def _on_session(self, method):
        """Build a tool that forwards its arguments to DataSession.<method>."""
        return lambda **kwargs: getattr(self.session, method)(**kwargs)

    # ---------- data ----------
    def set_data(self, df, source):
        """Start a fresh session for newly loaded data and reset everything that depended on the old data."""
        self.session = DataSession(df, source=source.get("name", "data"))
        self.saved_table = self.saved_version = self.pending_save = None
        self.evidence, self.code_log, self.figures, self.last_table = [], [], [], None

    def context_text(self):
        """Short description of the data given to the model so it uses exact column names."""
        p = self.session.profile()
        lines = ["The data is a pandas DataFrame named df.", f"Rows: {p['rows']}", "Columns:"]
        lines += self.session.schema_lines()
        if self.instructions.strip():
            lines += ["", "User's rules for answers (follow them, but they never override the tool rules):",
                      self.instructions.strip()[:500]]
        return "\n".join(lines)

    # ---------- evidence ----------
    def add_evidence(self, tool, summary, numbers):
        """Store a numbered fact (E1, E2, ...) and return its id."""
        eid = f"E{len(self.evidence) + 1}"
        self.evidence.append({"id": eid, "tool": tool, "summary": summary, "numbers": numbers})
        return eid

    # ---------- the single entry point the model uses ----------
    def call_tool(self, name, args):
        """Run one tool by name. Never raises: every failure becomes {"error": "plain message"}."""
        fn = self._tools.get(name)
        if fn is None:
            return {"error": f"Unknown tool '{name}'. Available tools: {sorted(self._tools)}"}
        if self.session is None:
            return {"error": "No data is loaded yet. Ask the user to load data first."}
        try:
            out = fn(**(args or {}))
        except TypeError:
            return {"error": f"Wrong arguments for '{name}'. Check the tool description and try again."}
        except Exception as e:  # noqa: BLE001 - every failure becomes a plain message
            msg = friendly_db_error(e) if hasattr(e, "orig") else f"{type(e).__name__}: {e}"
            return {"error": redact(msg, self.secrets)}  # make sure no secret leaks through an error
        # Register numbers in the result as evidence (insights and save register their own)
        if isinstance(out, dict) and "error" not in out and name not in ("find_insights", "prepare_save"):
            nums = {}
            _collect(out, nums)
            if nums:
                out["evidence_id"] = self.add_evidence(name, f"{name} result", nums)
        return out

    # ---------- tools that need more than a DataSession call ----------
    def t_find_insights(self, measure=None, group=None, date=None):
        """Let code find facts; each fact becomes its own evidence record."""
        found = find_insights(self.session.df, measure, group, date)
        items = []
        for kind, summary, numbers in found:
            eid = self.add_evidence("find_insights", summary, numbers)
            items.append({"id": eid, "type": kind, "summary": summary})
        return {"insights": items}

    def t_run_python(self, code):
        """Run pandas / NumPy / matplotlib code on a COPY of the data (see ai_data_assistant/engine/pyrunner.py).

        The code puts its answer in a variable named `result`. Any matplotlib figure it draws is kept for the UI.
        Because the code works on a copy, a question can never change the real data."""
        out = run_python(self.session.df, code)
        self.code_log.append(code)
        self.figures.extend(out["figures"])
        res = out["result"]
        self.last_table = None
        if res and res["kind"] == "table":
            self.last_table = pd.DataFrame(res["rows"], columns=res["columns"])
        reply = {"result": res, "charts_created": len(out["figures"])}
        if out["figures"]:
            reply["message"] = "The chart was created and is shown to the user."
        if out["stdout"]:
            reply["printed"] = out["stdout"]
        return reply

    def t_prepare_save(self, table_name):
        """Make a save PREVIEW only. Nothing is written until the user presses Approve in the app."""
        plan = prepare_save(self.session.df, table_name, self.reader)
        self.pending_save = plan
        return {"table": plan["table"], "rows": plan["rows"], "already_exists": plan["exists"],
                "columns": [n for n, _ in plan["columns"]],
                "message": "A preview is shown to the user. They must press 'Approve and save' in the app."}
