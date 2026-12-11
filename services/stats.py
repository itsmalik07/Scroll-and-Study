from datetime import timedelta

from models import CardState, ReviewLog, StudySession, db


def local_day(ts):
    return ts.astimezone().date()  # SQLite drops tzinfo; astimezone() treats naive as local, fine for one local user


def streak(days, today):
    """Consecutive review days ending today (or yesterday, so the streak survives until you miss a full day)."""
    day = today if today in days else today - timedelta(days=1)
    n = 0
    while day in days:
        n, day = n + 1, day - timedelta(days=1)
    return n


def mastery():
    out = {"new": 0, "learning": 0, "young": 0, "mature": 0}
    for s in CardState.query:
        out["new" if s.reps == 0 and s.interval_days == 0 and not s.lapses else
            "learning" if s.interval_days < 7 else "young" if s.interval_days < 21 else "mature"] += 1
    return out


def summary(today, days=14):
    logs = ReviewLog.query.all()
    by_day = {}
    for r in logs:
        d = local_day(r.reviewed_at)
        by_day[d] = by_day.get(d, 0) + 1
    sessions = db.session.query(db.func.sum(StudySession.watch_seconds),
                                db.func.sum(StudySession.study_seconds), db.func.count()).one()
    return {
        "reviews": len(logs),
        "accuracy": round(100 * sum(r.grade >= 2 for r in logs) / len(logs)) if logs else None,
        "today": by_day.get(today, 0),
        "streak": streak(set(by_day), today),
        "mastery": mastery(),
        "watch_seconds": sessions[0] or 0,
        "study_seconds": sessions[1] or 0,
        "sessions": sessions[2],
        "chart": [(today - timedelta(days=i), by_day.get(today - timedelta(days=i), 0))
                  for i in range(days - 1, -1, -1)],
    }
