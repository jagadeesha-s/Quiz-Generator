import json
import re

from anthropic import Anthropic

from .config import ANTHROPIC_API_KEY, MODEL

_client = Anthropic(api_key=ANTHROPIC_API_KEY)


def ask(system: str, user: str, max_tokens: int = 4000) -> str:
    r = _client.messages.create(
        model=MODEL,
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": user}],
    )
    return "".join(b.text for b in r.content if b.type == "text")


def ask_json(system: str, user: str, max_tokens: int = 4000):
    text = ask(system + "\nReturn ONLY valid JSON. No markdown fences, no commentary.", user, max_tokens)
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    starts = [i for i in (text.find("{"), text.find("[")) if i >= 0]
    return json.loads(text[min(starts):] if starts else text)