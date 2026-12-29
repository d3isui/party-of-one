"""The party's record of places: where they have been, how each place looks,
and what happened there.

The engine writes to it as the game is played. Nothing here asks the model for
anything: events come from what the rules engine saw happen (a fight, a meeting,
a quest, a rest), plus the one-line recap the Dungeon Master gives when the
party moves on.
"""
from __future__ import annotations

import re
import time
from collections import Counter

from .state import Campaign, Place, PlaceEvent, place_key  # noqa: F401 (place_key is used by the engine)

MAX_EVENTS = 40


def enter(c: Campaign, moved: bool) -> tuple[Place | None, bool]:
    """Make sure the current scene has a place record. Returns (place, been_here_before)."""
    sc = c.scene
    if not place_key(sc.location):
        return None, False
    place = c.place(sc.location)
    returning = place is not None
    if place is None:
        place = Place(name=sc.location.strip())
        c.places.append(place)
    elif moved:
        place.visits += 1
    if sc.description:
        place.description = sc.description
    place.last_seen = time.time()
    return place, returning and moved


def note(c: Campaign, kind: str, text: str, ts: float | None = None, place: Place | None = None) -> None:
    """Write down something that happened where the party is now."""
    text = " ".join((text or "").split())
    place = place or c.here
    if not text or place is None:
        return
    if place.events and place.events[-1].text == text:
        return
    place.events.append(PlaceEvent(kind=kind, text=text[:400], ts=ts or time.time()))
    del place.events[:-MAX_EVENTS]


def recent(place: Place, count: int = 4) -> str:
    return " ".join(e.text for e in place.events[-count:])


# --------------------------------------------------------------------------- wording
def plural(word: str) -> str:
    low = word.lower()
    if low.endswith(("folk", "fish", "sheep", "deer")):
        return word
    if low.endswith("man") and not low.endswith("human"):
        return word[:-2] + "en"
    if low.endswith(("lf", "arf")):                       # wolf, elf, dwarf
        return word[:-1] + "ves"
    if low.endswith("y") and not low.endswith(("ay", "ey", "oy", "uy")):
        return word[:-1] + "ies"
    if low.endswith(("s", "x", "ch", "sh")):
        return word + "es"
    return word + "s"


def creature_list(names: list[str]) -> str:
    """['Goblin 1', 'Goblin 2', 'Hobgoblin'] -> '2 goblins and a hobgoblin'."""
    counts = Counter(re.sub(r"\s+\d+$", "", n).strip().lower() for n in names if n and n.strip())
    parts = []
    for name, n in counts.items():
        if n > 1:
            head, _, last = name.rpartition(" ")
            parts.append(f"{n} {(head + ' ' if head else '')}{plural(last)}")
        else:
            parts.append(("an " if name[:1] in "aeiou" else "a ") + name)
    if len(parts) > 1:
        return ", ".join(parts[:-1]) + " and " + parts[-1]
    return parts[0] if parts else "something"


def fight_line(enemies: list[str], outcome: str, summary: str = "") -> str:
    out = (outcome or "").strip().lower().replace("_", " ")
    if out.startswith(("vic", "win", "won")):
        tail = "and won"
    elif out.startswith("enem"):                          # enemies_fled
        tail = "and drove them off"
    elif out.startswith(("party fled", "fle", "retreat", "escape", "ran")):
        tail = "and got away"
    elif out.startswith(("defeat", "los", "tpk")):
        tail = "and lost"
    elif out.startswith(("truce", "peace", "surrender", "parley")):
        tail = "until it ended in a truce"
    elif "player" in out or not out:
        tail = "until the fight was called off"
    else:
        tail = f"({out})"
    line = f"Fought {creature_list(enemies)} {tail}."
    summary = " ".join((summary or "").split())
    return f"{line} {summary}" if summary else line


def journal_line(kind: str, title: str, status: str = "active", new: bool = True) -> str:
    if kind == "quest":
        if status == "done":
            return f"Completed the quest: {title}."
        if status == "failed":
            return f"Failed the quest: {title}."
        return f"Took on the quest: {title}." if new else ""
    if not new:
        return ""
    return f"Found a clue: {title}." if kind == "clue" else f"Noted: {title}."


# --------------------------------------------------------------------------- older saves
def rebuild(c: Campaign) -> None:
    """Work out the places of an adventure saved before places were kept, from its
    story log: every tool call the Dungeon Master made is still in there."""
    c.places = []
    opening = (c.bible.get("opening") or {}) if isinstance(c.bible, dict) else {}
    current: Place | None = None

    def arrive(name: str, description: str, ts: float) -> None:
        nonlocal current
        if not place_key(name):
            return
        place = c.place(name)
        if place is None:
            place = Place(name=name.strip(), first_seen=ts, last_seen=ts)
            c.places.append(place)
        elif place is not current:
            place.visits += 1
        if description:
            place.description = description.strip()
        place.last_seen = ts
        current = place

    if opening.get("location"):
        arrive(str(opening["location"]), str(opening.get("description") or ""), c.created)
    for j in c.journal[:1]:                               # the quest the adventure opened with
        if current and j.kind == "quest" and abs(j.ts - c.created) < 5:
            note(c, "quest", journal_line("quest", j.title), c.created, current)

    met: set[str] = set()
    known: dict[str, str] = {place_key(j.title): "active" for j in c.journal[:1]}
    foes: list[str] = []
    for e in c.log:
        d = e.data or {}
        if e.role == "table" and current and (d.get("card") or {}).get("title") in ("Long rest", "Short rest"):
            note(c, "rest", f"Took a {d['card']['title'].lower()}.", e.ts, current)
            continue
        if e.role != "tool" or not d.get("ok"):
            continue
        tool, a = d.get("tool"), d.get("args") or {}
        if not isinstance(a, dict):
            continue
        if tool == "set_scene":
            arrive(str(a.get("location") or ""), str(a.get("description") or ""), e.ts)
        elif current is None:
            continue
        elif tool == "introduce_npc":
            name = str(a.get("name") or "").strip()
            if name and name.lower() not in met:
                met.add(name.lower())
                note(c, "met", f"Met {name}" + (f", {a['role']}" if a.get("role") else "") + ".", e.ts, current)
        elif tool == "journal":
            title, kind = str(a.get("title") or "").strip(), str(a.get("kind") or "note")
            status = str(a.get("status") or "active")
            key = place_key(title)
            line = journal_line(kind, title, status, key not in known)
            if title and line and known.get(key) != status:
                note(c, kind if kind in ("quest", "clue") else "note", line, e.ts, current)
            known[key] = status
        elif tool == "start_combat":
            for en in a.get("enemies") or []:
                if isinstance(en, dict) and en.get("monster"):
                    foes += [str(en["monster"])] * max(1, int(en.get("count") or 1) if str(en.get("count") or 1).isdigit() else 1)
        elif tool == "end_combat":
            note(c, "fight", fight_line(foes, str(a.get("outcome") or "victory"), str(a.get("summary") or "")), e.ts, current)
            foes = []
        elif tool == "rest":
            note(c, "rest", f"Took a {'long' if str(a.get('kind', '')).lower().startswith('long') else 'short'} rest.", e.ts, current)

    here, _ = enter(c, moved=False)                       # the scene the party is in now, with its pictures
    if here:
        here.image, here.map = c.scene.image, c.scene.map
