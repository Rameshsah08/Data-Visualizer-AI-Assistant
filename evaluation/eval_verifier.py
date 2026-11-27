"""Evaluation 1: does the number checker (verify_story) catch wrong numbers?

No AI model is involved. We build answers from REAL facts computed with pandas on the sample data, then damage
some of them on purpose (wrong number, missing evidence tag, tag pointing at the wrong fact) and count what the
checker flags. Run:  python -m evaluation.eval_verifier
"""
import json
import random
from pathlib import Path

import pandas as pd

from ai_data_assistant.core.session import DataSession
from ai_data_assistant.core.verify import verify_story

ROOT = Path(__file__).resolve().parents[1]
SEED = 7


def facts(df):
    """Real facts from the data: (evidence summary, {name: number}, template sentence with {n})."""
    out = []
    for col in ("sales", "profit"):
        out.append((f"total {col}", {"total": round(float(df[col].sum()), 2)}, f"Total {col} is {{n:,.2f}}"))
        out.append((f"mean {col}", {"mean": round(float(df[col].mean()), 2)}, f"Average {col} is {{n:,.2f}}"))
        out.append((f"max {col}", {"max": round(float(df[col].max()), 2)}, f"The largest {col} value is {{n:,.2f}}"))
    for g in ("region", "category"):
        for key, val in df.groupby(g)["sales"].sum().items():
            out.append((f"sales {key}", {"total": round(float(val), 2)}, f"Sales in {key} total {{n:,.2f}}"))
        for key, val in df.groupby(g)["profit"].mean().items():
            out.append((f"profit {key}", {"mean": round(float(val), 2)}, f"Average profit in {key} is {{n:,.2f}}"))
    out.append(("rows", {"rows": int(len(df))}, "The data has {n:,.0f} rows"))
    return out


def _flag(r):
    return bool(r["mismatched"] or r["untagged"])


def main():
    df = DataSession(pd.read_csv(ROOT / "sample_data" / "sample_sales.csv")).df
    rng = random.Random(SEED)
    fs = facts(df)
    evidence = [{"id": f"E{i + 1}", "tool": "run_python", "summary": s, "numbers": nums} for i, (s, nums, _) in enumerate(fs)]
    cases = []
    for i, (s, nums, tmpl) in enumerate(fs):
        n = list(nums.values())[0]
        tag = f"[E{i + 1}]"
        cases.append(("correct", tmpl.format(n=n) + f" {tag}.", 1))
        factor = rng.choice([0.5, 0.9, 1.1, 1.5, 2.0])         # a clearly different number (at least 10% off)
        cases.append(("wrong_number", tmpl.format(n=n * factor) + f" {tag}.", 1))
        cases.append(("missing_tag", tmpl.format(n=n) + ".", 1))
        other = f"[E{(i + 3) % len(fs) + 1}]"                    # a tag that belongs to a different fact
        cases.append(("wrong_tag", tmpl.format(n=n) + f" {other}.", 1))
        near = n * 1.004                                        # rounding-sized difference (0.4%)
        cases.append(("rounding_ok", tmpl.format(n=near) + f" {tag}.", 1))
    sweep = {}
    for tol in (0.001, 0.005, 0.01, 0.02, 0.05):             # how strict should the checker be?
        miss = sum(1 for k, tx, _ in cases if k == "wrong_tag" and not _flag(verify_story(tx, evidence, tol)))
        fa = sum(1 for k, tx, _ in cases if k == "rounding_ok" and _flag(verify_story(tx, evidence, tol)))
        sweep[str(tol)] = {"wrong_tag_missed": miss, "rounding_falsely_flagged": fa}
    res = {}
    for kind, text, _ in cases:
        r = verify_story(text, evidence)
        flagged = bool(r["mismatched"] or r["untagged"])
        d = res.setdefault(kind, {"cases": 0, "flagged": 0})
        d["cases"] += 1
        d["flagged"] += flagged
    summary = {"facts": len(fs), "cases": len(cases), "by_kind": res,
               "false_alarm_rate_correct": res["correct"]["flagged"] / res["correct"]["cases"],
               "false_alarm_rate_rounding": res["rounding_ok"]["flagged"] / res["rounding_ok"]["cases"],
               "detect_wrong_number": res["wrong_number"]["flagged"] / res["wrong_number"]["cases"],
               "detect_missing_tag": res["missing_tag"]["flagged"] / res["missing_tag"]["cases"],
               "detect_wrong_tag": res["wrong_tag"]["flagged"] / res["wrong_tag"]["cases"], "tolerance_sweep": sweep, "seed": SEED}
    (Path(__file__).parent / "results" / "verifier.json").write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
