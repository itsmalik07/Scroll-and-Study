"""Fetch YouTube Shorts for configured educational channels (no API key needed) and
optionally by keyword (needs YOUTUBE_API_KEY). Results are cached in the Video table;
FetchLog records when each source was last fetched so we skip redundant calls."""
import json
import os
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from sqlalchemy.exc import IntegrityError

from models import FetchLog, Video, db, utcnow

# Crash Course, Kurzgesagt, Veritasium, TED-Ed. Override with SHORTS_CHANNELS=UC...,UC...
DEFAULT_CHANNELS = [
    "UCX6b17PVsYBQ0ip5gyeme-Q",
    "UCsXVk37bltHxD1rDPwtNM8Q",
    "UCHnyfMqiRRG1u-2MsSQLbXA",
    "UCsooa4yRKGN_zEE8iknghZA",
]
CHANNEL_RE = re.compile(r"^UC[\w-]{22}$")
TTL = timedelta(hours=6)
TIMEOUT = 8
FEED_URL = "https://www.youtube.com/feeds/videos.xml?playlist_id="
SEARCH_URL = "https://www.googleapis.com/youtube/v3/search"
NS = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015"}


class ShortsError(Exception):
    pass


def configured_channels():
    raw = os.getenv("SHORTS_CHANNELS")
    ids = [c.strip() for c in raw.split(",")] if raw else DEFAULT_CHANNELS
    return [c for c in ids if CHANNEL_RE.match(c)]


def shorts_playlist_id(channel_id):
    """A channel's Shorts-only playlist id is its UC... id with the 'UC' prefix replaced by 'UUSH'."""
    if not CHANNEL_RE.match(channel_id or ""):
        raise ShortsError(f"Not a channel id: {channel_id!r}")
    return "UUSH" + channel_id[2:]


def _get(url, timeout=TIMEOUT):
    req = urllib.request.Request(url, headers={"User-Agent": "ScrollAndStudy/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def parse_feed(xml_bytes, channel_id=""):
    root = ET.fromstring(xml_bytes)
    channel_title = (root.findtext("a:author/a:name", namespaces=NS) or "").strip()
    out = []
    for e in root.findall("a:entry", NS):
        vid = e.findtext("yt:videoId", namespaces=NS)
        if vid:
            out.append({"video_id": vid, "title": (e.findtext("a:title", namespaces=NS) or "").strip(),
                        "channel_id": channel_id, "channel_title": channel_title})
    return out


def fetch_channel(channel_id):
    return parse_feed(_get(FEED_URL + shorts_playlist_id(channel_id)), channel_id)


def fetch_search(query, api_key, max_results=15):
    params = urllib.parse.urlencode({
        "part": "snippet", "type": "video", "videoDuration": "short", "videoEmbeddable": "true",
        "maxResults": max_results, "q": f"{query} #shorts", "key": api_key})
    data = json.loads(_get(f"{SEARCH_URL}?{params}"))
    return [{"video_id": i["id"]["videoId"], "title": i["snippet"].get("title", ""),
             "channel_id": i["snippet"].get("channelId", ""),
             "channel_title": i["snippet"].get("channelTitle", "")}
            for i in data.get("items", []) if i.get("id", {}).get("videoId")]


def _is_fresh(key):
    log = db.session.get(FetchLog, key)
    if log is None:
        return False
    fetched = log.fetched_at if log.fetched_at.tzinfo else log.fetched_at.replace(tzinfo=utcnow().tzinfo)
    return utcnow() - fetched < TTL


def _mark_fetched(key):
    log = db.session.get(FetchLog, key)
    if log is None:
        db.session.add(FetchLog(key=key))
    else:
        log.fetched_at = utcnow()


@contextmanager
def _commit_unless_raced():
    """Commit on exit. If a concurrent request stored the same videos first, drop our copy."""
    try:
        yield
        db.session.commit()
    except IntegrityError:
        db.session.rollback()


def _store(entries, topic=""):
    known = {v.source_id for v in Video.query.filter_by(source_type="youtube")}
    added = 0
    for e in entries:
        if e["video_id"] in known:
            continue
        known.add(e["video_id"])
        db.session.add(Video(source_id=e["video_id"], title=e["title"][:200], topic=topic[:80],
                             channel_id=e["channel_id"], channel_title=e["channel_title"][:120]))
        added += 1
    return added


def refresh_channels(channels=None, force=False, fetcher=fetch_channel):
    """Fetch every stale channel in parallel, then store new videos. Errors are per channel."""
    channels = channels if channels is not None else configured_channels()
    keys = {c: f"channel:{c}" for c in channels}
    stale = [c for c in channels if force or not _is_fresh(keys[c])]
    result = {"added": 0, "fetched": [], "skipped": [c for c in channels if c not in stale], "errors": {}}
    if stale:
        with ThreadPoolExecutor(max_workers=min(len(stale), 6)) as pool:
            futures = {c: pool.submit(fetcher, c) for c in stale}
        with _commit_unless_raced():
            for c, fut in futures.items():
                try:
                    entries = fut.result()
                except Exception as exc:  # network error, bad XML, removed channel
                    result["errors"][c] = str(exc)
                    continue
                result["added"] += _store(entries)
                _mark_fetched(keys[c])
                result["fetched"].append(c)
    return result


def refresh_search(query, force=False, fetcher=fetch_search):
    query = (query or "").strip()
    if not query:
        raise ShortsError("Enter a search term.")
    api_key = os.getenv("YOUTUBE_API_KEY")
    if not api_key:
        raise ShortsError("Keyword search needs YOUTUBE_API_KEY in .env.")
    key = f"search:{query.lower()}"
    if not force and _is_fresh(key):
        return {"added": 0, "fetched": [], "skipped": [key], "errors": {}}
    try:
        entries = fetcher(query, api_key)
    except Exception as exc:
        raise ShortsError(f"Search failed: {exc}") from exc
    with _commit_unless_raced():
        added = _store(entries, topic=query)
        _mark_fetched(key)
    return {"added": added, "fetched": [key], "skipped": [], "errors": {}}
