"""Access to Last.fm and Wikipedia, plus text cleanup."""
import html
import os
import re
import threading
import time
import unicodedata

import requests

LASTFM_URL = "https://ws.audioscrobbler.com/2.0/"
WIKI_URL = "https://en.wikipedia.org/w/api.php"
TIMEOUT = 5
# Generic "star" image that Last.fm returns when there is no cover art.
EMPTY_IMAGE = "2a96cbd8b46e442fc41c2b86b821562f"

session = requests.Session()
# Wikimedia applies stricter limits without a contact; WIKI_CONTACT is optional.
_contact = os.environ.get("WIKI_CONTACT", "").strip()
session.headers["User-Agent"] = "lastfm2kindle/1.0" + (f" ({_contact})" if _contact else "")
# Wikipedia requests run one at a time to avoid HTTP 429.
_wiki_lock = threading.Lock()


class SourceError(Exception):
    """The source did not answer or answered with an error."""


def _get_json(url, params):
    try:
        r = session.get(url, params=params, timeout=TIMEOUT)
        if r.status_code == 429:
            wait = r.headers.get("Retry-After", "")
            time.sleep(min(int(wait) if wait.isdigit() else 1, 3))
            r = session.get(url, params=params, timeout=TIMEOUT)
        if r.status_code == 429:
            raise SourceError("HTTP 429 (too many requests)")
        data = r.json()
    except (requests.RequestException, ValueError) as e:
        # The exception text is left out: it contains the URL with the API key.
        raise SourceError(type(e).__name__) from None
    if r.status_code >= 500:
        raise SourceError(f"HTTP {r.status_code}")
    return data


def lastfm(method, api_key, **params):
    data = _get_json(
        LASTFM_URL,
        {"method": method, "api_key": api_key, "format": "json", **params},
    )
    if "error" in data:
        # 6 = artist/album/track not found: not a failure.
        if data["error"] == 6 and method.endswith("getInfo"):
            return {}
        raise SourceError(f"Last.fm: {data.get('message', data['error'])}")
    return data


def current_track(user, api_key):
    """Track playing now or, if none, the last one played."""
    data = lastfm("user.getrecenttracks", api_key, user=user, limit=1)
    tracks = data.get("recenttracks", {}).get("track", [])
    if isinstance(tracks, dict):
        tracks = [tracks]
    if not tracks:
        return None
    t = tracks[0]
    cover = next(
        (i["#text"] for i in reversed(t.get("image", [])) if i.get("#text")), ""
    )
    if EMPTY_IMAGE in cover:
        cover = ""
    return {
        "title": t.get("name", ""),
        "artist": t.get("artist", {}).get("#text", ""),
        "album": t.get("album", {}).get("#text", ""),
        "cover": cover,
        "playing": t.get("@attr", {}).get("nowplaying") == "true",
    }


def clean(text):
    """Strips HTML and the legal notices that Last.fm appends."""
    text = re.sub(r"<a\b[^>]*>.*?</a>\.?", "", text or "", flags=re.S | re.I)
    text = re.sub(r"User-contributed text is available.*", "", text, flags=re.S)
    text = html.unescape(re.sub(r"<[^>]+>", "", text))
    return re.sub(r"\s+", " ", text).strip()


def shorten(text, limit=480):
    """Cuts at the last sentence end that fits."""
    if len(text) <= limit:
        return text
    cut = text[:limit]
    end = cut.rfind(". ")
    if end > limit // 3:
        return cut[: end + 1]
    return cut.rsplit(" ", 1)[0] + "…"


def base_name(name):
    """'Song - Remastered 2011' or 'Album (Deluxe Edition)' -> 'Song' / 'Album'."""
    # Some Spanish words are included because track metadata may use them.
    extras = r"remaster|deluxe|edition|edición|version|versión|live|en vivo|feat\.?|ft\.|mono|stereo|bonus|anniversary|radio edit"
    result = re.sub(rf"\s*[\(\[][^\)\]]*(?:{extras})[^\)\]]*[\)\]]", "", name, flags=re.I)
    result = re.sub(rf"\s+-\s+[^-]*(?:{extras}).*$", "", result, flags=re.I)
    return result.strip() or name


def strip_artist(title, artist):
    """'America - A Horse With No Name' by America -> 'A Horse With No Name'."""
    parts = re.split(r"\s+[-–—]\s+", title, maxsplit=1)
    if len(parts) == 2 and parts[1].strip() and normalize(parts[0]) == normalize(artist):
        return parts[1].strip()
    return title


def normalize(text):
    plain = unicodedata.normalize("NFKD", text)
    plain = "".join(c for c in plain if not unicodedata.combining(c))
    return " ".join(re.findall(r"\w+", plain.casefold()))


# Words the article introduction must contain, depending on what is searched.
WIKI_HINTS = {
    "artist": r"\b(band|singer|musician|group|songwriter|rapper|duo|trio|dj|composer|orchestra)\b",
    "album": r"\b(album|ep|compilation|soundtrack|mixtape)\b",
    "song": r"\b(song|single|track|composition|instrumental)\b",
}


def _wiki(params):
    with _wiki_lock:
        data = _get_json(
            WIKI_URL, {"action": "query", "format": "json", "formatversion": 2, **params}
        )
        time.sleep(0.2)
    if "error" in data:
        raise SourceError("Wikipedia: " + str(data["error"].get("code")))
    return data.get("query", {}).get("pages", [])


def wikipedia(kind, name, artist, full=False):
    """Introduction (or full article) in English, or '' if there is no safe match.

    Strict on purpose: showing nothing is better than showing the biography of
    something else with the same name.
    """
    # The extra word helps with ambiguous names such as "Queen".
    query = f"{name} band singer musician" if kind == "artist" else f"{name} {artist}"
    # A single request returns the search results and each introduction.
    pages = _wiki({
        "generator": "search", "gsrsearch": query, "gsrlimit": 5,
        "prop": "extracts|pageprops", "ppprop": "disambiguation",
        "exintro": 1, "explaintext": 1, "exlimit": 5,
    })
    if kind == "artist":
        # Exact-title lookup first, in case the search does not rank it.
        pages = _wiki({
            "prop": "extracts|pageprops", "ppprop": "disambiguation",
            "exintro": 1, "explaintext": 1, "exlimit": 3,
            "titles": f"{name}|{name} (band)|{name} (singer)", "redirects": 1,
        }) + sorted(pages, key=lambda p: p.get("index", 0))
    else:
        pages = sorted(pages, key=lambda p: p.get("index", 0))
    wanted = normalize(name)
    for page in pages:
        title, intro = page["title"], page.get("extract", "")
        if "disambiguation" in page.get("pageprops", {}):
            continue
        if normalize(re.sub(r"\s*\([^)]*\)$", "", title)) != wanted:
            continue
        if not re.search(WIKI_HINTS[kind], intro, flags=re.I):
            continue
        if kind != "artist" and normalize(artist) not in normalize(intro):
            continue
        if not full:
            return intro
        pages = _wiki({"prop": "extracts", "explaintext": 1, "titles": title})
        return pages[0].get("extract", "") if pages else ""
    return ""


# In order of preference: first the origin of the song, then its achievements.
FACT_PATTERNS = (
    r"\b(inspir|originat|originally|title comes|takes its (name|title)|joke|anecdote|"
    r"tribute|improvis|censor|banned|accident)",
    r"\b(wrote|written|composed|recorded|number one|topped|record-breaking|film|"
    r"video game|award|grammy|covered|sampled)",
)


def _sentences(body):
    """Sentences that make sense on their own: no interview quotes or fragments."""
    for paragraph in body.replace("\u200b", "").split("\n"):
        if not paragraph.strip() or paragraph.startswith("="):
            continue
        # First person outside quotation marks means it is a block quote.
        unquoted = re.sub(r'"[^"]*"|“[^”]*”', "", paragraph)
        if re.search(r"\b(I|[Ww]e|us|[Mm]y|[Oo]ur)\b", unquoted):
            continue
        quotes = 0
        for sentence in re.split(
            r"(?:(?<=[.!?])|(?<=[.!?][\"”]))\s+(?=[A-Z\"“(])", paragraph
        ):
            inside = quotes % 2
            quotes += sentence.count('"') + sentence.count("“") + sentence.count("”")
            # Keep only sentences that neither start nor end inside a quotation.
            if not inside and not quotes % 2:
                yield sentence.strip()


def fun_fact(article):
    """An 'interesting' sentence from the article, skipping the opening one."""
    body = re.split(r"\n==+\s*(?:References|See also|External links|Notes)", article)[0]
    sentences = list(_sentences(body))
    for pattern in FACT_PATTERNS:
        for sentence in sentences[1:]:
            if 60 <= len(sentence) <= 400 and re.search(pattern, sentence, flags=re.I):
                return sentence
    return ""
