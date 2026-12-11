from flask import (Blueprint, abort, flash, redirect, render_template,
                   request, url_for)

from models import Card, CardState, Deck, db
from services.generation import GenerationError, generate_cards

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

        deck = default_deck()
        existing = {norm(c.question) for c in Card.query.all()}
        added = 0
        for item in generated:
            key = norm(item["question"])
            if key in existing:
                continue
            existing.add(key)
            card = Card(deck_id=deck.id, question=item["question"], answer=item["answer"])
            card.state = CardState()
            db.session.add(card)
            added += 1
        db.session.commit()
        flash(f"Added {added} card(s).")
        return redirect(url_for("cards.index"))

    return render_template("index.html", flashcards=Card.query.order_by(Card.id).all())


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
        db.session.commit()
        return redirect(url_for("cards.index"))
    return render_template("edit.html", card=card)


@bp.route("/focus")
def focus():
    return render_template("focus.html", flashcards=Card.query.order_by(Card.id).all())
