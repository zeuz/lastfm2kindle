"""Artist and album summaries and a fun fact about the song."""
import logging
from concurrent.futures import ThreadPoolExecutor

from . import sources

log = logging.getLogger(__name__)


def _first(attempts):
    """Returns (result of the first successful attempt, whether any failed)."""
    failed = False
    for source, function in attempts:
        try:
            text = function()
        except sources.SourceError as e:
            log.warning("%s unavailable: %s", source, e)
            failed = True
            continue
        if text:
            return {"text": text, "source": source}, failed
    return None, failed


def _artist_summary(api_key, artist):
    def from_lastfm():
        d = sources.lastfm("artist.getInfo", api_key, artist=artist, autocorrect=1)
        return sources.shorten(sources.clean(d.get("artist", {}).get("bio", {}).get("summary")))

    def from_wikipedia():
        return sources.shorten(sources.clean(sources.wikipedia("artist", artist, artist)))

    attempts = [("Last.fm", from_lastfm)] if api_key else []
    return _first(attempts + [("Wikipedia", from_wikipedia)])


def _album_summary(api_key, artist, album):
    if not album:
        return None, False

    def from_lastfm():
        d = sources.lastfm(
            "album.getInfo", api_key, artist=artist, album=album, autocorrect=1
        )
        return sources.shorten(sources.clean(d.get("album", {}).get("wiki", {}).get("summary")))

    def from_wikipedia():
        article = sources.wikipedia("album", sources.base_name(album), artist)
        return sources.shorten(sources.clean(article))

    attempts = [("Last.fm", from_lastfm)] if api_key else []
    return _first(attempts + [("Wikipedia", from_wikipedia)])


def _song_fact(api_key, artist, title):
    def from_wikipedia():
        article = sources.wikipedia("song", sources.base_name(title), artist, full=True)
        return sources.fun_fact(article)

    def from_lastfm():
        d = sources.lastfm(
            "track.getInfo", api_key, artist=artist, track=title, autocorrect=1
        )
        text = sources.clean(d.get("track", {}).get("wiki", {}).get("summary"))
        return sources.shorten(text, 400)

    attempts = [("Last.fm", from_lastfm)] if api_key else []
    return _first([("Wikipedia", from_wikipedia)] + attempts)


def gather(api_key, artist, album, title):
    """Returns (info, complete). 'complete' is False if any source failed."""
    with ThreadPoolExecutor(max_workers=3) as pool:
        tasks = {
            "artist": pool.submit(_artist_summary, api_key, artist),
            "album": pool.submit(_album_summary, api_key, artist, album),
            "fact": pool.submit(_song_fact, api_key, artist, title),
        }
        results = {name: t.result() for name, t in tasks.items()}
    info = {name: r[0] for name, r in results.items()}
    complete = not any(r[1] for r in results.values())
    return info, complete
