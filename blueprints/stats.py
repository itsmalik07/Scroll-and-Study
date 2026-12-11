from datetime import date

from flask import Blueprint, render_template

from services.stats import summary

bp = Blueprint("stats", __name__)


@bp.route("/stats")
def stats():
    return render_template("stats.html", s=summary(date.today()))
