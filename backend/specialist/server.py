"""Remote Subject Specialist agent, exposed over the A2A protocol (port 9001)."""
import json

from fastapi import FastAPI, Request

from app.llm import ask_json

app = FastAPI(title="Subject Specialist (A2A)")

CARD = {
    "name": "Subject Specialist",
    "description": "Independent domain expert that fact-checks quiz questions against general academic knowledge.",
    "url": "http://localhost:9001/a2a",
    "version": "1.0.0",
    "capabilities": {"streaming": False},
    "skills": [
        {
            "id": "fact-check",
            "name": "Fact check",
            "description": "Judges whether a question and its keyed answer are factually correct and unambiguous.",
        }
    ],
}


@app.get("/.well-known/agent.json")
def card():
    return CARD


@app.post("/a2a")
async def a2a(req: Request):
    body = await req.json()
    params = body.get("params", {})
    text = params["message"]["parts"][0]["text"]
    verdict = ask_json(
        "You are a veteran subject-matter specialist reviewing exam questions. "
        "Judge ONLY factual correctness and ambiguity. "
        'Output {"factually_correct": true|false, "ambiguous": true|false, "comment": "<one sentence>"}',
        text,
        600,
    )
    return {
        "jsonrpc": "2.0",
        "id": body.get("id"),
        "result": {
            "id": params.get("id"),
            "status": {"state": "completed"},
            "artifacts": [{"parts": [{"type": "text", "text": json.dumps(verdict)}]}],
        },
    }