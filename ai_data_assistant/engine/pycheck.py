"""Safety check for Python code written by the AI model.

The model writes short pandas / NumPy / matplotlib snippets to answer questions. Before anything runs,
validate_code() must accept the code. It reads the code as a syntax tree (it does NOT run it) and refuses
anything that could touch files, the network, the operating system or the Python internals.

This check is one layer. The code also runs in a separate process with a locked-down worker
(see ai_data_assistant/engine/pyworker.py), so a mistake here does not give the code free access to your computer.
"""
import ast

MAX_CODE_CHARS = 4000

# Names the code may not use at all
BLOCKED_NAMES = {
    "open", "eval", "exec", "compile", "getattr", "setattr", "delattr", "hasattr", "globals", "locals", "vars",
    "dir", "input", "breakpoint", "exit", "quit", "help", "memoryview", "type", "object", "super",
    "os", "sys", "subprocess", "builtins", "importlib", "socket", "shutil", "pathlib", "pickle", "ctypes",
}

# Attribute names the code may not use (file access, system access, and ways to hop into other modules)
BLOCKED_ATTRS = {
    # reading and writing files
    "savefig", "save", "savez", "savez_compressed", "load", "loadtxt", "savetxt", "genfromtxt", "fromfile",
    "tofile", "memmap", "load_dataset", "get_dataset_names", "ExcelWriter", "HDFStore", "ExcelFile",
    "to_csv", "to_excel", "to_pickle", "to_sql", "to_json", "to_parquet", "to_hdf", "to_feather",
    "to_clipboard", "to_latex", "to_markdown", "to_xml", "to_stata", "to_orc", "to_gbq",
    # running code from strings
    "eval", "query", "format", "format_map", "system", "popen", "spawn", "fork", "environ", "getenv",
    # hopping from a library into modules that can reach the operating system
    "sys", "os", "importlib", "inspect", "logging", "threading", "subprocess", "builtins", "modules",
    "matplotlib", "io", "core", "util", "utils", "compat", "testing", "lib", "ctypeslib", "f2py",
    "distutils", "external", "api", "pickle", "pickler",
}


def _fail(msg):
    raise ValueError(msg)


def validate_code(code):
    """Return the code (stripped) if it is safe to run, otherwise raise ValueError with a plain-English reason."""
    code = str(code or "").strip("\n")
    if not code.strip():
        _fail("The code was empty. Write pandas code and put the final answer in a variable named result.")
    if len(code) > MAX_CODE_CHARS:
        _fail(f"The code is too long. Keep it under {MAX_CODE_CHARS} characters.")
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        _fail(f"The code has a syntax error on line {e.lineno}: {e.msg}.")

    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            _fail("Imports are not allowed (and not needed). These are already available: "
                  "df, pd (pandas), np (numpy), plt (matplotlib.pyplot), sns (seaborn), stats (scipy.stats).")
        if isinstance(node, (ast.Global, ast.Nonlocal, ast.ClassDef, ast.AsyncFunctionDef, ast.Await,
                             ast.Yield, ast.YieldFrom)):
            _fail("That kind of code is not allowed. Use simple pandas steps, loops and small functions.")
        if isinstance(node, ast.Name) and (node.id in BLOCKED_NAMES or node.id.startswith("__")):
            _fail(f"'{node.id}' is not allowed in analysis code.")
        if isinstance(node, ast.Attribute) and (node.attr.startswith(("_", "read_")) or node.attr in BLOCKED_ATTRS):
            _fail(f"'.{node.attr}' is not allowed in analysis code (no files, network or system access).")
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and "__" in node.value:
            _fail("Text containing double underscores is not allowed in analysis code.")
    return code
