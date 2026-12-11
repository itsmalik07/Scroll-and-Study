from models import Setting, db

TYPES = ("flip", "choice", "typed")
THEMES = ("system", "light", "dark")
DEFAULTS = {"quiz_min_s": 45, "quiz_max_s": 120, "new_per_day": 20, "types": ",".join(TYPES)}


def get():
    """Settings as {'quiz_min_s': int, 'quiz_max_s': int, 'new_per_day': int, 'types': [str]}."""
    raw = {**DEFAULTS, **{s.key: s.value for s in Setting.query}}
    return {"quiz_min_s": int(raw["quiz_min_s"]), "quiz_max_s": int(raw["quiz_max_s"]),
            "new_per_day": int(raw["new_per_day"]), "types": [t for t in raw["types"].split(",") if t in TYPES]}


def theme():
    row = db.session.get(Setting, "theme")
    return row.value if row and row.value in THEMES else "system"


def save(form):
    """Validate a submitted form and store it. Returns an error message, or None."""
    try:
        lo, hi, new = (int(form[k]) for k in ("quiz_min_s", "quiz_max_s", "new_per_day"))
    except (KeyError, ValueError):
        return "Enter whole numbers."
    types = [t for t in TYPES if t in form.getlist("types")]
    if not (5 <= lo <= hi <= 3600 and 0 <= new <= 1000):
        return "Need 5 <= min <= max <= 3600 seconds, and 0-1000 new cards a day."
    chosen = form.get("theme", "system")
    if chosen not in THEMES:
        return "Unknown theme."
    if not types:
        return "Pick at least one card type."
    for k, v in {"quiz_min_s": lo, "quiz_max_s": hi, "new_per_day": new, "types": ",".join(types), "theme": chosen}.items():
        db.session.merge(Setting(key=k, value=str(v)))
    db.session.commit()
