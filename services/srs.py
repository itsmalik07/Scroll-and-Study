from datetime import timedelta

from models import Card, CardState, ReviewLog, db, utcnow
from services import settings


def next_card(exclude=()):
    """Most overdue card first; if nothing is due, a random card so the quiz still fires."""
    cfg = settings.get()
    q = Card.query.join(CardState).filter(Card.id.notin_(exclude), Card.type.in_(cfg["types"]))
    due = q.filter(CardState.due <= utcnow())
    if new_today() >= cfg["new_per_day"]:  # daily limit reached: only cards already seen are due
        due = due.filter(Card.id.in_(db.select(ReviewLog.card_id)))
    return due.order_by(CardState.due).first() or q.order_by(db.func.random()).first()


def new_today():
    """Cards whose first-ever review happened since local midnight."""
    midnight = utcnow().astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
    first = db.select(ReviewLog.card_id).group_by(ReviewLog.card_id).having(db.func.min(ReviewLog.reviewed_at) >= midnight)
    return db.session.scalar(db.select(db.func.count()).select_from(first.subquery()))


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
