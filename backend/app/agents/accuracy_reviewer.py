import json

from .. import a2a_client, rag
from ..llm import ask_json

SYSTEM = """You are the ACCURACY REVIEWER agent. Decide if the keyed answer to the quiz question is
directly SUPPORTED by the retrieved excerpts. Do not use outside knowledge.
Output JSON: {"verdict": "supported|partial|unsupported", "evidence": "<short verbatim quote or empty>",
"source_id": "S#|null", "reason": "<one sentence>"}"""


def review(job_id: str, q: dict) -> dict:
    answer = q["options"][q["answer_index"]]
    ctx = rag.retrieve(job_id, f"{q['question']} {answer}", 4)
    if not ctx:
        rag_res = {"verdict": "unsupported", "evidence": "", "source_id": None, "reason": "No relevant material retrieved."}
    else:
        rag_res = ask_json(
            SYSTEM,
            f"QUESTION: {q['question']}\nKEYED ANSWER: {answer}\n\nEXCERPTS:\n{rag.fmt(ctx)}",
            700,
        )

    # --- A2A: consult the remote Subject Specialist ---
    spec_raw = a2a_client.send_task(
        f"Question: {q['question']}\nOptions: {q['options']}\nKeyed answer: {answer}\n"
        f"Supporting evidence: {rag_res.get('evidence', '')}"
    )
    spec = json.loads(spec_raw) if spec_raw else None

    problems = []
    if rag_res.get("verdict") != "supported":
        problems.append(f"Not grounded in material: {rag_res.get('reason', '')}")
    if spec and (spec.get("factually_correct") is False or spec.get("ambiguous")):
        problems.append(f"Specialist: {spec.get('comment', '')}")

    return {
        "rag": rag_res,
        "specialist": spec,
        "specialist_online": spec is not None,
        "final": "unsupported" if problems else "supported",
        "reason": " | ".join(problems),
    }