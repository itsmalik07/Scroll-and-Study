import json

import pytest

from app import create_app
from models import Card, Video, db
from services.generation import parse_cards


@pytest.fixture
def client():
    app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite://"})
    with app.app_context():
        yield app.test_client()


def add(client, q, a):
    from blueprints.cards import default_deck
    from models import CardState
    c = Card(deck_id=default_deck().id, question=q, answer=a)
    c.state = CardState()
    db.session.add(c)
    db.session.commit()
    return c.id


def test_parse_json_and_fenced():
    assert parse_cards('```json\n[{"question":"Q","answer":"A"}]\n```') == [
        {"question": "Q", "answer": "A", "type": "flip", "choices": None, "tags": ""}]


def test_parse_legacy_format():
    out = parse_cards("Question: a?\nAnswer: b\nQuestion: c?\nAnswer: d")
    assert [c["answer"] for c in out] == ["b", "d"]


def test_parse_garbage():
    assert parse_cards("nothing useful") == []


def test_ids_never_collide_after_delete(client):
    a, b = add(client, "q1", "a1"), add(client, "q2", "a2")
    client.post(f"/delete/{a}")
    c = add(client, "q3", "a3")
    assert c not in (a, b)
    assert {x.question for x in Card.query.all()} == {"q2", "q3"}


def test_delete_requires_post(client):
    a = add(client, "q1", "a1")
    assert client.get(f"/delete/{a}").status_code == 405


def test_edit_unknown_card_404(client):
    assert client.get("/edit/999").status_code == 404
    assert client.post("/edit/999", data={"question": "x", "answer": "y"}).status_code == 404


def test_edit_updates(client):
    a = add(client, "q1", "a1")
    client.post(f"/edit/{a}", data={"question": "new", "answer": "ans"})
    assert db.session.get(Card, a).question == "new"


def test_pages_render(client):
    add(client, "q1", "a1")
    assert client.get("/").status_code == 200
    assert client.get("/focus").status_code == 200


from services.videos import parse_youtube_id


@pytest.mark.parametrize("value", [
    "dQw4w9WgXcQ",
    "https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=5",
    "https://youtu.be/dQw4w9WgXcQ?si=x",
    "https://www.youtube.com/shorts/dQw4w9WgXcQ",
    "https://m.youtube.com/embed/dQw4w9WgXcQ",
    "youtube.com/watch?v=dQw4w9WgXcQ",
])
def test_parse_youtube_id_ok(value):
    assert parse_youtube_id(value) == "dQw4w9WgXcQ"


@pytest.mark.parametrize("value", ["", "nope", "https://example.com/watch?v=dQw4w9WgXcQ",
                                   "https://youtube.com/watch?v=short"])
def test_parse_youtube_id_bad(value):
    assert parse_youtube_id(value) is None


def test_add_and_remove_video(client):
    from models import Video
    client.post("/videos", data={"url": "https://youtu.be/dQw4w9WgXcQ", "title": "T"})
    client.post("/videos", data={"url": "dQw4w9WgXcQ"})  # duplicate ignored
    assert Video.query.count() == 1
    client.post("/videos", data={"url": "garbage"})
    assert Video.query.count() == 1
    client.post(f"/videos/{Video.query.first().id}/delete")
    assert Video.query.count() == 0


def test_feed_renders_empty_and_with_videos(client):
    assert b"No videos yet" in client.get("/feed").data
    client.post("/videos", data={"url": "dQw4w9WgXcQ", "title": "Hello"})
    html = client.get("/feed").data
    assert b'data-video-id="dQw4w9WgXcQ"' in html and b"feed.js" in html


# ---- Shorts fetching ----
from services import shorts

FEED_XML = b"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns:yt="http://www.youtube.com/xml/schemas/2015" xmlns="http://www.w3.org/2005/Atom">
 <title>Short videos</title><author><name>Some Channel</name></author>
 <entry><yt:videoId>AAAAAAAAAAA</yt:videoId><title>One</title></entry>
 <entry><yt:videoId>BBBBBBBBBBB</yt:videoId><title>Two</title></entry>
</feed>"""
CH = "UCX6b17PVsYBQ0ip5gyeme-Q"


def test_shorts_playlist_id():
    assert shorts.shorts_playlist_id(CH) == "UUSHX6b17PVsYBQ0ip5gyeme-Q"
    with pytest.raises(shorts.ShortsError):
        shorts.shorts_playlist_id("nope")


def test_parse_feed():
    out = shorts.parse_feed(FEED_XML, CH)
    assert [v["video_id"] for v in out] == ["AAAAAAAAAAA", "BBBBBBBBBBB"]
    assert out[0]["channel_title"] == "Some Channel" and out[0]["title"] == "One"


def test_refresh_caches_and_dedupes(client):
    from models import Video
    calls = []

    def fake(ch):
        calls.append(ch)
        return shorts.parse_feed(FEED_XML, ch)

    r1 = shorts.refresh_channels([CH], fetcher=fake)
    r2 = shorts.refresh_channels([CH], fetcher=fake)          # fresh -> skipped, no call
    r3 = shorts.refresh_channels([CH], force=True, fetcher=fake)  # forced, but nothing new
    assert (r1["added"], r2["added"], r3["added"]) == (2, 0, 0)
    assert r2["skipped"] == [CH] and len(calls) == 2
    assert Video.query.count() == 2


def test_refresh_reports_channel_errors_and_retries(client):
    def boom(ch):
        raise OSError("down")

    r = shorts.refresh_channels([CH], fetcher=boom)
    assert CH in r["errors"] and r["added"] == 0
    # a failure must not count as fetched
    assert shorts.refresh_channels([CH], fetcher=lambda c: shorts.parse_feed(FEED_XML, c))["added"] == 2


def test_search_requires_key(client, monkeypatch):
    monkeypatch.delenv("YOUTUBE_API_KEY", raising=False)
    with pytest.raises(shorts.ShortsError):
        shorts.refresh_search("physics")


def test_search_stores_with_topic_and_caches(client, monkeypatch):
    from models import Video
    monkeypatch.setenv("YOUTUBE_API_KEY", "k")
    fake = lambda q, k: [{"video_id": "CCCCCCCCCCC", "title": "t", "channel_id": "", "channel_title": "c"}]
    assert shorts.refresh_search("Physics", fetcher=fake)["added"] == 1
    assert shorts.refresh_search("physics", fetcher=fake)["skipped"]
    assert Video.query.one().topic == "Physics"


def test_refresh_endpoint_json_error(client):
    r = client.post("/shorts/search", data={"q": ""}, headers={"Accept": "application/json"})
    assert r.status_code == 400 and "error" in r.get_json()


def test_video_delete_json_bulk_and_clear():
    app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite://"})
    with app.app_context():
        db.session.add_all([Video(source_id=f"vid{i}", channel_title="Ch") for i in range(4)])
        db.session.commit()
        ids = [v.id for v in Video.query.order_by(Video.id)]
    c = app.test_client()
    assert c.get("/videos").status_code == 200
    r = c.post(f"/videos/{ids[0]}/delete", headers={"Accept": "application/json"})
    assert r.get_json() == {"deleted": [ids[0]]}
    r = c.post("/videos/bulk-delete", json={"ids": ids[1:3]})
    assert sorted(r.get_json()["deleted"]) == ids[1:3]
    with app.app_context():
        assert Video.query.count() == 1
    assert c.post("/videos/clear").get_json() == {"deleted_count": 1}


def test_next_card_and_review_flow(client):
    assert client.get("/api/next-card").get_json() == {"card": None}
    a, b = add(client, "q1", "a1"), add(client, "q2", "a2")
    got = client.get(f"/api/next-card?exclude={a}").get_json()["card"]
    assert got["id"] == b
    assert client.post("/api/review", json={"card_id": a, "grade": 5}).status_code == 400
    assert client.post("/api/review", json={"card_id": a, "grade": 2, "response_ms": 900}).status_code == 200
    state = db.session.get(Card, a).state
    assert state.interval_days == 1 and state.reps == 1
    client.post("/api/review", json={"card_id": a, "grade": 0})
    assert db.session.get(Card, a).state.lapses == 1
    # a reviewed-good card is no longer due, so the still-due card comes first
    assert client.get("/api/next-card").get_json()["card"]["id"] == b


def test_legacy_import_adds_only_new_cards(client, tmp_path):
    import json
    from app import import_legacy_json
    f = tmp_path / "f.json"
    f.write_text(json.dumps([{"question": "q1", "answer": "a"}]))
    assert import_legacy_json(str(f)) == 1
    f.write_text(json.dumps([{"question": "Q1", "answer": "a"}, {"question": "q2", "answer": "b"}]))
    assert import_legacy_json(str(f)) == 1
    assert Card.query.count() == 2


def test_cross_site_post_rejected(client):
    add(client, "q", "a")
    cid = Card.query.first().id
    assert client.post(f"/delete/{cid}", headers={"Origin": "http://evil.example"}).status_code == 403
    assert Card.query.count() == 1
    assert client.post(f"/delete/{cid}", headers={"Origin": "http://localhost"}).status_code == 302


def test_video_unique_index_and_dedupe(client):
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError
    from app import add_missing_columns
    db.session.add(Video(source_id="a" * 11))
    db.session.commit()
    db.session.add(Video(source_id="a" * 11))
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()
    # an old database with duplicates is cleaned up before the index is created
    db.session.execute(text("DROP INDEX uq_video_source"))
    db.session.add(Video(source_id="a" * 11))
    db.session.commit()
    add_missing_columns()
    assert Video.query.count() == 1


def test_concurrent_duplicate_store_is_ignored(client, monkeypatch):
    db.session.add(Video(source_id="a" * 11))
    db.session.commit()
    # _store checked "known" before the other request committed, so it inserts a duplicate
    monkeypatch.setattr(shorts, "_store", lambda entries, topic="": db.session.add(Video(source_id="a" * 11)) or 1)
    shorts.refresh_channels([CH], fetcher=lambda c: [])  # must not raise
    assert Video.query.count() == 1


def test_parse_typed_and_choice_cards():
    raw = ('[{"question":"q","answer":"b","type":"choice","choices":["a","b","c"],"tags":"x"},'
           '{"question":"q2","answer":"b","type":"choice","choices":["a","c"]},'
           '{"question":"q3","answer":"z","type":"typed"}]')
    c1, c2, c3 = parse_cards(raw)
    assert (c1["type"], c1["choices"], c1["tags"]) == ("choice", ["a", "b", "c"], "x")
    assert c2["type"] == "flip"  # answer missing from choices -> plain flip
    assert c3["type"] == "typed"


def test_export_import_roundtrip_and_filters(client):
    rows = [{"deck": "Bio", "type": "choice", "question": "q1", "answer": "a", "choices": ["a", "b"], "tags": "cell"},
            {"deck": "Chem", "question": "q2", "answer": "a2"}]
    import io
    client.post("/import", data={"file": (io.BytesIO(json.dumps(rows).encode()), "c.json")})
    client.post("/import", data={"file": (io.BytesIO(json.dumps(rows).encode()), "c.json")})  # dupes skipped
    assert Card.query.count() == 2
    out = client.get("/export.json").get_json()
    assert {r["deck"] for r in out} == {"Bio", "Chem"} and out[0]["choices"] == ["a", "b"]
    assert b"q2" not in client.get("/?q=cell").data
    bio = Card.query.filter_by(question="q1").one().deck_id
    assert b"q2" not in client.get(f"/?deck={bio}").data
    client.post(f"/decks/{bio}/delete")
    assert Card.query.count() == 1


def test_bad_import_flashes(client):
    import io
    r = client.post("/import", data={"file": (io.BytesIO(b"nope"), "c.json")}, follow_redirects=True)
    assert b"JSON file" in r.data


def test_next_card_includes_type_and_choices(client):
    from blueprints.cards import add_cards, default_deck
    add_cards([{"question": "q", "answer": "a", "type": "choice", "choices": ["a", "b"], "tags": ""}], default_deck())
    card = client.get("/api/next-card").get_json()["card"]
    assert card["type"] == "choice" and card["choices"] == ["a", "b"]


def test_streak():
    from datetime import date, timedelta
    from services.stats import streak
    t = date(2026, 1, 10)
    assert streak({t, t - timedelta(1), t - timedelta(2)}, t) == 3
    assert streak({t - timedelta(1)}, t) == 1   # not yet reviewed today: streak still alive
    assert streak({t - timedelta(2)}, t) == 0


def test_session_and_stats_flow(client):
    a = add(client, "q1", "a1")
    sid = client.post("/api/session").get_json()["id"]
    client.post(f"/api/session/{sid}", json={"watch_seconds": 120, "study_seconds": 30})
    client.post(f"/api/session/{sid}", json={"watch_seconds": -5, "study_seconds": "x"})  # ignored
    client.post("/api/review", json={"card_id": a, "grade": 2, "session_id": sid})
    client.post("/api/review", json={"card_id": a, "grade": 0})
    from datetime import date
    from services.stats import summary
    s = summary(date.today())
    assert (s["reviews"], s["accuracy"], s["today"], s["streak"]) == (2, 50, 2, 1)
    assert (s["watch_seconds"], s["study_seconds"], s["sessions"]) == (120, 30, 1)
    assert sum(s["mastery"].values()) == 1
    assert client.get("/stats").status_code == 200


def test_settings_validate_and_drive_next_card(client):
    add(client, "q", "a")
    assert b"Saved." in client.post("/settings", data={"quiz_min_s": 10, "quiz_max_s": 20, "new_per_day": 0,
                                                       "types": ["flip"]}, follow_redirects=True).data
    from services import settings
    assert settings.get() == {"quiz_min_s": 10, "quiz_max_s": 20, "new_per_day": 0, "types": ["flip"]}
    assert client.get("/api/next-card").get_json()["card"]["question"] == "q"  # random fallback still fires
    assert b"min" in client.post("/settings", data={"quiz_min_s": 50, "quiz_max_s": 20, "new_per_day": 1,
                                                    "types": ["flip"]}, follow_redirects=True).data
    assert settings.get()["quiz_min_s"] == 10  # bad input not stored
    client.post("/settings", data={"quiz_min_s": 10, "quiz_max_s": 20, "new_per_day": 1, "types": ["typed"]})
    assert client.get("/api/next-card").get_json()["card"] is None  # flip card filtered out


def test_new_card_limit(client):
    from services import settings, srs
    a, b = add(client, "q1", "a1"), add(client, "q2", "a2")
    client.post("/settings", data={"quiz_min_s": 10, "quiz_max_s": 20, "new_per_day": 1, "types": ["flip"]})
    client.post("/api/review", json={"card_id": a, "grade": 0})  # a is now "new today"
    assert srs.new_today() == 1
    from models import CardState
    from datetime import timedelta
    from models import utcnow
    db.session.get(CardState, a).due = db.session.get(CardState, b).due = utcnow() - timedelta(hours=1)
    db.session.commit()
    assert srs.next_card().id == a  # b is new and the limit is spent


def test_generation_rate_limit_and_cache(monkeypatch):
    from services import generation
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    generation._calls.clear(); generation._cache.clear()
    monkeypatch.setattr(generation.genai, "configure", lambda **k: None)
    calls = []
    class M:
        def __init__(self, *a, **k): pass
        def generate_content(self, *a, **k):
            calls.append(1)
            return type("R", (), {"text": '[{"question":"Q","answer":"A"}]'})()
    monkeypatch.setattr(generation.genai, "GenerativeModel", M)
    generation.generate_cards("t"); generation.generate_cards("t")
    assert len(calls) == 1  # cached
    for i in range(generation.MAX_CALLS_PER_MINUTE):
        try: generation.generate_cards(f"x{i}")
        except generation.GenerationError: pass
    assert len(calls) == generation.MAX_CALLS_PER_MINUTE
    generation._calls.clear(); generation._cache.clear()


def test_error_pages(client):
    r = client.get("/nope")
    assert r.status_code == 404 and b"Back to Main Page" in r.data
    assert client.get("/api/nope").get_json() == {"error": "Not Found"}


def test_empty_cards_message(client):
    assert b"No cards yet" in client.get("/").data
