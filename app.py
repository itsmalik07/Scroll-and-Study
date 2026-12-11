import json
import logging
import os

from dotenv import load_dotenv
from flask import Flask, abort, render_template, request

from models import Card, CardState, Deck, User, db

LEGACY_JSON = "flashcards.json"


def import_legacy_json(path=LEGACY_JSON):
    """Add cards from flashcards.json that aren't in the database yet (matched on question text)."""
    if not os.path.exists(path):
        return 0
    with open(path, "r", encoding="utf-8") as f:
        legacy = json.load(f)
    deck = Deck.query.first() or Deck(name="Default")
    db.session.add(deck)
    db.session.flush()
    seen = {c.question.strip().lower() for c in Card.query}
    added = 0
    for item in legacy:
        q, a = item.get("question", "").strip(), item.get("answer", "").strip()
        if q and a and q.lower() not in seen:
            seen.add(q.lower())
            added += 1
            card = Card(deck_id=deck.id, question=q, answer=a)
            card.state = CardState()
            db.session.add(card)
    db.session.commit()
    return added


def add_missing_columns():
    """create_all() never alters existing tables; add Video columns introduced after first release."""
    from sqlalchemy import inspect, text
    existing = {c["name"] for c in inspect(db.engine).get_columns("video")}
    for name in ("channel_id", "channel_title"):
        if name not in existing:
            db.session.execute(text(f"ALTER TABLE video ADD COLUMN {name} VARCHAR NOT NULL DEFAULT ''"))
    # Two concurrent feed loads could both insert the same video; drop old copies, then forbid new ones.
    db.session.execute(text("DELETE FROM video WHERE id NOT IN "
                            "(SELECT MIN(id) FROM video GROUP BY source_type, source_id)"))
    db.session.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS uq_video_source ON video (source_type, source_id)"))
    db.session.commit()


def create_app(config=None):
    load_dotenv()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    app = Flask(__name__)
    app.config.update(
        SQLALCHEMY_DATABASE_URI="sqlite:///data.db",
        SECRET_KEY=os.getenv("SECRET_KEY", "dev-only-change-me"),
    )
    if config:
        app.config.update(config)

    db.init_app(app)

    @app.before_request
    def reject_cross_site_posts():
        # Another website must not be able to post to this local app (CSRF).
        origin = request.headers.get("Origin")
        if request.method == "POST" and origin and origin != request.host_url.rstrip("/"):
            abort(403)

    @app.context_processor
    def inject_theme():
        from services import settings
        return {"theme": settings.theme()}

    @app.errorhandler(404)
    @app.errorhandler(403)
    @app.errorhandler(500)
    def error_page(e):
        code = getattr(e, "code", 500)
        if request.path.startswith("/api/"):
            return {"error": getattr(e, "name", "Server Error")}, code
        return render_template("error.html", code=code, name=getattr(e, "name", "Server Error")), code

    from blueprints.cards import bp as cards_bp
    app.register_blueprint(cards_bp)
    from blueprints.feed import bp as feed_bp
    app.register_blueprint(feed_bp)
    from blueprints.api import bp as api_bp
    app.register_blueprint(api_bp)
    from blueprints.stats import bp as stats_bp
    app.register_blueprint(stats_bp)
    from blueprints.settings import bp as settings_bp
    app.register_blueprint(settings_bp)

    with app.app_context():
        db.create_all()
        add_missing_columns()
        if User.query.first() is None:
            db.session.add(User(id=1))
            db.session.commit()
        if not app.config.get("TESTING") and Card.query.first() is None:  # first run only
            import_legacy_json()
    return app


if __name__ == "__main__":
    create_app().run(debug=True)
