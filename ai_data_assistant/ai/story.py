"""The Ask chat: turn a question into a "story card" whose numbers are checked by code.

Flow for one question:
    1. Give the model the data context + the question and let it call tools (ai_data_assistant/ai/llm_agent.py).
    2. verify_story() checks every number in its answer against the tool results (evidence).
    3. If some numbers do not match, send the model feedback and let it rewrite (up to `retries` times).
    4. Return a card: summary, answer, charts, verification report, Python code used.
"""
from ai_data_assistant.ai.llm_agent import run_agent
from ai_data_assistant.ai.tool_schemas import ASK_SCHEMAS
from ai_data_assistant.core.verify import verify_story


def data_summary(ctx):
    """Part 1 of the card, written by plain code (no AI): what the data is."""
    p = ctx.session.profile()
    cols = list(p["columns"])
    text = (f"This data comes from {ctx.session.source}. It has {p['rows']} rows and {len(cols)} columns: "
            f"{', '.join(cols[:8])}{'...' if len(cols) > 8 else ''}.")
    if "periods" in p:
        col, rng = next(iter(p["periods"].items()))
        text += f" The column '{col}' covers {rng}."
    return text


def ask(ctx, history, question, retries=2):
    """Answer one question. `history` is the running chat memory kept by the caller."""
    ctx.figures = []                     # matplotlib charts made while answering this question
    code_start = len(ctx.code_log)       # so we can show only this question's Python code
    text = f"DATA CONTEXT (use these exact names):\n{ctx.context_text()}\n\nUSER REQUEST: {question}"
    answer = run_agent(ctx, history, text, ASK_SCHEMAS)
    report = verify_story(answer, ctx.evidence)

    # Verify-and-retry loop: ask the model to fix numbers that do not match the evidence
    attempts = 0
    while (report["mismatched"] or report["untagged"]) and attempts < retries:
        attempts += 1
        bad = [m["sentence"] for m in report["mismatched"]] + report["untagged"]
        feedback = ("Some numbers in your answer could not be verified: " + " | ".join(bad[:3]) +
                    ". Rewrite the answer using only numbers from the tool results, and end every sentence "
                    "that has a number with its evidence tag like [E2].")
        answer = run_agent(ctx, history, feedback, ASK_SCHEMAS)
        report = verify_story(answer, ctx.evidence)

    return {"summary": data_summary(ctx), "answer": answer, "report": report, "retries": attempts,
            "charts": list(ctx.figures), "code": ctx.code_log[code_start:],
            "table": ctx.last_table if len(ctx.code_log) > code_start else None,
            "log": list(ctx.session.log)}
