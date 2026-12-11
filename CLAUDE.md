# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Run

Flask app with an app factory (`app.py: create_app`). Dependencies are in `requirements.txt`.

- Activate the virtualenv (PowerShell): `.\env\Scripts\Activate.ps1`
- Start the dev server: `python app.py` (debug mode, http://127.0.0.1:5000)
- Run the tests: `python -m pytest -q`
- Needs a `.env` with `GEMINI_API_KEY=...` (see `.env.example`). Generation fails with a flashed message if it is missing. The app itself starts without it.

## Architecture

- **Storage is SQLite** (`instance/data.db`, via Flask-SQLAlchemy). Models are in `models.py`: `User` (single local user), `Deck`, `Card`, `CardState` (SM-2 fields), `ReviewLog`, `StudySession`. Tables are created with `db.create_all()` at startup. There are no migrations yet.
- On first start with an empty `cards` table, `import_legacy_json()` loads `flashcards.json` once. The file is gitignored and is no longer written.
- **Routes** are in `blueprints/cards.py`: `/` (list and generate), `POST /delete/<id>`, `/edit/<id>`, `/focus`. Templates in `templates/` extend `base.html`. Styling is `static/Main.css`.
- **Card generation** is in `services/generation.py`. It asks Gemini (`gemini-2.5-flash-lite`) for a JSON array and falls back to parsing `Question:`/`Answer:` text. Duplicates are skipped by normalised question text.
- `tests/` uses an in-memory SQLite database (`create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite://"})`).

## Roadmap

The phased plan (video feed, quiz interruption engine, spaced repetition, analytics) is at `C:\Users\bdonm\.claude\plans\pasted-content-id-a587-i-have-silly-hanrahan-of-439dc715-91a1-4365-9ab4-698dfe2989fc.md`. Phases 0-4 are done (stats: `services/stats.py`, `/stats`; session tracking in quiz.js; storage, video feed, quiz overlay: `static/js/quiz.js`, `blueprints/api.py`, `services/srs.py`; card types flip/choice/typed, decks, search, JSON import/export). Phase 5 is partly done: settings page (`/settings`, `services/settings.py`: quiz interval, daily new-card limit, card types), Gemini rate limit + cache, logging, Dockerfile/gunicorn. Left: dedicated error/empty states, optional auth/Postgres.

## Gotchas

- `google-generativeai` is deprecated upstream (the import prints a FutureWarning). Migrate to `google.genai` before relying on it long-term.
- `instance/` is gitignored; the database is created on first run.
