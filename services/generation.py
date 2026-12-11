import json
import os
import re

import google.generativeai as genai

MODEL_NAME = "gemini-2.5-flash-lite"
TIMEOUT_SECONDS = 30

PROMPT = """Turn the following text into flashcards.
Return a JSON array of objects, each with a "question" and an "answer" string.
Return only the JSON.

Text:
{text}
"""


class GenerationError(Exception):
    pass


def parse_cards(raw):
    """Parse model output into [{'question','answer'}]. Accepts JSON, or the
    older 'Question: ... Answer: ...' format as a fallback."""
    raw = (raw or "").strip()
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw)
    try:
        data = json.loads(raw)
        if isinstance(data, dict):
            data = data.get("cards", [])
        out = []
        for item in data:
            q = str(item.get("question", "")).strip()
            a = str(item.get("answer", "")).strip()
            if q and a:
                out.append({"question": q, "answer": a})
        return out
    except (ValueError, AttributeError, TypeError):
        pass

    out = []
    for chunk in raw.split("Question:"):
        if "Answer:" in chunk:
            q, _, a = chunk.partition("Answer:")
            q, a = q.strip(), a.strip()
            if q and a:
                out.append({"question": q, "answer": a})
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
