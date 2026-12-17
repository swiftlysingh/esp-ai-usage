"""The dial shows three rows at a time. Only the Mac knows their YouTube IDs."""
import json
import math
from pathlib import Path
import re
import secrets
import unicodedata
import zlib

VIEWS = {"recents": "Recents", "favorites": "Favorites", "queue": "Queue"}


def clean(value, limit):
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())[:limit]


def label(text, limit):
    # Montserrat on the ESP has ASCII glyphs. Keep original names in the Mac cache.
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    return text.encode("ascii", "replace").decode()[:limit]


def track(raw, live=False):
    if not isinstance(raw, dict):
        return None
    key = raw.get("id")
    if not isinstance(key, str) or not re.fullmatch(r"[\w-]{11}", key, re.ASCII):
        if not live or not clean(raw.get("title"), 160):
            return None
        key = ""
    return dict(id=key, title=clean(raw.get("title"), 160) or "YouTube Music",
                artist=clean(raw.get("artist"), 120), art=clean(raw.get("art"), 1024))


def seconds(value):
    return int(value) if isinstance(value, (int, float)) and 0 <= value <= 864000 else 0


class Dial:
    def __init__(self, cache: Path):
        self.cache = cache
        self.recent, self.pins = [], {}
        try:
            saved = json.loads(cache.read_text())
            self.recent = saved["recent"]
            self.pins = saved["pins"]
        except (ValueError, KeyError, TypeError, OSError):
            pass
        self.view, self.page, self.folder = "player", 0, ""
        self.rev = secrets.randbelow(1 << 30) + 1
        self.targets = None
        self.disconnect()

    def save(self):
        tmp = self.cache.with_suffix(".tmp")
        tmp.write_text(json.dumps(dict(recent=self.recent, pins=self.pins), ensure_ascii=False))
        tmp.replace(self.cache)

    def disconnect(self):
        self.playing = False
        self.current = None
        self.queue = []
        self.original_rows = []
        self.index = -1
        self.pos = self.duration = 0
        self.status = "Waiting for music app"
        if self.view == "queue":
            self.view, self.page = "recents", 0

    def update(self, msg):
        self.current = track(msg.get("track"), live=True)
        self.playing = msg.get("playing") is True
        self.pos, self.duration = seconds(msg.get("pos")), seconds(msg.get("duration"))
        self.status = clean(msg.get("status"), 42)
        raw = msg.get("queue")
        # Preserve the original DOM index even when a row has no usable video link.
        self.original_rows = raw[:200] if isinstance(raw, list) else []
        self.queue = [dict(t, index=i) for i, row in enumerate(self.original_rows)
                      if (t := track(row, live=True))]
        self.index = msg.get("index", -1)
        if self.view == "queue" and not self.queue:
            self.view, self.page = "recents", 0
        if self.playing and self.current and self.current["id"] and self.recent[:1] != [self.current]:
            self.recent = [self.current] + [t for t in self.recent if t["id"] != self.current["id"]][:19]
            self.save()

    def pin(self, playlist, remove):
        if not isinstance(playlist, dict):
            return
        key = playlist.get("id")
        if not isinstance(key, str) or not re.fullmatch(r"[\w-]{2,100}", key, re.ASCII):
            return
        if remove:
            self.pins.pop(key, None)
            if self.folder == key:
                self.view, self.page, self.folder = "favorites", 0, ""
        else:
            rows = playlist.get("tracks")
            if not isinstance(rows, list):
                return
            songs = [t for row in rows[:200] if (t := track(row))]
            if not songs:
                return
            self.pins[key] = dict(id=key, title=clean(playlist.get("title"), 120) or "Playlist",
                                  artist=f"{len(songs)} songs", art=songs[0]["art"], tracks=songs)
        self.save()

    def items(self):
        if self.view == "recents":
            return self.recent
        if self.view == "favorites":
            return list(self.pins.values())
        if self.view == "playlist":
            return self.pins[self.folder]["tracks"]
        return self.queue if self.view == "queue" else []

    def frame(self, screen, notice=""):
        current = self.current or next(iter(self.recent), None)
        items = self.items()
        pages = max(1, math.ceil(len(items) / 3))
        self.page = max(0, min(self.page, pages - 1))
        rows = items[self.page * 3:self.page * 3 + 3]
        targets = (self.view, self.folder, self.page, current and current["id"], self.playing,
                   [(r["id"], r.get("index"), r["title"], r["artist"]) for r in rows])
        if self.targets != targets:
            self.rev += 1
            self.targets = targets
        heading = VIEWS.get(self.view, "")
        if self.view == "playlist":
            heading = self.pins[self.folder]["title"]
        art = {}

        def picture(row, slot):
            if not row or not row["art"]:
                return 0
            key = zlib.crc32(row["art"].encode(), slot + 1) or 1
            art[slot] = (key, row["art"])
            return key

        def active(row):
            if self.view == "queue" and self.index != -1:
                return row["index"] == self.index
            return bool(row["id"] and self.current and row["id"] == self.current["id"])

        state = dict(v=1, music=True, screen=screen, rev=self.rev, view=self.view,
                     playing=self.playing, pos=self.pos, duration=self.duration,
                     title=label(current["title"], 80) if current else "YouTube Music",
                     artist=label(current["artist"], 64) if current else "Tap the record to browse",
                     art=picture(current, 0) if self.view == "player" else 0,
                     status=label(notice or self.status, 47), heading=label(heading, 47),
                     page=self.page, pages=pages,
                     rows=[dict(title=label(r["title"], 80), artist=label(r["artist"], 64),
                                active=active(r), art=picture(r, i+1)) for i, r in enumerate(rows)])
        return state, art

    def command(self, event):
        if event.get("rev") != self.rev:
            return
        cmd = event.get("cmd")
        if self.view == "player":
            if cmd in ("browse", "down", "up"):
                self.view = "queue" if cmd == "up" and self.queue else "recents"
                self.page = 0
                if self.view == "queue":
                    self.page = next((i // 3 for i, r in enumerate(self.queue)
                                      if r["index"] == self.index), 0)
            elif cmd in ("left", "next", "right", "prev"):
                return {"cmd": "next" if cmd in ("left", "next") else "prev"}
            elif cmd == "toggle":
                if not self.current and self.recent:
                    return {"cmd": "select", "id": self.recent[0]["id"]}
                return {"cmd": "pause" if self.playing else "play"}
        elif cmd == "back":
            self.view = "favorites" if self.view == "playlist" else "player"
            self.page, self.folder = 0, ""
        elif cmd in ("up", "down"):
            self.page += 1 if cmd == "up" else -1
        elif cmd in ("left", "right"):
            views = list(VIEWS) if self.queue else ["recents", "favorites"]
            i = views.index("favorites" if self.view == "playlist" else self.view)
            self.view = views[(i + (1 if cmd == "left" else -1)) % len(views)]
            self.page, self.folder = 0, ""
        elif cmd == "select" and type(event.get("row")) is int and 0 <= event["row"] < 3:
            i = self.page * 3 + event["row"]
            items = self.items()
            if i >= len(items):
                return
            row = items[i]
            if self.view == "favorites":
                self.view, self.folder, self.page = "playlist", row["id"], 0
                return
            request = dict(cmd="select", id=row["id"])
            if self.view == "queue":
                original = self.original_rows[row["index"]]
                request.update(index=row["index"], title=original.get("title", ""),
                               artist=original.get("artist", ""))
            if self.view == "playlist":
                request["list"] = self.folder
            self.view, self.page, self.folder = "player", 0, ""
            return request
