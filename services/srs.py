from datetime import timedelta

from models import Card, CardState, ReviewLog, db, utcnow


def next_card(exclude=()):
    """Most overdue card first; if nothing is due, a random card so the quiz still fires."""
    q = Card.query.join(CardState).filter(Card.id.notin_(exclude))
    return (q.filter(CardState.due <= utcnow()).order_by(CardState.due).first()
            or q.order_by(db.func.random()).first())


def review(card, grade, response_ms=None, source="feed", session_id=None):
    """SM-2. grade: 0 again, 1 hard, 2 good, 3 easy."""
    s = card.state or CardState()
    card.state = s
    if grade == 0:
        s.reps, s.interval_days, s.lapses = 0, 0, (s.lapses or 0) + 1
    else:
        s.reps = (s.reps or 0) + 1
        s.interval_days = (1 if s.reps == 1 else 3 if s.reps == 2 else round(s.interval_days * s.ease)) \
            if grade > 1 else max(1, s.interval_days)
        if grade == 3:
            s.interval_days = round(s.interval_days * 1.3)
    s.ease = max(1.3, s.ease + (-0.3, -0.15, 0, 0.15)[grade])
    # again = retry in 10 minutes, still inside the same session
    s.due = utcnow() + (timedelta(minutes=10) if grade == 0 else timedelta(days=s.interval_days))
    db.session.add(ReviewLog(card_id=card.id, session_id=session_id, grade=grade, response_ms=response_ms, source=source))
    db.session.commit()
