"""Evaluation 5: how well does the real language model (Ollama, qwen2.5:3b) do?  RUN THIS ON YOUR OWN COMPUTER.

It asks the 20 questions in questions.py twice: once with the answer checker's rewrite loop switched off
(first attempt only) and once with it on (up to 2 rewrites). Everything is saved to evaluation/results/.

    1. ollama serve            (or open the Ollama app) and  ollama pull qwen2.5:3b
    2. python -m evaluation.eval_llm                 # about 20-40 minutes on a laptop
       python -m evaluation.eval_llm --limit 5       # quick trial
       python -m evaluation.eval_llm --dry-run       # tests this script with a scripted stand-in, NOT the model

Measured per question: did the model use run_python, were the numbers in its answer correct (compared with pandas),
did the checker flag the answer, how many rewrites were needed, was a requested chart drawn, and how long it took.
"""
import argparse
import csv
import json
import re
import sys
import time
import types
from pathlib import Path

import pandas as pd

from evaluation.questions import QUESTIONS

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(__file__).parent / "results"
NUM = re.compile(r"-?\d[\d,]*\.?\d*")


def answer_numbers(text):
    out = []
    for m in NUM.findall(re.sub(r"\[E\d+\]", "", text or "")):
        try:
            out.append(float(m.replace(",", "").rstrip(".")))
        except ValueError:
            pass
    return out


def install_dry_run():
    """A scripted stand-in for the model (only to test this script). It is NOT a measurement of any model."""
    if "openai" not in sys.modules:
        try:
            import openai  # noqa: F401
        except ImportError:
            fake = types.ModuleType("openai")
            fake.OpenAI = lambda **k: None
            sys.modules["openai"] = fake
    from ai_data_assistant.ai import story
    from evaluation.eval_tasks import REFERENCE_CODE
    state = {"i": 0}

    def scripted(ctx, history, text, tools, **kw):
        if "USER REQUEST: " in text:
            asked = text.split("USER REQUEST: ", 1)[1]
            state["i"] = [q for q, _, _ in QUESTIONS].index(asked)
        out = ctx.call_tool("run_python", {"code": REFERENCE_CODE[state["i"]]})
        res = out.get("result") or {}
        val = res.get("value") if res.get("kind") == "value" else list(res["rows"][0].values())[-1]
        return f"The answer is {float(val):,.2f} [{out['evidence_id']}]."
    story.run_agent = scripted


def run_once(question, retries):
    from ai_data_assistant.ai.story import ask
    from ai_data_assistant.ai.tools import AppContext
    from ai_data_assistant.core.security import SecretStore
    ctx = AppContext(SecretStore())
    ctx.set_data(pd.read_csv(ROOT / "sample_data" / "sample_sales.csv"), {"name": "the sample sales CSV"})
    t = time.time()
    card = ask(ctx, [], question, retries=retries)
    return ctx, card, time.time() - t


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=len(QUESTIONS))
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    if args.dry_run:
        install_dry_run()
    rows = []
    for qi, (question, kind, truth) in enumerate(QUESTIONS[: args.limit]):
        for mode, retries in (("first_attempt", 0), ("with_rewrites", 2)):
            ctx, card, secs = run_once(question, retries)
            expected = [float(x) for x in truth(ctx.session.df)]
            got = answer_numbers(card["answer"])
            correct = bool(got) and all(any(abs(g - e) <= max(abs(e) * 0.01, 0.05) for g in got) for e in expected)
            rep = card["report"]
            flagged = bool(rep.get("mismatched") or rep.get("untagged"))
            rows.append({"q": qi + 1, "question": question, "mode": mode, "used_python": bool(card["code"]),
                         "numbers_correct": correct, "checker_flagged": flagged, "rewrites": card["retries"],
                         "chart_requested": kind == "chart", "chart_drawn": bool(card["charts"]),
                         "seconds": round(secs, 1), "answer": card["answer"][:300].replace("\n", " ")})
            print(f"Q{qi + 1:02d} {mode:14s} correct={correct} flagged={flagged} rewrites={card['retries']} {secs:.0f}s")
    name = "llm_results_DRYRUN.csv" if args.dry_run else "llm_results.csv"
    with open(OUT / name, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    summary = {}
    for mode in ("first_attempt", "with_rewrites"):
        r = [x for x in rows if x["mode"] == mode]
        wrong = [x for x in r if not x["numbers_correct"]]
        charts = [x for x in r if x["chart_requested"]]
        summary[mode] = {"questions": len(r), "used_python": sum(x["used_python"] for x in r),
                         "numbers_correct": sum(x["numbers_correct"] for x in r),
                         "checker_flagged": sum(x["checker_flagged"] for x in r),
                         "wrong_answers": len(wrong), "wrong_and_flagged": sum(x["checker_flagged"] for x in wrong),
                         "charts_drawn": f"{sum(x['chart_drawn'] for x in charts)}/{len(charts)}",
                         "median_seconds": sorted(x["seconds"] for x in r)[len(r) // 2]}
    (OUT / name.replace(".csv", "_summary.json")).write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary, indent=1))
    if args.dry_run:
        print("DRY RUN: these numbers come from a scripted stand-in, not from a model. Do not report them.")


if __name__ == "__main__":
    main()
