# lastfm2kindle

Show what you are listening to on your Kindle: song, artist, album, cover art,
short artist and album summaries and a fun fact about the song.

Built with Python and Flask, packaged in a slim Docker image for your local
network or AWS Lambda.

## Data source: Last.fm as RSS

The current track can be read from an RSS feed, so **no Last.fm API key is
needed**:

- **Feed:** `https://lfm.xiffy.nl/YOUR_USER` (service home:
  <https://lfm.xiffy.nl/>)
- **Feed source code:** <https://github.com/xiffy/lfm>

Replace `YOUR_USER` with your Last.fm username. The feed is a free third-party
service, not part of this project: it may lag a few minutes or stop working.
Thanks to [xiffy](https://github.com/xiffy) for running it.

The Last.fm API is also supported as an alternative; since December 1, 2026 its
keys require a Pro account.

## Features

- Black and white page designed for the Kindle browser.
- Light and dark mode.
- Reloads only when the track changes, to avoid e-ink flashing.
- Summaries and fun facts from [Wikipedia](https://en.wikipedia.org/)
  (text available under
  [CC BY-SA](https://creativecommons.org/licenses/by-sa/4.0/)); sections without
  a confident match are hidden.
- Optional access token for public deployments.

## Quick start

```sh
cp .env.example .env
# edit .env:  FEED_URL=https://lfm.xiffy.nl/YOUR_USER
docker compose up -d --build
```

Then open `http://YOUR-SERVER-IP:8080` on the Kindle.

## License

[MIT](LICENSE). Wikipedia text shown by the app keeps its own CC BY-SA license.

## More

- [README.md](README.md): full configuration and AWS deployment options.
- [HISTORY.md](HISTORY.md): change history.
