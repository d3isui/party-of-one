"""Music composed for the table by an open music model (ACE Music v1 Flash) running in ComfyUI.

One instrumental track is made for each kind of place and mood the story reaches, plus one for
fights. Tracks are composed once and kept in a library that every adventure shares, so the wait
is paid the first time only; the built-in sound plays until a track exists.

The workflow follows ComfyUI's own "ACE Music V1 Flash: Text to Music" template: the model writes
its own score from the caption, an empty lyric sheet makes it instrumental, and the result is
sampled in 15 steps and saved as an MP3.
"""
from __future__ import annotations

import json
import random
import re
import time
from pathlib import Path

from .. import oplog
from ..config import Settings
from ..paths import data_dir
from .images import ArtError, ComfyClient, run_sound, sound_decoder

CHECKPOINT = "ace_music_v1_flash_int8_convrot.safetensors"
NODE = "TextEncodeAceMusicFlash"
SECONDS = 100.0
TIMEOUT = 1500.0            # a first run loads seven gigabytes before it writes a note

MOODS = {
    "calm": "gentle and unhurried at a slow tempo, soft plucked lute and harp over warm sustained strings, peaceful",
    "merry": "a lively dance tune at a brisk tempo, fiddle and lute with hand drum and tambourine, cheerful, in a major key",
    "wonder": "spacious and luminous at a slow tempo, harp arpeggios, soft sustained strings and a solo wooden flute, a sense of awe",
    "tense": "low and uneasy, a slow pulse on a deep drum, tremolo strings and sparse dissonant notes, suspense that never resolves",
    "eerie": "dark and very slow, glassy bowed tones, distant bells and a low drone, unsettling and cold, almost no rhythm",
    "sombre": "slow and mournful in a minor key, a solo cello and a quiet low flute over soft strings, grief held in check",
    "battle": "fast and driving orchestral battle music, pounding war drums, an urgent low string ostinato and bold brass, dangerous and heroic",
}
PLACES = {
    "tavern": "a crowded medieval tavern", "town": "a busy market town", "forest": "a deep old forest",
    "plains": "the open road across wide fields", "mountain": "high cold mountains", "swamp": "a murky swamp",
    "sea": "a windswept coast", "river": "a quiet riverside", "ship": "a ship under sail",
    "cave": "caverns deep underground", "crypt": "an ancient crypt", "camp": "a campfire at night", "indoors": "a quiet old hall",
}


def key(ambience: str, mood: str) -> str:
    """Which track a scene calls for. A fight has its own, wherever it happens."""
    if mood == "battle":
        return "battle"
    return f"{ambience if ambience in PLACES else 'indoors'}-{mood if mood in MOODS else 'calm'}"


def split(k: str) -> tuple[str, str]:
    place, _, mood = k.partition("_")[0].rpartition("-")       # a key may end in a mark: "_" and six letters and digits
    return place, mood


def steered(k: str) -> bool:
    """Whether a track was composed to words of the player's own (its key carries their mark)."""
    return "_" in k


def describe(k: str) -> str:
    place, mood = split(k)
    what = "music for a fight" if mood == "battle" else f"{mood} music for {PLACES.get(place, 'this place')}"
    return what + (", to your direction" if steered(k) else "")


def caption(k: str, words: str = "") -> str:
    """What the model is asked for: the sound, in plain words. The player's own direction, when they have
    given one, goes in as written and takes the place of the game's usual limits on instruments."""
    place, mood = split(k)
    where = f" for {PLACES[place]}" if place in PLACES else ""
    words = " ".join((words or "").split()).rstrip(".")
    if words:
        return (f"Instrumental fantasy adventure soundtrack{where}: {MOODS.get(mood, MOODS['calm'])}. "
                f"{words[0].upper()}{words[1:]}. No sung words.")
    return (f"Instrumental fantasy adventure soundtrack{where}: {MOODS.get(mood, MOODS['calm'])}. "
            "Acoustic and orchestral instruments only. No vocals, no singing, no electronic drums or synthesizers.")


# The decoder works through a piece five seconds (128 latent frames) at a time whatever it is given, so
# only pieces smaller than that lower what it needs: 64 frames halves it, 32 quarters it. The overlap is
# half a piece, so the unsteady ends of each piece are faded under the steady middle of its neighbour.
PIECES = [(64, 32), (32, 16)]


def graph(text: str, seconds: float, seed: int, saver: str = "SaveAudioMP3", piece: tuple[int, int] | None = None) -> dict:
    """The workflow, in the form ComfyUI's API takes. ``piece``: decode in pieces of (size, overlap) latent frames."""
    if saver == "SaveAudioMP3":
        save = {"class_type": "SaveAudioMP3", "inputs": {"audio": ["6", 0], "filename_prefix": "partyofone/music", "quality": "V0"}}
    else:                                   # the newer node, whose format carries its quality as a nested choice
        save = {"class_type": "SaveAudioAdvanced", "inputs": {"audio": ["6", 0], "filename_prefix": "partyofone/music",
                                                               "format": "mp3", "format.quality": "V0"}}
    return {
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": CHECKPOINT}},
        "2": {"class_type": NODE, "inputs": {"clip": ["1", 1], "caption": text, "lyrics": "", "duration": float(seconds),
                                             "seed": seed, "use_abc": True}},
        "3": {"class_type": "EmptyAceMusicFlashLatentAudio", "inputs": {"seconds": ["2", 1], "batch_size": 1}},
        "4": {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["2", 0]}},
        "5": {"class_type": "KSampler", "inputs": {"model": ["1", 0], "seed": seed, "steps": 15, "cfg": 1.0, "sampler_name": "ab3",
                                                  "scheduler": "simple", "positive": ["2", 0], "negative": ["4", 0],
                                                  "latent_image": ["3", 0], "denoise": 1.0}},
        "6": sound_decoder(["5", 0], ["1", 2], piece),
        "7": save,
    }


# ---- the library: every track made so far, shared by all adventures
def library() -> Path:
    d = data_dir() / "music"
    d.mkdir(parents=True, exist_ok=True)
    return d


_NAME = re.compile(r"^([a-z]+(?:-[a-z]+)?(?:_[0-9a-f]{6})?)-(\d+)\.mp3$")


def tracks() -> dict[str, list[str]]:
    """File names in the library, by the kind of scene they are for."""
    out: dict[str, list[str]] = {}
    for f in sorted(library().glob("*.mp3")):
        m = _NAME.match(f.name)
        if m:
            out.setdefault(m.group(1), []).append(f.name)
    return out


def listing() -> list[dict]:
    rows = []
    for k, names in tracks().items():
        for name in names:
            try:
                meta = json.loads((library() / name).with_suffix(".json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                meta = {}
            rows.append({"key": k, "file": name, "url": f"/music/{name}", "what": describe(k), "made": meta.get("made", 0),
                         "words": meta.get("words", "")})
    return rows


def wanted(sound: dict) -> list[str]:
    """Tracks this scene would use that don't exist yet: its own first, then the one for a fight."""
    if not sound.get("music"):
        return []
    have = tracks()
    mark = sound.get("track", "").partition("_")[1:]            # ("_", "abc123") when the player has given the composer words
    fight = "battle" + "".join(mark)
    out = [k for k in (sound.get("track") or key(sound.get("ambience", ""), sound["music"]), fight) if k not in have]
    return list(dict.fromkeys(out))


def remove(name: str) -> bool:
    if not _NAME.match(name):
        return False
    f = library() / name
    found = f.is_file()
    f.unlink(missing_ok=True)
    f.with_suffix(".json").unlink(missing_ok=True)
    return found


def installed(s: Settings) -> bool:
    """Could music be composed, if it were switched on? (A ComfyUI of the player's own is taken on trust.)"""
    from ..services import comfy
    return comfy.music_ready() if comfy.is_local(s.comfy_url) else True


def available(s: Settings) -> bool:
    """Is composing switched on, and (for the ComfyUI the game runs) is the model there?"""
    from ..services import comfy
    return bool(s.music_enabled) and (comfy.music_ready() if comfy.is_local(s.comfy_url) else True)


async def compose(s: Settings, k: str, client: ComfyClient | None = None, words: str = "") -> Path:
    """Compose the track for one kind of scene and add it to the library. ``words``: the player's direction."""
    client = client or ComfyClient(s.comfy_url, timeout=TIMEOUT)
    if not await client.has_node(NODE):
        raise ArtError("This ComfyUI is too old to run ACE Music v1 Flash: it needs a build from 11 December 2026 or later. "
                       "Open Setup and press Add generated music again to update it.")
    if not await client.has_model("CheckpointLoaderSimple", "ckpt_name", CHECKPOINT):
        raise ArtError(f"The music model isn't in ComfyUI's checkpoints folder ({CHECKPOINT}). Open Setup and press Add generated music.")
    saver = "SaveAudioMP3" if await client.has_node("SaveAudioMP3") else "SaveAudioAdvanced"
    text = caption(k, words)
    seed = random.getrandbits(48)
    began = time.time()
    try:
        with oplog.doing("sound", f"Composing {describe(k)}"):
            audio = await run_sound(client, lambda piece: graph(text, SECONDS, seed, saver, piece), PIECES, "music")
    except ArtError as e:
        oplog.error("sound", f"Composing {describe(k)} failed: {e}", {"told": text, "model": "ACE Music v1 Flash"})
        raise
    oplog.record("sound", f"Composed {describe(k)} ({SECONDS} s of sound)", time.time() - began, {"told": text, "model": "ACE Music v1 Flash", "key": k})
    n = 1 + max([int(_NAME.match(x).group(2)) for x in tracks().get(k, [])], default=0)
    path = library() / f"{k}-{n}.mp3"
    path.write_bytes(audio)
    path.with_suffix(".json").write_text(json.dumps({"key": k, "caption": text, "words": words, "seconds": SECONDS, "made": time.time(),
                                                     "model": "ACE Music v1 Flash"}, indent=1), encoding="utf-8")
    return path
