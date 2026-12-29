"""Campaign state and its persistence (one JSON file per campaign)."""
from __future__ import annotations

import json
import os
import shutil
import time
import uuid
from typing import Any

from pydantic import BaseModel, Field

from ..paths import campaigns_dir
from ..rules.character import Character, sheet


class Combatant(BaseModel):
    id: str
    name: str
    side: str = "enemy"      # party | enemy | neutral
    kind: str = "monster"    # pc | monster
    ref: str = ""            # character id, or SRD monster key
    initiative: int = 0
    init_detail: str = ""
    hp: int = 0
    max_hp: int = 0
    temp_hp: int = 0
    ac: int = 10
    conditions: list[str] = Field(default_factory=list)
    status: str = "ok"       # ok | dead | fled
    surprised: bool = False
    stat: dict[str, Any] = Field(default_factory=dict)


class Combat(BaseModel):
    round: int = 1
    turn: int = 0
    order: list[str] = Field(default_factory=list)
    combatants: dict[str, Combatant] = Field(default_factory=dict)
    cols: int = 20                    # the battle map is a grid of 5-foot squares
    rows: int = 12
    positions: dict[str, list[int]] = Field(default_factory=dict)   # combatant id -> [x, y]

    def current(self) -> Combatant | None:
        if not self.order:
            return None
        return self.combatants[self.order[self.turn % len(self.order)]]


class Memory(BaseModel):
    """Something a person remembers about the party."""
    kind: str = "note"       # promise | favor | slight | debt | note
    text: str
    ts: float = Field(default_factory=time.time)
    open: bool = False       # a promise or debt not yet settled
    outcome: str = ""        # kept | broken, once it is


class NPC(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:8])
    name: str
    role: str = ""
    description: str = ""
    personality: str = ""
    voice: str = ""          # free-text voice description; text-to-speech will match a voice to it
    attitude: str = ""       # friendly | wary | hostile ...
    secret: str = ""         # DM-only
    portrait: str = ""       # media file, filled by the image provider
    tts_voice: str = ""      # the speech voice cast for them
    met: bool = False
    memories: list[Memory] = Field(default_factory=list)    # what they remember about the party, oldest first


class Scene(BaseModel):
    location: str = ""
    description: str = ""
    time: str = ""
    mood: str = ""
    sound: str = ""          # the place sound the Dungeon Master named, if it did (see soundscape.AMBIENCES)
    image: str = ""          # media file, filled by the image provider
    map: str = ""            # media file, filled by the map provider


class PlaceEvent(BaseModel):
    kind: str = "story"      # story | fight | met | quest | clue | note | rest | reward | death
    text: str
    ts: float = Field(default_factory=time.time)


class Place(BaseModel):
    """Somewhere the party has been: how it looks, and what happened there."""
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:6])
    name: str
    description: str = ""
    image: str = ""          # media file: the painting of the place
    map: str = ""            # media file: its battle map, if a fight broke out here
    sound: str = ""          # its place sound, when the Dungeon Master named one
    visits: int = 1
    first_seen: float = Field(default_factory=time.time)
    last_seen: float = Field(default_factory=time.time)
    events: list[PlaceEvent] = Field(default_factory=list)


class Moment(BaseModel):
    """A painting of the party together."""
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:6])
    image: str = ""
    caption: str = ""
    place: str = ""
    from_portraits: bool = False     # painted with the portraits as references, not from descriptions alone
    ts: float = Field(default_factory=time.time)


class JournalEntry(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:6])
    kind: str = "note"       # quest | clue | note
    title: str
    text: str = ""
    status: str = "active"   # active | done | failed
    ts: float = Field(default_factory=time.time)


class LogEntry(BaseModel):
    id: int = 0
    ts: float = Field(default_factory=time.time)
    role: str                # player | dm | companion | tool | table | system
    name: str = ""
    text: str = ""
    data: dict[str, Any] = Field(default_factory=dict)


class Campaign(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:10])
    title: str = "Untitled adventure"
    created: float = Field(default_factory=time.time)
    updated: float = Field(default_factory=time.time)
    ruleset: str = "srd-5.1"
    prompt: str = ""
    tone: str = ""
    bible: dict[str, Any] = Field(default_factory=dict)
    party: list[Character] = Field(default_factory=list)
    npcs: list[NPC] = Field(default_factory=list)
    scene: Scene = Field(default_factory=Scene)
    combat: Combat | None = None
    journal: list[JournalEntry] = Field(default_factory=list)
    log: list[LogEntry] = Field(default_factory=list)
    summary: str = ""
    summarized_upto: int = 0
    started: bool = False
    chattiness: str = "normal"   # quiet | normal | lively
    next_log_id: int = 1
    last_banter: str = ""
    minutes: int = 540           # the clock, in minutes since midnight before day one (used when time is tracked)
    weather: str = "clear"
    weather_until: int = 0       # when the weather may next turn
    last_long_rest: int = -100000
    recap: str = ""              # the last "Previously..." told, and the entry of the story it ran up to
    recap_upto: int = 0
    places: list[Place] = Field(default_factory=list)          # everywhere the party has been, in order
    moments: list[Moment] = Field(default_factory=list)        # paintings of the party together
    voice_notes: dict[str, str] = Field(default_factory=dict)  # how the player wants someone to sound, by name
    art: dict[str, str] = Field(default_factory=dict)          # "monster:goblin" -> media file
    voice_cast: dict[str, str] = Field(default_factory=dict)   # speaker name -> voice id

    # --- helpers -----------------------------------------------------------
    @property
    def player(self) -> Character | None:
        return next((c for c in self.party if c.kind == "pc"), None)

    @property
    def companions(self) -> list[Character]:
        return [c for c in self.party if c.kind == "companion"]

    def character(self, cid: str) -> Character | None:
        return next((c for c in self.party if c.id == cid), None)

    def place(self, name: str) -> Place | None:
        """The record of a place, by name (case, punctuation and a leading 'the' don't matter)."""
        key = place_key(name)
        return next((p for p in self.places if place_key(p.name) == key), None) if key else None

    @property
    def here(self) -> Place | None:
        return self.place(self.scene.location)

    def add_log(self, role: str, text: str = "", name: str = "", data: dict | None = None) -> LogEntry:
        entry = LogEntry(id=self.next_log_id, role=role, name=name, text=text, data=data or {})
        self.next_log_id += 1
        self.log.append(entry)
        return entry

    def public_state(self) -> dict:
        """What the browser shows beside the story (everything except the log and DM secrets)."""
        combat = None
        if self.combat:
            cb = self.combat
            cur = cb.current()
            rows = []
            for cid in cb.order:
                c = cb.combatants[cid]
                row = {"id": c.id, "name": c.name, "side": c.side, "kind": c.kind, "initiative": c.initiative,
                       "status": c.status, "conditions": c.conditions, "ac": c.ac,
                       "hp": c.hp, "max_hp": c.max_hp, "temp_hp": c.temp_hp,
                       "type": c.stat.get("type", ""), "cr": c.stat.get("cr"),
                       "size": c.stat.get("size", "medium"), "pos": cb.positions.get(cid),
                       "portrait": self.media_url(self.art.get(f"monster:{c.ref}", ""))}
                if c.kind == "pc":
                    ch = self.character(c.ref)
                    if ch:
                        row.update({"hp": ch.hp, "max_hp": ch.max_hp, "temp_hp": ch.temp_hp,
                                    "conditions": ch.conditions, "portrait": self.media_url(ch.portrait),
                                    "status": "dead" if ch.dead else ("down" if ch.hp <= 0 else "ok")})
                rows.append(row)
            combat = {"round": cb.round, "current": cur.id if cur else None, "order": rows,
                      "cols": cb.cols, "rows": cb.rows}
        party = []
        for c in self.party:
            sh = sheet(c)
            sh["portrait"] = self.media_url(c.portrait)
            party.append(sh)
        npcs = []
        for n in self.npcs:
            if n.met:
                row = n.model_dump(exclude={"secret"})
                row["portrait"] = self.media_url(n.portrait)
                npcs.append(row)
        from . import clock, direction, soundscape
        scene = self.scene.model_dump()
        scene["image"] = self.media_url(self.scene.image)
        scene["map"] = self.media_url(self.scene.map)
        here = self.here
        places = [{"id": p.id, "name": p.name, "description": p.description, "visits": p.visits,
                   "image": self.media_url(p.image), "map": self.media_url(p.map), "current": p is here,
                   "last_seen": p.last_seen, "events": [{"kind": e.kind, "text": e.text} for e in p.events]}
                  for p in self.places]
        return {
            "id": self.id, "title": self.title, "started": self.started, "tone": self.tone,
            "pitch": self.bible.get("pitch", ""), "chattiness": self.chattiness,
            "party": party, "npcs": npcs, "scene": scene, "places": places, "sound": soundscape.of(self), "clock": clock.now(self) if clock.on() else None,
            "steer": {**soundscape.explain(self), **direction.report(self)},
            "moments": [{"id": m.id, "image": self.media_url(m.image), "caption": m.caption, "place": m.place,
                         "from_portraits": m.from_portraits}
                        for m in self.moments if m.image],
            "combat": combat,
            "journal": [j.model_dump() for j in self.journal],
        }

    def media_url(self, filename: str) -> str:
        return f"/media/{self.id}/{filename}" if filename else ""

    def header(self) -> dict:
        return {
            "id": self.id, "title": self.title, "created": self.created, "updated": self.updated,
            "pitch": self.bible.get("pitch", ""), "started": self.started,
            "party": [{"name": c.name, "level": c.level, "class_name": c.class_name,
                       "race_label": c.race_label, "kind": c.kind} for c in self.party],
            "location": self.scene.location, "turns": sum(1 for e in self.log if e.role == "player"),
            "places": len(self.places),
        }


def place_key(name: str) -> str:
    key = " ".join("".join(ch if ch.isalnum() else " " for ch in (name or "").lower()).split())
    return key[4:] if key.startswith("the ") else key


# --------------------------------------------------------------------------- persistence
def _path(cid: str, suffix: str = ".json"):
    if not cid.isalnum():
        raise ValueError("bad campaign id")
    return campaigns_dir() / f"{cid}{suffix}"


def save_campaign(c: Campaign) -> None:
    c.updated = time.time()
    path = _path(c.id)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(c.model_dump_json(), encoding="utf-8")
    os.replace(tmp, path)


def load_campaign(cid: str) -> Campaign:
    path = _path(cid)
    if not path.is_file():
        raise FileNotFoundError(cid)
    c = Campaign.model_validate_json(path.read_text(encoding="utf-8"))
    if not c.places and (c.scene.location or c.log):      # saved before places were kept: work them out
        from .places import rebuild
        rebuild(c)
    return c


def list_campaigns() -> list[dict]:
    out = []
    for path in campaigns_dir().glob("*.json"):
        if path.name.endswith(".undo.json"):
            continue
        try:
            out.append(Campaign.model_validate_json(path.read_text(encoding="utf-8")).header())
        except (ValueError, OSError):
            continue
    out.sort(key=lambda h: -h["updated"])
    return out


def delete_campaign(cid: str) -> None:
    for suffix in (".json", ".undo.json", ".direction.json"):
        p = _path(cid, suffix)
        if p.exists():
            p.unlink()
    from ..paths import data_dir
    media = data_dir() / "media" / cid
    if media.is_dir():
        shutil.rmtree(media, ignore_errors=True)


def snapshot(c: Campaign) -> None:
    """Remember the state before a player turn so it can be undone or retried."""
    path = _path(c.id)
    if path.exists():
        shutil.copyfile(path, _path(c.id, ".undo.json"))


def undo(cid: str) -> Campaign | None:
    snap = _path(cid, ".undo.json")
    if not snap.exists():
        return None
    os.replace(snap, _path(cid))
    return load_campaign(cid)


def has_undo(cid: str) -> bool:
    return _path(cid, ".undo.json").exists()


def export_json(c: Campaign) -> str:
    return json.dumps(json.loads(c.model_dump_json()), indent=2, ensure_ascii=False)
