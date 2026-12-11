import json
import os
import re

import google.generativeai as genai

MODEL_NAME = "gemini-2.5-flash-lite"
TIMEOUT_SECONDS = 30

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
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        raise GenerationError("GEMINI_API_KEY is not set.")
    genai.configure(api_key=key)
    model = genai.GenerativeModel(
        MODEL_NAME,
        generation_config={"response_mime_type": "application/json"},
    )
    try:
        resp = model.generate_content(
            PROMPT.format(text=text),
            request_options={"timeout": TIMEOUT_SECONDS},
        )
        cards = parse_cards(resp.text)
    except Exception as exc:  # network, quota, blocked response
        raise GenerationError(f"Card generation failed: {exc}") from exc
    if not cards:
        raise GenerationError("The model returned no usable cards.")
    return cards
