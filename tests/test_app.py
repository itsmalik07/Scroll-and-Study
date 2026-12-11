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
