
import json
import re
import time

from google import genai
from google.genai import types

from .config import GEMINI_API_KEY, MODEL


if not GEMINI_API_KEY:
    raise RuntimeError(
        "GEMINI_API_KEY is missing. Add it to backend/.env"
    )


_client = genai.Client(api_key=GEMINI_API_KEY)


def _call(system: str, user: str, max_tokens: int, json_mode: bool) -> str:

    cfg = types.GenerateContentConfig(
        system_instruction=system,
        max_output_tokens=max_tokens,
        response_mime_type="application/json" if json_mode else "text/plain",
    )

    last = None

    # Retry up to 5 times for temporary Gemini errors
    for attempt in range(5):

        try:
            response = _client.models.generate_content(
                model=MODEL,
                contents=user,
                config=cfg
            )

            if not response.text:
                raise RuntimeError("Empty response from Gemini")

            return response.text

        except Exception as e:

            last = e
            msg = str(e)

            retryable = any(code in msg for code in (
                "429",
                "500",
                "502",
                "503",
                "504",
                "UNAVAILABLE",
                "RESOURCE_EXHAUSTED"
            ))

            if retryable and attempt < 4:

                wait_seconds = 3 * (2 ** attempt)

                print(
                    f"Gemini temporarily unavailable. "
                    f"Retrying in {wait_seconds} seconds..."
                )

                time.sleep(wait_seconds)
                continue

            raise

    raise last


def ask(
    system: str,
    user: str,
    max_tokens: int = 4000
) -> str:

    return _call(
        system,
        user,
        max_tokens,
        json_mode=False
    )


def ask_json(
    system: str,
    user: str,
    max_tokens: int = 4000
):

    text = _call(
        system + "\nReturn ONLY valid JSON. No markdown fences, no commentary.",
        user,
        max(max_tokens, 4096),
        json_mode=True
    )

    text = re.sub(
        r"^```(?:json)?|```$",
        "",
        text.strip(),
        flags=re.M
    ).strip()

    try:
        return json.loads(text)

    except json.JSONDecodeError:

        starts = [
            i for i in (
                text.find("{"),
                text.find("[")
            )
            if i >= 0
        ]

        if not starts:
            raise ValueError(
                "Gemini did not return valid JSON: " + text[:500]
            )

        return json.loads(text[min(starts):])
