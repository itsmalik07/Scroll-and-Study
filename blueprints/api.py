from flask import Blueprint, jsonify, request

from models import Card, StudySession, db
from services import srs

bp = Blueprint("api", __name__, url_prefix="/api")


@bp.route("/next-card")
def next_card():
    exclude = [int(i) for i in request.args.get("exclude", "").split(",") if i.isdigit()]
    card = srs.next_card(exclude) or srs.next_card()  # all excluded -> allow a repeat
    if not card:
        return jsonify(card=None)
    return jsonify(card={"id": card.id, "type": card.type, "choices": card.choices,
                               "question": card.question, "answer": card.answer})


@bp.route("/review", methods=["POST"])
def review():
    data = request.get_json(silent=True) or {}
    grade = data.get("grade")
    if grade not in (0, 1, 2, 3) or not isinstance(data.get("card_id"), int):
        return jsonify(error="card_id and grade (0-3) required"), 400
    srs.review(db.get_or_404(Card, data["card_id"]), grade, data.get("response_ms"),
               session_id=data.get("session_id") if isinstance(data.get("session_id"), int) else None)
    return jsonify(ok=True)


@bp.route("/session", methods=["POST"])
def new_session():
    sess = StudySession()
    db.session.add(sess)
    db.session.commit()
    return jsonify(id=sess.id)


@bp.route("/session/<int:session_id>", methods=["POST"])
def update_session(session_id):
    """The client sends running totals (idempotent), so a lost or repeated beat is harmless."""
    sess = db.get_or_404(StudySession, session_id)
    data = request.get_json(silent=True) or {}
    for field in ("watch_seconds", "study_seconds"):
        v = data.get(field)
        if isinstance(v, (int, float)) and 0 <= v < 86400:
            setattr(sess, field, int(v))
    db.session.commit()
    return jsonify(ok=True)
