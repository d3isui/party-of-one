"""HTTP API and static web UI. Everything runs on localhost; nothing leaves the machine
except requests to the model server you point it at."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import random
import re
import time
import traceback
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Awaitable, Callable
from urllib.parse import quote, urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .. import __version__
from ..config import Settings, load_settings, make_client, save_settings
from ..game import state as st
from ..game.create import NewCampaign, create_campaign
from .. import oplog
from ..game import art, chronicle, direction, persona, recap, soundscape, voicing
from ..game.dm import Table
from ..game.engine import Engine, Result
from ..llm.client import LLMClient, LLMError
from ..media import capture
from ..media.capture import CaptureError
from ..media import ambient, music
from ..media.images import ArtError, ComfyClient
from ..media.speech import SpeechClient, VoiceError, cast_voice, pick_narrator
from ..paths import data_dir, logs_dir, media_dir, sounds_dir
from ..rules import character as C
from ..rules import dice
from ..rules.options import builder_options
from ..services import CORE, ORDER, SetupError, ears, manager, placement
from ..srd import ALIASES, KINDS, brief, get_srd, norm

log = logging.getLogger("partyofone")
WEB = Path(__file__).resolve().parent.parent / "web"
LOG_TAIL = 500



@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Bring up the helper programs the game installed, and stop them when it closes."""
    starting = None
    if not os.environ.get("PARTYOFONE_NO_AUTOSTART"):
        starting = asyncio.create_task(manager.autostart())
    try:
        yield
    finally:
        if starting and not starting.done():
            starting.cancel()
        await manager.cancel()
        manager.stop_all()
        capture.discard_now()                  # a recording of what's playing doesn't outlive the game


app = FastAPI(title="Party of One", version=__version__, lifespan=lifespan)
_locks: dict[str, asyncio.Lock] = {}
_rng = random.Random()


def lock_for(cid: str) -> asyncio.Lock:
    return _locks.setdefault(cid, asyncio.Lock())


def get_campaign(cid: str) -> st.Campaign:
    try:
        return st.load_campaign(cid)
    except (FileNotFoundError, ValueError):
        raise HTTPException(404, "No such campaign.")


def media_of(s: Settings) -> dict:
    """What the table can do right now, and the switches the Audio and Visual tabs show."""
    return {"art": s.art_enabled, "voice": s.voice_enabled, "voice_auto": s.voice_auto,
            "scene_painter": _scene_painter(s), "voice_engine": s.voice_engine, "music": music.available(s) or ambient.available(s),
            "listen": bool(s.listen_enabled) and ears.installed(), "listen_send": s.listen_send,
            "switches": {**{k: getattr(s, k) for k in SWITCHES}, "art_auto_skip": list(s.art_auto_skip)},
            "has": {"composer": music.installed(s), "ambience": ambient.installed(s), "ears": ears.installed()},
            "art_style": s.art_style}


def view(c: st.Campaign) -> dict:
    s = load_settings()
    return {"state": c.public_state(), "log": [e.model_dump() for e in c.log[-LOG_TAIL:]],
            "has_undo": st.has_undo(c.id), "generation_error": c.bible.get("generation_error", ""),
            "media": media_of(s)}


def _scene_painter(s: Settings) -> bool:
    """Can paintings of the moment use the portraits? (Known for the painter Setup installs.)"""
    from ..services import comfy
    return comfy.scene_ready() if comfy.is_local(s.comfy_url) else True


Emit = Callable[[dict], Awaitable[None]]


def stream(worker: Callable[[Emit], Awaitable[None]], lock: asyncio.Lock | None = None, composer_for: str = "") -> StreamingResponse:
    """Run a long job, sending its events to the browser as newline-delimited JSON."""
    queue: asyncio.Queue = asyncio.Queue()

    async def emit(ev: dict):
        await queue.put(ev)

    async def run():
        try:
            if lock:
                async with lock:
                    await worker(emit)
            else:
                await worker(emit)
        except LLMError as e:
            await queue.put({"type": "error", "message": str(e)})
        except asyncio.CancelledError:
            raise
        except Exception as e:   # keep the table alive whatever happens
            log.error("turn failed: %s", traceback.format_exc())
            oplog.error("game", f"Something went wrong: {type(e).__name__}: {e}", {"traceback": traceback.format_exc()})
            await queue.put({"type": "error", "message": f"Something went wrong: {type(e).__name__}: {e}"})
        finally:
            await queue.put({"type": "done"})
            await queue.put(None)

    task = asyncio.create_task(run())
    if composer_for:
        _composers[composer_for] = task

    async def gen():
        try:
            while True:
                ev = await queue.get()
                if ev is None:
                    break
                yield json.dumps(ev, ensure_ascii=False) + "\n"
        finally:
            if not task.done():
                task.cancel()

    return StreamingResponse(gen(), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


def busy_check(cid: str):
    if lock_for(cid).locked():
        raise HTTPException(409, "The table is busy — wait for the current turn to finish, or press Stop.")


_composers: dict[str, asyncio.Task] = {}        # per campaign: music being composed between turns


async def table_free(cid: str):
    """Before anything that needs the table. Composing music only fills idle time, so it is stopped
    (and waited for, while it hands the graphics card back) rather than allowed to hold the player up."""
    job = _composers.get(cid)
    if job and not job.done():
        if not job.cancelling():                   # once is enough: a second cancel would cut its tidying-up short
            job.cancel()
        await asyncio.wait([job], timeout=25)
    busy_check(cid)


# --------------------------------------------------------------------------- settings and models
@app.get("/api/health")
async def health():
    return {"ok": True, "version": __version__}


@app.get("/api/settings")
async def get_settings():
    return load_settings().model_dump()


@app.put("/api/settings")
async def put_settings(s: Settings):
    s.base_url = s.base_url.strip().rstrip("/")
    kept = load_settings()                     # the narrator's panel saves these itself, the moment they change;
    s.narrator_style, s.narrator_script = kept.narrator_style, kept.narrator_script   # a form loaded earlier mustn't undo them
    save_settings(s)
    if s.voice_batch != kept.voice_batch and "premium" in manager.procs and manager.procs["premium"].alive():
        await manager.stop("premium")          # it reads this when it starts; it starts again with the next line
    return s.model_dump()


# The on-off settings the Audio and Visual tabs can flip from the table, one at a time.
SWITCHES = ("voice_enabled", "voice_auto", "voice_batch", "music_enabled", "ambience_enabled", "listen_enabled", "listen_send",
            "art_enabled", "art_auto")
ART_KINDS = ("scene", "map", "char", "npc", "monster")


class SwitchRequest(BaseModel):
    name: str
    value: Any = None


@app.post("/api/settings/switch")
async def switch(req: SwitchRequest):
    """Flip one setting without sending the whole form (which could undo something changed elsewhere)."""
    s = load_settings()
    if req.name in SWITCHES:
        setattr(s, req.name, bool(req.value))
    elif req.name == "art_auto_skip" and isinstance(req.value, list):
        s.art_auto_skip = [k for k in ART_KINDS if k in req.value]
    else:
        raise HTTPException(400, "That isn't a setting the table can change.")
    save_settings(s)
    return {"media": media_of(s)}


class ProbeRequest(BaseModel):
    settings: Settings | None = None


@app.post("/api/settings/test")
async def test_settings(req: ProbeRequest):
    s = req.settings or load_settings()
    client = make_client(s, "dm")
    models: list[str] = []
    try:
        models = await client.list_models()
    except LLMError as e:
        return {"ok": False, "tools": False, "detail": str(e), "models": []}
    if s.backend != "demo" and not s.model:
        return {"ok": True, "tools": False, "models": models,
                "detail": "Connected. Now choose a model." if models else "Connected, but the server lists no models. Pull one first."}
    out = await client.probe()
    out["models"] = models
    return out


@app.get("/api/status")
async def status():
    s = load_settings()
    if s.backend == "demo":
        return {"backend": "demo", "model": "demo narrator", "connected": True, "ready": True,
                "detail": "Demo narrator (no AI model)"}
    client = LLMClient(s.base_url, s.model, s.api_key)
    try:
        models = await client.list_models()
    except LLMError as e:
        return {"backend": s.backend, "model": s.model, "connected": False, "ready": False, "detail": str(e)}
    ready = bool(s.model) and (s.model in models or not models)
    detail = s.model if ready else ("No model chosen" if not s.model else f"'{s.model}' is not on the server")
    return {"backend": s.backend, "model": s.model, "connected": True, "ready": ready, "detail": detail,
            "models": models, "label": s.dm_base if s.model.startswith("partyofone-dm") else s.model,
            "gpu": await gpu_reading(s)}


async def gpu_reading(s: Settings) -> dict:
    r = await placement.reading(s)
    return {**r, "ok": placement.on_card(r), "detail": "" if placement.on_card(r) else placement.describe(r)}


@app.post("/api/dm/restore")
async def dm_restore():
    """Move the Dungeon Master's model back onto the graphics card."""
    return await placement.restore(load_settings())


# --------------------------------------------------------------------------- rules content
@app.get("/api/builder")
async def builder():
    return builder_options()


class PreviewRequest(BaseModel):
    spec: C.CharacterSpec


@app.post("/api/builder/preview")
async def builder_preview(req: PreviewRequest):
    spec, _ = C.normalize_spec(req.spec, random.Random(7))
    _, problems = C.normalize_spec(spec, random.Random(7))   # only what filling in defaults could not settle
    ch = C.build_character(spec, "pc", random.Random(7), strict=False)
    lim = C.spell_limits(spec.cls, 1, ch.abilities)
    return {"problems": problems, "sheet": C.sheet(ch), "filled": spec.model_dump(), "spell_limits": lim}


class RandomRequest(BaseModel):
    cls: str | None = None
    race: str | None = None
    name: str = ""
    persona: bool = False          # also say who they are: gender, looks, manner, past (from the tables, at once)


@app.post("/api/builder/random")
async def builder_random(req: RandomRequest):
    spec = C.random_spec(_rng, req.cls, req.race, req.name)
    if req.persona:
        spec.persona = persona.roll(_rng, spec)
    return spec.model_dump()


class PersonaRequest(BaseModel):
    spec: C.CharacterSpec
    model: bool = True             # let the Dungeon Master's model write it, when there is one
    keep: list[str] = Field(default_factory=list, max_length=8)    # text the player wrote: left alone, and written around


@app.post("/api/builder/persona")
async def builder_persona(req: PersonaRequest):
    """Who this character is, written to fit the sheet and the gender and sex the player set.
    The model writes it when it can; otherwise, and at once when ``model`` is false, the tables do."""
    spec, _ = C.normalize_spec(req.spec)
    spec.persona = req.spec.persona
    keep = tuple(k for k in req.keep if k in persona.TEXT)
    s = load_settings()
    if req.model and s.backend != "demo" and s.model:
        try:
            written = await asyncio.wait_for(persona.write(make_client(s, "dm"), spec, _rng, keep), timeout=150)
        except asyncio.TimeoutError:
            written = None
        if written:
            return {"persona": written.model_dump(), "by": "model"}
    return {"persona": persona.roll(_rng, spec, keep_identity=True, keep=keep).model_dump(), "by": "tables"}


@app.get("/api/builder/roll-abilities")
async def roll_abilities():
    rolls = [dice.roll("4d6kh3", _rng) for _ in range(6)]
    return {"scores": sorted((r.total for r in rolls), reverse=True), "detail": [r.detail() for r in rolls]}


@app.get("/api/srd/search")
async def srd_search(q: str = "", kind: str = "all", limit: int = 20):
    srd = get_srd()
    kinds = ["spells", "monsters", "conditions", "weapons", "armor", "gear", "magic_items", "rules"] \
        if kind == "all" else [ALIASES.get(kind, kind)]
    out = []
    for k in kinds:
        if k not in KINDS:
            raise HTTPException(400, "Unknown category.")
        rows = srd.collection(k).search(q, limit if kind != "all" else 6) if q.strip() else []
        for r in rows:
            sub = ""
            if k == "spells":
                sub = "cantrip" if r["level"] == 0 else f"level {r['level']} {r['school']}"
            elif k == "monsters":
                sub = f"{r['type']}, CR {r['cr']}"
            elif k == "magic_items":
                sub = r["rarity"]
            elif k == "rules":
                sub = r.get("section", "")
            out.append({"kind": k, "key": r["key"], "name": r["name"], "sub": sub})
    if kind == "all":
        n = norm(q)
        out.sort(key=lambda r: (0 if norm(r["name"]) == n else 1 if norm(r["name"]).startswith(n) else 2))
    return out[:limit]


@app.get("/api/srd/{kind}/{key}")
async def srd_entry(kind: str, key: str):
    srd = get_srd()
    try:
        row = srd.collection(kind).get(key)
    except KeyError:
        raise HTTPException(400, "Unknown category.")
    if not row:
        raise HTTPException(404, "Not found.")
    return {"kind": kind, "entry": row, "text": brief(kind, row)}


@app.get("/api/about")
async def about():
    srd = get_srd()
    return {"version": __version__, "content": srd.meta, "counts": {k: len(srd.collection(k)) for k in KINDS}}


# --------------------------------------------------------------------------- campaigns
@app.get("/api/campaigns")
async def campaigns():
    return st.list_campaigns()


@app.post("/api/campaigns")
async def new_campaign(req: NewCampaign):
    _, problems = C.normalize_spec(req.character)
    if problems:
        raise HTTPException(422, " ".join(problems))
    settings = load_settings()

    async def work(emit: Emit):
        c = await create_campaign(req, settings, emit, _rng)
        await emit({"type": "created", "id": c.id, "title": c.title,
                    "warning": c.bible.get("generation_error", "")})

    return stream(work)


@app.get("/api/campaigns/{cid}")
async def campaign(cid: str):
    return view(get_campaign(cid))


@app.delete("/api/campaigns/{cid}")
async def remove_campaign(cid: str):
    await table_free(cid)
    get_campaign(cid)
    st.delete_campaign(cid)
    return {"ok": True}


class CampaignPatch(BaseModel):
    title: str | None = None
    chattiness: str | None = None


@app.patch("/api/campaigns/{cid}")
async def patch_campaign(cid: str, patch: CampaignPatch):
    await table_free(cid)
    c = get_campaign(cid)
    if patch.title is not None and patch.title.strip():
        c.title = patch.title.strip()[:120]
    if patch.chattiness in ("quiet", "normal", "lively"):
        c.chattiness = patch.chattiness
    st.save_campaign(c)
    return view(c)


@app.get("/api/campaigns/{cid}/export")
async def export_campaign(cid: str):
    c = get_campaign(cid)
    return Response(st.export_json(c), media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="campaign-{c.id}.json"'})


async def play(cid: str, action: Callable[[Table], Awaitable[None]], dm: bool = True) -> StreamingResponse:
    await table_free(cid)
    get_campaign(cid)   # 404 early
    settings = load_settings()

    async def work(emit: Emit):
        c = st.load_campaign(cid)
        table = Table(c, settings, emit, _rng)

        async def say(text: str):
            await emit({"type": "status", "text": text})

        try:
            if dm:      # a model that slipped onto the processor is moved back before it costs a slow turn
                await placement.guard(settings, say)
            await action(table)
        finally:
            st.save_campaign(c)
            await emit({"type": "state", "state": c.public_state(), "has_undo": st.has_undo(cid)})
        # and checked again afterwards, now that it has certainly been loaded
        await emit({"type": "gpu", **(await placement.guard(settings, say, fix=dm))})

    return stream(work, lock_for(cid))


class TurnRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


@app.post("/api/campaigns/{cid}/start")
async def start(cid: str):
    return await play(cid, lambda t: t.start())


@app.post("/api/campaigns/{cid}/turn")
async def turn(cid: str, req: TurnRequest):
    c = get_campaign(cid)
    if not c.started:
        raise HTTPException(400, "The adventure hasn't started yet.")
    return await play(cid, lambda t: t.player_turn(req.text))


@app.post("/api/campaigns/{cid}/whisper")
async def whisper(cid: str, req: TurnRequest):
    """A word to the Dungeon Master, out of character: direction for him, not something the character does."""
    c = get_campaign(cid)
    if not c.started:
        raise HTTPException(400, "The adventure hasn't started yet.")
    return await play(cid, lambda t: t.whisper(req.text))


@app.post("/api/campaigns/{cid}/continue")
async def carry_on(cid: str):
    return await play(cid, lambda t: t.continue_story())


@app.post("/api/campaigns/{cid}/end-turn")
async def end_turn(cid: str):
    return await play(cid, lambda t: t.end_turn())


@app.post("/api/campaigns/{cid}/companions/{char_id}/act")
async def companion_act(cid: str, char_id: str):
    c = get_campaign(cid)
    if not c.character(char_id):
        raise HTTPException(404, "No such character.")
    return await play(cid, lambda t: t.companion_act(char_id))


@app.post("/api/campaigns/{cid}/undo")
async def undo(cid: str):
    await table_free(cid)
    c = st.undo(cid)
    if not c:
        raise HTTPException(400, "Nothing to undo.")
    return view(c)


# ---- things the player does by hand (no AI involved) ------------------------------------------
async def by_hand(cid: str, fn: Callable[[st.Campaign, Engine], Result | str | None], who: str = "") -> dict:
    await table_free(cid)
    c = get_campaign(cid)
    eng = Engine(c, _rng)
    res = fn(c, eng)
    if isinstance(res, Result):
        if not res.ok:
            raise HTTPException(400, res.text.replace("ERROR: ", ""))
        if res.text:
            c.add_log("table", res.text.split("\n")[0][:400], who, {"card": res.card} if res.card else {})
    elif isinstance(res, str) and res:
        c.add_log("table", res, who)
    st.save_campaign(c)
    return view(c)


class RollRequest(BaseModel):
    expression: str
    label: str = ""
    character: str = ""


@app.post("/api/campaigns/{cid}/roll")
async def manual_roll(cid: str, req: RollRequest):
    def fn(c, eng: Engine):
        who = c.character(req.character) or c.player
        name = who.name if who else "Player"
        r = eng.roll(req.expression, f"{name} rolls {req.label or req.expression}", name)
        return r
    return await by_hand(cid, fn)


class CheckRequest(BaseModel):
    character: str
    check: str
    kind: str = "check"       # check | save
    advantage: str = "normal"


@app.post("/api/campaigns/{cid}/check")
async def manual_check(cid: str, req: CheckRequest):
    def fn(c, eng: Engine):
        ch = c.character(req.character)
        if not ch:
            raise HTTPException(404, "No such character.")
        if req.kind == "save":
            r = C.resolve_check(req.check)
            if not r or r[0] != "ability":
                raise HTTPException(400, "Unknown ability.")
            d, notes = eng._d20(None, C.save_bonus(ch, r[1]), eng._mode(req.advantage))
            label = f"{C.T.ABILITY_NAMES[r[1]]} save"
        else:
            got = C.check_bonus(ch, req.check)
            if not got:
                raise HTTPException(400, "Unknown skill or ability.")
            d, notes = eng._d20(None, got[0], eng._mode(req.advantage))
            label = f"{got[1]} check"
        from ..game.engine import card
        return Result(True, f"{ch.name} — {label}: {d.detail()}",
                      card("check", f"{ch.name}: {label}", [d.detail()], big=d.total, who=ch.name))
    return await by_hand(cid, fn)


class CharacterPatch(BaseModel):
    hp: int | None = None
    temp_hp: int | None = None
    conditions: list[str] | None = None
    notes: str | None = None
    armor: str | None = None
    shield: bool | None = None
    gold: float | None = None
    slots_used: dict[str, int] | None = None
    resources_used: dict[str, int] | None = None
    add_item: str | None = None
    remove_item: str | None = None
    quantity: int = 1
    persona: C.Persona | None = None
    name: str | None = None


@app.patch("/api/campaigns/{cid}/characters/{char_id}")
async def patch_character(cid: str, char_id: str, p: CharacterPatch):
    def fn(c: st.Campaign, eng: Engine):
        ch = c.character(char_id)
        if not ch:
            raise HTTPException(404, "No such character.")
        notes = []
        if p.hp is not None:
            new = max(0, min(ch.max_hp, p.hp))
            if new != ch.hp:
                if new > 0 and ch.hp <= 0:
                    ch.dead, ch.stable = False, False
                    ch.death_saves = {"successes": 0, "failures": 0}
                    ch.conditions = [x for x in ch.conditions if x != "unconscious"]
                if new == 0 and ch.hp > 0 and "unconscious" not in ch.conditions:
                    ch.conditions.append("unconscious")
                ch.hp = new
                notes.append(f"HP set to {new}/{ch.max_hp}")
        if p.temp_hp is not None:
            ch.temp_hp = max(0, p.temp_hp)
            notes.append(f"temporary HP {ch.temp_hp}")
        if p.conditions is not None:
            ch.conditions = [norm(x) for x in p.conditions if norm(x)][:12]
            notes.append("conditions: " + (", ".join(ch.conditions) or "none"))
        if p.notes is not None:
            ch.notes = p.notes[:8000]
        if p.name is not None and p.name.strip():
            ch.name = p.name.strip()[:60]
        if p.persona is not None:
            ch.persona = p.persona
        if p.gold is not None:
            ch.gold = max(0.0, round(p.gold, 2))
            notes.append(f"gold {ch.gold:g} gp")
        if p.add_item:
            C._add_item(ch, p.add_item.strip()[:80], max(1, p.quantity))
            notes.append(f"added {p.add_item.strip()}")
        if p.remove_item:
            it = next((i for i in ch.inventory if norm(i.name) == norm(p.remove_item)), None)
            if it:
                it.qty -= max(1, p.quantity)
                if it.qty <= 0:
                    ch.inventory.remove(it)
                    if norm(ch.armor) == norm(it.name):
                        ch.armor = ""
                    if norm(it.name) == "shield":
                        ch.shield = False
                notes.append(f"removed {it.name}")
        if p.armor is not None:
            if p.armor == "" or any(norm(i.name) == norm(p.armor) for i in ch.inventory) and get_srd().armor_piece(p.armor):
                ch.armor = p.armor
                notes.append(f"now wearing {p.armor or 'no armour'}")
        if p.shield is not None:
            ch.shield = bool(p.shield) and any(norm(i.name) == "shield" for i in ch.inventory)
            notes.append("shield " + ("raised" if ch.shield else "stowed"))
        if p.slots_used is not None and ch.spellcasting:
            for k, v in p.slots_used.items():
                if k in ch.spellcasting.slots:
                    ch.spellcasting.used[k] = max(0, min(ch.spellcasting.slots[k], int(v)))
            notes.append("spell slots adjusted")
        if p.resources_used is not None:
            for k, v in p.resources_used.items():
                if k in ch.resources:
                    ch.resources[k]["used"] = max(0, min(ch.resources[k]["max"], int(v)))
            notes.append("feature uses adjusted")
        return f"{ch.name}'s sheet was edited by hand: {'; '.join(notes)}." if notes else None
    return await by_hand(cid, fn)


class SpellsRequest(BaseModel):
    cantrips: list[str] | None = None
    spells: list[str] | None = None
    prepared: list[str] | None = None


@app.get("/api/campaigns/{cid}/characters/{char_id}/spell-options")
async def spell_options(cid: str, char_id: str):
    c = get_campaign(cid)
    ch = c.character(char_id)
    if not ch or not ch.spellcasting:
        raise HTTPException(404, "No such spellcaster.")
    srd = get_srd()
    lim = C.spell_limits(ch.cls, ch.level, ch.abilities)
    rows = [{"key": s["key"], "name": s["name"], "level": s["level"], "school": s["school"],
             "desc": s["desc"][:500], "concentration": s["concentration"], "ritual": s["ritual"]}
            for s in srd.class_spells(ch.cls) if s["level"] <= lim["max_level"]]
    sc = ch.spellcasting
    return {"limits": lim, "options": rows, "cantrips": sc.cantrips, "spells": sc.spells,
            "prepared": sc.prepared, "always": sc.always, "mode": sc.mode}


@app.post("/api/campaigns/{cid}/characters/{char_id}/spells")
async def set_spells(cid: str, char_id: str, req: SpellsRequest):
    await table_free(cid)
    c = get_campaign(cid)
    ch = c.character(char_id)
    if not ch:
        raise HTTPException(404, "No such character.")
    problems = C.set_spells(ch, req.cantrips, req.spells, req.prepared)
    if problems:
        raise HTTPException(422, " ".join(problems))
    st.save_campaign(c)
    return view(c)


class LevelUpRequest(BaseModel):
    hp: str = "average"
    asi: dict[str, int] | None = None


@app.post("/api/campaigns/{cid}/characters/{char_id}/level-up")
async def level_up(cid: str, char_id: str, req: LevelUpRequest):
    await table_free(cid)
    c = get_campaign(cid)
    ch = c.character(char_id)
    if not ch:
        raise HTTPException(404, "No such character.")
    if not C.can_level_up(ch):
        raise HTTPException(400, f"{ch.name} doesn't have the experience to level up yet.")
    gained = C.level_up(ch, req.hp, req.asi, _rng, auto=ch.kind == "companion")
    bits = [f"+{gained['hp']} HP"] + gained["features"]
    if gained.get("asi"):
        bits.append("ability scores: " + ", ".join(f"{k.upper()} +{v}" for k, v in gained["asi"].items()))
    from ..game.engine import card
    c.add_log("table", f"{ch.name} reaches level {ch.level}! " + "; ".join(bits) + ".", ch.name,
              {"card": card("reward", f"{ch.name} reaches level {ch.level}", bits, who=ch.name)})
    st.save_campaign(c)
    out = view(c)
    out["gained"] = gained
    return out


class RestRequest(BaseModel):
    kind: str = "short"
    hit_dice: dict[str, int] | None = None


@app.get("/api/campaigns/{cid}/chronicle")
async def chronicle_book(cid: str, embed: bool = False):
    """The adventure as an illustrated book. With embed=1 the pictures travel inside the one file, to keep or send."""
    c = get_campaign(cid)
    page = chronicle.build(c, embed=embed)
    headers = {"Cache-Control": "no-store"}
    if embed:
        name = re.sub(r"[^A-Za-z0-9 _-]+", "", c.title or "adventure").strip() or "adventure"
        headers["Content-Disposition"] = f'attachment; filename="{name} - chronicle.html"'
    return Response(page, media_type="text/html; charset=utf-8", headers=headers)


class TalkRequest(BaseModel):
    why: str = ""                # "rest": the pause after a rest; empty: the player asked


@app.post("/api/campaigns/{cid}/banter")
async def party_talk(cid: str, req: TalkRequest):
    """The companions talk among themselves for a moment."""
    return await play(cid, lambda t: t.party_talk(req.why))


class RecapRequest(BaseModel):
    again: bool = False          # tell it even if the player hasn't been away


@app.post("/api/campaigns/{cid}/recap")
async def story_so_far(cid: str, req: RecapRequest):
    """'Previously...': offered when an adventure is picked up after a while away."""
    await table_free(cid)
    async with lock_for(cid):
        c = get_campaign(cid)
        if not (req.again or recap.due(c)):
            return {"due": False, "text": ""}
        if req.again and c.recap and c.log and c.recap_upto == c.log[-1].id:
            return {"due": True, "text": c.recap}               # nothing has happened since it was last told
        s = load_settings()
        text = await recap.tell(c, None if s.backend == "demo" else make_client(s, "dm"))
        st.save_campaign(c)
        return {"due": True, "text": text}


@app.post("/api/campaigns/{cid}/rest")
async def rest(cid: str, req: RestRequest):
    return await by_hand(cid, lambda c, eng: eng.rest(req.kind, req.hit_dice))


@app.post("/api/campaigns/{cid}/combat/end")
async def end_combat(cid: str):
    return await by_hand(cid, lambda c, eng: eng.end_combat("ended by the player"))


# --------------------------------------------------------------------------- art, maps and voices
class PaintRequest(BaseModel):
    target: str = "scene"     # scene | map | party | place:<id> | char:<id> | npc:<id> | monster:<key>
    note: str = Field(default="", max_length=400)   # for "party": what they are doing, in the player's words


@app.post("/api/campaigns/{cid}/paint")
async def paint(cid: str, req: PaintRequest):
    if not load_settings().art_enabled:
        raise HTTPException(400, "Art is switched off. Turn it on in Settings.")
    return await play(cid, lambda t: t.paint(req.target, req.note), dm=False)


class BackRequest(BaseModel):
    target: str = Field(max_length=60)


@app.post("/api/campaigns/{cid}/paint/back")
async def paint_back(cid: str, req: BackRequest):
    """Put back the picture something had before it was last repainted (and, pressed again, the newer one)."""
    def swap(c: st.Campaign, eng: Engine):
        if not art.go_back(c, req.target):
            raise HTTPException(400, "There is no earlier picture to go back to.")
    return await by_hand(cid, swap)


class DirectionRequest(BaseModel):
    changes: dict[str, Any] = Field(default_factory=dict)


@app.post("/api/campaigns/{cid}/direction")
async def steer(cid: str, req: DirectionRequest):
    """The player's hand on how this adventure sounds and looks. It is kept apart from the saved game,
    so it can be changed at any moment, in the middle of a turn too."""
    c = get_campaign(cid)
    try:
        direction.change(c, req.changes)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"sound": soundscape.of(c), "steer": {**soundscape.explain(c), **direction.report(c)}}


class MoveRequest(BaseModel):
    id: str
    x: int
    y: int


@app.post("/api/campaigns/{cid}/combat/move")
async def move_token(cid: str, req: MoveRequest):
    return await by_hand(cid, lambda c, eng: eng.set_position(req.id, req.x, req.y))


@app.get("/media/{cid}/{name}")
async def media(cid: str, name: str):
    import re as _re
    if not cid.isalnum() or not _re.fullmatch(r"[A-Za-z0-9._-]+", name) or ".." in name:
        raise HTTPException(404, "Not found.")
    path = media_dir(cid) / name
    if not path.is_file():
        raise HTTPException(404, "Not found.")
    return FileResponse(path, headers={"Cache-Control": "max-age=31536000, immutable"})


class PrepareRequest(BaseModel):
    segments: list[dict] = Field(default_factory=list, max_length=200)   # [{speaker, text}], as the browser will play them


@app.post("/api/campaigns/{cid}/voices/prepare")
async def prepare_voices(cid: str, req: PrepareRequest):
    """Premium voices: record a turn's lines in one go, telling the browser as each is ready."""
    s = load_settings()
    if not s.voice_enabled or s.voice_engine != "premium":
        raise HTTPException(400, "Premium voices are switched off.")
    await table_free(cid)
    get_campaign(cid)

    async def work(emit: Emit):
        c = st.load_campaign(cid)
        try:
            await voicing.speak_premium(c, s, req.segments, emit)
        except VoiceError as e:
            await emit({"type": "notice", "text": str(e)})

    return stream(work, lock_for(cid))


# ---- the player's say in how a character sounds (premium voices)
class VoiceChange(BaseModel):
    speaker: str = Field(default="", max_length=80)
    note: str | None = Field(default=None, max_length=4000)     # None: keep the words as they are; "": the story's own
    text: str = Field(default="", max_length=600)               # a line to hear; their latest in the story if empty


def premium_only(s: Settings) -> None:
    if not s.voice_enabled or s.voice_engine != "premium":
        raise HTTPException(400, "Describing a voice in words needs Premium voices. Choose them under Voices in Settings.")


def speaker_of(c: st.Campaign, s: Settings, name: str) -> str:
    """The listed name of someone whose voice can be changed here."""
    if not name.strip():
        raise HTTPException(400, "The narrator's voice is set in Settings, under Voices.")
    known = {v["speaker"] for v in voicing.cast(c, s)}
    full = voicing.name_of(c, name)
    if full not in known:
        raise HTTPException(404, f"Nobody called {name.strip()} has joined the story yet.")
    return full


@app.get("/api/campaigns/{cid}/voices")
async def voices_cast(cid: str):
    c, s = get_campaign(cid), load_settings()
    return {"premium": s.voice_enabled and s.voice_engine == "premium", "note_max": voicing.NOTE_MAX, "voices": voicing.cast(c, s)}


@app.post("/api/campaigns/{cid}/voices/hear")
async def voices_hear(cid: str, req: VoiceChange):
    """A line in someone's voice, to judge it by."""
    s = load_settings()
    premium_only(s)
    await table_free(cid)                                # the voice engine needs the card: not in the middle of a turn
    async with lock_for(cid):
        c = get_campaign(cid)
        try:
            path = await voicing.hear(c, s, speaker_of(c, s, req.speaker), req.text)
        except VoiceError as e:
            raise HTTPException(502, str(e))
    return FileResponse(path, media_type="audio/wav", headers={"Cache-Control": "no-store"})


@app.post("/api/campaigns/{cid}/voices/remake")
async def voices_remake(cid: str, req: VoiceChange):
    """Make someone's voice again, from the player's words if they give any. Answers with a line in the new voice."""
    s = load_settings()
    premium_only(s)
    await table_free(cid)
    async with lock_for(cid):
        c = get_campaign(cid)
        who = speaker_of(c, s, req.speaker)
        before = voicing.player_note(c, who)
        if req.note is not None:
            note = " ".join(req.note.split())
            if len(note) > voicing.NOTE_MAX:
                raise HTTPException(400, f"That description is {len(note)} characters long. Keep it to {voicing.NOTE_MAX} or fewer: "
                                         "a couple of sentences is what the voice engine uses best.")
            voicing.set_note(c, who, note)
        vid = voicing.voice_id(c, who)
        was = voicing.version(vid)
        try:
            path = await voicing.remake(c, s, who, note_before=before)
        except VoiceError as e:
            raise HTTPException(502, str(e))
        finally:
            if voicing.version(vid) != was:        # a new voice was made, so its words are the ones to keep
                st.save_campaign(c)
    return FileResponse(path, media_type="audio/wav", headers={"Cache-Control": "no-store"})


@app.post("/api/campaigns/{cid}/voices/undo")
async def voices_undo(cid: str, req: VoiceChange):
    """Swap someone's voice with the one they had before."""
    s = load_settings()
    premium_only(s)
    await table_free(cid)
    async with lock_for(cid):
        c = get_campaign(cid)
        who = speaker_of(c, s, req.speaker)
        try:
            voicing.undo(c, who)
        except VoiceError as e:
            raise HTTPException(400, str(e))
        st.save_campaign(c)
        return {"voices": voicing.cast(c, s)}


class NarratorRequest(BaseModel):
    mode: str = "describe"                    # describe | sample | script
    description: str = Field(default="", max_length=500)
    script: str = Field(default="", max_length=8000)            # what to read aloud when recording a sample
    audio_b64: str = Field(default="", max_length=12_000_000)   # a WAV recording, base64
    transcript: str = Field(default="", max_length=600)
    consent: bool = False


@app.get("/api/voices/timing")
async def voices_timing():
    """Where the time of the last premium recording went."""
    return {"timing": voicing.last_timing, "text": voicing.timing_text(voicing.last_timing)}


@app.get("/api/voices/narrator")
async def narrator_get():
    return voicing.narrator_status(load_settings())


@app.post("/api/voices/narrator")
async def narrator_set(req: NarratorRequest, request: Request):
    local_only(request)
    s = load_settings()
    if req.mode == "sample":
        if not req.consent:
            raise HTTPException(400, "Tick the box to confirm this is your own voice, or one you have permission to use.")
        import base64
        import binascii
        try:
            audio = base64.b64decode(req.audio_b64, validate=True)
        except (binascii.Error, ValueError):
            raise HTTPException(400, "The recording didn't arrive intact. Try again.")
        try:
            voicing.save_sample(voicing.NARRATOR, audio, req.transcript)
        except VoiceError as e:
            raise HTTPException(400, str(e))
    elif req.mode == "script":                 # only what the player reads from; a voice already kept is untouched
        passage = " ".join(req.script.split())
        if len(passage) > voicing.SCRIPT_MAX:
            raise HTTPException(400, f"That passage is {len(passage)} characters long. Keep it to {voicing.SCRIPT_MAX} or fewer: "
                                     "recording stops at 30 seconds, and two or three sentences is plenty.")
        s.narrator_script = "" if passage == voicing.READ_ALOUD else passage
        save_settings(s)
    elif req.mode == "describe":
        s.narrator_style = req.description.strip()
        save_settings(s)
        voicing.forget(voicing.NARRATOR)       # the voice is made afresh from the description the next time it speaks
    else:
        raise HTTPException(400, "The narrator's voice can be set by description, by sample, or given a passage to read.")
    return voicing.narrator_status(s)


@app.delete("/api/voices/narrator")
async def narrator_reset(request: Request):
    local_only(request)
    voicing.forget(voicing.NARRATOR)
    return voicing.narrator_status(load_settings())


@app.post("/api/voices/narrator/preview")
async def narrator_preview(request: Request):
    """A test line in the narrator's voice. Takes the graphics card for a moment."""
    local_only(request)
    try:
        path = await voicing.preview_narrator(load_settings())
    except VoiceError as e:
        raise HTTPException(502, str(e))
    return FileResponse(path, media_type="audio/wav", headers={"Cache-Control": "no-store"})


# ---- speaking your turn: a recording from the page's microphone, written down
@app.get("/api/listen")
async def listen_state():
    s = load_settings()
    return {"installed": ears.installed(), "enabled": s.listen_enabled, "send": s.listen_send, "size": ears.SIZE}


@app.post("/api/listen/warm")
async def listen_warm():
    """The player pressed Speak: have the listening engine up by the time they finish talking."""
    return {"ready": ears.installed() and await manager.ensure("ears")}


@app.post("/api/listen")
async def listen(request: Request):
    """What the player just said, as text. The recording is passed to the listening engine and kept nowhere."""
    if not ears.installed():
        raise HTTPException(400, "Speaking your turn isn't installed. Open Setup and add it.")
    audio = await request.body()
    if not 1000 < len(audio) <= 6_000_000:
        raise HTTPException(400, "That recording is empty or too long. A minute at a time is plenty.")
    if not await manager.ensure("ears"):
        raise HTTPException(502, "The listening engine didn't start. " + manager.why_not("ears")[-300:])
    began = time.time()
    try:
        heard = await ears.transcribe(audio)
    except SetupError as e:
        oplog.error("listen", f"The listening engine failed: {e}")
        raise HTTPException(502, str(e))
    text = " ".join(str(heard.get("text") or "").split())
    oplog.record("listen", f"Heard {heard.get('seconds', 0)} s of speech: “{text[:200]}”", time.time() - began)
    return {"text": text, "seconds": heard.get("seconds", 0)}


# ---- sound: the player's own files, used in place of the built-in ambience, music and effects
SOUND_KINDS = {"ambience": (*soundscape.AMBIENCES, *soundscape.WEATHERS, "night"), "music": soundscape.MOODS,
               "effects": ("dice", "hit", "crit", "miss", "hurt", "spell", "heal", "success", "failure", "coins",
                           "initiative", "turn", "victory", "defeat", "rest", "page")}
SOUND_TYPES = {".ogg": "audio/ogg", ".oga": "audio/ogg", ".opus": "audio/ogg", ".mp3": "audio/mpeg", ".wav": "audio/wav",
               ".flac": "audio/flac", ".m4a": "audio/mp4", ".webm": "audio/webm"}


@app.get("/api/sounds")
async def sounds_index():
    """The files in the sounds folder, by what they are for. Makes the folders, so there is somewhere to put them."""
    root = sounds_dir()
    out: dict[str, Any] = {"folder": str(root), "generated": {k: [f"/music/{n}" for n in names] for k, names in music.tracks().items()},
                           "library": music.listing() + ambient.listing(), "composer": music.available(load_settings()),
                           "composer_installed": music.installed(load_settings()),
                           "generated_ambience": {k: [f"/ambience/{n}" for n in names] for k, names in ambient.tracks().items()},
                           "ambient_installed": ambient.installed(load_settings())}
    for kind, names in SOUND_KINDS.items():
        out[kind] = {}
        for name in names:
            d = root / kind / name
            d.mkdir(parents=True, exist_ok=True)
            files = sorted(f.name for f in d.iterdir() if f.is_file() and f.suffix.lower() in SOUND_TYPES)
            if files:
                out[kind][name] = [f"/sounds/{kind}/{name}/{quote(f)}" for f in files]
    note = root / "README.txt"
    if not note.exists():
        note.write_text("Put your own sound files here and Party of One plays them instead of its built-in sounds.\n\n"
                        "ambience/<place>/   loops for a kind of place (tavern, forest, cave...), for weather, and for night\n"
                        "music/<mood>/       music for a mood (calm, merry, wonder, tense, eerie, sombre, battle)\n"
                        "effects/<name>/     short sounds (dice, hit, miss, spell, heal, coins...)\n\n"
                        "Any of .ogg .mp3 .wav .flac .m4a .opus works. With several files in a folder, one is picked each time.\n"
                        "An empty folder means the built-in sound is used.\n", encoding="utf-8")
    return out


@app.get("/sounds/{kind}/{name}/{file}")
async def sound_file(kind: str, name: str, file: str):
    if name not in SOUND_KINDS.get(kind, ()) or Path(file).name != file or Path(file).suffix.lower() not in SOUND_TYPES:
        raise HTTPException(404, "No such sound.")
    path = sounds_dir() / kind / name / file
    if not path.is_file():
        raise HTTPException(404, "No such sound.")
    return FileResponse(path, media_type=SOUND_TYPES[path.suffix.lower()])


# ---- music composed for the table (an optional extra): the library, and composing what a scene lacks
@app.get("/music/{file}")
async def music_file(file: str):
    path = music.library() / file
    if not music._NAME.match(file) or not path.is_file():
        raise HTTPException(404, "No such track.")
    return FileResponse(path, media_type="audio/mpeg")


@app.get("/ambience/{file}")
async def ambience_file(file: str):
    path = ambient.library() / file
    if not ambient._NAME.match(file) or not path.is_file():
        raise HTTPException(404, "No such loop.")
    return FileResponse(path, media_type="audio/mpeg")


@app.delete("/api/music/{file}")
async def music_remove(file: str, request: Request, kind: str = "music"):
    local_only(request)
    if not (ambient.remove(file) if kind == "ambience" else music.remove(file)):
        raise HTTPException(404, "No such track.")
    return {"library": music.listing() + ambient.listing()}


class ComposeRequest(BaseModel):
    again: str = ""            # "music" or "ambience": another take of what is playing, though one exists


@app.post("/api/campaigns/{cid}/music/compose")
async def music_compose(cid: str, req: ComposeRequest | None = None):
    """Compose the tracks the current scene would use and doesn't have. The Dungeon Master's model
    steps off the card for it, like for a painting. Closing the connection stops the work at once."""
    s = load_settings()
    if not (music.available(s) or ambient.available(s)):
        raise HTTPException(400, "Generated music and ambience aren't installed or aren't switched on. Open Setup to add them.")
    get_campaign(cid)

    async def work(emit: Emit):
        scene = soundscape.of(st.load_campaign(cid))
        loops = ambient.wanted(scene) if ambient.available(s) else []          # the place first: it is the quicker of the two
        todo = music.wanted(scene) if music.available(s) else []
        again = req.again if req else ""
        if again == "music" and music.available(s) and scene.get("track"):
            todo = [scene["track"]] + [k for k in todo if k != scene["track"]]
        if again == "ambience" and ambient.available(s) and ambient.keys(scene):
            loops = ambient.keys(scene)[:1] + [k for k in loops if k != ambient.keys(scene)[0]]
        if not loops and not todo:
            return
        client = ComfyClient(s.comfy_url, timeout=music.TIMEOUT)
        try:
            await emit({"type": "status", "text": "Clearing the GPU for the composer…"})
            if not await manager.ensure("art", s=s):
                raise ArtError("ComfyUI isn't running, so no music can be composed. " + manager.why_not("art")[-300:])
            await placement.unload_dm(s)
            for k in loops:
                await emit({"type": "status", "text": f"Recording {ambient.describe(k)}…"})
                path = await ambient.compose(s, k, client, scene.get("sound_words", ""))
                await emit({"type": "music", "kind": "generated_ambience", "key": k, "url": f"/ambience/{path.name}"})
            for k in todo:
                await emit({"type": "status", "text": f"Composing {music.describe(k)}…"})
                path = await music.compose(s, k, client, scene.get("music_words", ""))
                await emit({"type": "music", "kind": "generated", "key": k, "url": f"/music/{path.name}"})
        except ArtError as e:
            await emit({"type": "notice", "text": str(e)})
        except asyncio.CancelledError:
            await asyncio.shield(client.interrupt())   # the player has something to say: stop composing now, whatever else happens
            raise
        finally:
            if await asyncio.shield(placement.release_painter(s)) == "stuck":
                await emit({"type": "notice", "text": "ComfyUI is still holding video memory. If the Dungeon Master turns slow, restart Art and maps in Setup."})

    await table_free(cid)                          # one at a time, and never over a turn in progress
    return stream(work, lock_for(cid), composer_for=cid)


# ---- a narrator sample from whatever is playing on this computer
@app.post("/api/voices/capture/start")
async def capture_start(request: Request):
    local_only(request)
    try:
        return await capture.start()
    except CaptureError as e:
        raise HTTPException(400, str(e))


@app.get("/api/voices/capture")
async def capture_status(request: Request):
    local_only(request)
    return capture.status()


@app.post("/api/voices/capture/stop")
async def capture_stop(request: Request):
    """The recording as a WAV file. Nothing is kept here: the page decides what happens to it."""
    local_only(request)
    try:
        audio = await capture.stop()
    except CaptureError as e:
        raise HTTPException(400, str(e))
    return Response(audio, media_type="audio/wav", headers={"Cache-Control": "no-store"})


@app.delete("/api/voices/capture")
async def capture_drop(request: Request):
    local_only(request)
    await capture.discard()
    return {"ok": True}


_voice_lists: dict[str, tuple[float, list[str]]] = {}


def audio_kind(data: bytes) -> tuple[str, str]:
    """File extension and media type for a clip, from its first bytes."""
    head = data[:4]
    if head == b"RIFF":
        return "wav", "audio/wav"
    if head == b"OggS":
        return "ogg", "audio/ogg"
    if head == b"fLaC":
        return "flac", "audio/flac"
    return "mp3", "audio/mpeg"


def offline_help(part: str, s: Settings) -> str:
    """Why a helper isn't answering, and what to do about it, in a sentence."""
    name, url = ("ComfyUI", s.comfy_url) if part == "art" else ("The voice engine", s.tts_url)
    if not manager.managed(part, s):
        return (f"Nothing is answering at {url}. Start your own server there, or open Setup "
                "and let the game install and run one for you.")
    from ..services import comfy, voices
    if not (comfy.installed() if part == "art" else voices.installed()):
        return f"{name} isn't installed yet. Open Setup and the game will install and run it for you."
    tail = manager.why_not(part)
    return f"{name} is installed but didn't start." + (f" Its last words: {tail[-300:]}" if tail else " Open Setup to see why.")


async def server_voices(s: Settings) -> list[str]:
    import time as _t
    hit = _voice_lists.get(s.tts_url)
    if hit and _t.time() - hit[0] < 120:
        return hit[1]
    client = SpeechClient(s.tts_url, s.tts_model)
    try:
        voices = await client.voices()
    except VoiceError:
        if not await manager.ensure("voices", s=s):  # ours to start? then start it and ask again
            raise VoiceError(offline_help("voices", s)) from None
        voices = await client.voices()
    _voice_lists[s.tts_url] = (_t.time(), voices)
    return voices


def _speaker_description(c: st.Campaign, speaker: str) -> str:
    """What we know about how a named speaker sounds."""
    n = norm(speaker)
    for ch in c.party:
        if n in (norm(ch.name), norm(ch.name.split()[0])):
            return f"{C.voice_hint(ch.persona)}. {ch.persona.voice} {ch.persona.speech} {ch.race_label} {ch.class_name}"
    for npc in c.npcs:
        if n in (norm(npc.name), norm(npc.name.split()[0])) or norm(npc.name).endswith(" " + n):
            return f"{npc.voice} {npc.description} {npc.role}"
    return ""


class SpeakRequest(BaseModel):
    text: str = Field(min_length=1, max_length=3000)
    speaker: str = ""         # empty = the narrator


@app.post("/api/campaigns/{cid}/speak")
async def speak(cid: str, req: SpeakRequest):
    """Speech for one line. Voices are cast per speaker and kept in the campaign's media folder."""
    import hashlib
    s = load_settings()
    if not s.voice_enabled:
        raise HTTPException(400, "Voices are switched off. Turn them on in Settings.")
    c = get_campaign(cid)
    folder = media_dir(cid)
    if s.voice_engine == "premium":
        try:
            path = voicing.premium_recording(c, req.speaker, req.text)
            if path is None:                       # not recorded yet (a Listen button, say): make it now
                await table_free(cid)                    # but never pull the card out from under a turn in progress
                await voicing.speak_premium(c, s, [{"speaker": req.speaker, "text": req.text}])
                path = voicing.premium_recording(c, req.speaker, req.text)
            if path is None:
                raise VoiceError("The voice engine made no recording for that line.")
        except VoiceError as e:
            raise HTTPException(502, str(e))
        return FileResponse(path, media_type="audio/wav",
                            headers={"X-Voice": voicing.voice_id(c, req.speaker), "Cache-Control": "no-store"})
    cast_path = folder / "voices.json"
    try:
        cast = json.loads(cast_path.read_text(encoding="utf-8")) if cast_path.is_file() else {}
    except ValueError:
        cast = {}
    try:
        available = await server_voices(s)
        narrator = pick_narrator(available, s.narrator_voice)
        key = norm(req.speaker)
        if not key:
            voice, speed = narrator, 1.0
        elif key in cast and cast[key]["voice"] in available:
            voice, speed = cast[key]["voice"], cast[key].get("speed", 1.0)
        else:
            taken = {v["voice"] for v in cast.values()} | {narrator}
            voice, speed = cast_voice(req.speaker, _speaker_description(c, req.speaker), available, taken)
            cast[key] = {"voice": voice, "speed": speed, "name": req.speaker}
            cast_path.write_text(json.dumps(cast, indent=1), encoding="utf-8")
        if not voice:
            raise HTTPException(502, "The speech server lists no voices.")
        digest = hashlib.sha1(f"{s.tts_model}|{voice}|{speed}|{req.text}".encode("utf-8")).hexdigest()[:20]
        path = next(iter(sorted(folder.glob(f"speech-{digest}.*"))), None)
        if path is None:
            began = time.time()
            audio = await SpeechClient(s.tts_url, s.tts_model).speak(req.text, voice, speed)
            path = folder / f"speech-{digest}.{audio_kind(audio)[0]}"
            path.write_bytes(audio)
            oplog.record("voice", f"Quick voices: {req.speaker or 'the narrator'} spoke {len(req.text):,} characters as {voice}", time.time() - began,
                         {"voice": voice, "speed": speed, "text": req.text, "server": s.tts_url})
    except VoiceError as e:
        raise HTTPException(502, str(e))
    kind = {"wav": "audio/wav", "ogg": "audio/ogg", "flac": "audio/flac"}.get(path.suffix[1:], "audio/mpeg")
    return FileResponse(path, media_type=kind, headers={"X-Voice": voice, "Cache-Control": "no-store"})


@app.post("/api/settings/test-art")
async def test_art(req: ProbeRequest):
    s = req.settings or load_settings()
    client = ComfyClient(s.comfy_url, s.art_workflow)
    try:
        from ..media.images import load_workflow
        load_workflow(s.art_workflow)
        try:
            stats = await client.ping()
        except ArtError:
            if not await manager.ensure("art", s=s):
                return {"ok": False, "detail": offline_help("art", s), "fix": "setup"}
            stats = await client.ping()
    except ArtError as e:
        return {"ok": False, "detail": str(e)}
    devices = ", ".join(d.get("name", "") for d in (stats.get("devices") or [])[:2])
    return {"ok": True, "detail": "ComfyUI is running" + (f" on {devices}" if devices else "") + "."}


@app.post("/api/settings/test-voice")
async def test_voice(req: ProbeRequest):
    s = req.settings or load_settings()
    if s.voice_engine == "premium":
        from ..services import premium
        if not premium.installed():
            return {"ok": False, "voices": [], "fix": "setup",
                    "detail": "Premium voices aren't installed yet. Open Setup and press Install on Premium voices."}
        return {"ok": True, "voices": [], "narrator": "",
                "detail": "Premium voices are installed. The voice engine starts by itself when a line is spoken."}
    try:
        _voice_lists.pop(s.tts_url, None)
        voices = await server_voices(s)
    except VoiceError as e:
        return {"ok": False, "detail": str(e), "voices": [], "fix": "setup"}
    return {"ok": bool(voices), "voices": voices, "narrator": pick_narrator(voices, s.narrator_voice),
            "detail": f"Connected: {len(voices)} voices." if voices else "Connected, but the server lists no voices."}


# --------------------------------------------------------------------------- setup
LOOPBACK = {"127.0.0.1", "::1", "localhost", "testclient"}


def local_only(request: Request) -> None:
    """Installing and starting programs is only for someone sitting at this computer."""
    client = request.client.host if request.client else ""
    host = urlsplit("//" + request.headers.get("host", "")).hostname or ""
    if client not in LOOPBACK or host not in LOOPBACK | {"testserver"}:
        raise HTTPException(403, "Setup can only be used from the computer the game runs on.")
    # ...and only from the game's own page: another website open in the same browser mustn't be able to ask
    origin = urlsplit(request.headers.get("origin", "")).hostname
    if request.headers.get("sec-fetch-site", "same-origin") not in ("same-origin", "none") or (origin and origin not in LOOPBACK | {"testserver"}):
        raise HTTPException(403, "That request didn't come from the game's own page.")


class InstallRequest(BaseModel):
    parts: list[str] = Field(default_factory=lambda: list(CORE))
    dm_model: str = ""
    music: bool = False                         # with the art part: also fetch the model that composes music
    ambience: bool = False                      # ...and the one that records ambience


@app.get("/api/setup")
async def setup_status():
    return await manager.status()


@app.post("/api/setup/install")
async def setup_install(req: InstallRequest, request: Request):
    local_only(request)
    try:
        manager.begin([p for p in req.parts if p in ORDER], req.dm_model.strip(), {"music": req.music, "ambience": req.ambience})
    except SetupError as e:
        raise HTTPException(409, str(e))
    return await manager.status()


@app.post("/api/setup/cancel")
async def setup_cancel(request: Request):
    local_only(request)
    await manager.cancel()
    return await manager.status()


@app.post("/api/setup/{part}/{action}")
async def setup_control(part: str, action: str, request: Request):
    local_only(request)
    if part not in ORDER or action not in ("start", "stop"):
        raise HTTPException(404, "Not found.")
    if action == "stop":
        await manager.stop(part)
    elif not await manager.ensure(part):
        s = load_settings()
        detail = offline_help(part, s) if part != "dm" else (
            "Ollama didn't start. " + manager.why_not("dm")[-300:] if manager.managed("dm", s)
            else "The Dungeon Master is set to use your own model server; start it yourself.")
        raise HTTPException(502, detail)
    _voice_lists.clear()
    return await manager.status()


# --------------------------------------------------------------------------- static UI
@app.middleware("http")
async def same_origin(request: Request, call_next):
    """Refuse changes sent by other web sites open in the same browser."""
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        origin = request.headers.get("origin")
        if origin and urlsplit(origin).netloc != request.headers.get("host", ""):
            return JSONResponse({"error": "Cross-site request refused."}, status_code=403)
    return await call_next(request)


@app.middleware("http")
async def no_cache(request: Request, call_next):
    response = await call_next(request)
    if not request.url.path.startswith(("/api/", "/fonts/", "/media/")):
        response.headers["Cache-Control"] = "no-cache"
    return response


@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException):
    if exc.status_code >= 500:
        oplog.error("game", f"{request.method} {request.url.path} answered {exc.status_code}: {exc.detail}")
    return JSONResponse({"error": exc.detail}, status_code=exc.status_code)


@app.exception_handler(Exception)
async def unexpected(request: Request, exc: Exception):
    oplog.error("game", f"{request.method} {request.url.path} failed: {type(exc).__name__}: {exc}", {"traceback": "".join(traceback.format_exception(exc))})
    return JSONResponse({"error": f"Something went wrong: {type(exc).__name__}: {exc}"}, status_code=500)


# ---- Logs: what is running, what the game has been doing, and the helpers' own log files
@app.get("/api/logs")
async def logs(after: int = 0):
    rows = oplog.recent(after)
    return {"entries": rows, "last": rows[-1]["id"] if rows else after, "now": oplog.now()}


@app.get("/api/logs/detail/{n}")
async def log_detail(n: int):
    d = oplog.detail(n)
    if d is None:
        raise HTTPException(404, "The detail of that entry is no longer kept (only the newest are).")
    return d


@app.get("/api/logs/running")
async def logs_running():
    """Everything that is running for the game right now, and on what."""
    from ..services import premium, system
    s = load_settings()
    gpu = system.best_gpu()
    rows = [{"what": "The game", "state": "running", "where": "this computer",
             "detail": f"Party of One {__version__} (process {os.getpid()}), up {_ago(oplog.started)}. Saves, pictures and logs are in {data_dir()}."},
            {"what": "Graphics card", "state": "found" if gpu.get("vendor") else "none found", "where": "",
             "detail": gpu.get("label", "") + (f", {gpu['vram'] / 1024 ** 3:.0f} GB" if gpu.get("vram") else "")}]
    # the Dungeon Master's model
    if s.backend == "demo":
        rows.append({"what": "Dungeon Master", "state": "demo narrator", "where": "inside the game", "detail": "A scripted stand-in: no model is used."})
    else:
        where = await placement.reading(s)
        thinking = "thinks before its turns" if s.thinking else "asked not to think first"
        if not where.get("known"):
            rows.append({"what": "Dungeon Master", "state": "its own server", "where": s.base_url, "detail": f"{s.model or 'no model chosen'}; {thinking}. This server doesn't say what it has loaded."})
        elif not where.get("loaded"):
            rows.append({"what": "Dungeon Master", "state": "not loaded", "where": s.base_url, "detail": f"{s.model}; {thinking}. It loads when next needed."})
        else:
            rows.append({"what": "Dungeon Master", "state": "loaded", "where": "graphics card" if placement.on_card(where) else "partly on the processor (slow)",
                         "detail": f"{s.model}; {where.get('size', 0) / 1024 ** 3:.1f} GB, {where.get('percent', 0)}% of it on the graphics card; {thinking}."})
    up = dict(zip(ORDER, await asyncio.gather(*(manager.running(p, s) for p in ORDER))))
    def helper(part: str, what: str, more: str = "", where: str = "") -> dict:
        proc = manager.procs.get(part)
        ours = bool(proc and proc.alive())
        return {"what": what, "state": "running" if up.get(part) else "not running", "where": where if up.get(part) else "",
                "detail": ((f"started by the game (process {proc.proc.pid})" if ours else "not started by the game") + (f"; {more}" if more else "")) if up.get(part) else more,
                "log": proc.log_path.name if proc else ""}
    held = await placement.painter_held(s.comfy_url) if up.get("art") else None
    rows.append(helper("art", "Painter, composer and sound recorder (ComfyUI)", (f"holding {held / 1024 ** 3:.1f} GB of video memory" if held else "holding no video memory") if up.get("art") else
                       ("switched off in Settings" if not s.art_enabled else "starts when a picture is next wanted"), "graphics card"))
    rows.append(helper("voices", "Quick voices (Kokoro)", "" if up.get("voices") else ("voices are switched off" if not s.voice_enabled else ""), "processor"))
    if premium.installed():
        h = (await premium.health() or {}) if up.get("premium") else {}
        loaded = ", ".join({"design": "the voice inventor", "clone": "the speaker"}.get(m, m) for m in h.get("loaded", [])) or "no model loaded"
        rows.append(helper("premium", "Premium voices (Qwen3-TTS)", f"{loaded}; holding {h.get('held', 0) / 1024 ** 3:.1f} GB of video memory" if h else "starts when a line is next recorded",
                           "processor (slow)" if str(h.get("device", "")).startswith("cpu") else "graphics card"))
    if ears.installed():
        rows.append(helper("ears", "Speech-to-text (Whisper)", "" if up.get("ears") else "starts the first time Speak is pressed", "processor"))
    return {"rows": rows, "now": oplog.now()}


def _ago(t: float) -> str:
    secs = int(time.time() - t)
    return f"{secs // 3600} h {secs % 3600 // 60} min" if secs >= 3600 else f"{secs // 60} min" if secs >= 60 else f"{secs} s"


@app.get("/api/logs/files")
async def log_files():
    """The log files the game and its helpers write."""
    files = [{"name": p.name, "size": p.stat().st_size, "changed": p.stat().st_mtime}
             for p in sorted(logs_dir().glob("*")) if p.is_file() and p.suffix in (".log", ".1")]
    return {"folder": str(logs_dir()), "files": sorted(files, key=lambda f: -f["changed"])}


@app.get("/api/logs/file")
async def log_file(name: str, lines: int = 300):
    """The end of one log file. Only files in the logs folder can be read."""
    known = {p.name: p for p in logs_dir().glob("*") if p.is_file() and p.suffix in (".log", ".1")}
    path = known.get(name)
    if path is None:
        raise HTTPException(404, "There is no log file by that name.")
    lines = max(20, min(2000, lines))
    size = path.stat().st_size
    with open(path, "rb") as f:
        f.seek(max(0, size - lines * 400))
        text = f.read().decode("utf-8", "replace")
    tail = text.splitlines()[-lines:]
    return {"name": name, "size": size, "lines": len(tail), "text": "\n".join(tail)}


@app.get("/")
async def index():
    return FileResponse(WEB / "index.html")


app.mount("/", StaticFiles(directory=WEB), name="web")
