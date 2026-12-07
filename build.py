#!/usr/bin/env python3
"""Build the Electric Mango setlist site: static HTML, CSS and JS in docs/.

    python3 build.py [path/to/setlists.json]

Without a path, it reads the "setlists" entry of local.json (kept out of git).
Every run wipes docs/ and writes it again, so after a new show: add the show to
the setlist data, add its venue to venues.json, run this, commit and push.

The setlist data is one JSON file:
    {"covers": {"Song": "Original artist"}, "next_show": null,
     "shows": [{"date": "YYYY-MM-DD", "changes": "...",
                "sets": [{"name": "Set 1", "songs": [{"song": "...", "len": 305.6, "seg": true}]}]}]}
  len    = seconds (left out when the show has no timings)
  seg    = went straight into the next song
  inside = played inside the song before it; the site joins the two into one
           entry, "A -> B", with one length
  added  = played but not on the written setlist
Only those fields are read. Venues come from venues.json, footnotes from
footnotes.json and song names and credits from songs.json, so nothing else in the
data file reaches the site.

Plain Python 3.9+, no packages.
"""
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import sys
import unicodedata
from collections import Counter
from html import escape as esc

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "docs")
STATIC = os.path.join(HERE, "static")
BAND = "Electric Mango"
INSTAGRAM = "https://www.instagram.com/electricmangomusic/"
SITE_URL = "https://electricmangoband.github.io/"   # for link previews (og:image)
BASE_PATH = "/"          # where the site sits on its host; only the 404 page needs it
KEEP = {"CNAME"}         # files in docs/ that a rebuild leaves alone


# ---------- small helpers ----------

def die(msg):
    sys.exit("build.py: " + msg)


def mmss(sec):
    sec = int(round(sec))
    return f"{sec // 60}:{sec % 60:02d}"


def dur(sec):
    m = int(round(sec / 60))
    return f"{m} min" if m < 60 else f"{m // 60} h {m % 60:02d} min"


def d_short(iso):
    d = dt.date.fromisoformat(iso)
    return f"{d.month}/{d.day}/{d.strftime('%y')}"


def d_med(iso):
    d = dt.date.fromisoformat(iso)
    return f"{d.strftime('%b')} {d.day}, {d.year}"


def d_long(iso):
    d = dt.date.fromisoformat(iso)
    return f"{d.strftime('%A')}, {d.strftime('%B')} {d.day}, {d.year}"


def slugify(name):
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    s = re.sub(r"['`]", "", s.lower())
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def nm(name):
    """A song name or free text for display: escaped, with '->' drawn as an arrow."""
    return esc(name).replace("-&gt;", "→")


def plural(n, word):
    return f"{n} {word}" + ("" if n == 1 else "s")


# ---------- the model: shows, songs and their stats ----------

def rename_text(text, renames):
    """Apply song renames inside free text (a show's setlist notes)."""
    for old, new in renames.items():
        tail = new[len(old):] if new.startswith(old) else ""
        rx = r"\b" + re.escape(old) + r"\b" + (f"(?!{re.escape(tail)})" if tail else "")
        text = re.sub(rx, lambda m: new, text)
    return text


def build_model(data, venues, footnotes, credits):
    renames = credits.get("renames", {})
    extras = credits.get("songs", {})
    covers = {renames.get(k, k): v for k, v in data.get("covers", {}).items()}
    raw = sorted(data["shows"], key=lambda s: s["date"])
    shows, songs, per_date = [], {}, Counter()
    for n, sh in enumerate(raw, 1):
        per_date[sh["date"]] += 1
        sid = sh["date"] if per_date[sh["date"]] == 1 else f'{sh["date"]}-{per_date[sh["date"]]}'
        v = venues.get(sid)
        if not v or not v.get("venue"):
            die(f"no venue for the {sid} show: add it to venues.json")
        show = {"n": n, "id": sid, "date": sh["date"], "venue": v["venue"], "city": v.get("city", ""),
                "event": v.get("event", ""), "changes": rename_text(sh.get("changes", ""), renames),
                "sets": [], "played": []}
        for st in sh["sets"]:
            one = {"name": st["name"], "songs": []}
            for x in st["songs"]:
                x = dict(x, song=renames.get(x["song"], x["song"]))
                if x.get("inside") and one["songs"]:
                    # Played inside the song before it: the two are one entry, "A -> B", with one length.
                    p = one["songs"][-1]
                    p["parts"].append(x["song"])
                    p["song"] = " -> ".join(p["parts"])
                    p["seg"] = bool(x.get("seg"))
                    p["len"] = (p["len"] or 0) + (x.get("len") or 0) or None
                    p["added"] = p["added"] or bool(x.get("added"))
                    p["noted"] = p["noted"] or bool(x.get("note"))
                    continue
                p = {"song": x["song"], "parts": [x["song"]], "seg": bool(x.get("seg")), "len": x.get("len") or None,
                     "added": bool(x.get("added")), "noted": bool(x.get("note")),
                     "set": st["name"], "show": show, "k": len(show["played"])}
                one["songs"].append(p)
                show["played"].append(p)
            show["sets"].append(one)
        pl = show["played"]
        for p in pl:
            p["slug"] = slugify(p["song"])
            fns = [footnotes.get(f'{sid}|{p["song"]}'), extras.get(p["song"], {}).get("note"),
                   "Not on the written setlist." if p["added"] else None]
            p["fn"] = " ".join(f for f in fns if f) or None
            if p["noted"] and not p["fn"] and f'{sid}|{p["song"]}' not in footnotes:
                print(f'  note not published (no entry in footnotes.json): {sid} | {p["song"]}')
        show["secs"] = sum(p["len"] or 0 for p in pl)
        show["timed"] = show["secs"] > 0
        # A total in minutes only counts when every song has a time.
        show["complete"] = show["timed"] and all(p["len"] for p in pl)
        for p in pl:
            s = songs.get(p["slug"])
            if s is None:
                cover = covers.get(p["song"])
                if cover is None and len(p["parts"]) > 1 and all(x in covers for x in p["parts"]):
                    cover = " / ".join(covers[x] for x in p["parts"] if covers[x] != "cover") or "cover"
                extra = extras.get(p["song"], {})
                is_cover = extra["count_as"] == "cover" if extra.get("count_as") else bool(cover or extra.get("artist"))
                s = songs[p["slug"]] = {"name": p["song"], "slug": p["slug"], "is_cover": is_cover,
                                        "artist": extra.get("artist") or ("" if cover in (None, "cover") else cover),
                                        "kind": extra.get("kind", ""), "by": extra.get("by", ""),
                                        "perfs": [], "shows": [], "open": 0, "close": 0}
            elif s["name"] != p["song"]:
                die(f'two song names share the page name "{p["slug"]}": {s["name"]} / {p["song"]}')
            p["by"] = by_text(s)
            p["debut"] = not s["perfs"]
            p["gap"] = None if p["debut"] else n - s["perfs"][-1]["show"]["n"]
            s["perfs"].append(p)
            if not s["shows"] or s["shows"][-1] is not show:
                s["shows"].append(show)
            if p["k"] == 0:
                s["open"] += 1
            if p["k"] == len(pl) - 1:
                s["close"] += 1
        show["debuts"] = sum(1 for p in pl if p["debut"])
        shows.append(show)
    total = len(shows)
    for s in songs.values():
        timed = [p for p in s["perfs"] if p["len"]]
        s["times"] = len(s["shows"])
        s["first"], s["last"] = s["shows"][0], s["shows"][-1]
        s["gap"] = total - s["last"]["n"]
        s["longest"] = max(timed, key=lambda p: p["len"]) if timed else None
        s["avg"] = sum(p["len"] for p in timed) / len(timed) if timed else None
        s["timed"] = timed
    ranked = sorted(songs.values(), key=lambda s: (-s["times"], s["first"]["date"], s["name"]))
    return shows, ranked


def by_text(s):
    """The small credit shown next to a song: the original artist, for covers."""
    if s["by"]:
        return s["by"]
    if s["is_cover"]:
        return s["artist"] or "cover"
    return ""


# ---------- page shell ----------

NAV = [("index.html", "Shows", "shows"), ("songs/index.html", "Songs", "songs"),
       ("stats.html", "Stats", "stats"), ("me.html", "My Stats", "me")]


def page(title, body, root, active, ver, desc=""):
    full = BAND if not title else f"{title} · {BAND}"
    desc = desc or "Setlists and song stats for every Electric Mango show."
    nav = "".join(f'<a href="{root}{href}"{" class=on aria-current=page" if key == active else ""}>{label}</a>'
                  for href, label, key in NAV)
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(full)}</title>
<meta name="description" content="{esc(desc)}">
<meta property="og:title" content="{esc(full)}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:type" content="website">
<meta property="og:image" content="{SITE_URL}assets/logo-square.jpg">
<meta name="theme-color" content="#000000">
<link rel="icon" href="{root}assets/mango.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="{root}assets/apple-touch-icon.png">
<link rel="stylesheet" href="{root}assets/site.css?v={ver}">
</head>
<body data-root="{root}">
<header class="top">
<a class="brand" href="{root}index.html"><img src="{root}assets/logo-wide.jpg" width="1200" height="733" alt="Electric Mango"></a>
<div class="tag">Setlists &amp; stats</div>
</header>
<nav class="tabs" aria-label="Main">{nav}</nav>
<main>
{body}
</main>
<footer>
<p><b>{BAND}</b> · Boulder / Denver, Colorado · <a href="{INSTAGRAM}" rel="noopener">Instagram</a></p>
<p>Song lengths are approximate. “I was there” lives only in your browser: no accounts, nothing sent anywhere.</p>
</footer>
<script src="{root}assets/data.js?v={ver}"></script>
<script src="{root}assets/site.js?v={ver}"></script>
</body>
</html>
"""


def tiles(items):
    return '<div class="tiles">' + "".join(
        f'<div class="tile"><b>{v}</b><span>{esc(label)}</span></div>' for v, label in items) + "</div>"


def attend(show, big=False):
    return (f'<label class="attend{" big" if big else ""}"><input type="checkbox" data-attend="{show["id"]}">'
            f'<span class="off">+ I was there</span><span class="yes">✓ I was there</span></label>')


def show_sub(show):
    return " · ".join(esc(x) for x in (show["city"], show["event"]) if x)


def show_meta(show):
    bits = [plural(len(show["played"]), "song")]
    if show["complete"]:
        bits.append(dur(show["secs"]))
    elif show["timed"]:
        bits.append(dur(show["secs"]) + " timed")
    return " · ".join(bits)


def footnote_numbers(show):
    """Footnote text -> its number, in order of first appearance at this show."""
    nums = {}
    for p in show["played"]:
        if p["fn"] and p["fn"] not in nums:
            nums[p["fn"]] = len(nums) + 1
    return nums


def song_link(p, root):
    return f'<a href="{root}songs/{p["slug"]}.html">{nm(p["song"])}</a>'


# ---------- pages ----------

def home_page(shows, ranked, data, ver):
    plays = sum(len(s["played"]) for s in shows)
    secs = sum(s["secs"] for s in shows)
    cards = []
    for show in reversed(shows):
        d = dt.date.fromisoformat(show["date"])
        nums = footnote_numbers(show)
        lines = []
        for st in show["sets"]:
            parts = []
            for i, p in enumerate(st["songs"]):
                sup = f'<sup>{nums[p["fn"]]}</sup>' if p["fn"] else ""
                last = i == len(st["songs"]) - 1
                join = ' <span class="seg">→</span> ' if p["seg"] and not last else ("" if last else ", ")
                by = f' <small class="by">{nm(p["by"])}</small>' if p["by"] else ""
                parts.append(f'<span class="sn">{song_link(p, "")}{sup}</span>{by}{join}')
            lines.append(f'<p class="setline"><b>{esc(st["name"])}:</b> {"".join(parts)}</p>')
        notes = "".join(f'<p class="fn"><sup>{k}</sup> {nm(t)}</p>' for t, k in nums.items())
        href = f'shows/{show["id"]}.html'
        cards.append(f"""<article class="card show">
<div class="sh-head">
<a class="datebox" href="{href}" aria-label="{esc(d_long(show['date']))}"><span>{d.strftime('%b')}</span><b>{d.day}</b><span>{d.year}</span></a>
<div><h2><a href="{href}">{esc(show['venue'])}</a></h2>
<div class="sub">{show_sub(show)}</div><div class="meta">{show_meta(show)}</div></div>
</div>
{''.join(lines)}{notes}
<div class="card-foot">{attend(show)}<a class="more" href="{href}">Full setlist →</a></div>
</article>""")
    nxt = data.get("next_show")
    banner = f'<p class="next"><b>Next show:</b> {nm(str(nxt))}</p>' if nxt else ""
    body = f"""{tiles([(len(shows), 'shows'), (plays, 'songs played'), (len(ranked), 'different songs'),
                    (f'{secs / 3600:.1f} h', 'of music timed')])}
{banner}
<p class="you" id="you" hidden></p>
<h1 class="h">Shows</h1>
{''.join(cards)}
<p class="key"><span class="seg">→</span> straight into the next song · tick <b>I was there</b> on the shows you saw, then open <a href="me.html">My Stats</a>.</p>"""
    return page("", body, "", "shows", ver)


def show_page(show, shows, ver):
    root = "../"
    nums = footnote_numbers(show)
    blocks = []
    k = 0
    for st in show["sets"]:
        rows = []
        for p in st["songs"]:
            k += 1
            sup = f'<sup>{nums[p["fn"]]}</sup>' if p["fn"] else ""
            badge = '<span class="badge">debut</span>' if p["debut"] else ""
            seg = ' <span class="seg" title="straight into the next song">→</span>' if p["seg"] else ""
            right = f'<span class="len">{mmss(p["len"])}</span>' if p["len"] else '<span class="len dim">–</span>'
            by = f'<small class="by">{nm(p["by"])}</small>' if p["by"] else ""
            rows.append(f'<li><span class="k">{k}</span>'
                        f'<span class="t">{song_link(p, root)}{sup}{seg} {badge}{by}</span>{right}</li>')
        secs = sum(p["len"] or 0 for p in st["songs"])
        tot = f'<span>{dur(secs)}</span>' if secs else ""
        blocks.append(f'<section class="card set"><h2>{esc(st["name"])}{tot}</h2><ol class="songs">{"".join(rows)}</ol></section>')
    notes = "".join(f'<p class="fn"><sup>{n}</sup> {nm(t)}</p>' for t, n in nums.items())
    if show["changes"]:
        notes += f'<p class="fn"><b>Setlist notes:</b> {nm(show["changes"])}</p>'
    if not show["timed"]:
        notes += '<p class="fn">No song timings for this show.</p>'
    i = shows.index(show)
    older = shows[i - 1] if i > 0 else None
    newer = shows[i + 1] if i + 1 < len(shows) else None
    pn = '<div class="pn">'
    pn += (f'<a href="{older["id"]}.html">← {esc(d_short(older["date"]))}<small>{esc(older["venue"])}</small></a>'
           if older else "<span></span>")
    pn += (f'<a class="r" href="{newer["id"]}.html">{esc(d_short(newer["date"]))} →<small>{esc(newer["venue"])}</small></a>'
           if newer else "<span></span>")
    pn += "</div>"
    meta = [f'Show #{show["n"]}', show_meta(show)]
    if show["debuts"]:
        meta.append(plural(show["debuts"], "debut"))
    body = f"""<div class="crumb"><a href="{root}index.html">← All shows</a></div>
<div class="phead">
<div class="eyebrow">{esc(d_long(show['date']))}</div>
<h1>{esc(show['venue'])}</h1>
<div class="sub">{show_sub(show)}</div>
<div class="meta">{' · '.join(meta)}</div>
{attend(show, big=True)}
</div>
{''.join(blocks)}
<div class="notes">{notes}</div>
<p class="key"><span class="seg">→</span> straight into the next song · <span class="badge">debut</span> first time played</p>
{pn}"""
    title = f'{d_med(show["date"])}, {show["venue"]}'
    desc = f'{BAND} setlist: {d_med(show["date"])} at {show["venue"]}, {show["city"]}.'
    return page(title, body, root, "shows", ver, desc)


def kind(s):
    by = by_text(s)
    if s["kind"]:
        return s["kind"] + (f" · {by}" if by else "")
    if not s["is_cover"]:
        return "Original"
    return f"Cover · {by}" if s["artist"] else "Cover"


def song_page(s, shows, ver):
    root = "../"
    total = len(shows)
    longest = s["longest"]
    top = max((p["len"] for p in s["timed"]), default=0)
    rows = []
    for p in reversed(s["perfs"]):
        sh = p["show"]
        pl = sh["played"]
        ctx = []
        if p["k"] > 0 and pl[p["k"] - 1]["seg"]:
            ctx.append(f'out of {nm(pl[p["k"] - 1]["song"])}')
        if p["seg"] and p["k"] + 1 < len(pl):
            ctx.append(f'→ {nm(pl[p["k"] + 1]["song"])}')
        if p["k"] == 0:
            ctx.append("show opener")
        if p["k"] == len(pl) - 1:
            ctx.append("show closer")
        where = [esc(sh["venue"])]
        if len(sh["sets"]) > 1:
            where.append(esc(p["set"]))
        gap = "debut" if p["debut"] else ("same show" if p["gap"] == 0 else f'gap {p["gap"]}')
        best = longest is p and len(s["timed"]) > 1
        if p["len"]:
            right = (f'<div class="v-len"><b>{mmss(p["len"])}</b>{"<span class=star>★ longest</span>" if best else ""}</div>'
                     f'<div class="v-bar"><i style="width:{p["len"] / top * 100:.0f}%"></i></div>')
        else:
            right = '<div class="v-len dim">not timed</div>'
        fn = f'<div class="v-fn">{nm(p["fn"])}</div>' if p["fn"] else ""
        rows.append(f'<li{" class=best" if best else ""}><div class="v-main">'
                    f'<a href="{root}shows/{sh["id"]}.html">{esc(d_med(sh["date"]))}</a>'
                    f'<span>{" · ".join(where)} · {gap}</span>'
                    f'{"<span>" + " · ".join(ctx) + "</span>" if ctx else ""}{fn}</div>{right}</li>')
    t = [(s["times"], f'of {total} shows ({s["times"] / total:.0%})'),
         (s["gap"], "show since last played" if s["gap"] == 1 else "shows since last played")]
    facts = [("First played", f'<a href="{root}shows/{s["first"]["id"]}.html">{esc(d_med(s["first"]["date"]))}</a> · {esc(s["first"]["venue"])}'),
             ("Last played", f'<a href="{root}shows/{s["last"]["id"]}.html">{esc(d_med(s["last"]["date"]))}</a> · {esc(s["last"]["venue"])}')]
    if longest:
        facts.append(("Longest", f'{mmss(longest["len"])} · {esc(d_med(longest["show"]["date"]))}'))
        if len(s["timed"]) > 1:
            facts.append(("Average", f'{mmss(s["avg"])} over {len(s["timed"])} timed versions'))
    if s["open"]:
        facts.append(("Opened", plural(s["open"], "show")))
    if s["close"]:
        facts.append(("Closed", plural(s["close"], "show")))
    body = f"""<div class="crumb"><a href="index.html">← All songs</a></div>
<div class="phead">
<div class="eyebrow">{esc(kind(s))}</div>
<h1>{nm(s['name'])}</h1>
<p class="seen" data-seen-song="{s['slug']}" hidden></p>
</div>
{tiles(t)}
<dl class="facts">{''.join(f'<div><dt>{esc(a)}</dt><dd>{b}</dd></div>' for a, b in facts)}</dl>
<h2 class="h">Every version</h2>
<ol class="versions card">{''.join(rows)}</ol>
<p class="key">Gap = shows since the time before. Lengths are approximate.</p>"""
    name = s["name"].replace("->", "→")
    desc = f'{name}: played at {s["times"]} of {total} {BAND} shows.'
    return page(name, body, root, "songs", ver, desc)


def songs_index(ranked, shows, ver):
    rows = []
    for s in ranked:
        longest = mmss(s["longest"]["len"]) if s["longest"] else ""
        rows.append(f'<li data-kind="{"cover" if s["is_cover"] else "original"}" data-times="{s["times"]}" '
                    f'data-gap="{s["gap"]}" data-name="{esc(s["name"].lower())}" data-slug="{s["slug"]}">'
                    f'<a class="row" href="{s["slug"]}.html"><span class="r-main"><b>{nm(s["name"])}</b>'
                    f'<small>{esc(kind(s))}</small></span>'
                    f'<span class="r-side"><b>×{s["times"]}</b><small>last {esc(d_short(s["last"]["date"]))}'
                    f'{" · " + longest if longest else ""}</small></span></a></li>')
    n_cov = sum(1 for s in ranked if s["is_cover"])
    body = f"""<h1 class="h">Songs</h1>
<p class="lede">{len(ranked)} songs played so far: {len(ranked) - n_cov} originals and {n_cov} covers.</p>
<div class="chips" id="song-tools" hidden>
<button type="button" data-filter="all" class="on">All</button>
<button type="button" data-filter="original">Originals</button>
<button type="button" data-filter="cover">Covers</button>
<select id="song-sort" aria-label="Sort songs">
<option value="times">Most played</option><option value="name">A to Z</option><option value="gap">Longest gap</option>
</select>
</div>
<ol class="rows card" id="song-list">{''.join(rows)}</ol>
<p class="key">× = shows played at · last time played · longest timed version.</p>"""
    return page("Songs", body, "../", "songs", ver, f"Every song {BAND} has played live, with counts and gaps.")


def bar_rows(items, top):
    """items: (label html, value number, value text, small text)"""
    out = []
    for label, val, text, small in items:
        out.append(f'<li><div class="b-top"><span>{label}</span><b>{text}</b></div>'
                   f'<div class="v-bar"><i style="width:{(val / top * 100 if top else 0):.0f}%"></i></div>'
                   f'{"<small>" + small + "</small>" if small else ""}</li>')
    return '<ol class="bars card">' + "".join(out) + "</ol>"


def split_bar(label, a, b, fmt=str):
    tot = (a + b) or 1
    return (f'<div class="split"><div class="s-label">{esc(label)}</div>'
            f'<div class="s-bar"><i style="width:{a / tot * 100:.1f}%"></i></div>'
            f'<div class="s-legend"><span><b>{fmt(a)}</b> originals ({a / tot:.0%})</span>'
            f'<span><b>{fmt(b)}</b> covers ({b / tot:.0%})</span></div></div>')


def stats_page(shows, ranked, ver):
    total = len(shows)
    plays = sum(len(s["played"]) for s in shows)
    secs = sum(s["secs"] for s in shows)
    link = lambda s: f'<a href="songs/{s["slug"]}.html">{nm(s["name"])}</a>'
    slink = lambda sh: f'<a href="shows/{sh["id"]}.html">{esc(d_short(sh["date"]))} {esc(sh["venue"])}</a>'

    most = bar_rows([(link(s), s["times"], f'{s["times"]}', "") for s in ranked], ranked[0]["times"])

    versions = sorted((p for sh in shows for p in sh["played"] if p["len"]), key=lambda p: -p["len"])[:10]
    jams = bar_rows([(f'<a href="songs/{p["slug"]}.html">{nm(p["song"])}</a>', p["len"], mmss(p["len"]),
                      slink(p["show"])) for p in versions], versions[0]["len"] if versions else 0)

    by_songs = sorted(shows, key=lambda sh: (-len(sh["played"]), sh["date"]))
    nights_songs = bar_rows([(slink(sh), len(sh["played"]), plural(len(sh["played"]), "song"), "") for sh in by_songs],
                            len(by_songs[0]["played"]))
    timed = sorted((sh for sh in shows if sh["complete"]), key=lambda sh: -sh["secs"])
    nights_mins = bar_rows([(slink(sh), sh["secs"], dur(sh["secs"]), "") for sh in timed],
                           timed[0]["secs"] if timed else 0)
    untimed = total - len(timed)

    orig = [s for s in ranked if not s["is_cover"]]
    cov = [s for s in ranked if s["is_cover"]]
    p_o = sum(len(s["perfs"]) for s in orig)
    p_c = sum(len(s["perfs"]) for s in cov)
    t_o = sum(p["len"] for s in orig for p in s["timed"])
    t_c = sum(p["len"] for s in cov for p in s["timed"])
    split = (split_bar("Songs in the catalog", len(orig), len(cov))
             + split_bar("Times played", p_o, p_c)
             + split_bar("Minutes of music (timed shows)", t_o, t_c, lambda x: str(int(round(x / 60)))))
    for x in ranked:
        if x["kind"]:
            split += (f'<p class="fn">{link(x)} ({nm(x["kind"].lower())}) is counted with the '
                      f'{"covers" if x["is_cover"] else "originals"}.</p>')

    facts = []
    club = [s for s in ranked if s["times"] == total]
    if club and total > 1:
        facts.append(("Every-show club", f'{", ".join(link(s) for s in club)}: played at all {total} shows.'))
    closers = Counter(sh["played"][-1]["slug"] for sh in shows)
    openers = Counter(sh["played"][0]["slug"] for sh in shows)
    by_slug = {s["slug"]: s for s in ranked}
    facts.append(("Openers", ", ".join(f'{link(by_slug[g])} ×{n}' for g, n in openers.most_common()) + "."))
    facts.append(("Closers", ", ".join(f'{link(by_slug[g])} ×{n}' for g, n in closers.most_common()) + "."))
    segs = Counter()
    for sh in shows:
        for a, b in zip(sh["played"], sh["played"][1:]):
            if a["seg"]:
                segs[(a["slug"], b["slug"])] += 1
    if segs:
        facts.append(("Segues", "; ".join(f'{link(by_slug[a])} <span class="seg">→</span> {link(by_slug[b])} ×{n}'
                                           for (a, b), n in segs.most_common()) + "."))
    reg = [s for s in ranked if len(s["timed"]) >= 2]
    if reg:
        a = max(reg, key=lambda s: s["avg"])
        facts.append(("Jam vehicle", f'{link(a)} averages {mmss(a["avg"])} over {len(a["timed"])} timed versions, the longest of any regular.'))
    bust = sorted((s for s in ranked if s["gap"] >= 2), key=lambda s: -s["gap"])
    if bust:
        facts.append(("Bustout watch", "; ".join(f'{link(s)} ({s["gap"]} shows, last {esc(d_short(s["last"]["date"]))})' for s in bust) + "."))
    once = [s for s in ranked if s["times"] == 1]
    if once:
        facts.append(("Played once", ", ".join(link(s) for s in once) + "."))
    dates = [dt.date.fromisoformat(sh["date"]) for sh in shows]
    best = None
    for i in range(len(dates)):
        j = i
        while j + 1 < len(dates) and (dates[j + 1] - dates[i]).days <= 7:
            j += 1
        if j > i and (best is None or j - i > best[1] - best[0]):
            best = (i, j)
    if best:
        i, j = best
        facts.append(("Busiest week", f'{j - i + 1} shows in {(dates[j] - dates[i]).days + 1} days: '
                      + ", ".join(slink(shows[x]) for x in range(i, j + 1)) + "."))
    fx = "".join(f'<div class="fact"><b>{esc(t)}</b> {b}</div>' for t, b in facts)

    body = f"""<h1 class="h">Stats</h1>
{tiles([(total, 'shows'), (plays, 'songs played'), (len(ranked), 'different songs'), (f'{secs / 3600:.1f} h', 'of music timed')])}
<h2 class="h">Most played</h2>
<p class="lede">Shows each song has been played at.</p>
{most}
<h2 class="h">Longest jams</h2>
<p class="lede">The ten longest timed versions.</p>
{jams}
<h2 class="h">Biggest nights</h2>
<p class="lede">By number of songs.</p>
{nights_songs}
<p class="lede">By minutes of music{f" ({plural(untimed, 'show')} without full timings left out)" if untimed else ""}.</p>
{nights_mins}
<h2 class="h">Originals vs. covers</h2>
<div class="card pad">{split}</div>
<h2 class="h">Fun facts</h2>
<div class="factlist">{fx}</div>"""
    return page("Stats", body, "", "stats", ver, f"{BAND} by the numbers: most played songs, longest jams and biggest nights.")


def me_page(shows, ranked, ver):
    checks = "".join(
        f'<li><div><a href="shows/{sh["id"]}.html">{esc(d_med(sh["date"]))}</a>'
        f'<small>{esc(sh["venue"])} · {esc(sh["city"])}</small></div>{attend(sh)}</li>' for sh in reversed(shows))
    body = f"""<h1 class="h">My Stats</h1>
<p class="lede">Tick every show you were at. Your list is saved in this browser only.</p>
<ol class="checks card">{checks}</ol>
<noscript><p class="lede">My Stats needs JavaScript turned on.</p></noscript>
<div id="me" hidden>
<div class="tiles" id="me-tiles"></div>
<div class="card pad"><div class="s-label" id="me-progress-label"></div><div class="s-bar leaf"><i id="me-progress"></i></div></div>
<h2 class="h">Most seen</h2>
<div class="card pad" id="me-most"></div>
<h2 class="h">Songs you’ve seen</h2>
<div class="chiplist" id="me-seen"></div>
<h2 class="h">Still to catch</h2>
<div class="chiplist" id="me-never"></div>
<p class="key"><button type="button" class="reset" id="me-reset">Clear my shows</button></p>
</div>
<p class="lede" id="me-empty" hidden>Nothing ticked yet. Pick a show above to see your stats.</p>"""
    return page("My Stats", body, "", "me", ver, f"Track the {BAND} shows you were at and the songs you have seen.")


def not_found(ver):
    body = f'<h1 class="h">Page not found</h1><p class="lede">That page isn’t here. <a href="{BASE_PATH}index.html">Back to the shows</a>.</p>'
    return page("Not found", body, BASE_PATH, "", ver)


# ---------- write everything ----------

def data_js(shows, ranked):
    d = {"shows": [{"id": sh["id"], "date": d_med(sh["date"]), "venue": sh["venue"], "city": sh["city"],
                    "songs": sorted({p["slug"] for p in sh["played"]}), "count": len(sh["played"]),
                    "mins": int(round(sh["secs"] / 60))} for sh in shows],
         "songs": {s["slug"]: {"name": s["name"].replace("->", "→"), "times": s["times"]} for s in ranked}}
    return "window.MANGO = " + json.dumps(d, ensure_ascii=False, separators=(",", ":")) + ";\n"


def version(*texts):
    h = hashlib.md5("".join(texts).encode("utf-8")).hexdigest()[:8]
    return "".join(chr(ord("a") + int(c, 16)) for c in h)   # letters only


def write(rel, text):
    path = os.path.join(OUT, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def main():
    src = sys.argv[1] if len(sys.argv) > 1 else None
    if not src:
        cfg = os.path.join(HERE, "local.json")
        if os.path.exists(cfg):
            src = json.loads(read(cfg)).get("setlists")
    if not src:
        die("give the path to setlists.json, or put it in local.json as {\"setlists\": \"...\"}")
    src = os.path.join(HERE, os.path.expanduser(src))
    data = json.loads(read(src))
    venues = json.loads(read(os.path.join(HERE, "venues.json")))
    footnotes = json.loads(read(os.path.join(HERE, "footnotes.json")))
    credits = json.loads(read(os.path.join(HERE, "songs.json")))
    shows, ranked = build_model(data, venues, footnotes, credits)
    if not shows:
        die("no shows in the data")

    css, js, icon = (read(os.path.join(STATIC, n)) for n in ("site.css", "site.js", "mango.svg"))
    djs = data_js(shows, ranked)
    ver = version(css, js, djs)

    os.makedirs(OUT, exist_ok=True)
    for name in os.listdir(OUT):                      # wipe the old build
        if name in KEEP:
            continue
        p = os.path.join(OUT, name)
        shutil.rmtree(p) if os.path.isdir(p) else os.remove(p)

    write(".nojekyll", "")
    write("assets/site.css", css)
    write("assets/site.js", js)
    write("assets/mango.svg", icon)
    for name in sorted(os.listdir(STATIC)):           # images: copied as they are
        if name.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
            shutil.copyfile(os.path.join(STATIC, name), os.path.join(OUT, "assets", name))
    write("assets/data.js", djs)
    write("index.html", home_page(shows, ranked, data, ver))
    write("stats.html", stats_page(shows, ranked, ver))
    write("me.html", me_page(shows, ranked, ver))
    write("404.html", not_found(ver))
    write("songs/index.html", songs_index(ranked, shows, ver))
    for sh in shows:
        write(f'shows/{sh["id"]}.html', show_page(sh, shows, ver))
    for s in ranked:
        write(f'songs/{s["slug"]}.html', song_page(s, shows, ver))
    print(f"built {len(shows)} shows and {len(ranked)} songs into {os.path.relpath(OUT, HERE)}/ "
          f"(latest show {shows[-1]['date']})")


if __name__ == "__main__":
    main()
