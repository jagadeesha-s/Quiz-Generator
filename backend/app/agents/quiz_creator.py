from .. import rag
from ..llm import ask_json


CREATE = """You are the QUIZ CREATOR agent. Write multiple-choice questions grounded ONLY in the excerpts.
Each question must be answerable from a cited excerpt. Output JSON array:
[{{"question": "...", "options": ["A","B","C","D"], "answer_index": 0,
  "explanation": "...", "source_ids": ["S1"]}}]
Exactly 4 options, one correct. Difficulty: {difficulty}. Count: {n}."""


REVISE = """You are the QUIZ CREATOR agent revising a question the Accuracy Reviewer flagged as unsupported.
Rewrite it so the correct answer is directly stated in the excerpts (or write a new question on the same idea
that IS supported). Output ONE JSON object:
{"question": "...", "options": ["A","B","C","D"], "answer_index": 0, "explanation": "...", "source_ids": ["S1"]}"""


def _clean(q):
    if (
        not isinstance(q.get("options"), list)
        or len(q["options"]) != 4
        or not isinstance(q.get("answer_index"), int)
        or not 0 <= q["answer_index"] < 4
    ):
        return None
    q["source_ids"] = q.get("source_ids", [])
    return q


def create(job_id, analysis, n, difficulty):
    seen, ctx = set(), []
    for t in analysis.get("topics", []):
        for c in rag.retrieve(job_id, t["title"] + " " + " ".join(t["key_points"][:2]), 2):
            if c["id"] not in seen:
                seen.add(c["id"])
                ctx.append(c)
    ctx = ctx[:16] or rag.sample(job_id, 12)
    raw = ask_json(
        CREATE.format(difficulty=difficulty, n=n),
        "EXCERPTS:\n" + rag.fmt(ctx),
        6000,
    )
    qs = [q for q in (_clean(x) for x in raw) if q]
    for i, q in enumerate(qs, 1):
        q["id"] = f"Q{i}"
        q["revisions"] = 0
        q["history"] = []
    return qs


def revise(job_id, q, feedback):
    ctx = rag.retrieve(job_id, q["question"] + " " + q["options"][q["answer_index"]], 5)
    raw = ask_json(
        REVISE,
        f"ORIGINAL QUESTION:\n{q['question']}\nKEYED ANSWER: {q['options'][q['answer_index']]}\n"
        f"REVIEWER FEEDBACK: {feedback}\n\nEXCERPTS:\n{rag.fmt(ctx)}",
        1500,
    )
    new = _clean(raw)
    if not new:
        return q
    new["id"] = q["id"]
    new["revisions"] = q.get("revisions", 0) + 1
    new["history"] = q.get("history", []) + [{"question": q["question"], "reason": feedback}]
    return new