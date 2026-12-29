"""Starting a new campaign: the player's character, AI companions, and a generated world."""
from __future__ import annotations

import json
import random
import re
from typing import Any, Awaitable, Callable

from pydantic import BaseModel, Field

from ..config import Settings, make_client
from ..llm.client import LLMError, extract_json
from ..rules import character as C
from ..srd import tables as T
from . import persona, prompts
from .state import Campaign, JournalEntry, NPC, Scene, save_campaign

ROLES = {
    "front": ["fighter", "paladin", "barbarian"],
    "healer": ["cleric", "druid", "bard"],
    "arcane": ["wizard", "sorcerer", "warlock"],
    "skirmish": ["rogue", "ranger", "monk"],
}


class NewCampaign(BaseModel):
    prompt: str = ""                 # what kind of adventure; empty = surprise me
    surprise: bool = False
    tone: str = ""
    character: C.CharacterSpec
    companions: int = 2              # 0-3 AI party members
    chattiness: str = "normal"


def pick_companion_classes(player_cls: str, n: int, rng: random.Random) -> list[str]:
    """Round out the party: cover the roles the player's class doesn't."""
    have = next((r for r, classes in ROLES.items() if player_cls in classes), None)
    order = [r for r in ("healer", "front", "arcane", "skirmish") if r != have]
    if have:
        order.append(have)
    out = []
    for role in order[:n]:
        options = [c for c in ROLES[role] if c != player_cls and c not in out]
        out.append(rng.choice(options))
    return out


def read_notes(text: str, thought: str = "") -> dict:
    """The world notes in a model's reply. A reasoning model's server can hand the whole answer over as
    "thinking" when it is asked for JSON, so when the reply itself holds no notes, the thinking is searched."""
    try:
        return _clean_bible(extract_json(text))
    except ValueError as first:
        best: dict = {}
        starts = [m.start() for m in re.finditer(r"\{", thought)][:60]
        for i in starts:
            try:
                notes = _clean_bible(extract_json(thought[i:]))
            except ValueError:
                continue
            if len(json.dumps(notes)) > len(json.dumps(best)):
                best = notes
        if best:
            return best
        raise first


def why_unread(e: Exception, text: str, info: dict) -> str:
    """Why a reply couldn't be used as world notes, for the player."""
    text = (text or "").strip()
    if not text and info.get("thought"):
        return ("the model spent its whole reply thinking and never wrote the notes"
                + (" (it ran out of room)" if info.get("finish") == "length" else ""))
    if not text:
        return "the model's reply was empty"
    start = " ".join(text[:90].split())
    return f"the reply wasn't in the form asked for ({e}); it began: “{start}”"


def _clean_bible(raw: Any) -> dict:
    """Keep only the shapes the game expects, so a sloppy reply can't break play."""
    if not isinstance(raw, dict):
        raise ValueError("campaign reply was not a JSON object")
    out: dict[str, Any] = {}
    for key in ("title", "pitch", "setting", "tone", "hook", "truth"):
        if isinstance(raw.get(key), (str, int, float)):
            out[key] = str(raw[key]).strip()
    for key in ("opening", "villain", "first_quest"):
        if isinstance(raw.get(key), dict):
            out[key] = {str(k): str(v).strip() for k, v in raw[key].items() if isinstance(v, (str, int, float))}
    for key in ("acts", "locations", "npcs", "encounters", "companions"):
        rows = []
        for row in raw.get(key) or []:
            if isinstance(row, dict):
                clean = {}
                for k, v in row.items():
                    if isinstance(v, (str, int, float)):
                        clean[str(k)] = str(v).strip()
                    elif isinstance(v, list):
                        clean[str(k)] = [str(x).strip() for x in v if isinstance(x, (str, int, float))]
                rows.append(clean)
        out[key] = rows
    out["rewards"] = [str(x) for x in raw.get("rewards") or [] if isinstance(x, (str, int, float))]
    if not out.get("title") or not (out.get("opening") or out.get("setting")):
        raise ValueError("campaign reply is missing a title or an opening")
    return out


def fallback_bible(request: str) -> dict:
    return {
        "title": "An Unwritten Road",
        "pitch": request[:300] or "A road, a rumour, and trouble waiting at the end of both.",
        "setting": "A frontier of small towns and old ruins, where news travels slower than monsters.",
        "hook": "Work is scarce, and a notice nailed to the tavern door promises coin for the brave.",
        "opening": {"location": "A roadside tavern", "description": "Woodsmoke, low beams, a fire that needs feeding.",
                    "situation": "A stranger bursts in out of the rain, asking for anyone who can hold a sword."},
        "acts": [], "locations": [], "npcs": [], "encounters": [], "rewards": [], "companions": [],
        "first_quest": {"title": "Hear the stranger out", "text": "Find out what the stranger needs and what it pays."},
    }


async def create_campaign(req: NewCampaign, settings: Settings,
                          progress: Callable[[dict], Awaitable[None]] | None = None,
                          rng: random.Random | None = None, client=None) -> Campaign:
    rng = rng or random.Random()

    async def say(stage: str, **extra):
        if progress:
            await progress({"type": "progress", "stage": stage, **extra})

    await say("Rolling up the party…")
    player = C.build_character(req.character, "pc", rng, strict=True)
    party = [player]
    n = max(0, min(3, req.companions))
    taken_names = set(player.name.lower().split())
    for cls in pick_companion_classes(player.cls, n, rng):
        races = [r for r in sorted(T.RACES) if r != player.race]
        spec = C.random_spec(rng, cls, rng.choice(races))
        tries = 0
        while set(spec.name.lower().split()) & taken_names and tries < 30:   # no shared first or family names
            spec.name = C.random_name(rng, spec.race)
            tries += 1
        taken_names |= set(spec.name.lower().split())
        spec.level = player.level
        # who they are, from the tables (its own dice, so the adventure's dice fall as before); the world's
        # author may rewrite the words below, but not their gender
        spec.persona = persona.roll(random.Random(f"{spec.name}|{spec.race}|{spec.cls}"), spec)
        party.append(C.build_character(spec, "companion", rng, strict=False))

    request = req.prompt.strip()
    if req.surprise or not request:
        seed = prompts.surprise_seed(rng)
        request = (request + " " if request else "") + seed
    c = Campaign(prompt=request, tone=req.tone.strip(), party=party,
                 chattiness=req.chattiness if req.chattiness in ("quiet", "normal", "lively") else "normal")

    client = client or make_client(settings, "dm")
    await say("Writing the world…")
    bible, written = None, 0

    async def on_text(piece: str):
        nonlocal written
        written += len(piece)
        await say("Writing the world…", chars=written)

    async def on_think(chars: int):
        if not written:
            await say("Writing the world…", thinking=chars)

    companions = [p for p in party if p.kind == "companion"]
    error = ""
    # Two tries, the second without the server's JSON mode: on some servers that mode and a thinking
    # model get in each other's way. Neither asks the model to think first.
    for plan in ({"json_mode": True, "max_tokens": 5000}, {"json_mode": False, "max_tokens": 6000}):
        text, info = "", {}
        try:
            text = await client.complete(
                prompts.campaign_messages(request, c.tone, party, rng), temperature=1.0,
                on_text=on_text, on_think=on_think, think=False, info=info,
                meta={"purpose": "campaign", "companions": [p.name for p in companions]}, **plan)
            notes = read_notes(text, info.get("thought", ""))
            error = ""
            if bible is None and info.get("finish") == "length" and info.get("thought"):
                bible = notes              # thinking took part of the room and the notes were cut short:
                written = 0                # keep them, and try once more now that room is left for it
                await say("Rewriting the world…")
                continue
            bible = notes
            break
        except LLMError as e:
            error = "" if bible else str(e).rstrip(".")
            break
        except ValueError as e:
            if bible:
                break                      # the cut-short notes from the first try will do
            error = why_unread(e, text, info)
            if not text.strip() and info.get("thought") and info.get("finish") == "length":
                break                      # already asked twice with more room: it only thinks
            written = 0
            await say("Rewriting the world…")
    if bible is None:
        bible = fallback_bible(request)
        bible["generation_error"] = error
    c.bible = bible
    c.title = bible.get("title") or "Untitled adventure"
    if not c.tone and bible.get("tone"):
        c.tone = bible["tone"]

    # companions get the personas written for them
    await say("Meeting your companions…")
    personas = bible.get("companions") or []
    for i, ch in enumerate(companions):
        p = personas[i] if i < len(personas) else {}
        written = {k: str(p.get(k) or "").strip() for k in ("personality", "appearance", "backstory", "speech", "voice", "bond", "flaw")}
        ch.persona = ch.persona.model_copy(update={k: v for k, v in written.items() if v})
        new_name = str(p.get("name") or "").strip()
        if new_name and 2 <= len(new_name) <= 40 and new_name.split()[0].lower() not in (
                x.name.split()[0].lower() for x in party if x.id != ch.id):
            ch.name = new_name
    for n_ in bible.get("npcs") or []:
        if n_.get("name"):
            c.npcs.append(NPC(name=n_["name"], role=n_.get("role", ""), description=n_.get("description", ""),
                              personality=n_.get("personality", ""), voice=n_.get("voice", ""),
                              attitude=n_.get("attitude", ""), secret=n_.get("secret", "")))
    op = bible.get("opening") or {}
    c.scene = Scene(location=op.get("location", ""), description=op.get("description", ""))
    from . import places
    places.enter(c, moved=False)                          # the opening scene is the first place on record
    fq = bible.get("first_quest") or {}
    if fq.get("title"):
        c.journal.append(JournalEntry(kind="quest", title=fq["title"], text=fq.get("text", "")))
        places.note(c, "quest", places.journal_line("quest", fq["title"]))
    save_campaign(c)
    return c
