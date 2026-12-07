# Electric Mango setlists

Setlists and song stats for every Electric Mango show: what was played, in what order, how long each song ran, and how often it comes around. Fans can tick "I was there" on the shows they saw and get their own stats (shows attended, songs seen, songs still to catch). That list is kept in the fan's own browser; there are no accounts.

**The site: https://electricmangoband.github.io/**

## What's in here

| Path | What it is |
|---|---|
| `build.py` | Reads the setlist data and writes the whole site. Plain Python 3.9+, no packages. |
| `venues.json` | Venue, city and event for each show date. |
| `footnotes.json` | Footnotes shown under a setlist (teases, jams, songs added on the night). |
| `songs.json` | Song names and credits the setlist data can't express: a song shown under another name, an original that runs into a cover, a footnote for every time a song is played. |
| `static/` | The stylesheet, the script behind "I was there" and My Stats, the icon, and the band logo images (header, link previews, home-screen icon). |
| `docs/` | The built site, served by GitHub Pages. Never edit it by hand: the next build replaces it. |

## After a show

1. Add the show to the setlist data file (its format is described at the top of `build.py`).
2. Add the show's date to `venues.json`. The build stops if a show has no venue.
3. Optional: add footnotes for that date to `footnotes.json`.
4. Rebuild, look at it, then commit and push:

```bash
python3 build.py path/to/setlists.json
python3 -m http.server --directory docs 8000    # then open http://localhost:8000
git add -A && git commit -m "Add the <date> show" && git push
```

To skip typing the path, put it in a `local.json` next to `build.py` (it is ignored by git):

```json
{"setlists": "path/to/setlists.json"}
```
