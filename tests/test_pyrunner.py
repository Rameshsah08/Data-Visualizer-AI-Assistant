"""Tests for AI-written Python: what is refused, what runs, and that it cannot touch files or your data."""
import pandas as pd
import pytest

from ai_data_assistant.engine.pycheck import validate_code
from ai_data_assistant.engine.pyrunner import run_python


def sample():
    return pd.DataFrame({"region": ["East", "West", "East", "West", "North"],
                         "sales": [10.0, 20.0, 30.0, 40.0, 5.0]})


# ---------- the checker refuses unsafe code ----------
@pytest.mark.parametrize("code", [
    "import os",
    "from os import system",
    "open('/etc/passwd').read()",
    "__import__('os').system('ls')",
    "eval('1+1')",
    "exec('x=1')",
    "getattr(df, 'sum')()",
    "df.__class__",
    "df.to_csv('x.csv')",
    "pd.read_csv('x.csv')",
    "plt.savefig('x.png')",
    "plt.sys.modules['os'].system('ls')",
    "np.load('x.npy')",
    "sns.load_dataset('tips')",
    "'{0.__class__}'.format(df)",
    "df.query('sales > 1')",
    "x = '__class__'",
    "class A: pass",
    "def f(:",
    "",
])
def test_checker_refuses(code):
    with pytest.raises(ValueError):
        validate_code(code)


def test_checker_accepts_normal_pandas():
    validate_code("result = df.groupby('region')['sales'].sum().reset_index()\nplt.bar(result['region'], result['sales'])")
    validate_code("totals = {}\nfor r, g in df.groupby('region'):\n    totals[r] = g['sales'].sum()\nresult = pd.Series(totals)")
    validate_code("result = f\"{df['sales'].mean():.2f}\"")


# ---------- the runner does real work ----------
def test_total_sales_by_region_and_bar_chart():
    out = run_python(sample(), "result = df.groupby('region')['sales'].sum().reset_index()\n"
                               "plt.bar(result['region'], result['sales'])\nplt.title('Total sales by region')")
    rows = {r["region"]: r["sales"] for r in out["result"]["rows"]}
    assert rows == {"East": 40.0, "North": 5.0, "West": 60.0}
    assert len(out["figures"]) == 1 and out["figures"][0][:4] == b"\x89PNG"


def test_scalar_series_and_numpy_results():
    assert run_python(sample(), "result = df['sales'].mean()")["result"] == {"kind": "value", "value": 21.0}
    assert run_python(sample(), "result = np.median(df['sales'])")["result"]["value"] == 20.0
    series = run_python(sample(), "result = df.groupby('region')['sales'].mean()")["result"]
    assert series["kind"] == "table" and series["columns"] == ["region", "sales"]


def test_scipy_and_seaborn_are_available():
    out = run_python(sample(), "result = stats.pearsonr(df.index, df['sales'])[0]\nsns.barplot(data=df, x='region', y='sales')")
    assert isinstance(out["result"]["value"], float) and len(out["figures"]) == 1


def test_real_data_is_never_changed():
    df = sample()
    before = df.copy()
    run_python(df, "df['sales'] = 0\nresult = df['sales'].sum()")
    assert df.equals(before)


# ---------- errors are plain messages ----------
def test_runtime_errors_say_what_and_where():
    with pytest.raises(ValueError, match=r"KeyError.*line 2"):
        run_python(sample(), "x = 1\nresult = df['nope'].sum()")


def test_must_produce_something():
    with pytest.raises(ValueError, match="result"):
        run_python(sample(), "x = df['sales'].sum()")


def test_runaway_code_is_stopped():
    with pytest.raises(ValueError, match="took longer"):
        run_python(sample(), "while True:\n    pass", timeout=8)


# ---------- the sandbox still holds even if the checker is bypassed ----------
def test_worker_blocks_files_programs_and_network(tmp_path):
    """Even if unsafe code got past the checker, the worker's audit hook must block it."""
    import json
    import subprocess
    import sys
    from ai_data_assistant.engine.pyrunner import WORKER

    outside = tmp_path.parent / "should_not_exist.txt"
    probe = tmp_path / "probe.py"
    probe.write_text(f'''
import sys, os, socket, subprocess
sys.path.insert(0, {str(WORKER.parent)!r})
import pyworker
pyworker.install_audit_hook([{str(tmp_path)!r}])
results = {{}}
for name, fn in {{
    "write_outside": lambda: open({str(outside)!r}, "w"),
    "run_program": lambda: os.system("echo hi"),
    "popen": lambda: subprocess.Popen(["echo", "hi"]),
    "network": lambda: socket.create_connection(("example.com", 80), timeout=1),
    "write_inside": lambda: open({str(tmp_path / "ok.txt")!r}, "w").close(),
}}.items():
    try:
        fn(); results[name] = "allowed"
    except PermissionError:
        results[name] = "blocked"
    except Exception as e:
        results[name] = "other:" + type(e).__name__
print(__import__("json").dumps(results))
''')
    done = subprocess.run([sys.executable, "-I", "-B", str(probe)], capture_output=True, text=True, timeout=30)
    res = json.loads(done.stdout.strip().splitlines()[-1])
    assert res["write_outside"] == res["run_program"] == res["popen"] == res["network"] == "blocked"
    assert res["write_inside"] == "allowed"
    assert not outside.exists()
