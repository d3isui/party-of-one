"""Premium voices: who sounds like what, and getting the lines spoken.

With the premium engine every speaker has a voice of their own, kept as a short
sample. A character's voice is invented from how the story describes them the
first time they speak; the narrator's is invented from a description in
Settings, or taken from a recording the player supplied. Speaking a line means
cloning the kept voice, which needs the graphics card, so lines are made in a
batch after the Dungeon Master's turn: the language model steps off the card,
the voice engine speaks, and then gives the card back.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import io
import json
import os
import re
import time
import wave
from pathlib import Path
from typing import Awaitable, Callable

import httpx

from ..config import Settings
from ..media.speech import VoiceError
from .. import oplog
from ..paths import media_dir
from ..rules import character as C
from ..services import placement, premium
from ..services.qwen_tts_server import pieces as split_pieces
from .state import NPC, Campaign, Character

MODEL = "qwen3-tts"
NARRATOR = "narrator"
DEFAULT_NARRATOR = ("A warm, unhurried storyteller with a rich, low voice: clear and measured, a little weathered, "
                    "like someone reading aloud by a fire.")
PREVIEW = "Rain ticks on the shutters, and somewhere below the town a bell begins to ring. So. Where were we?"
READ_ALOUD = ("The road ran north through the pines, and by dusk we could see the lights of the inn. "
              "Nobody had told us about the bell, or what it meant when it rang twice.")
SCRIPT_MAX = 400      # characters: about as much as fits in the 30 seconds a recording may last
NOTE_MAX = 300        # characters of the player's own words about a voice
STOCK_LINE = "Well now. Sit down, and tell me what brings you all this way."     # said by someone with no lines yet
Emit = Callable[[dict], Awaitable[None]]


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")[:40] or "someone"


def find(c: Campaign | None, speaker: str) -> Character | NPC | None:
    """Who a name in the story belongs to. The story may write "Granny" for Granny Wren, or
    "Captain Ost" for Ost: a name counts when it matches exactly, or when one name's words are
    all in the other's and that picks out one person."""
    words = [w for w in slug(speaker).split("-") if w]
    if c is None or not (speaker or "").strip() or not words:
        return None
    people: list[Character | NPC] = [*c.party, *c.npcs]
    for p in people:
        if slug(p.name) == "-".join(words):
            return p
    hits = [p for p in people if set(words) <= set(slug(p.name).split("-")) or set(slug(p.name).split("-")) <= set(words)]
    return hits[0] if len(hits) == 1 else None


def name_of(c: Campaign | None, speaker: str) -> str:
    p = find(c, speaker)
    return p.name if p else (speaker or "").strip()


def voice_id(c: Campaign | None, speaker: str) -> str:
    """The kept voice for a speaker. The narrator's is shared by every adventure. One person has
    one voice, however the story writes their name."""
    return NARRATOR if not (speaker or "").strip() or c is None else f"{c.id}-{slug(name_of(c, speaker))}"


def story_note(c: Campaign, speaker: str) -> str:
    """What the story itself says about how someone sounds."""
    p = find(c, speaker)
    if isinstance(p, NPC):
        return p.voice.strip()
    if isinstance(p, Character):
        return (p.persona.voice or p.persona.speech or "").strip()
    return ""


def player_note(c: Campaign, speaker: str) -> str:
    """How the player has said someone should sound, if they have."""
    return (c.voice_notes.get(slug(name_of(c, speaker))) or "").strip()


def describe(c: Campaign | None, s: Settings, speaker: str) -> str:
    """The words a speaker's voice is made from: the player's, if they have given any, or else how
    the story describes the voice; then who the speaker is."""
    speaker = (speaker or "").strip()
    if not speaker or c is None:
        return (s.narrator_style or DEFAULT_NARRATOR).strip()[:500]
    p = find(c, speaker)
    how = " ".join((player_note(c, speaker) or story_note(c, speaker)).split()).rstrip(". ")
    if isinstance(p, NPC):
        who = f"{p.name}, {p.role or 'someone the party met'}" + (f": {p.description}" if p.description else "")
        fit = "Make it fit that person's age, build and manner"
    elif isinstance(p, Character):
        who = f"{p.name}, a {p.race_label.split(' (')[0].lower()} {p.class_name.lower()}" + \
            (f": {p.persona.appearance}" if p.persona.appearance else "")
        fit = "Make it fit that adventurer"
        hint = C.voice_hint(p.persona)
        if hint and not player_note(c, speaker):          # the player's own words about a voice come first, unqualified
            how = f"{hint[0].upper()}{hint[1:]}. {how}" if how else f"{hint[0].upper()}{hint[1:]}"
    elif how:
        return f"{how}. This is the voice of {speaker}, a character in a fantasy adventure."[:500]
    else:
        return f"A distinctive voice for {speaker}, a character in a fantasy adventure."
    text = f"{how}. This is the voice of {who}" if how else f"The voice of {who}. {fit}"
    return " ".join(text.split())[:500].rstrip(". ") + "."


def last_line(c: Campaign, speaker: str) -> str:
    """The latest thing someone said in the story, so a voice can be heard on their own words."""
    vid = voice_id(c, speaker)
    for e in reversed(c.log[-300:]):
        found = ""
        if e.role == "companion" and voice_id(c, e.name) == vid:
            found = re.sub(r'["“”]', "", e.text)
        elif e.role == "dm":
            for raw in reversed(e.text.splitlines()):
                m = _SPEECH.match(raw.strip())
                if m and voice_id(c, m.group(1)) == vid:
                    found = m.group(2).strip('"“”')
                    break
        found = " ".join(found.split())
        if found:
            if len(found) > 220:                       # a sentence or two is enough to judge a voice by
                cut = max(found.rfind(mark, 0, 220) for mark in ".!?")
                found = found[:cut + 1] if cut > 40 else found[:220]
            return found
    return ""


_SPEECH = re.compile(r"""^\**([A-Z][\w'’. -]{0,38}?)\**\s*(?:\([^)]{0,40}\))?\s*:\**\s*(["“].+)$""")   # Name: "line", as the page reads it


# --------------------------------------------------------------------------- kept voices (files)
def _files(vid: str) -> tuple[Path, Path]:
    d = premium.voices_dir()
    return d / f"{vid}.wav", d / f"{vid}.json"


def profile(vid: str) -> dict | None:
    wav, meta = _files(vid)
    if not wav.is_file():
        return None
    try:
        return json.loads(meta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def version(vid: str) -> str:
    """Changes whenever the voice does, so old recordings in another voice aren't reused."""
    wav, _ = _files(vid)
    try:
        st = wav.stat()
        return f"{st.st_mtime_ns}-{st.st_size}"
    except OSError:
        return "0"


# ---- the voice before: one step back is kept whenever a voice is made again
def _before(vid: str) -> tuple[Path, Path, Path]:
    d = premium.voices_dir() / "previous"
    return d / f"{vid}.wav", d / f"{vid}.json", d / f"{vid}.note"


def can_undo(vid: str) -> bool:
    return _before(vid)[0].is_file()


def _set_aside(vid: str, note: str) -> None:
    """Move the current voice to the 'previous' shelf, with the player's words that went with it.
    Moving keeps the file's date, so if it comes back its old recordings are found again."""
    wav, meta = _files(vid)
    old_wav, old_meta, old_note = _before(vid)
    old_wav.parent.mkdir(parents=True, exist_ok=True)
    os.replace(wav, old_wav)
    if meta.is_file():
        os.replace(meta, old_meta)
    else:
        old_meta.unlink(missing_ok=True)
    old_note.write_text(note, encoding="utf-8")


def _bring_back(vid: str) -> str:
    """Put the previous voice back in use. Returns the player's words that went with it."""
    wav, meta = _files(vid)
    old_wav, old_meta, old_note = _before(vid)
    os.replace(old_wav, wav)
    if old_meta.is_file():
        os.replace(old_meta, meta)
    else:
        meta.unlink(missing_ok=True)
    try:
        note = old_note.read_text(encoding="utf-8")
    except OSError:
        note = ""
    old_note.unlink(missing_ok=True)
    return note


def wav_seconds(data: bytes) -> float:
    try:
        with wave.open(io.BytesIO(data)) as w:
            return w.getnframes() / float(w.getframerate() or 1)
    except (wave.Error, EOFError, ValueError):
        return 0.0


def save_sample(vid: str, audio: bytes, transcript: str = "") -> dict:
    """Keep a recording as a voice. Raises VoiceError if it can't be used."""
    seconds = wav_seconds(audio)
    if seconds <= 0:
        raise VoiceError("That isn't a WAV recording the voice engine can read.")
    if not 3 <= seconds <= 45:
        raise VoiceError(f"The sample is {seconds:.0f} seconds long. Between 3 and 45 seconds works; about 10 is ideal.")
    wav, meta = _files(vid)
    wav.write_bytes(audio)
    data = {"kind": "clone", "text": " ".join((transcript or "").split())[:600], "seconds": round(seconds, 1)}
    meta.write_text(json.dumps(data, indent=1), encoding="utf-8")
    return data


def forget(vid: str) -> None:
    for f in (*_files(vid), *_before(vid)):
        f.unlink(missing_ok=True)


def needs_design(vid: str, description: str) -> bool:
    """A voice has to be invented when there is none yet, or (for the narrator) when the
    description in Settings no longer matches the one it was made from. A recording is never replaced."""
    p = profile(vid)
    if p is None:
        return True
    if p.get("kind") == "clone":
        return False
    return vid == NARRATOR and (p.get("description") or "") != description


def read_aloud(s: Settings) -> str:
    """What the player reads when recording a sample for the narrator: their own passage, or the usual one."""
    return " ".join((s.narrator_script or "").split())[:SCRIPT_MAX] or READ_ALOUD


def narrator_status(s: Settings) -> dict:
    p = profile(NARRATOR)
    passage = read_aloud(s)
    return {"kind": (p or {}).get("kind", "none"), "seconds": (p or {}).get("seconds"),
            "description": s.narrator_style or DEFAULT_NARRATOR, "default_description": DEFAULT_NARRATOR,
            "read_aloud": passage, "default_read_aloud": READ_ALOUD, "own_read_aloud": passage != READ_ALOUD,
            "read_aloud_max": SCRIPT_MAX, "installed": premium.installed()}


def speech_file(folder: Path, model: str, voice: str, speed: float, text: str) -> tuple[Path | None, str]:
    """The cached recording of a line, if there is one, and the name to cache it under."""
    digest = hashlib.sha1(f"{model}|{voice}|{speed}|{text}".encode("utf-8")).hexdigest()[:20]
    return next(iter(sorted(folder.glob(f"speech-{digest}.*"))), None), f"speech-{digest}"


# --------------------------------------------------------------------------- speaking
async def _post(path: str, body: dict | None, timeout: float = 300.0) -> httpx.Response:
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=6)) as http:
            return await http.post(premium.URL + path, json=body or {})
    except httpx.HTTPError as e:
        raise VoiceError(f"The voice engine stopped answering ({type(e).__name__}). Open Setup to see why.") from e


def _why(r: httpx.Response) -> str:
    try:
        return str((r.json() or {}).get("error") or r.status_code)
    except ValueError:
        return str(r.status_code)


# ---- where the time of the last recording went, for the player and for the log
last_timing: dict = {}
_warming: set = set()
_told_slow = False
CHUNK_PIECES, CHUNK_CHARS = 8, 1500        # how much is recorded in one go: one batch on the card


def timing_text(t: dict) -> str:
    """'Voices took 41 s for 12 s of speech: clearing the card 3 s, …' from a timing record."""
    if not t:
        return ""
    parts = [(t.get("card", 0), "clearing the graphics card"), (t.get("engine", 0), "waking the voice engine"),
             (t.get("load", 0), "loading the voice models"), (t.get("design", 0), "making new voices"),
             (t.get("speak", 0), "speaking")]
    said = ", ".join(f"{name} {secs:.0f} s" for secs, name in parts if secs >= 0.5)
    where = "on the processor" if str(t.get("device", "")).startswith("cpu") else "on the graphics card"
    return (f"Voices took {t.get('total', 0):.0f} s for {t.get('audio', 0):.0f} s of speech, {where}"
            + (f": {said}" if said else "") + ".")


def _log_timing(t: dict) -> None:
    try:
        from ..paths import data_dir
        d = data_dir() / "logs"
        d.mkdir(parents=True, exist_ok=True)
        with open(d / "voices-timing.log", "a", encoding="utf-8") as f:
            f.write(json.dumps({"at": time.strftime("%Y-%m-%d %H:%M:%S"), **t}) + "\n")
    except OSError:
        pass


async def _warm_dm(s: Settings) -> None:
    """Once the voices have let go of the card, put the Dungeon Master's model back on it straight away,
    so the wait happens while the player is listening and not when they next speak."""
    try:
        now = await placement.reading(s)
        if now.get("known") and not now.get("loaded"):
            await placement.load_dm(s)
    except Exception:
        pass


def _chunks(lines: list[dict]) -> list[list[dict]]:
    """Lines in reading order, a batch's worth at a time, so the first ones can play while the rest are made."""
    out, cur, n, chars = [], [], 0, 0
    for line in lines:
        k = max(1, len(split_pieces(line["text"])))
        if cur and (n + k > CHUNK_PIECES or chars + len(line["text"]) > CHUNK_CHARS):
            out.append(cur)
            cur, n, chars = [], 0, 0
        cur.append(line)
        n, chars = n + k, chars + len(line["text"])
    return out + ([cur] if cur else [])


async def synthesize(s: Settings, lines: list[dict], emit: Emit | None = None) -> None:
    """Make recordings. Each line: {voice, description, who, text, path (without extension), index}.
    Lines whose recording already exists are skipped. New voices are made together, then the lines are
    recorded a batch at a time, in reading order. The card is handed over, and handed back."""
    global last_timing, _told_slow

    async def tell(ev: dict) -> None:
        if emit:
            await emit(ev)

    def recorded(path: Path) -> bool:
        return next(iter(sorted(path.parent.glob(path.name + ".*"))), None) is not None

    todo = [line for line in lines if not recorded(line["path"]) or needs_design(line["voice"], line["description"])]
    if not todo:
        for line in lines:
            await tell({"type": "spoken", "index": line.get("index", 0)})
        return
    if not premium.installed():
        raise VoiceError("Premium voices aren't installed yet. Open Setup to add them, or switch Voices to the quick engine in Settings.")
    from ..services import manager
    began = time.time()
    clock: dict = {"card": 0.0, "engine": 0.0, "load": 0.0, "design": 0.0, "speak": 0.0, "audio": 0.0, "pieces": 0, "device": ""}

    def add(t: dict) -> None:
        for k in ("load", "design", "speak", "audio"):
            clock[k] = round(clock[k] + float(t.get(k) or 0), 2)
        clock["pieces"] += int(t.get("pieces") or 0)
        clock["device"] = t.get("device") or clock["device"]

    try:
        await tell({"type": "status", "text": "Clearing the GPU for the voices…"})
        t = time.time()
        await placement.unload_dm(s)
        clock["card"] = round(time.time() - t, 2)
        await tell({"type": "status", "text": "Waking the voice engine…"})
        t = time.time()
        if not await manager.ensure("premium"):
            raise VoiceError("The voice engine didn't start. " + manager.why_not("premium")[-300:])
        clock["engine"] = round(time.time() - t, 2)
        health = await premium.health() or {}
        clock["device"] = health.get("device", "")
        premium.note_device(clock["device"])
        if str(clock["device"]).startswith("cpu") and not _told_slow and premium.wants_card():
            _told_slow = True
            await tell({"type": "notice", "text": "The voice engine is running on the processor, not the graphics card, so every "
                                                  "line will take minutes. Open Setup and press Repair on Premium voices."})

        # new voices, all in one go
        new: dict[str, dict] = {}
        for line in lines:
            if line["voice"] not in new and needs_design(line["voice"], line["description"]):
                new[line["voice"]] = line
        if new:
            names = [x["who"] for x in new.values()]
            await tell({"type": "status", "text": "Finding a voice for " + (", ".join(names[:-1]) + " and " + names[-1] if len(names) > 1 else names[0]) + "…"})
            r = await _post("/v1/voices/design", {"voices": [{"id": vid, "description": x["description"]} for vid, x in new.items()]}, timeout=900)
            if r.status_code != 200:
                raise VoiceError(f"The voice engine couldn't make a voice for {names[0]}: {_why(r)}")
            add((r.json() or {}).get("timing") or {})

        # the lines: a new voice means a new recording, so look again under each voice's current version
        want = []
        for line in lines:
            path = line["path"] if line["voice"] not in new else line["remake"](version(line["voice"]))
            want.append((line, path))
        pending = [(line, path) for line, path in want if not recorded(path)]
        groups = _chunks([line for line, _ in pending])
        where = {id(line): path for line, path in pending}
        done: set[int] = set()
        upto = 0                                                   # lines before this one have been announced

        async def announce() -> None:
            nonlocal upto
            while upto < len(want) and (id(want[upto][0]) in done or id(want[upto][0]) not in where):
                await tell({"type": "spoken", "index": want[upto][0].get("index", 0)})
                upto += 1

        await announce()
        for group in groups:
            who = list(dict.fromkeys(line["who"] for line in group))
            await tell({"type": "status", "text": "Recording " + (", ".join(who[:-1]) + " and " + who[-1] if len(who) > 1 else who[0]) + "…"})
            r = await _post("/v1/audio/speech/batch", {"lines": [{"text": line["text"], "voice": line["voice"]} for line in group]}, timeout=900)
            if r.status_code != 200:
                raise VoiceError(f"The voice engine couldn't speak that line: {_why(r)}")
            body = r.json() or {}
            sounds = body.get("audio") or []
            if len(sounds) != len(group):
                raise VoiceError("The voice engine answered with the wrong number of recordings.")
            for line, sound in zip(group, sounds):
                where[id(line)].with_suffix(".wav").write_bytes(base64.b64decode(sound))
                done.add(id(line))
            add(body.get("timing") or {})
            await announce()
    finally:
        released = await placement.release_voices()
        if clock["pieces"] or clock["design"] or clock["load"]:
            clock["total"] = round(time.time() - began, 1)
            last_timing = dict(clock)
            _log_timing(last_timing)
            oplog.record("voice", timing_text(last_timing), clock["total"], dict(last_timing))
            await tell({"type": "voice_timing", "text": timing_text(last_timing), **last_timing})
        if released == "stuck":
            await tell({"type": "notice", "text": "The voice engine is still holding video memory. If the Dungeon Master "
                                                  "turns slow, stop Premium voices in Setup."})
        elif s.backend != "demo":
            task = asyncio.get_running_loop().create_task(_warm_dm(s))
            _warming.add(task)
            task.add_done_callback(_warming.discard)


def lines_for(c: Campaign, s: Settings, segments: list[dict]) -> list[dict]:
    """Turn what the browser wants read ({speaker, text} pieces) into recordings to make."""
    folder = media_dir(c.id)
    out = []
    for i, seg in enumerate(segments):
        speaker, text = str(seg.get("speaker") or "").strip(), " ".join(str(seg.get("text") or "").split())
        if not text:
            continue
        vid = voice_id(c, speaker)

        def path_for(ver: str, vid=vid, text=text) -> Path:
            return folder / speech_file(folder, MODEL, f"{vid}@{ver}", 1.0, text)[1]

        out.append({"index": i, "voice": vid, "description": describe(c, s, speaker), "who": speaker or "the narrator",
                    "text": text[:1200], "path": path_for(version(vid)), "remake": path_for})
    return out


async def speak_premium(c: Campaign, s: Settings, segments: list[dict], emit: Emit | None = None) -> None:
    await synthesize(s, lines_for(c, s, segments), emit)


def premium_recording(c: Campaign, speaker: str, text: str) -> Path | None:
    folder = media_dir(c.id)
    vid = voice_id(c, speaker)
    return speech_file(folder, MODEL, f"{vid}@{version(vid)}", 1.0, " ".join(text.split()))[0]


async def preview_narrator(s: Settings) -> Path:
    """A test line in the narrator's voice (making the voice first if need be)."""
    d = premium.voices_dir() / "previews"
    d.mkdir(exist_ok=True)
    desc = describe(None, s, "")

    def path_for(ver: str) -> Path:
        return d / f"preview-{hashlib.sha1(f'{ver}|{PREVIEW}'.encode()).hexdigest()[:12]}"

    await synthesize(s, [{"index": 0, "voice": NARRATOR, "description": desc, "who": "the narrator", "text": PREVIEW,
                          "path": path_for(version(NARRATOR)), "remake": path_for}])
    return path_for(version(NARRATOR)).with_suffix(".wav")


# --------------------------------------------------------------------------- the player's say in a voice
def cast(c: Campaign, s: Settings) -> list[dict]:
    """Everyone who can speak, and the words their voice is (or would be) made from."""
    people = [(ch.name, "party", ch.kind == "pc", f"{ch.race_label.split(' (')[0]} {ch.class_name}") for ch in c.party]
    people += [(n.name, "npc", False, n.role) for n in c.npcs if n.met]
    out = []
    for name, kind, you, role in people:
        vid = voice_id(c, name)
        p = profile(vid)
        out.append({"speaker": name, "kind": kind, "you": you, "role": role, "made": p is not None,
                    "note": player_note(c, name), "story": story_note(c, name),
                    "made_from": (p or {}).get("description", ""), "can_undo": can_undo(vid)})
    return out


def set_note(c: Campaign, speaker: str, note: str) -> None:
    key = slug(name_of(c, speaker))
    note = " ".join((note or "").split())
    if note:
        c.voice_notes[key] = note
    else:
        c.voice_notes.pop(key, None)


async def hear(c: Campaign, s: Settings, speaker: str, text: str = "") -> Path:
    """A line in someone's voice: their latest in the story unless one is given. Makes the voice if there is none."""
    text = " ".join((text or "").split()) or last_line(c, speaker) or STOCK_LINE
    await speak_premium(c, s, [{"speaker": speaker, "text": text}])
    path = premium_recording(c, speaker, text)
    if path is None:
        raise VoiceError("The voice engine made no recording for that line.")
    return path


async def remake(c: Campaign, s: Settings, speaker: str, note_before: str = "", text: str = "") -> Path:
    """Make someone's voice again from how it is described now, keeping the one before to go back to.
    Returns a recording of a line in the new voice. If no new voice gets made, the old one stays in use."""
    vid = voice_id(c, speaker)
    had = profile(vid) is not None
    shelf = _before(vid)
    hold = [f.with_name(f.name + ".hold") for f in shelf]      # what is on the shelf now, until this has worked
    if had:
        for f, h in zip(shelf, hold):
            if f.is_file():
                os.replace(f, h)
        _set_aside(vid, note_before)
    try:
        return await hear(c, s, speaker, text)
    except BaseException:
        if had and profile(vid) is None:                       # no new voice came of it: everything back as it was
            _bring_back(vid)
            for f, h in zip(shelf, hold):
                if h.is_file():
                    os.replace(h, f)
        raise
    finally:
        for h in hold:
            h.unlink(missing_ok=True)


def undo(c: Campaign, speaker: str) -> None:
    """Swap the voice in use with the one before it, words and all. Doing it twice comes back."""
    vid = voice_id(c, speaker)
    if not can_undo(vid) or profile(vid) is None:
        raise VoiceError("There is no earlier voice to go back to.")
    wav, meta = _files(vid)
    hold = [wav.with_suffix(".wav.swap"), meta.with_suffix(".json.swap")]
    os.replace(wav, hold[0])
    if meta.is_file():
        os.replace(meta, hold[1])
    was = player_note(c, speaker)
    set_note(c, speaker, _bring_back(vid))
    old_wav, old_meta, old_note = _before(vid)
    os.replace(hold[0], old_wav)
    if hold[1].is_file():
        os.replace(hold[1], old_meta)
    old_note.write_text(was, encoding="utf-8")
