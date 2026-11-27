"""Run AI-written pandas / NumPy / matplotlib code safely and return the answer.

run_python(df, code) does this:
    1. validate_code()  - refuse unsafe code (ai_data_assistant/engine/pycheck.py)
    2. save a COPY of the data to a temporary folder
    3. start ai_data_assistant/engine/pyworker.py in a separate Python process with a nearly empty environment and a time limit
    4. read back the result table / number and any matplotlib charts (as PNG images)
The temporary folder is deleted afterwards. Your real DataFrame is never changed.
"""
import base64
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from ai_data_assistant.engine.pycheck import validate_code

WORKER = Path(__file__).with_name("pyworker.py")
# matplotlib builds a font cache the first time. Keeping it here makes later runs fast.
CACHE_DIR = Path(tempfile.gettempdir()) / "ai_data_assistant_mpl"


def run_python(df, code, timeout=30):
    """Run validated code on a copy of df. Returns {'result', 'figures', 'stdout'}; raises ValueError with a plain message."""
    code = validate_code(code)
    CACHE_DIR.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="ada_") as work:
        work = Path(work)
        (work / "code.py").write_text(code, encoding="utf-8")
        df.to_pickle(work / "df.pkl")
        # The worker gets no passwords or keys: only what Python needs to start.
        env = {"PATH": os.environ.get("PATH", ""), "HOME": str(work), "MPLCONFIGDIR": str(CACHE_DIR),
               "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1"}
        cmd = [sys.executable, "-I", "-B", str(WORKER), str(work / "df.pkl"), str(work / "code.py"),
               str(work / "out.json"), str(work), str(CACHE_DIR)]
        try:
            subprocess.run(cmd, cwd=work, env=env, capture_output=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            raise ValueError(f"The analysis took longer than {timeout} seconds and was stopped. "
                             "Try a simpler calculation.")
        out_file = work / "out.json"
        if not out_file.exists():
            raise ValueError("The analysis could not run. Please try a simpler request.")
        out = json.loads(out_file.read_text(encoding="utf-8"))
    if out["error"]:
        raise ValueError(out["error"])
    return {"result": out["result"], "stdout": out["stdout"],
            "figures": [base64.b64decode(f) for f in out["figures"]]}
