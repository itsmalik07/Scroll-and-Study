from flask import (Blueprint, flash, redirect, render_template, request,
                   url_for)

from models import Video, db
from services.videos import parse_youtube_id

bp = Blueprint("feed", __name__)


@bp.route("/feed")
def feed():
    videos = Video.query.order_by(Video.id).all()
    return render_template("feed.html", videos=videos)


@bp.route("/videos", methods=["GET", "POST"])
def videos():
    if request.method == "POST":
        yt_id = parse_youtube_id(request.form.get("url", ""))
        if not yt_id:
            flash("That doesn't look like a YouTube link or video id.")
        elif Video.query.filter_by(source_type="youtube", source_id=yt_id).first():
            flash("That video is already in the list.")
        else:
            db.session.add(Video(
                source_id=yt_id,
                title=request.form.get("title", "").strip()[:200],
                topic=request.form.get("topic", "").strip()[:80],
            ))
            db.session.commit()
            flash("Video added.")
        return redirect(url_for("feed.videos"))
    return render_template("videos.html", videos=Video.query.order_by(Video.id).all())


@bp.route("/videos/<int:video_id>/delete", methods=["POST"])
def delete_video(video_id):
    db.session.delete(db.get_or_404(Video, video_id))
    db.session.commit()
    return redirect(url_for("feed.videos"))
