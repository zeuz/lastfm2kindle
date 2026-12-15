"""Kindle page showing the track currently playing according to Last.fm."""
import hashlib
import hmac
import logging
import os

import requests
from flask import Flask, Response, abort, render_template, request

from . import feed, info, sources
from .cache import Cache

log = logging.getLogger(__name__)


def create_app():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    app = Flask(__name__)

    user = os.environ.get("LASTFM_USER", "").strip()
    api_key = os.environ.get("LASTFM_API_KEY", "").strip()
    feed_url = os.environ.get("FEED_URL", "").strip()
    token = os.environ.get("ACCESS_TOKEN", "").strip()
    refresh = max(15, int(os.environ.get("REFRESH_SECONDS") or 30))

    track_cache = Cache(max_size=1)
    info_cache = Cache(max_size=200)
    cover_cache = Cache(max_size=20)

    def fetch_track():
        # The feed takes precedence: it needs no API key.
        if feed_url:
            t = feed.current_track(feed_url)
        else:
            t = sources.current_track(user, api_key)
        if t:
            # Some scrobbles repeat the artist inside the title.
            t["title"] = sources.strip_artist(t["title"], t["artist"])
        return t

    def current():
        cached = track_cache.get("current")
        if cached is None:
            # The tuple lets "nothing to show" (None) be cached too.
            cached = (fetch_track(),)
            # The feed is a free third-party service: ask it less often.
            track_cache.set("current", cached, 30 if feed_url else 10)
        return cached[0]

    def track_id(t):
        if not t:
            return "empty"
        raw = "|".join([t["artist"], t["album"], t["title"], str(t["playing"])])
        return hashlib.sha1(raw.encode()).hexdigest()[:12]

    def information(t):
        key = (t["artist"], t["album"], t["title"])
        data = info_cache.get(key)
        if data is None:
            data, complete = info.gather(api_key, *key)
            # If something failed, retry soon.
            info_cache.set(key, data, 86400 if complete else 300)
        return data

    @app.before_request
    def protect():
        if token and request.path != "/health":
            given = request.args.get("key", "")
            if not hmac.compare_digest(given.encode(), token.encode()):
                abort(403)

    @app.get("/")
    def index():
        context = {"refresh": refresh, "key": token, "track": None,
                   "info": {}, "error": None, "id": "",
                   # Read on the server so dark pages never flash white first.
                   "dark": request.cookies.get("theme") == "dark"}
        if not feed_url and not (user and api_key):
            context["error"] = "Set FEED_URL, or LASTFM_USER and LASTFM_API_KEY."
        else:
            try:
                t = current()
                context["track"] = t
                context["id"] = track_id(t)
                if t:
                    context["info"] = information(t)
            except sources.SourceError as e:
                log.warning("Could not get the current track: %s", e)
                context["error"] = "Could not get the current track. Retrying soon."
        response = app.make_response(render_template("index.html", **context))
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.get("/status")
    def status():
        """The page polls this to find out whether the track changed."""
        try:
            return {"id": track_id(current())}, {"Cache-Control": "no-store"}
        except sources.SourceError:
            return {"error": "lastfm"}, 503

    @app.get("/cover")
    def cover():
        # The app downloads the image so the Kindle does not depend on the CDN's
        # HTTPS. The URL always comes from Last.fm, never from the browser.
        try:
            t = current()
        except sources.SourceError:
            abort(502)
        if not t or not t["cover"]:
            abort(404)
        image = cover_cache.get(t["cover"])
        if image is None:
            try:
                r = sources.session.get(t["cover"], timeout=sources.TIMEOUT)
                r.raise_for_status()
            except requests.RequestException:
                abort(502)
            image = (r.content, r.headers.get("Content-Type", "image/jpeg"))
            cover_cache.set(t["cover"], image, 3600)
        return Response(image[0], content_type=image[1])

    @app.get("/health")
    def health():
        return {"ok": True}

    return app
