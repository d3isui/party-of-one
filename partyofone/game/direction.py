"""The player's hand on the automations: how this adventure should sound and look where the game's own
choices don't suit. The game still chooses everything; what is written here is used in place of its
choice, for one place or for the whole adventure, until the player hands the choice back.

It is kept beside the saved game, not in it, so it can be changed at any moment (in the middle of a
turn, too) and Undo never takes it back. Everything empty means: decide for me."""
from __future__ import annotations

import hashlib
import json
import os

from pydantic import BaseModel, Field

from .state import Campaign, _path, place_key

AMBIENCES = ("tavern", "town", "forest", "plains", "mountain", "swamp", "sea", "river", "ship", "cave", "crypt", "camp", "indoors")
WEATHERS = ("rain", "storm", "wind", "snow")
MOODS = ("calm", "merry", "wonder", "tense", "eerie", "sombre", "battle")
WORDS = 200          # how much the player can tell a generator
STYLE = 300


class Steer(BaseModel):
    """One place."""
    ambience: str = ""       # a place sound, "none" for silence, or "" for the game's choice
    weather: str = ""        # rain | storm | wind | snow, "fair" for none, or ""
    time: str = ""           # day | night | ""
    music: str = ""          # a mood, "none", or ""
    sound_words: str = ""    # for the ambience recorder: what this place should sound like
    look: str = ""           # for the painter: what this place should look like

    def blank(self) -> bool:
        return not any(self.model_dump().values())


class Direction(BaseModel):
    music: str = ""          # everywhere: a mood, "none", or "" (a choice made for a place comes first)
    fight: str = ""          # in a fight: a mood, "none", or "" for the battle music
    music_words: str = ""    # for the composer, everywhere
    style: str = ""          # for the painter: this adventure's look ("" is the style in Settings)
    places: dict[str, Steer] = Field(default_factory=dict)      # by place_key(name)
    looks: dict[str, str] = Field(default_factory=dict)         # "char:<id>" | "npc:<id>" | "map:<place key>" -> words for the painter
    before: dict[str, str] = Field(default_factory=dict)        # "char:<id>" | "npc:<id>" | "place:<id>" | "map:<id>" -> the picture before the last repaint

    def here(self, c: Campaign) -> Steer:
        return self.places.get(place_key(c.scene.location)) or Steer()


_cache: dict[str, tuple[float, Direction]] = {}


def file(cid: str):
    return _path(cid, ".direction.json")


def load(cid: str) -> Direction:
    p = file(cid)
    try:
        stamp = os.stat(p).st_mtime_ns
    except OSError:
        return Direction()
    hit = _cache.get(cid)
    if hit and hit[0] == stamp:
        return hit[1].model_copy(deep=True)
    try:
        d = Direction.model_validate_json(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = Direction()
    _cache[cid] = (stamp, d)
    return d.model_copy(deep=True)


def save(cid: str, d: Direction) -> Direction:
    d.places = {k: v for k, v in d.places.items() if not v.blank()}
    d.looks = {k: v for k, v in d.looks.items() if v}
    p = file(cid)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(d.model_dump_json(indent=1), encoding="utf-8")
    os.replace(tmp, p)
    _cache.pop(cid, None)
    return d


def forget(cid: str) -> None:
    file(cid).unlink(missing_ok=True)
    _cache.pop(cid, None)


def _words(v: object, limit: int = WORDS) -> str:
    return " ".join(str(v or "").split())[:limit]


def _one_of(v: object, allowed: tuple[str, ...]) -> str:
    v = str(v or "").strip().lower()
    if v and v not in allowed:
        raise ValueError(f"'{v}' isn't one of the choices")
    return v


def change(c: Campaign, changes: dict) -> Direction:
    """Apply the player's choices. Keys: for the place the party is in, ``ambience``, ``weather``, ``time``,
    ``place_music``, ``sound_words``, ``look``; for the whole adventure, ``music``, ``fight``, ``music_words``,
    ``style``; ``looks``, a dict of painter's words by target; and ``reset``, "sound", "pictures" or "place",
    which hands those choices back to the game."""
    d = load(c.id)
    key = place_key(c.scene.location)
    st = d.places.get(key) or Steer()
    reset = changes.get("reset")
    if reset == "sound":
        d.music = d.fight = d.music_words = ""
        for s in d.places.values():
            s.ambience = s.weather = s.time = s.music = s.sound_words = ""
        st = d.places.get(key) or Steer()
    elif reset == "pictures":
        d.style = ""
        d.looks = {}
        for s in d.places.values():
            s.look = ""
        st = d.places.get(key) or Steer()
    elif reset == "place":
        st = Steer(look=st.look)
    elif reset:
        raise ValueError("unknown reset")
    if "ambience" in changes:
        st.ambience = _one_of(changes["ambience"], AMBIENCES + ("none",))
    if "weather" in changes:
        st.weather = _one_of(changes["weather"], WEATHERS + ("fair",))
    if "time" in changes:
        st.time = _one_of(changes["time"], ("day", "night"))
    if "place_music" in changes:
        st.music = _one_of(changes["place_music"], MOODS + ("none",))
    if "sound_words" in changes:
        st.sound_words = _words(changes["sound_words"])
    if "look" in changes:
        st.look = _words(changes["look"], 240)
    if "music" in changes:
        d.music = _one_of(changes["music"], MOODS + ("none",))
    if "fight" in changes:
        d.fight = _one_of(changes["fight"], MOODS + ("none",))
    if "music_words" in changes:
        d.music_words = _words(changes["music_words"])
    if "style" in changes:
        d.style = _words(changes["style"], STYLE)
    for target, words in (changes.get("looks") or {}).items():
        kind, _, ref = str(target).partition(":")
        if kind == "map":
            target = f"map:{key}"
        elif kind not in ("char", "npc") or not ref.isalnum():
            raise ValueError("unknown picture")
        d.looks[target] = _words(words, 240)
    if key:
        d.places[key] = st
    return save(c.id, d)


def tag(words: str) -> str:
    """A short mark for a set of words, so music or a loop made to them is kept apart from the plain one."""
    words = " ".join((words or "").lower().split())
    return "_" + hashlib.sha1(words.encode()).hexdigest()[:6] if words else ""


def report(c: Campaign) -> dict:
    """What the player has steered, for the page."""
    d = load(c.id)
    st = d.here(c)
    key = place_key(c.scene.location)
    return {"place": c.scene.location, "here": st.model_dump(), "music": d.music, "fight": d.fight, "music_words": d.music_words,
            "style": d.style, "looks": {**{k: v for k, v in d.looks.items() if not k.startswith("map:")}, "map": d.looks.get(f"map:{key}", "")},
            "before": sorted(d.before), "steered_places": sorted(k for k, v in d.places.items() if not v.blank())}
