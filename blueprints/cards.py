import json

from flask import (Blueprint, abort, flash, jsonify, redirect, render_template,
                   request, url_for)

from models import Card, CardState, Deck, db
from services.generation import GenerationError, clean_card, generate_cards

bp = Blueprint("cards", __name__)


def default_deck():
    deck = Deck.query.first()
    if deck is None:
        deck = Deck(name="Default")
        db.session.add(deck)
        db.session.flush()
    return deck


def norm(text):
    return " ".join(text.lower().split())


def get_deck(name):
    name = (name or "").strip()
    if not name:
        return default_deck()
    deck = Deck.query.filter_by(name=name).first()
    if deck is None:
        deck = Deck(name=name)
        db.session.add(deck)
        db.session.flush()
    return deck


def add_cards(items, deck):
    """Insert cleaned cards, skipping questions that already exist. Returns how many were added."""
    existing = {norm(c.question) for c in Card.query.all()}
    added = 0
    for item in items:
        key = norm(item["question"])
        if key in existing:
            continue
        existing.add(key)
        card = Card(deck_id=deck.id, question=item["question"], answer=item["answer"],
                    type=item["type"], choices=item["choices"], tags=item["tags"])
        card.state = CardState()
        db.session.add(card)
        added += 1
    db.session.commit()
    return added


@bp.route("/", methods=["GET", "POST"])
def index():
    if request.method == "POST":
        text = request.form.get("user_input", "").strip()
        if not text:
            flash("Paste some text first.")
            return redirect(url_for("cards.index"))
        try:
            generated = generate_cards(text)
        except GenerationError as exc:
            flash(str(exc))
            return redirect(url_for("cards.index"))

        added = add_cards(generated, get_deck(request.form.get("deck")))
        flash(f"Added {added} card(s).")
        return redirect(url_for("cards.index"))

    cards = Card.query.order_by(Card.id)
    deck_id = request.args.get("deck", type=int)
    q = request.args.get("q", "").strip()
    if deck_id:
        cards = cards.filter_by(deck_id=deck_id)
    if q:
        like = f"%{q}%"
        cards = cards.filter(db.or_(Card.question.ilike(like), Card.answer.ilike(like), Card.tags.ilike(like)))
    return render_template("index.html", flashcards=cards.all(), decks=Deck.query.order_by(Deck.name).all(),
                           deck_id=deck_id, q=q)


@bp.route("/export.json")
def export():
    rows = [{"deck": c.deck.name, "type": c.type, "question": c.question, "answer": c.answer,
             "choices": c.choices, "tags": c.tags} for c in Card.query.order_by(Card.id)]
    resp = jsonify(rows)
    resp.headers["Content-Disposition"] = "attachment; filename=cards.json"
    return resp


@bp.route("/import", methods=["POST"])
def import_cards():
    try:
        rows = json.load(request.files["file"])
        assert isinstance(rows, list)
    except (KeyError, ValueError, AssertionError):
        flash("Choose a JSON file exported from this app (a list of cards).")
        return redirect(url_for("cards.index"))
    added = 0
    for row in rows:
        card = clean_card(row) if isinstance(row, dict) else None
        if card:
            added += add_cards([card], get_deck(row.get("deck")))
    flash(f"Imported {added} card(s).")
    return redirect(url_for("cards.index"))


@bp.route("/decks/<int:deck_id>/delete", methods=["POST"])
def delete_deck(deck_id):
    db.session.delete(db.get_or_404(Deck, deck_id))
    db.session.commit()
    return redirect(url_for("cards.index"))


@bp.route("/delete/<int:card_id>", methods=["POST"])
def delete(card_id):
    card = db.get_or_404(Card, card_id)
    db.session.delete(card)
    db.session.commit()
    return redirect(url_for("cards.index"))


@bp.route("/edit/<int:card_id>", methods=["GET", "POST"])
def edit(card_id):
    card = db.get_or_404(Card, card_id)
    if request.method == "POST":
        question = request.form.get("question", "").strip()
        answer = request.form.get("answer", "").strip()
        if not question or not answer:
            flash("Question and answer can't be empty.")
            return redirect(url_for("cards.edit", card_id=card_id))
        card.question, card.answer = question, answer
        card.tags = request.form.get("tags", "").strip()
        db.session.commit()
        return redirect(url_for("cards.index"))
    return render_template("edit.html", card=card)


@bp.route("/focus")
def focus():
    return render_template("focus.html", flashcards=Card.query.order_by(Card.id).all())
