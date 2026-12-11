from flask import Blueprint, flash, redirect, render_template, request, url_for

from services import settings

bp = Blueprint("settings", __name__)


@bp.route("/settings", methods=["GET", "POST"])
def page():
    if request.method == "POST":
        flash(settings.save(request.form) or "Saved.")
        return redirect(url_for("settings.page"))
    return render_template("settings.html", s=settings.get(), types=settings.TYPES, themes=settings.THEMES)
