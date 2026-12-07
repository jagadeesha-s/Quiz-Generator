import uuid

import httpx

from .config import SPECIALIST_URL


def agent_card():
    try:
        r = httpx.get(f"{SPECIALIST_URL}/.well-known/agent.json", timeout=5)
        r.raise_for_status()
        return r.json()
    except Exception:
        return None


def send_task(text: str, skill: str = "fact-check"):
    """A2A JSON-RPC 'tasks/send' call to the remote Subject Specialist agent."""
    payload = {
        "jsonrpc": "2.0",
        "id": str(uuid.uuid4()),
        "method": "tasks/send",
        "params": {
            "id": str(uuid.uuid4()),
            "skill": skill,
            "message": {"role": "user", "parts": [{"type": "text", "text": text}]},
        },
    }
    try:
        r = httpx.post(f"{SPECIALIST_URL}/a2a", json=payload, timeout=90)
        r.raise_for_status()
        res = r.json()["result"]
        return res["artifacts"][0]["parts"][0]["text"]
    except Exception:
        return None