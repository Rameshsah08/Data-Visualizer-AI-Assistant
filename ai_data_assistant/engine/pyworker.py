"""The worker: runs ONE analysis snippet in its own Python process (started by ai_data_assistant/engine/pyrunner.py).

What the snippet can use:  df (a COPY of your data), pd, np, plt, sns, stats.
What it produces:          a variable named `result` (table, number or text) and/or matplotlib figures.

Safety, in layers:
  1. ai_data_assistant/engine/pycheck.py already refused unsafe code (checked again here).
  2. Only a small set of built-in functions is available (no open, no import).
  3. A Python "audit hook" (below) blocks starting programs, using the network and writing files
     outside the temporary folder. A hook cannot be removed once it is installed.
  4. The parent process stops this worker after a time limit and gives it a nearly empty environment
     (no passwords, no API keys).
Because it works on a copy, the snippet can never change your real data.
"""
import base64
import builtins
import contextlib
import io
import json
import os
import sys
import traceback

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # so pycheck can be imported in isolated mode

# Built-in functions the snippet may use (everything else, like open and __import__, does not exist for it)
SAFE_BUILTINS = {n: getattr(builtins, n)
                 for n in ("abs", "all", "any", "bool", "dict", "divmod", "enumerate", "filter", "float", "int",
                           "isinstance", "len", "list", "map", "max", "min", "pow", "print", "range", "reversed",
                           "round", "set", "slice", "sorted", "str", "sum", "tuple", "zip", "True", "False", "None",
                           "ValueError", "KeyError", "TypeError", "Exception")}

BLOCKED_EVENTS = {"os.system", "os.exec", "os.posix_spawn", "os.spawn", "os.fork", "os.forkpty", "os.kill",
                  "os.killpg", "subprocess.Popen", "socket.__new__", "socket.connect", "socket.bind",
                  "socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr", "socket.sendto",
                  "ctypes.dlopen", "ctypes.dlsym"}
PATH_EVENTS = {"os.remove", "os.rmdir", "os.rename", "os.mkdir", "os.chmod", "os.truncate", "os.symlink",
               "os.link", "shutil.rmtree", "shutil.copyfile", "shutil.move"}


def install_audit_hook(allowed_dirs):
    """Block dangerous actions for the rest of this process. Writes are allowed only inside allowed_dirs."""
    roots = tuple(os.path.realpath(d) + os.sep for d in allowed_dirs) + ("/dev/",)
    write_flags = os.O_WRONLY | os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_TRUNC

    def inside(p):
        try:
            p = os.path.realpath(os.fspath(p)) + os.sep
        except (TypeError, ValueError):
            return False
        return p.startswith(roots)

    def hook(event, args):
        if event in BLOCKED_EVENTS:
            raise PermissionError("blocked")
        if event == "open":
            path, mode, flags = args
            writing = (isinstance(flags, int) and flags & write_flags) or (isinstance(mode, str) and set(mode) & set("wax+"))
            if writing and not inside(path):
                raise PermissionError("blocked")
        elif event in PATH_EVENTS:
            for a in args[:2]:
                if isinstance(a, (str, bytes, os.PathLike)) and not inside(a):
                    raise PermissionError("blocked")

    sys.addaudithook(hook)


def to_jsonable(obj, pd, np):
    """Turn the snippet's `result` into something small we can send back as JSON."""
    if isinstance(obj, pd.Series):
        obj = obj.to_frame(obj.name if obj.name is not None else "value").reset_index()
    if isinstance(obj, pd.DataFrame):
        shown = obj.head(100)
        shown.columns = [str(c) for c in shown.columns]
        rows = json.loads(shown.to_json(orient="records", date_format="iso", double_precision=6))
        return {"kind": "table", "columns": list(shown.columns), "total_rows": int(len(obj)), "rows": rows}
    if isinstance(obj, (np.generic,)):
        obj = obj.item()
    if isinstance(obj, (bool, int, float, str)) or obj is None:
        if isinstance(obj, float) and obj != obj:
            obj = None
        return {"kind": "value", "value": obj}
    if isinstance(obj, (list, tuple, dict, set)):
        text = json.dumps(obj if not isinstance(obj, set) else sorted(obj, key=str), default=str)
        return {"kind": "value", "value": json.loads(text[:20000]) if len(text) <= 20000 else text[:500]}
    return {"kind": "text", "value": str(obj)[:500]}


def friendly_error(exc):
    """One plain line about what went wrong in the snippet, with its line number when known."""
    if isinstance(exc, PermissionError):
        return "That action is not allowed in the analysis sandbox (no files, network or programs)."
    line = None
    for frame in traceback.extract_tb(exc.__traceback__):
        if frame.filename == "<analysis>":
            line = frame.lineno
    where = f" (line {line})" if line else ""
    return f"{type(exc).__name__}: {str(exc)[:300]}{where}"


def main():
    pkl, codefile, outfile, workdir, cachedir = sys.argv[1:6]
    out = {"error": None, "result": None, "figures": [], "stdout": ""}
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        import numpy as np
        import pandas as pd

        namespace = {"df": pd.read_pickle(pkl), "pd": pd, "np": np, "plt": plt}
        try:
            import seaborn as sns
            namespace["sns"] = sns
        except ImportError:
            pass
        try:
            from scipy import stats
            namespace["stats"] = stats
        except ImportError:
            pass

        import pycheck
        with open(codefile, encoding="utf-8") as f:
            code = pycheck.validate_code(f.read())
        compiled = compile(code, "<analysis>", "exec")

        install_audit_hook([workdir, cachedir])  # from here on, dangerous actions are blocked
        namespace["__builtins__"] = SAFE_BUILTINS
        printed = io.StringIO()
        try:
            with contextlib.redirect_stdout(printed):
                exec(compiled, namespace)
        except Exception as e:  # noqa: BLE001 - any error in the snippet becomes a plain message
            out["error"] = friendly_error(e)
        out["stdout"] = printed.getvalue()[:2000]

        if out["error"] is None:
            for num in plt.get_fignums()[:4]:
                buf = io.BytesIO()
                plt.figure(num).savefig(buf, format="png", dpi=110, bbox_inches="tight")
                out["figures"].append(base64.b64encode(buf.getvalue()).decode())
            plt.close("all")
            result = namespace.get("result")
            if result is not None:
                out["result"] = to_jsonable(result, pd, np)
            elif not out["figures"]:
                out["error"] = ("Nothing to show. Put your final answer in a variable named result, "
                                "or draw a chart with plt.")
    except Exception as e:  # noqa: BLE001
        out["error"] = friendly_error(e)
    with open(outfile, "w", encoding="utf-8") as f:
        json.dump(out, f)


if __name__ == "__main__":
    main()
