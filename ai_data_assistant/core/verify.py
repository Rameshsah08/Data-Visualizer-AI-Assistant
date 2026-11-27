"""verify_story: CODE (not the LLM) checks every number in an answer against the evidence.

Every sentence that contains a number must end with an evidence tag like [E3], and the number
must match a number stored under that tag (within a small rounding tolerance).
"""
import re

# regex helpers: a number, an evidence tag like [E3], and a list bullet like '1.' or '-'
NUM = re.compile(r"-?\d[\d,]*\.?\d*")
TAG = re.compile(r"\[(E\d+)\]")
LIST_MARK = re.compile(r"^\s*(\d+[.)]|[-*•])\s+")


def _numbers(text):
    """Find every number in a piece of text (handles 1,200.50)."""
    out = []
    for m in NUM.findall(text):
        try:
            out.append(float(m.replace(",", "").rstrip(".")))
        except ValueError:
            pass
    return out


def verify_story(text, evidence, tol=0.01):
    """Return {'verified', 'total_numbers', 'mismatched', 'untagged'} for an answer.

    tol=0.01 allows 1% rounding difference (e.g. 12.3 vs 12.34).
    """
    # Build {evidence id: [numbers]} and a set of years (a year like 2024 is not a statistic to verify)
    ev = {}
    years = set()
    for e in evidence:
        vals = [float(v) for v in e.get("numbers", {}).values()
                if isinstance(v, (int, float)) and not isinstance(v, bool)]
        ev[e["id"]] = vals
        years |= {int(v) for v in vals if float(v).is_integer() and 1800 <= v <= 2100}
        years |= {int(y) for y in re.findall(r"\b(1[89]\d\d|20\d\d)\b", str(e.get("summary", "")))}

    # Check sentence by sentence
    report = {"verified": 0, "mismatched": [], "untagged": [], "total_numbers": 0}
    lines = [LIST_MARK.sub("", ln) for ln in (text or "").splitlines()]
    for sent in re.split(r"(?<=[.!?])\s+", "\n".join(lines)):
        tags = TAG.findall(sent)
        nums = [n for n in _numbers(TAG.sub("", sent)) if not (n.is_integer() and int(n) in years)]
        if not nums:
            continue
        report["total_numbers"] += len(nums)
        if not tags:
            report["untagged"].append(sent.strip())
            continue
        allowed = [v for t in tags for v in ev.get(t, [])]
        for n in nums:
            if any(abs(n - v) <= max(abs(v) * tol, 0.05) for v in allowed):
                report["verified"] += 1
            else:
                report["mismatched"].append({"number": n, "sentence": sent.strip()})
    return report
