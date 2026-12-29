"""What the game is doing under the hood: every request to a model, every hand-off of the graphics
card, every painting, recording and composition, each tool the Dungeon Master used, helpers starting
and stopping, and whatever went wrong. The Logs page shows it.

The last several hundred entries are kept in memory, the newest of them with their full detail (for
a model request: exactly what was sent and what came back). Every entry also goes to logs/game.log,
one line of JSON each, without the bulky detail. Keys and passwords are never recorded."""
from __future__ import annotations

import collections
import contextlib
import json
import threading
import time

KEEP = 800                 # entries in memory
DETAILS = 60               # of which this many keep their full detail
MAX_FILE = 4 * 1024 * 1024
KINDS = ("model", "card", "rules", "picture", "voice", "sound", "listen", "helper", "setup", "whisper", "game")

_lock = threading.Lock()
_entries: collections.deque = collections.deque(maxlen=KEEP)
_details: collections.OrderedDict = collections.OrderedDict()
_doing: dict[int, dict] = {}
_next = 1
started = time.time()


def _write(entry: dict) -> None:
    try:
        from .paths import logs_dir
        path = logs_dir() / "game.log"
        if path.exists() and path.stat().st_size > MAX_FILE:
            path.replace(path.with_suffix(".log.1"))
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps({**entry, "at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(entry["t"]))}, ensure_ascii=False) + "\n")
    except OSError:
        pass


def record(kind: str, text: str, secs: float | None = None, detail: dict | None = None, level: str = "info") -> int:
    """Note something that happened. ``level``: info, warn or error. Returns the entry's number."""
    global _next
    with _lock:
        n, _next = _next, _next + 1
        entry = {"id": n, "t": time.time(), "kind": kind if kind in KINDS else "game", "level": level,
                 "text": " ".join(str(text).split())[:600], "secs": None if secs is None else round(float(secs), 2),
                 "detail": bool(detail)}
        _entries.append(entry)
        if detail:
            _details[n] = detail
            while len(_details) > DETAILS:
                _details.popitem(last=False)
    _write(entry)
    return n


def error(kind: str, text: str, detail: dict | None = None) -> int:
    return record(kind, text, detail=detail, level="error")


def recent(after: int = 0, limit: int = 400) -> list[dict]:
    with _lock:
        rows = [dict(e, detail=e["id"] in _details) for e in _entries if e["id"] > after]
    return rows[-limit:]


def detail(n: int) -> dict | None:
    with _lock:
        return _details.get(n)


@contextlib.contextmanager
def doing(kind: str, text: str):
    """Mark something as going on right now, for as long as the block runs."""
    global _next
    with _lock:
        n, _next = _next, _next + 1
        _doing[n] = {"kind": kind, "text": text, "since": time.time()}
    try:
        yield
    finally:
        with _lock:
            _doing.pop(n, None)


def now() -> list[dict]:
    """What is going on at this moment, oldest first."""
    with _lock:
        return [dict(d, secs=round(time.time() - d["since"], 1)) for d in sorted(_doing.values(), key=lambda d: d["since"])]


def clear() -> None:
    """Forget everything in memory (tests; the file is left alone)."""
    with _lock:
        _entries.clear(); _details.clear(); _doing.clear()
