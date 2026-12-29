"""The art director: decides what needs painting and hands the GPU back and forth.

Painting happens between turns. The language model is asked to leave the GPU
first, ComfyUI renders, then ComfyUI is asked to unload so the next message can
bring the Dungeon Master back.
"""
from __future__ import annotations

import re
import time
import uuid
from dataclasses import dataclass, field
from typing import Awaitable, Callable

from ..config import Settings
from ..media import scene as scene_painter
from ..media.images import ArtError, ComfyClient
from ..services import placement
from ..paths import media_dir
from ..rules import character as C
from ..srd import get_srd
from .. import oplog
from . import direction
from .places import creature_list
from .state import Campaign, Moment, place_key

SIZES = {"scene": (1344, 768), "map": (1600, 960), "portrait": (768, 768)}   # the map matches the 20 x 12 grid
_last_notice: dict[str, tuple[str, float]] = {}


@dataclass
class Job:
    target: str          # scene | map | moment | party | place:<id> | char:<id> | npc:<id> | monster:<key>
    label: str
    prompt: str
    size: tuple[int, int]
    refs: list[tuple[str, float]] = field(default_factory=list)   # (media file, megapixels): pictures to stay faithful to
    ref_prompt: str = ""                                          # the wording to use when those pictures can be used
    caption: str = ""


def _a(word: str) -> str:
    """'a' or 'an' with the word after it; just 'a' when there is no word."""
    return ("an " if word[:1].lower() in "aeiou" else "a ") + word if word else "a"


def _clean(text: str, limit: int = 420) -> str:
    return re.sub(r"\s+", " ", text or "").strip()[:limit]


def _slot(c: Campaign, target: str):
    """The thing a picture belongs to: (what to call it when keeping its last picture, the object, the field)."""
    kind, _, key = target.partition(":")
    if kind in ("scene", "map"):
        return (f"{'place' if kind == 'scene' else 'map'}:{c.here.id}", c.here, "image" if kind == "scene" else "map") if c.here else ("", None, "")
    if kind == "place":
        pl = next((x for x in c.places if x.id == key), None)
        return (f"place:{pl.id}", pl, "image") if pl else ("", None, "")
    if kind == "char":
        ch = c.character(key)
        return (target, ch, "portrait") if ch else ("", None, "")
    if kind == "npc":
        n = next((x for x in c.npcs if x.id == key), None)
        return (target, n, "portrait") if n else ("", None, "")
    return "", None, ""


def current(c: Campaign, target: str) -> tuple[str, str]:
    """The picture a target has now, and the name its last picture is kept under."""
    slot, obj, field_name = _slot(c, target)
    return (getattr(obj, field_name, "") if obj is not None else ""), slot


def go_back(c: Campaign, target: str) -> bool:
    """Swap a picture with the one it had before. Doing it again swaps them back."""
    slot, obj, field_name = _slot(c, target)
    d = direction.load(c.id)
    old = d.before.get(slot, "")
    if not old or obj is None or not (media_dir(c.id) / old).is_file():
        return False
    now = getattr(obj, field_name)
    setattr(obj, field_name, old)
    if obj is c.here:                                       # the scene shows its place's picture
        setattr(c.scene, field_name, old)
    d.before[slot] = now
    direction.save(c.id, d)
    return True


class ArtDirector:
    def __init__(self, campaign: Campaign, settings: Settings,
                 emit: Callable[[dict], Awaitable[None]], client: ComfyClient | None = None):
        self.c = campaign
        self.s = settings
        self.emit = emit
        self.own_client = client is None
        self.client = client or ComfyClient(settings.comfy_url, settings.art_workflow)
        self._note = ""
        self._caption, self._used_refs = "", False
        self._new_entries: list = []

    # ------------------------------------------------------------------ prompts
    # ------------------------------------------------------------------ the moment: place and people in one picture
    def _present_npcs(self) -> list:
        """The people who are in the scene: those named in the last few lines of the story."""
        recent = " ".join(e.text for e in self.c.log[-8:] if e.role in ("dm", "companion", "player"))[-3000:].lower()
        return [n for n in self.c.npcs if n.met and re.search(r"\b" + re.escape(n.name.split()[0].lower()) + r"\b", recent)][:3]

    def _happening(self) -> str:
        """What is going on right now, from the Dungeon Master's latest words, retold in the third person."""
        c = self.c
        text = next((e.text for e in reversed(c.log) if e.role == "dm" and e.text.strip()), "")
        text = re.sub(r"[*_#>`]+", "", text)
        sentences = [x.strip() for x in re.findall(r"[^.!?]+[.!?]+", text) if not x.strip().endswith("?")]
        out = ""
        for x in sentences:                                # the opening of the passage, a few sentences of it
            if len(out) + len(x) > 320:
                break
            out += x + " "
        hero = c.player.name.split()[0] if c.player else "the hero"
        for pattern, repl in ((r"\b[Yy]ou(?:'re| are)\b", f"{hero} is"), (r"\b[Yy]ou(?:'ve| have)\b", f"{hero} has"),
                              (r"\b[Yy]ours?\b", f"{hero}'s"), (r"\b[Yy]ou\b", hero)):
            out = re.sub(pattern, repl, out)
        return _clean(out, 340)

    def moment_job(self, target: str, note: str = "") -> Job:
        """The party (and, for a moment, whoever else is there) in one picture, where they are now.
        Portraits and the place's own painting go along as references when the scene painter can use them."""
        c, sc, style = self.c, self.c.scene, self.style
        folder = media_dir(c.id)
        refs: list[tuple[str, float]] = []

        def ref(name: str, megapixels: float) -> int:
            """Take a picture along as a reference. Returns its number in the prompt (0: not taken)."""
            if not name or len(refs) >= scene_painter.MAX_REFERENCES or not (folder / name).is_file():
                return 0
            refs.append((name, megapixels))
            return len(refs)

        place_n = ref(sc.image, 1.0)
        people: list[tuple[str, int]] = []
        for ch in [x for x in c.party if not x.dead][:4]:
            look = f" ({_clean(ch.persona.appearance, 110)})" if ch.persona.appearance else ""
            people.append((f"{ch.name.split()[0]}, {_a(C.presentation(ch.persona.gender))} {ch.race_label.split(' (')[0].lower()} {ch.class_name.lower()}{look}",
                           ref(ch.portrait, 0.6)))
        note = _clean(note, 240)
        if target == "moment":
            for n in self._present_npcs():
                look = f" ({_clean(n.description, 110)})" if n.description else ""
                people.append((f"{n.name}, {n.role or 'a local'}{look}", ref(n.portrait, 0.6)))
            if c.combat:
                foes: dict[str, list[str]] = {}
                for x in c.combat.combatants.values():
                    if x.kind == "monster" and x.side == "enemy" and x.status == "ok":
                        foes.setdefault(x.ref, []).append(x.name)
                for key, names in list(foes.items())[:2]:
                    people.append((creature_list(names), ref(c.art.get(f"monster:{key}", ""), 0.6)))
            doing = note or self._happening() or "They are in the middle of things, each busy with their part."
        elif c.combat and not note:
            foes = [x.name for x in c.combat.combatants.values() if x.kind == "monster" and x.side == "enemy" and x.status == "ok"]
            doing = "They are in the middle of a fight" + (f" against {creature_list(foes)}" if foes else "") + "."
        else:
            doing = note or "They are talking things over, each reacting to the others."
        count = {1: "One adventurer", 2: "Two adventurers", 3: "Three adventurers", 4: "Four adventurers"}.get(
            sum(1 for x in c.party if not x.dead), "A band of adventurers")
        where = f"at {sc.location}. {_clean(sc.description, 220)}" if sc.location else "on the road."
        lead = f"{count} together {where}" if target == "party" else f"A scene {where}"
        finish = "Everyone in the same picture, in action, full figures, faces visible, wide shot, no text, no watermark."
        plain = f"{lead} They are: {'; '.join(p for p, _ in people)}. {doing} {finish} {style}"
        with_refs = (f"{lead} {'Image 1 shows this place: keep its look. ' if place_n else ''}They are: "
                     + "; ".join(p + (f" (as in image {n})" if n else "") for p, n in people)
                     + f". {doing} Keep each one's face, hair, build, clothing and colours exactly as in their image. "
                     f"{finish} {style}")
        if target == "party":
            caption = note or (f"The party at {sc.location}" if sc.location else "The party on the road")
        else:
            caption = note or (f"A moment at {sc.location}" if sc.location else "A moment on the road")
        return Job(target, "Painting the party together" if target == "party" else "Painting this moment",
                   plain, SIZES["scene"], refs=refs, ref_prompt=with_refs, caption=caption)

    @property
    def style(self) -> str:
        """The look of this adventure: the player's own for it, or else the style in Settings."""
        return direction.load(self.c.id).style or self.s.art_style

    def job_for(self, target: str, note: str = "") -> Job | None:
        c, style = self.c, self.style
        kind, _, key = target.partition(":")
        sc = c.scene
        d = direction.load(c.id)

        def said(words: str, before: str = ", ", after: str = "") -> str:
            """The player's words for the painter, where they have given any."""
            words = _clean(words, 240).rstrip(". ")
            return f"{before}{words}{after}" if words else ""

        if kind in ("party", "moment") and c.party:
            return self.moment_job(kind, note)
        if kind == "scene" and sc.location:
            mood = ", ".join(x for x in (sc.time, sc.mood) if x)
            return Job(target, f"Painting {sc.location}",
                       f"{sc.location}{said(d.here(c).look)}. {_clean(sc.description)} {mood}. Wide establishing shot of the place, "
                       f"atmospheric, no text, no watermark. {style}", SIZES["scene"])
        if kind == "map" and sc.location:
            return Job(target, "Drawing the battle map",
                       f"Top-down tabletop battle map of {sc.location}: {_clean(sc.description, 300).rstrip('. ')}{said(d.looks.get('map:' + place_key(sc.location), ''), '. ')}. "
                       "Orthographic bird's-eye view from directly above, flat ground plan with clear terrain and "
                       "obstacles, no people, no creatures, no text, no labels, no grid lines, even lighting, "
                       "hand-painted tabletop RPG battle map.", SIZES["map"])
        if kind == "place":                               # somewhere they have been, painted on request
            pl = next((x for x in c.places if x.id == key), None)
            if pl:
                steer = d.places.get(place_key(pl.name))
                return Job(target, f"Painting {pl.name}",
                           f"{pl.name}{said(steer.look if steer else '')}. {_clean(pl.description)} Wide establishing shot of the place, "
                           f"atmospheric, no text, no watermark. {style}", SIZES["scene"])
        if kind == "char":
            ch = c.character(key)
            if ch:
                look = _clean(ch.persona.appearance, 240)
                return Job(target, f"Painting {ch.name}",
                           f"Portrait of {ch.name}, {_a(C.presentation(ch.persona.gender))} {ch.race_label.split(' (')[0].lower()} {ch.class_name.lower()} adventurer"
                           + said(d.looks.get(target, "")) + (f", {look}" if look else "") + ". Head and shoulders, facing the viewer, expressive face, "
                           f"plain dark background, no text. {style}", SIZES["portrait"])
        if kind == "npc":
            n = next((x for x in c.npcs if x.id == key), None)
            if n:
                return Job(target, f"Painting {n.name}",
                           f"Portrait of {n.name}, {n.role or 'a local'}{said(d.looks.get(target, ''))}. {_clean(n.description, 260)} "
                           f"Head and shoulders, facing the viewer, plain dark background, no text. {style}",
                           SIZES["portrait"])
        if kind == "monster":
            row = get_srd().monsters.get(key)
            if row:
                return Job(target, f"Painting the {row['name'].lower()}",
                           f"A {row['name'].lower()}, a {row['size']} {row['type']} from a fantasy bestiary. "
                           f"Full figure, menacing pose, plain dark background, no text. {style}", SIZES["portrait"])
        return None

    def pending(self) -> list[str]:
        """Everything on the table that has no picture yet, most visible first."""
        c = self.c
        out: list[str] = []
        if c.scene.location and not c.scene.image:
            out.append("scene")
        if c.combat:
            if c.scene.location and not c.scene.map:
                out.append("map")
            for ref in dict.fromkeys(cb.ref for cb in c.combat.combatants.values() if cb.kind == "monster"):
                if f"monster:{ref}" not in c.art:
                    out.append(f"monster:{ref}")
        out += [f"npc:{n.id}" for n in c.npcs if n.met and not n.portrait]
        out += [f"char:{ch.id}" for ch in c.party if not ch.portrait]
        skip = set(self.s.art_auto_skip or [])              # kinds the player would rather ask for themselves
        return [t for t in out if t.partition(":")[0] not in skip]

    # ------------------------------------------------------------------ painting
    def _store(self, target: str, data: bytes) -> str:
        kind, _, key = target.partition(":")
        name = f"{kind}-{re.sub(r'[^a-z0-9]+', '-', key.lower()) or 'x'}-{uuid.uuid4().hex[:8]}.png"
        (media_dir(self.c.id) / name).write_bytes(data)
        c = self.c
        here = c.here
        was, slot = current(c, target)
        if was and slot:                                    # keep the picture it replaces, to go back to
            d = direction.load(c.id)
            d.before[slot] = was
            direction.save(c.id, d)
        if kind in ("party", "moment"):
            moment = Moment(image=name, caption=self._caption or "The party", place=c.scene.location,
                            from_portraits=self._used_refs)
            c.moments.append(moment)
            del c.moments[:-40]
            self._new_entries.append(c.add_log("table", moment.caption, data={"picture": name, "caption": moment.caption}))
        elif kind == "scene":
            c.scene.image = name
            if here:
                here.image = name                          # the place keeps its picture for the next visit
        elif kind == "map":
            c.scene.map = name
            if here:
                here.map = name
        elif kind == "place":
            pl = next((x for x in c.places if x.id == key), None)
            if pl:
                pl.image = name
                if pl is here:
                    c.scene.image = name
        elif kind == "char":
            ch = c.character(key)
            if ch:
                ch.portrait = name
        elif kind == "npc":
            n = next((x for x in c.npcs if x.id == key), None)
            if n:
                n.portrait = name
        elif kind == "monster":
            c.art[target] = name
        return name

    async def _notice(self, text: str):
        last = _last_notice.get(self.c.id)
        if last and last[0] == text and time.time() - last[1] < 300:
            return
        _last_notice[self.c.id] = (text, time.time())
        await self.emit({"type": "notice", "text": text})

    async def paint(self, targets: list[str], limit: int = 4, note: str = "") -> int:
        """Render up to `limit` pictures. Returns how many were made."""
        self._note = note
        jobs = [j for j in (self.job_for(t, note) for t in targets) if j][:limit]
        if not jobs:
            return 0
        done = 0
        try:
            if self.own_client:                     # ours to start? make sure it is up before clearing the GPU
                from ..services import manager
                if not await manager.ensure("art", s=self.s):
                    raise ArtError(f"ComfyUI isn't answering at {self.s.comfy_url}. "
                                   "Open Setup to install or start it.")
            if self.s.art_unload_llm and self.s.backend != "demo":
                await self.emit({"type": "status", "text": "Clearing the GPU for the painter…"})
                await placement.unload_dm(self.s)          # waits until Ollama has really let go
            for job in jobs:
                await self.emit({"type": "status", "text": job.label + "…"})
                self._caption, self._used_refs = job.caption, False
                began = time.time()
                if job.refs and await self.client.has_model("UNETLoader", "unet_name", scene_painter.UNET):
                    # the scene painter is there: hand it the portraits and the place to stay faithful to
                    names = [(await self.client.upload((media_dir(self.c.id) / f).read_bytes(), f"partyofone-{self.c.id}-{i}.png"), mp)
                             for i, (f, mp) in enumerate(job.refs)]
                    seed = uuid.uuid4().int % (2 ** 31)
                    with oplog.doing("picture", job.label):
                        data = await self.client.run(scene_painter.scene_graph(job.ref_prompt, names, *job.size, seed))
                    self._used_refs = True
                else:
                    with oplog.doing("picture", job.label):
                        data = await self.client.generate(job.prompt, *job.size)
                oplog.record("picture", f"{job.label}: done" + (" from the portraits, with the scene painter" if self._used_refs else ""), time.time() - began,
                             {"target": job.target, "size": list(job.size), "told": job.ref_prompt if self._used_refs else job.prompt})
                self._store(job.target, data)
                done += 1
                while self._new_entries:                # a painting of the party goes into the story where it was made
                    await self.emit({"type": "entry", "entry": self._new_entries.pop(0).model_dump()})
                await self.emit({"type": "state", "state": self.c.public_state()})
        except ArtError as e:
            oplog.error("picture", f"Painting failed: {e}")
            await self._notice(f"Art is switched on, but: {e}")
        finally:
            if done or jobs:
                # give the card back, and wait until it is really free: a model that loads
                # while the painter still holds memory ends up on the processor
                if await placement.release_painter(self.s) == "stuck":
                    await self._notice("The painter is still holding video memory. If the Dungeon Master turns slow, "
                                       "stop Art and maps in Setup.")
        return done

    async def paint_pending(self, limit: int = 4) -> int:
        return await self.paint(self.pending(), limit)
