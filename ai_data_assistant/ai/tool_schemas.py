"""The lists of tools the AI model is allowed to call.

A "tool" is a normal Python function in ai_data_assistant/ai/tools.py. The model cannot run anything else.
Each entry below tells the model the tool's name, what it does, and which arguments it takes.
Descriptions are short and simple because a small local model follows short text best.

Two lists:
  ASK_SCHEMAS   - tools for the Ask chat (step 5): insights, Python analysis and charts, save preview
  CLEAN_SCHEMAS - tools for the Clean chat (step 3): all the data-cleaning operations

There is deliberately NO tool that saves to the database or that accepts a password:
saving needs the user to press the Approve button in the app.
"""


def _obj(props=None, required=None):
    """Helper: build the JSON-schema 'object' wrapper every tool needs."""
    return {"type": "object", "properties": props or {}, "required": required or []}


_STR = {"type": "string"}

# ---------------- tools used in both chats ----------------
_PROFILE = {"name": "get_profile", "description": "Show rows, columns, null counts and duplicate count.",
            "input_schema": _obj()}
_DUPES = {"name": "remove_duplicates", "description": "Remove duplicate rows from the data.",
          "input_schema": _obj()}
_FILL = {"name": "fill_nulls",
         "description": "Replace null (missing) values. column is a column name or '*' for all columns.",
         "input_schema": _obj({"column": _STR,
                               "method": {"type": "string", "enum": ["auto", "mean", "median", "mode", "constant"]},
                               "value": _STR}, ["column"])}
_UNDO = {"name": "undo_last", "description": "Undo the last cleaning change.", "input_schema": _obj()}

# ---------------- tools only for the Ask chat ----------------
_INSIGHTS = {"name": "find_insights",
             "description": "Find facts, trends and patterns in the data. "
                            "Use for 'what is the trend' or 'tell me about the data'.",
             "input_schema": _obj({"measure": _STR, "group": _STR, "date": _STR})}
_PYTHON = {"name": "run_python",
           "description": "Do calculations and draw charts by running short Python code on the data. "
                          "The data is a pandas DataFrame named df; pd, np, plt (matplotlib), sns (seaborn) and "
                          "stats (scipy.stats) are ready. Do NOT import. Put the final table or number in a "
                          "variable named result. To draw a chart, use plt in the same code. "
                          "Example: result = df.groupby('region')['sales'].sum().reset_index(); "
                          "plt.bar(result['region'], result['sales'])",
           "input_schema": _obj({"code": _STR}, ["code"])}
_SAVE = {"name": "prepare_save",
         "description": "Prepare saving the data to a MySQL table. This only shows a preview; the user must approve.",
         "input_schema": _obj({"table_name": _STR}, ["table_name"])}

# ---------------- tools only for the Clean chat ----------------
_DTYPE = {"name": "change_dtype",
          "description": "Change a column's data type to number, integer, text, date, category or boolean.",
          "input_schema": _obj({"column": _STR,
                                "dtype": {"type": "string",
                                          "enum": ["number", "integer", "text", "date", "category", "boolean"]}},
                               ["column", "dtype"])}
_RENAME = {"name": "rename_column", "description": "Rename one column.",
           "input_schema": _obj({"old": _STR, "new": _STR}, ["old", "new"])}
_DROPCOLS = {"name": "drop_columns", "description": "Remove one or more columns.",
             "input_schema": _obj({"columns": {"type": "array", "items": _STR}}, ["columns"])}
_DROPNULL = {"name": "drop_null_rows",
             "description": "Remove rows that have missing values. column is a column name or '*' for any column.",
             "input_schema": _obj({"column": _STR})}
_REPLACE = {"name": "replace_value", "description": "Replace every cell equal to `old` with `new` in one column.",
            "input_schema": _obj({"column": _STR, "old": _STR, "new": _STR}, ["column", "old", "new"])}
_CASE = {"name": "text_case", "description": "Change text to lower, upper or title case, or strip extra spaces.",
         "input_schema": _obj({"column": _STR, "mode": {"type": "string", "enum": ["lower", "upper", "title", "strip"]}},
                              ["column", "mode"])}
_FILTER = {"name": "filter_rows",
           "description": "KEEP only rows where the column matches the condition (others are removed). "
                          "To remove rows where sales < 0, keep rows where sales >= 0.",
           "input_schema": _obj({"column": _STR,
                                 "operator": {"type": "string", "enum": ["==", "!=", ">", ">=", "<", "<=", "contains"]},
                                 "value": _STR}, ["column", "operator", "value"])}
_ROUND = {"name": "round_numbers", "description": "Round a numeric column to a number of decimals.",
          "input_schema": _obj({"column": _STR, "decimals": {"type": "integer"}}, ["column"])}

# The Ask chat cannot change your data (no cleaning tools): it only analyses, charts and previews a save.
ASK_SCHEMAS = [_PROFILE, _INSIGHTS, _PYTHON, _SAVE]
CLEAN_SCHEMAS = [_PROFILE, _DUPES, _FILL, _UNDO, _DTYPE, _RENAME, _DROPCOLS, _DROPNULL, _REPLACE, _CASE,
                 _FILTER, _ROUND]
