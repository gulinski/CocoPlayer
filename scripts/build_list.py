#!/usr/bin/env python3
"""Rebuild list.txt from a Pinboard tag and YouTube playlists (see feeds.json).

Pinboard: uses the API with PINBOARD_TOKEN if set (includes private bookmarks),
otherwise the public feed for user + tag.
YouTube: uses yt-dlp --flat-playlist if available (whole playlist), otherwise the
playlist RSS feed (latest 15 only).
Existing lines in list.txt are kept, so links never disappear from the player.
"""
import json, os, re, subprocess, sys, urllib.parse, urllib.request
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
cfg = json.load(open(os.path.join(ROOT, "feeds.json")))
UA = {"User-Agent": "personal-player-feed/1.0"}

import http.cookiejar
OPENER = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

def get(url):
    return OPENER.open(urllib.request.Request(url, headers=UA), timeout=30).read()

def pinboard():
    user, tag = cfg.get("pinboard_user", "").strip(), cfg.get("pinboard_tag", "").strip()
    token = os.environ.get("PINBOARD_TOKEN", "").strip()
    if not tag or not (user or token):
        return []
    if token:
        q = urllib.parse.urlencode({"auth_token": token, "tag": tag, "format": "json"})
        data = json.loads(get("https://api.pinboard.in/v1/posts/all?" + q))
        return [p["href"] for p in data]
    url = "https://feeds.pinboard.in/json/u:%s/t:%s/?count=400" % (
        urllib.parse.quote(user), urllib.parse.quote(tag))
    return [p["u"] for p in json.loads(get(url))]

def playlist_id(s):
    m = re.search(r"[?&]list=([\w-]+)", s)
    return m.group(1) if m else s.strip()

def youtube(pl):
    pid = playlist_id(pl)
    try:
        out = subprocess.run(["yt-dlp", "--flat-playlist", "--print", "id",
                              "https://www.youtube.com/playlist?list=" + pid],
                             capture_output=True, text=True, timeout=300)
        if out.returncode: print("yt-dlp:", out.stderr[-500:], file=sys.stderr)
        out = out.stdout
        ids = [l.strip() for l in out.splitlines() if l.strip()]
        if ids:
            return ["https://www.youtube.com/watch?v=" + i for i in ids]
    except Exception as e:
        print("yt-dlp failed, using RSS:", e, file=sys.stderr)
    root = ET.fromstring(get("https://www.youtube.com/feeds/videos.xml?playlist_id=" + pid))
    ns = {"yt": "http://www.youtube.com/xml/schemas/2015"}
    return ["https://www.youtube.com/watch?v=" + e.text for e in root.iter("{%s}videoId" % ns["yt"])]

# ---------- resolving pages into something the player can embed ----------
PLAYABLE = re.compile(r"(youtube\.com|youtu\.be|mixcloud\.com|soundcloud\.com|nts\.live/shows/.+/episodes/|nts\.live/[12]$)")
CACHE_PATH = os.path.join(ROOT, "resolved.json")

def html(url):
    return get(url).decode("utf-8", "replace")

def bandcamp_id(url):
    """Return 'album=123' / 'track=123' for a Bandcamp album/track page, or for an
    artist/label page its first release."""
    u = urllib.parse.urlsplit(url)
    if not re.search(r"/(album|track)/", u.path):
        page = html(url)
        m = re.search(r'href="(/(?:album|track)/[^"?#]+)"', page)
        if not m:
            return None
        url = "%s://%s%s" % (u.scheme or "https", u.netloc, m.group(1))
    page = html(url)
    m = re.search(r'bc-page-properties"\s+content="([^"]+)"', page)
    if m:
        props = json.loads(m.group(1).replace("&quot;", '"'))
        kind = {"a": "album", "t": "track"}.get(props.get("item_type"))
        if kind and props.get("item_id"):
            return "%s=%s" % (kind, props["item_id"])
    m = re.search(r"EmbeddedPlayer/(?:v=2/)?(album|track)=(\d+)", page) or re.search(r"(album|track)[_ ]id&quot;:\s*(\d+)", page)
    return "%s=%s" % (m.group(1), m.group(2)) if m else None

EMBED_PATTERNS = [
    r"https?://(?:www\.)?mixcloud\.com/[\w.-]+/[\w%.-]+/",
    r"(?:player-widget|www)\.mixcloud\.com/widget/iframe/\?[^\"'\s<>]*feed=([^&\"'\s<>]+)",
    r"https?://w\.soundcloud\.com/player/\?[^\"'\s<>]*url=([^&\"'\s<>]+)",
    r"https?://soundcloud\.com/[\w-]+/(?!sets/)[\w-]+",
    r"https?://(?:www\.)?youtube(?:-nocookie)?\.com/embed/[\w-]{11}",
    r"https?://(?:www\.)?youtube\.com/watch\?v=[\w-]{11}",
    r"https?://youtu\.be/[\w-]{11}",
]
SKIP = re.compile(r"mixcloud\.com/(?:developers|upload|discover|select|about|tag|widget)|soundcloud\.com/(?:pages|discover|upload|you)", re.I)

def find_player(url):
    page = html(url)
    for pat in EMBED_PATTERNS:
        for m in re.finditer(pat, page):
            found = urllib.parse.unquote(m.group(1) if m.groups() else m.group(0))
            if found.startswith("/"):
                found = "https://www.mixcloud.com" + found
            if "api.soundcloud.com" in found or SKIP.search(found):
                if "api.soundcloud.com/tracks/" not in found:
                    continue
            return found.replace("&amp;", "&")
    m = re.search(r"bandcamp\.com/EmbeddedPlayer/(?:v=2/)?(album|track)=(\d+)", page)
    if m:
        return "bandcamp:%s=%s" % (m.group(1), m.group(2))
    return None

def resolve(url, cache):
    """Annotate a link so the app can play it: Bandcamp gets #album=ID, other pages
    get #via=<embeddable url>. Unresolvable links are returned unchanged."""
    if url in cache:
        return cache[url] or url
    out = None
    try:
        host = urllib.parse.urlsplit(url).netloc.lower()
        if PLAYABLE.search(url) or "google." in host:
            out = None
        elif host.endswith("bandcamp.com"):
            bid = bandcamp_id(url)
            out = url.split("#")[0] + "#" + bid if bid else None
        else:
            found = find_player(url)
            if found and found.startswith("bandcamp:"):
                out = url.split("#")[0] + "#" + found[9:]
            elif found:
                out = url.split("#")[0] + "#via=" + urllib.parse.quote(found, safe="")
    except Exception as e:
        print("resolve failed", url, e, file=sys.stderr)
        return url  # don't cache errors, retry next run
    cache[url] = out
    print("resolved", url, "->", out)
    return out or url

def main():
    path = os.path.join(ROOT, "list.txt")
    extra_path = os.path.join(ROOT, "extra.txt")
    extra = [l.strip() for l in open(extra_path)] if os.path.exists(extra_path) else []
    cache = json.load(open(CACHE_PATH)) if os.path.exists(CACHE_PATH) else {}
    links = []
    for name, fn in [("pinboard", pinboard)] + [("youtube " + p, lambda p=p: youtube(p)) for p in cfg.get("youtube_playlists", [])]:
        try:
            got = fn()
            print(f"{name}: {len(got)} links")
            links += got
        except Exception as e:
            print(f"{name} failed: {e}", file=sys.stderr)
    seen, out = set(), []
    for l in links + [l for l in extra if l and not l.startswith("#")]:
        if l not in seen:
            seen.add(l); out.append(resolve(l, cache))
    json.dump(cache, open(CACHE_PATH, "w"), indent=1, sort_keys=True)
    header = "# Generated by scripts/build_list.py from feeds.json and extra.txt. Edit extra.txt, not this file.\n"
    open(path, "w").write(header + "\n".join(out) + "\n")

if __name__ == "__main__":
    main()
