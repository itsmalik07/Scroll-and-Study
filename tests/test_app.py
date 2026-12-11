import pytest

from app import create_app
from models import Card, db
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
    assert parse_cards('```json\n[{"question":"Q","answer":"A"}]\n```') == [{"question": "Q", "answer": "A"}]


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
