from flask import (Blueprint, current_app, flash, jsonify, redirect,
                   render_template, request, url_for)
from sqlalchemy import func

from models import Video, db
from services import settings, shorts
from services.videos import parse_youtube_id

FEED_SIZE = 50

bp = Blueprint("feed", __name__)


@bp.route("/feed")
def feed():
    if not current_app.config.get("TESTING"):
        shorts.refresh_channels()  # only hits the network for channels older than the cache TTL
    videos = Video.query.order_by(func.random()).limit(FEED_SIZE).all()
    return render_template("feed.html", videos=videos, quiz=settings.get())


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
    vids = Video.query.order_by(Video.id.desc()).all()
    channels = sorted({v.channel_title for v in vids if v.channel_title})
    return render_template("videos.html", videos=vids, channels=channels)


@bp.route("/videos/<int:video_id>/delete", methods=["POST"])
def delete_video(video_id):
    db.session.delete(db.get_or_404(Video, video_id))
    db.session.commit()
    if _wants_json():
        return jsonify(deleted=[video_id])
    return redirect(url_for("feed.videos"))


@bp.route("/videos/bulk-delete", methods=["POST"])
def bulk_delete_videos():
    ids = [i for i in (request.get_json(silent=True) or {}).get("ids", []) if isinstance(i, int)]
    if ids:
        Video.query.filter(Video.id.in_(ids)).delete(synchronize_session=False)
        db.session.commit()
    return jsonify(deleted=ids)


@bp.route("/videos/clear", methods=["POST"])
def clear_videos():
    count = Video.query.delete()
    db.session.commit()
    return jsonify(deleted_count=count)


def _wants_json():
    return request.accept_mimetypes.best == "application/json"


def _respond(run):
    try:
        result = run()
    except shorts.ShortsError as exc:
        if _wants_json():
            return jsonify(error=str(exc)), 400
        flash(str(exc))
        return redirect(url_for("feed.videos"))
    if _wants_json():
        return jsonify(result)
    msg = f"Added {result['added']} video(s)."
    if result["errors"]:
        msg += f" {len(result['errors'])} channel(s) failed."
    flash(msg)
    return redirect(url_for("feed.videos"))


@bp.route("/shorts/refresh", methods=["POST"])
def shorts_refresh():
    force = request.values.get("force") in ("1", "true", "on")
    return _respond(lambda: shorts.refresh_channels(force=force))


@bp.route("/shorts/search", methods=["POST"])
def shorts_search():
    return _respond(lambda: shorts.refresh_search(request.values.get("q", "")))
