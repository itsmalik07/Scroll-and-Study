from datetime import datetime, timezone

from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


def utcnow():
    return datetime.now(timezone.utc)


class User(db.Model):
    """Single local user for now; user_id columns exist so accounts can be added later."""
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), default="me", nullable=False)


class Deck(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), default=1, nullable=False)
    name = db.Column(db.String(120), nullable=False)
    cards = db.relationship("Card", backref="deck", cascade="all, delete-orphan")


class Card(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    deck_id = db.Column(db.Integer, db.ForeignKey("deck.id"), nullable=False)
    type = db.Column(db.String(20), default="flip", nullable=False)  # flip | choice | typed
    question = db.Column(db.Text, nullable=False)
    answer = db.Column(db.Text, nullable=False)
    choices = db.Column(db.JSON)  # list of strings, for type == "choice"
    tags = db.Column(db.String(255), default="", nullable=False)  # comma separated
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow)
    state = db.relationship("CardState", backref="card", uselist=False,
                            cascade="all, delete-orphan")
    reviews = db.relationship("ReviewLog", backref="card", cascade="all, delete-orphan")


class CardState(db.Model):
    """Spaced-repetition scheduling state (SM-2 fields; swappable for FSRS)."""
    card_id = db.Column(db.Integer, db.ForeignKey("card.id"), primary_key=True)
    ease = db.Column(db.Float, default=2.5, nullable=False)
    interval_days = db.Column(db.Integer, default=0, nullable=False)
    reps = db.Column(db.Integer, default=0, nullable=False)
    lapses = db.Column(db.Integer, default=0, nullable=False)
    due = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)


class StudySession(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), default=1, nullable=False)
    started_at = db.Column(db.DateTime(timezone=True), default=utcnow)
    watch_seconds = db.Column(db.Integer, default=0, nullable=False)
    study_seconds = db.Column(db.Integer, default=0, nullable=False)


class ReviewLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    card_id = db.Column(db.Integer, db.ForeignKey("card.id"), nullable=False)
    session_id = db.Column(db.Integer, db.ForeignKey("study_session.id"))
    reviewed_at = db.Column(db.DateTime(timezone=True), default=utcnow)
    grade = db.Column(db.Integer, nullable=False)  # 0 again, 1 hard, 2 good, 3 easy
    response_ms = db.Column(db.Integer)
    source = db.Column(db.String(20), default="feed")  # feed | focus


class Video(db.Model):
    """A curated video. source_type lets uploaded files join later behind the same player interface."""
    id = db.Column(db.Integer, primary_key=True)
    source_type = db.Column(db.String(20), default="youtube", nullable=False)
    source_id = db.Column(db.String(64), nullable=False)  # YouTube video id
    title = db.Column(db.String(200), default="", nullable=False)
    topic = db.Column(db.String(80), default="", nullable=False)
    channel_id = db.Column(db.String(40), default="", nullable=False)
    channel_title = db.Column(db.String(120), default="", nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow)


class FetchLog(db.Model):
    """When each remote source (channel or search) was last fetched, so we skip redundant calls."""
    key = db.Column(db.String(200), primary_key=True)  # "channel:UC..." or "search:<query>"
    fetched_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)


class Setting(db.Model):
    """User preferences as key/value text; defaults live in services/settings.py."""
    key = db.Column(db.String(40), primary_key=True)
    value = db.Column(db.String(200), nullable=False)
