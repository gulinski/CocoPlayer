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

def get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30).read()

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

def main():
    path = os.path.join(ROOT, "list.txt")
    old = open(path).read().splitlines() if os.path.exists(path) else []
    links = []
    for name, fn in [("pinboard", pinboard)] + [("youtube " + p, lambda p=p: youtube(p)) for p in cfg.get("youtube_playlists", [])]:
        try:
            got = fn()
            print(f"{name}: {len(got)} links")
            links += got
        except Exception as e:
            print(f"{name} failed: {e}", file=sys.stderr)
    seen, out = set(), []
    for l in links + [l for l in old if l.strip() and not l.startswith("#")]:
        if l not in seen:
            seen.add(l); out.append(l)
    header = "# Generated from feeds.json by scripts/build_list.py. Edits below are kept.\n"
    open(path, "w").write(header + "\n".join(out) + "\n")

if __name__ == "__main__":
    main()
