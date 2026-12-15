"""Offline tests: Last.fm and Wikipedia are faked."""
import os
import unittest
from unittest import mock

from app import sources
from app.main import create_app

ARTICLE = (
    '"Bohemian Rhapsody" is a song by the British band Queen.\n'
    "== History ==\n"
    "The song was recorded in several studios over three weeks, which was unusual at the time."
)


def fake_get_json(url, params):
    if url == sources.WIKI_URL:
        text = ARTICLE.split("\n")[0] if params.get("exintro") else ARTICLE
        return {"query": {"pages": [
            {"title": "Bohemian Rhapsody", "index": 1, "extract": text}]}}
    method = params["method"]
    if method == "user.getrecenttracks":
        return {"recenttracks": {"track": [{
            "name": "Bohemian Rhapsody - Remastered 2011",
            "artist": {"#text": "Queen"},
            "album": {"#text": "A Night at the Opera"},
            "image": [{"#text": ""}],
            "@attr": {"nowplaying": "true"},
        }]}}
    if method == "artist.getInfo":
        return {"artist": {"bio": {"summary":
            'English <script>x</script> band. <a href="https://last.fm">Read more</a>.'}}}
    return {}


def environment(**extra):
    return mock.patch.dict(
        os.environ, {"LASTFM_USER": "u", "LASTFM_API_KEY": "k", "ACCESS_TOKEN": "", **extra}
    )


@mock.patch.object(sources, "_get_json", fake_get_json)
class AppTests(unittest.TestCase):
    def test_full_page(self):
        with environment():
            client = create_app().test_client()
        body = client.get("/").get_data(as_text=True)
        for text in ("Now playing", "Queen", "A Night at the Opera",
                     "band.", "recorded in several studios"):
            self.assertIn(text, body)
        self.assertNotIn("<script>x", body)
        self.assertNotIn("Read more", body)
        self.assertNotIn("The album</h2>", body)
        self.assertIn(client.get("/status").json["id"], body)

    def test_dark_mode_follows_cookie(self):
        with environment():
            client = create_app().test_client()
        self.assertNotIn('class="dark"', client.get("/").get_data(as_text=True))
        client.set_cookie("theme", "dark")
        body = client.get("/").get_data(as_text=True)
        self.assertIn('class="dark"', body)
        self.assertIn("Light mode", body)

    def test_token(self):
        with environment(ACCESS_TOKEN="secret"):
            client = create_app().test_client()
        for path in ("/", "/status", "/cover", "/?key=other"):
            self.assertEqual(client.get(path).status_code, 403, path)
        self.assertEqual(client.get("/?key=secret").status_code, 200)
        self.assertEqual(client.get("/health").status_code, 200)

    def test_lastfm_down(self):
        def fail(url, params):
            raise sources.SourceError("Timeout")

        with environment():
            client = create_app().test_client()
        with mock.patch.object(sources, "_get_json", fail):
            self.assertIn("Could not get the current track", client.get("/").get_data(as_text=True))
            self.assertEqual(client.get("/status").status_code, 503)


class TextTests(unittest.TestCase):
    def test_base_name(self):
        self.assertEqual(sources.base_name("Song - Remastered 2011"), "Song")
        self.assertEqual(sources.base_name("Album (Deluxe Edition)"), "Album")
        self.assertEqual(sources.base_name("Live and Let Die"), "Live and Let Die")

    def test_wikipedia_rejects_another_artist(self):
        with mock.patch.object(sources, "_get_json", fake_get_json):
            self.assertEqual(sources.wikipedia("song", "Bohemian Rhapsody", "Muse"), "")

    def test_strip_artist(self):
        for title, artist, expected in (
            ("America - A Horse With No Name", "America", "A Horse With No Name"),
            ("cafe tacvba – Eres", "Café Tacvba", "Eres"),
            ("Song - Remastered 2011", "Queen", "Song - Remastered 2011"),
            ("America", "America", "America"),
        ):
            self.assertEqual(sources.strip_artist(title, artist), expected)

    def test_fun_fact_skips_quotes(self):
        article = (
            "Opening sentence.\n"
            "It was a joke, a very successful joke that lasted for years. We recorded it.\n"
            'He said: "It was a long day. It was originally a joke between all of the members."\n'
            "The title originates from a running joke between the members of the band."
        )
        self.assertEqual(
            sources.fun_fact(article),
            "The title originates from a running joke between the members of the band.",
        )


if __name__ == "__main__":
    unittest.main()
