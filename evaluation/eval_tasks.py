"""Evaluation 4: does the Python engine give the same answer as a direct pandas calculation?

For each of the 20 questions we run REFERENCE code (written by hand, standing in for what the model should write)
through the real engine and compare the numbers with pandas computed outside the sandbox. This measures the engine
and the evidence/verification pipeline, NOT the language model. (The model is measured by eval_llm.py.)
It also saves the real chart and evidence report used as figures in the portfolio.
Run:  python -m evaluation.eval_tasks
"""
import json
import time
from pathlib import Path

import pandas as pd

from ai_data_assistant.ai.tools import AppContext
from ai_data_assistant.core.security import SecretStore
from ai_data_assistant.core.verify import verify_story
from evaluation.questions import QUESTIONS

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(__file__).parent / "results"

REFERENCE_CODE = [
    "result = df['sales'].sum()",
    "result = df['profit'].mean()",
    "result = df['quantity'].median()",
    "result = len(df)",
    "result = int(df['sales'].isna().sum())",
    "result = df.groupby('region')['sales'].sum().max()",
    "result = df.groupby('region')['sales'].sum().min()",
    "result = df.groupby('category')['profit'].sum().min()",
    "result = df.groupby('category')['profit'].mean().max()",
    "result = df['sales'].max()",
    "result = df['sales'].corr(df['profit'])",
    "t = df.groupby('region')['sales'].sum()\nresult = t.max() / df['sales'].sum() * 100",
    "r = df.groupby('region')['sales'].sum()\nr.plot(kind='bar', color='#4F46E5')\nplt.title('Total sales by region')\nplt.ylabel('Sales')\nplt.tight_layout()\nresult = r.reset_index()",
    "r = df.groupby('category')['profit'].mean()\nr.plot(kind='bar', color='#4F46E5')\nplt.title('Average profit by category')\nplt.tight_layout()\nresult = r.reset_index()",
    "r = df.groupby('category')['sales'].sum()\nplt.pie(r, labels=r.index, autopct='%1.0f%%')\nresult = r.reset_index()",
    "m = df.groupby(df['order_date'].dt.to_period('M'))['sales'].sum()\nm.index = m.index.astype(str)\nm.plot(marker='o')\nplt.title('Total sales per month')\nplt.tight_layout()\nresult = m.max()",
    "result = df.groupby('region')['sales'].sum().nlargest(3).reset_index()",
    "result = df[df['region'] == 'East']['quantity'].mean()",
    "result = df[df['region'] == 'West']['profit'].sum()",
    "result = df['sales'].quantile(0.9)",
]


def numbers_in(res):
    if res is None:
        return []
    if res["kind"] == "table":
        vals = [v for row in res["rows"] for v in (row.values() if isinstance(row, dict) else row)]
        return [float(v) for v in vals if isinstance(v, (int, float)) and not isinstance(v, bool)]
    return [float(res["value"])] if isinstance(res.get("value"), (int, float)) else []


def main():
    ctx = AppContext(SecretStore())
    ctx.set_data(pd.read_csv(ROOT / "sample_data" / "sample_sales.csv"), {"name": "sample"})
    df = ctx.session.df
    rows, verified_tot, nums_tot = [], 0, 0
    for (q, kind, truth), code in zip(QUESTIONS, REFERENCE_CODE):
        expected = [float(x) for x in truth(df)]
        t = time.time()
        ctx.figures = []
        out = ctx.call_tool("run_python", {"code": code})
        secs = time.time() - t
        res = out.get("result") if "error" not in out else None
        got = numbers_in(res)
        correct = all(any(abs(g - e) <= max(abs(e) * 0.001, 0.005) for g in got) for e in expected)
        drew = out.get("charts_created", 0) > 0
        # An answer that quotes exactly the numbers of the evidence must verify
        eid = out.get("evidence_id")
        sentence = f"The result is {expected[0]:,.2f} [{eid}]." if eid else ""
        rep = verify_story(sentence, ctx.evidence) if sentence else {"verified": 0, "total_numbers": 0}
        if rep["total_numbers"] and rep["verified"] != rep["total_numbers"]:
            print("NOT VERIFIED:", q, expected[0], ctx.evidence[-1]["numbers"])
        verified_tot += rep["verified"]
        nums_tot += rep["total_numbers"]
        rows.append({"question": q, "numbers_correct": correct, "chart_requested": kind == "chart", "chart_drawn": drew,
                     "seconds": round(secs, 2)})
        if q.startswith("Calculate total sales by region"):
            (OUT / "figure_sales_by_region.png").write_bytes(ctx.figures[-1])
            (OUT / "example_evidence.json").write_text(json.dumps(
                {"question": q, "python_code": code, "evidence": ctx.evidence[-1], "verification": rep}, indent=1, default=str))
    asked = [r for r in rows if r["chart_requested"]]
    summary = {"questions": len(rows), "numbers_correct": sum(r["numbers_correct"] for r in rows),
               "charts_requested": len(asked), "charts_drawn": sum(r["chart_drawn"] for r in asked),
               "evidence_numbers_verified": f"{verified_tot}/{nums_tot}",
               "median_seconds": round(sorted(r["seconds"] for r in rows)[len(rows) // 2], 2),
               "max_seconds": max(r["seconds"] for r in rows), "detail": rows}
    (OUT / "tasks.json").write_text(json.dumps(summary, indent=1))
    print({k: v for k, v in summary.items() if k != "detail"})
    for r in rows:
        if not r["numbers_correct"] or (r["chart_requested"] and not r["chart_drawn"]):
            print("PROBLEM:", r)


if __name__ == "__main__":
    main()
