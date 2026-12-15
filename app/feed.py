"""Reads the current track from an lfm.xiffy.nl RSS feed (no API key needed)."""
import re
from urllib.parse import urlsplit
from xml.etree import ElementTree

import requests

from . import sources

NS = {"lfm": "https://www.last.fm/api"}
MAX_BYTES = 2_000_000


def cover_url(url):
    """Returns a larger version of the cover, or '' if the host is not Last.fm's.

    The feed is third-party content and the app downloads this URL, so only
    Last.fm's image CDN is accepted.
    """
    parts = urlsplit(url or "")
    if (parts.scheme != "https"
            or not re.fullmatch(r"lastfm[\w-]*\.freetls\.fastly\.net", parts.netloc)
            or sources.EMPTY_IMAGE in parts.path):
        return ""
    return url.replace("/i/u/174s/", "/i/u/300x300/")


def parse(content):
    """Turns the feed into the most recent track, or None if it has none."""
    if len(content) > MAX_BYTES or b"<!DOCTYPE" in content or b"<!ENTITY" in content:
        raise sources.SourceError("Feed: unexpected content")
    try:
        root = ElementTree.fromstring(content)
    except ElementTree.ParseError:
        raise sources.SourceError("Feed: invalid XML") from None
    if root.tag != "rss":
        raise sources.SourceError("Feed: not an RSS document")
    item = root.find("channel/item")
    if item is None:
        return None

    def field(name):
        return (item.findtext(f"lfm:{name}", default="", namespaces=NS) or "").strip()

    title, artist = field("track"), field("artist")
    if not title or not artist:
        # The service reports errors as a fake item without these fields.
        raise sources.SourceError("Feed: the service returned an error")
    enclosure = item.find("enclosure")
    return {
        "title": title,
        "artist": artist,
        "album": field("album"),
        "cover": cover_url(enclosure.get("url") if enclosure is not None else ""),
        # Last.fm gives no date for the track that is playing right now.
        "playing": item.find("pubDate") is None,
    }


def current_track(url):
    try:
        r = sources.session.get(url, timeout=10)
        r.raise_for_status()
    except requests.RequestException as e:
        raise sources.SourceError(f"Feed: {type(e).__name__}") from None
    return parse(r.content)
