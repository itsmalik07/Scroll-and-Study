import json
import logging
import os
import re
import time
from collections import deque

from google import genai
from google.genai import types

MODEL_NAME = "gemini-2.5-flash-lite"
TIMEOUT_SECONDS = 30
MAX_CALLS_PER_MINUTE = 5
log = logging.getLogger(__name__)
_calls = deque()  # shortcut: per-process state, so it is per gunicorn worker; use Redis if you scale out
_cache = {}       # text -> cards; unbounded but small, restart clears it

PROMPT = """Turn the following text into flashcards.
Return a JSON array of objects, each with a "question" and an "answer" string,
a "type" ("flip" by default; "choice" for multiple choice; "typed" when the answer is a short word or phrase),
and a "tags" string (comma separated, optional).
For "choice" cards also give "choices": 4 strings, one of which is exactly the answer.
Return only the JSON.

Text:
{text}
"""


class GenerationError(Exception):
    pass


def clean_card(item):
    q = str(item.get("question", "")).strip()
    a = str(item.get("answer", "")).strip()
    if not (q and a):
        return None
    card = {"question": q, "answer": a, "type": "flip", "choices": None,
            "tags": str(item.get("tags") or "").strip()}
    choices = item.get("choices")
    if item.get("type") == "choice" and isinstance(choices, list):
        choices = [str(c).strip() for c in choices if str(c).strip()]
        if a in choices and len(set(choices)) >= 2:
            card.update(type="choice", choices=list(dict.fromkeys(choices)))
    elif item.get("type") == "typed":
        card["type"] = "typed"
    return card


def parse_cards(raw):
    """Parse model output into [{'question','answer'}]. Accepts JSON, or the
    older 'Question: ... Answer: ...' format as a fallback."""
    raw = (raw or "").strip()
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw)
    try:
        data = json.loads(raw)
        if isinstance(data, dict):
            data = data.get("cards", [])
        return [c for c in map(clean_card, data) if c]
    except (ValueError, AttributeError, TypeError):
        pass

    out = []
    for chunk in raw.split("Question:"):
        if "Answer:" in chunk:
            q, _, a = chunk.partition("Answer:")
            card = clean_card({"question": q, "answer": a})
            if card:
                out.append(card)
    return out


def generate_cards(text):
    if text in _cache:
        return _cache[text]
    now = time.monotonic()
    while _calls and now - _calls[0] > 60:
        _calls.popleft()
    if len(_calls) >= MAX_CALLS_PER_MINUTE:
        raise GenerationError("Too many requests; wait a minute and try again.")
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        raise GenerationError("GEMINI_API_KEY is not set.")
    _calls.append(now)
    try:
        client = genai.Client(api_key=key, http_options=types.HttpOptions(api_version="v1beta", timeout=TIMEOUT_SECONDS * 1000))
        resp = client.models.generate_content(
            model=MODEL_NAME,
            contents=PROMPT.format(text=text),
            config=types.GenerateContentConfig(response_mime_type="application/json"),
        )
        cards = parse_cards(resp.text)
    except Exception as exc:  # network, quota, blocked response
        log.warning("Gemini call failed: %s", exc)
        raise GenerationError(f"Card generation failed: {exc}") from exc
    if not cards:
        raise GenerationError("The model returned no usable cards.")
    _cache[text] = cards
    return cards
