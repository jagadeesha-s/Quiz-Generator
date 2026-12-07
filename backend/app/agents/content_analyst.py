from .. import rag
from ..llm import ask_json

SYSTEM = """You are the CONTENT ANALYST agent for a teacher.
Use ONLY the provided source excerpts. Every key point must cite excerpt ids like S3.
Output JSON:
{"summary": "<3-4 sentences>",
 "topics": [{"title": "...", "key_points": ["..."], "sources": ["S1"]}],
 "glossary": [{"term": "...", "definition": "...", "sources": ["S2"]}]}
4-7 topics, 3-5 key points each, up to 8 glossary terms."""


def analyze(job_id: str) -> dict:
    ctx = rag.sample(job_id, 14)
    data = ask_json(SYSTEM, "SOURCE EXCERPTS:\n" + rag.fmt(ctx), 4000)
    valid = {c["id"] for c in rag._load(job_id)["chunks"]}
    for t in data.get("topics", []):
        t["sources"] = [s for s in t.get("sources", []) if s in valid]
    return data