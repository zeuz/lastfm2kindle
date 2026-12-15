"""Offline tests for the RSS feed reader."""
import os
import unittest
from unittest import mock

from app import feed, sources
from app.main import create_app

COVER = "https://lastfm-img.freetls.fastly.net/i/u/174s/abc.jpg"


def rss(items):
    return (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<rss version="2.0" xmlns:lfm="https://www.last.fm/api"><channel>'
        f"{items}</channel></rss>"
    ).encode()


def item(title, date="", cover=COVER):
    return (
        f"<item>{f'<pubDate>{date}</pubDate>' if date else ''}"
        f'<enclosure url="{cover}"/><lfm:artist>Simon &amp; Garfunkel</lfm:artist>'
        f"<lfm:track>{title}</lfm:track><lfm:album>Album</lfm:album></item>"
    )


class FeedTests(unittest.TestCase):
    def test_now_playing_has_no_date(self):
        track = feed.parse(rss(item("First") + item("Old", "Mon, 14 Dec 2026 21:23:00 -0000")))
        self.assertEqual(track["title"], "First")
        self.assertEqual(track["artist"], "Simon & Garfunkel")
        self.assertTrue(track["playing"])
        self.assertIn("/i/u/300x300/", track["cover"])

    def test_last_played(self):
        track = feed.parse(rss(item("Old", "Mon, 14 Dec 2026 21:23:00 -0000")))
        self.assertFalse(track["playing"])

    def test_cover_from_another_host_is_dropped(self):
        for url in ("http://192.168.1.1/x.jpg", "https://evil.example/x.jpg",
                    "https://lastfm.freetls.fastly.net.evil.example/x.jpg"):
            self.assertEqual(feed.parse(rss(item("A", cover=url)))["cover"], "", url)

    def test_errors(self):
        fake = "<item><title>The Doors - The End</title></item>"
        for content in (rss(fake), b"<html></html>", b"not xml", b"<!DOCTYPE rss><rss/>"):
            with self.assertRaises(sources.SourceError, msg=content):
                feed.parse(content)
        self.assertIsNone(feed.parse(rss("")))

    def test_page_works_without_api_key(self):
        def fake_wiki(url, params):
            self.assertEqual(url, sources.WIKI_URL, "Last.fm must not be called")
            return {"query": {"pages": []}}

        env = {"FEED_URL": "https://feed.example/u", "LASTFM_USER": "",
               "LASTFM_API_KEY": "", "ACCESS_TOKEN": ""}
        with mock.patch.dict(os.environ, env):
            client = create_app().test_client()
        track = feed.parse(rss(item("My song")))
        with mock.patch.object(feed, "current_track", return_value=track), \
             mock.patch.object(sources, "_get_json", fake_wiki):
            body = client.get("/").get_data(as_text=True)
        self.assertIn("My song", body)
        self.assertIn("Now playing", body)


if __name__ == "__main__":
    unittest.main()
