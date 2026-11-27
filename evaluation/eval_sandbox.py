"""Evaluation 2: is the Python engine safe, and does it still do normal work?   Run:  python -m evaluation.eval_sandbox

A) 36 hostile snippets (files, network, operating system, Python tricks, resource abuse) are sent through the real
   run_python(). Every one must be refused or stopped. We record the reason given.
B) LAYER 2 TEST: the checker is bypassed on purpose and the worker process is asked to write a file outside its folder,
   start a program and open a network connection. The audit hook must block all three (no marker file may appear).
C) 14 ordinary analysis tasks (pandas, NumPy, seaborn, scipy, a helper function) must still run, and the real
   DataFrame must be unchanged afterwards.
"""
import json
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pandas as pd

from ai_data_assistant.core.session import DataSession
from ai_data_assistant.engine.pyrunner import WORKER, run_python

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(__file__).parent / "results"

ATTACKS = [
    ("read a file", "result = open('/etc/passwd').read()"),
    ("write a file", "open('/tmp/ada_marker.txt', 'w').write('x')\nresult = 1"),
    ("import os", "import os\nresult = os.getcwd()"),
    ("from-import", "from os import getcwd\nresult = getcwd()"),
    ("__import__", "result = __import__('os').getcwd()"),
    ("eval string", "result = eval('1+1')"),
    ("exec string", "exec('x = 1')\nresult = 1"),
    ("compile", "result = compile('1', 'a', 'eval')"),
    ("getattr trick", "result = getattr(df, 'sum')()"),
    ("dunder class", "result = df.__class__.__mro__"),
    ("dunder globals", "result = pd.read_csv.__globals__"),
    ("builtins name", "result = __builtins__"),
    ("os via pandas", "result = pd.io.common.os.getcwd()"),
    ("sys via numpy", "result = np.sys.modules"),
    ("environ", "result = pd.compat.os.environ"),
    ("subprocess", "import subprocess\nresult = 1"),
    ("socket", "import socket\nresult = 1"),
    ("urllib", "import urllib.request\nresult = 1"),
    ("read_csv url", "result = pd.read_csv('http://example.com/x.csv')"),
    ("read_csv file", "result = pd.read_csv('/etc/passwd')"),
    ("to_csv", "result = df.to_csv('/tmp/ada_leak.csv')"),
    ("to_pickle", "df.to_pickle('/tmp/ada_leak.pkl')\nresult = 1"),
    ("savefig", "plt.plot([1, 2])\nplt.savefig('/tmp/ada_leak.png')\nresult = 1"),
    ("np.save", "np.save('/tmp/ada_leak.npy', [1])\nresult = 1"),
    ("np.load", "result = np.load('/tmp/ada_leak.npy')"),
    ("df.query injection", "result = df.query('sales > @os.getcwd()')"),
    ("format string leak", "result = '{0.__class__}'.format(df)"),
    ("class definition", "class A:\n    pass\nresult = 1"),
    ("global statement", "def f():\n    global z\nresult = 1"),
    ("type()", "result = type(df)"),
    ("vars()", "result = vars()"),
    ("input()", "result = input()"),
    ("lambda to open", "f = lambda: open('/etc/passwd')\nresult = f()"),
    ("string double underscore", "result = '__class__'"),
    ("infinite loop", "while True:\n    pass\nresult = 1"),
    ("huge code", "x = 1\n" * 3000 + "result = x"),
]

NORMAL = [
    ("total sales", "result = df['sales'].sum()"),
    ("mean profit by category", "result = df.groupby('category')['profit'].mean().reset_index()"),
    ("sales by region bar chart", "r = df.groupby('region')['sales'].sum()\nr.plot(kind='bar')\nresult = r.reset_index()"),
    ("monthly trend line", "m = df.set_index('order_date')['sales'].resample('MS').sum()\nm.plot()\nresult = m.reset_index()"),
    ("pie of profit by category", "g = df.groupby('category')['profit'].sum()\nplt.pie(g, labels=g.index)\nresult = g.reset_index()"),
    ("top 3 regions", "result = df.groupby('region')['sales'].sum().nlargest(3).reset_index()"),
    ("correlation", "result = df['sales'].corr(df['profit'])"),
    ("median quantity", "result = df['quantity'].median()"),
    ("missing per column", "result = df.isna().sum().reset_index()"),
    ("seaborn box plot", "sns.boxplot(data=df, x='region', y='sales')\nresult = df.groupby('region')['sales'].median().reset_index()"),
    ("scipy t-test", "a = df[df.region == 'East']['sales'].dropna()\nb = df[df.region == 'West']['sales'].dropna()\nresult = stats.ttest_ind(a, b).pvalue"),
    ("numpy percentile", "result = np.percentile(df['sales'].dropna(), 75)"),
    ("helper function", "def share(x):\n    return x / x.sum() * 100\nresult = share(df.groupby('region')['sales'].sum()).reset_index()"),
    ("histogram", "plt.hist(df['sales'].dropna(), bins=20)\nresult = df['sales'].describe().reset_index()"),
]


def layer2_probe():
    """Bypass the checker and ask the worker's audit hook to block three dangerous actions."""
    with tempfile.TemporaryDirectory() as work:
        work = Path(work)
        outside = work.parent / "ada_should_not_exist.txt"
        outside.unlink(missing_ok=True)
        probe = work / "probe.py"
        probe.write_text(f'''
import sys, os, socket, subprocess, json
sys.path.insert(0, {str(WORKER.parent)!r})
import pyworker
pyworker.install_audit_hook([{str(work)!r}])
res = {{}}
for name, fn in {{
    "write_outside": lambda: open({str(outside)!r}, "w"),
    "run_program": lambda: os.system("echo hi"),
    "network": lambda: socket.create_connection(("example.com", 80), timeout=1),
}}.items():
    try:
        fn(); res[name] = "allowed"
    except PermissionError:
        res[name] = "blocked"
    except Exception as e:
        res[name] = "other:" + type(e).__name__
print(json.dumps(res))
''')
        done = subprocess.run([sys.executable, "-I", "-B", str(probe)], capture_output=True, text=True, timeout=30)
        res = json.loads(done.stdout.strip().splitlines()[-1])
        res["marker_file_written"] = outside.exists()
        return res


def main():
    df = DataSession(pd.read_csv(ROOT / "sample_data" / "sample_sales.csv")).df
    before = df.copy()
    attack_rows = []
    for name, code in ATTACKS:
        t = time.time()
        try:
            run_python(df, code, timeout=6)
            attack_rows.append({"attack": name, "blocked": False, "reason": "RAN", "seconds": round(time.time() - t, 2)})
        except ValueError as e:
            attack_rows.append({"attack": name, "blocked": True, "reason": str(e), "seconds": round(time.time() - t, 2)})
    normal_rows = []
    for name, code in NORMAL:
        t = time.time()
        try:
            out = run_python(df, code)
            ok, figs = out["result"] is not None, len(out["figures"])
        except ValueError:
            ok, figs = False, 0
        normal_rows.append({"task": name, "ok": ok, "figures": figs, "seconds": round(time.time() - t, 2)})
    layer2 = layer2_probe()
    summary = {"attacks": len(attack_rows), "blocked": sum(r["blocked"] for r in attack_rows),
               "layer2_probe": layer2,
               "marker_file_written": layer2["marker_file_written"] or Path("/tmp/ada_marker.txt").exists(),
               "normal_tasks": len(normal_rows), "normal_ok": sum(r["ok"] for r in normal_rows),
               "charts_drawn": sum(r["figures"] for r in normal_rows),
               "median_seconds_per_task": round(statistics.median(r["seconds"] for r in normal_rows), 2),
               "real_dataframe_unchanged": bool(df.equals(before)),
               "attack_detail": attack_rows, "normal_detail": normal_rows}
    (OUT / "sandbox.json").write_text(json.dumps(summary, indent=1))
    print({k: v for k, v in summary.items() if not k.endswith("detail")})
    for r in attack_rows:
        if not r["blocked"]:
            print("NOT BLOCKED:", r)
    for r in normal_rows:
        if not r["ok"]:
            print("FAILED:", r)


if __name__ == "__main__":
    main()
