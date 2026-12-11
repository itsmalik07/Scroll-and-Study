import re
from urllib.parse import parse_qs, urlparse

_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")


def parse_youtube_id(value):
    """Return the 11-char YouTube id from a watch/shorts/embed/youtu.be URL or a bare id, else None."""
    value = (value or "").strip()
    if _ID.match(value):
        return value
    if "://" not in value:
        value = "https://" + value
    try:
        url = urlparse(value)
    except ValueError:
        return None
    host = (url.hostname or "").lower().removeprefix("www.").removeprefix("m.")
    candidate = None
    if host == "youtu.be":
        candidate = url.path.lstrip("/").split("/")[0]
    elif host in ("youtube.com", "youtube-nocookie.com"):
        parts = [p for p in url.path.split("/") if p]
        if url.path == "/watch":
            candidate = (parse_qs(url.query).get("v") or [None])[0]
        elif len(parts) >= 2 and parts[0] in ("shorts", "embed", "live", "v"):
            candidate = parts[1]
    return candidate if candidate and _ID.match(candidate) else None
