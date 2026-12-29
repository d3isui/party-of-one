"""Ambience recorded for the table by an open sound model (Stable Audio Open 1.0) running in ComfyUI.

A loop of about 47 seconds is made for each kind of place the story reaches (with a night version
where night sounds different) and for each kind of weather, once, and kept in a library that every
adventure shares. The built-in ambience plays until a loop exists. It is an optional extra.

The workflow is ComfyUI's own "Stable Audio 1.0: Text to Audio" template.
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

CHECKPOINT = "stable-audio-open-1.0.safetensors"
ENCODER = "t5-base.safetensors"
SECONDS = 47.0
TIMEOUT = 1500.0
AVOID = "music, melody, singing, speech, narration, low quality"
TAIL = ", field recording, ambient sound, no music"

SOUNDS = {
    "tavern": "Interior of a busy medieval tavern, a crowd talking and laughing, mugs clinking, a fireplace crackling, wooden room",
    "town": "A medieval market square by day, crowd chatter, footsteps on cobblestones, a cart rolling past, a distant bell",
    "town-night": "A quiet town street at night, a dog barking far off, light wind, crickets, an occasional footstep",
    "forest": "A deep forest in the daytime, birdsong, leaves rustling in a light breeze",
    "forest-night": "A forest at night, crickets, an owl hooting far off, gentle wind in the trees",
    "plains": "Open grassland on a breezy day, wind through tall grass, a few distant birds",
    "plains-night": "Open fields at night, crickets and a soft wind",
    "mountain": "A high mountain pass, strong cold wind gusting over bare rock",
    "swamp": "A swamp at dusk, frogs croaking, insects buzzing, slow water bubbling",
    "sea": "Ocean waves breaking on a rocky shore, seagulls, a steady wind",
    "river": "A gentle stream flowing over stones, water babbling, a few birds",
    "ship": "The deck of a wooden sailing ship at sea, timbers creaking, waves against the hull, wind in the rigging",
    "cave": "Inside a large cave, water dripping with long echoes, a faint low wind",
    "crypt": "An ancient stone crypt, deep silence, a low airy drone, a distant drip, a faint eerie draught",
    "camp": "A campfire crackling outdoors at night, crickets, a soft breeze",
    "indoors": "A quiet old stone hall, room tone, a small fire crackling, an occasional creak of wood",
    "rain": "Steady rain falling outdoors, no thunder",
    "storm": "A heavy thunderstorm, pouring rain, gusting wind, rolling thunder",
    "wind": "Strong wind howling and gusting",
    "snow": "A soft cold wind over deep snow, muffled and quiet",
}
WEATHER = ("rain", "storm", "wind", "snow")


def keys(sound: dict) -> list[str]:
    """The loops a scene calls for: its place (by night, if night sounds different there), then its weather."""
    place = sound.get("ambience") or ""
    mark = "".join((sound.get("loop") or "").partition("_")[1:])     # "_abc123" when the player has said how this place sounds
    out = []
    if place in SOUNDS:
        out.append(f"{place}{mark}-night" if sound.get("night") and f"{place}-night" in SOUNDS else f"{place}{mark}")
    if sound.get("weather") in WEATHER:
        out.append(sound["weather"])
    return out


def plain(k: str) -> str:
    """A key without the player's mark: 'tavern_abc123-night' is a kind of 'tavern-night'."""
    return re.sub(r"_[0-9a-f]{6}", "", k)


def describe(k: str) -> str:
    base = plain(k)
    what = "the sound of " + SOUNDS.get(base, base).split(",")[0].lower().replace("interior of ", "").replace("inside ", "").replace("the deck of ", "")
    return what + (", to your direction" if base != k else "")


def prompt(k: str, words: str = "") -> str:
    """What the model is asked for. The player's words about the place come first."""
    words = " ".join((words or "").split()).rstrip(".")
    return (f"{words[0].upper()}{words[1:]}. " if words and plain(k) != k else "") + SOUNDS[plain(k)] + TAIL


PIECES = [(256, 32), (128, 32)]      # in latent frames, about 21 to a second: twelve seconds at a time, then six


def graph(text: str, seconds: float, seed: int, saver: str = "SaveAudioMP3", piece: tuple[int, int] | None = None) -> dict:
    """The workflow, in the form ComfyUI's API takes. ``piece``: decode in pieces of (size, overlap) latent frames."""
    if saver == "SaveAudioMP3":
        save = {"class_type": "SaveAudioMP3", "inputs": {"audio": ["7", 0], "filename_prefix": "partyofone/ambience", "quality": "V0"}}
    else:
        save = {"class_type": "SaveAudioAdvanced", "inputs": {"audio": ["7", 0], "filename_prefix": "partyofone/ambience",
                                                               "format": "mp3", "format.quality": "V0"}}
    return {
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": CHECKPOINT}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": ENCODER, "type": "stable_audio", "device": "default"}},
        "3": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": text}},
        "4": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": AVOID}},
        "5": {"class_type": "EmptyLatentAudio", "inputs": {"seconds": float(seconds), "batch_size": 1}},
        "6": {"class_type": "KSampler", "inputs": {"model": ["1", 0], "seed": seed, "steps": 50, "cfg": 4.98, "sampler_name": "dpmpp_3m_sde_gpu",
                                                  "scheduler": "exponential", "positive": ["3", 0], "negative": ["4", 0],
                                                  "latent_image": ["5", 0], "denoise": 1.0}},
        "7": sound_decoder(["6", 0], ["1", 2], piece),
        "8": save,
    }


def library() -> Path:
    d = data_dir() / "ambience"
    d.mkdir(parents=True, exist_ok=True)
    return d


_NAME = re.compile(r"^([a-z]+(?:_[0-9a-f]{6})?(?:-night)?)-(\d+)\.mp3$")


def tracks() -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for f in sorted(library().glob("*.mp3")):
        m = _NAME.match(f.name)
        if m and plain(m.group(1)) in SOUNDS:
            out.setdefault(m.group(1), []).append(f.name)
    return out


def listing() -> list[dict]:
    return [{"key": k, "file": name, "url": f"/ambience/{name}", "what": describe(k), "kind": "ambience"} for k, names in tracks().items() for name in names]


def wanted(sound: dict) -> list[str]:
    have = tracks()
    return [k for k in keys(sound) if k not in have]


def remove(name: str) -> bool:
    f = library() / name
    if not _NAME.match(name) or not f.is_file():
        return False
    f.unlink()
    f.with_suffix(".json").unlink(missing_ok=True)
    return True


def installed(s: Settings) -> bool:
    from ..services import comfy
    return comfy.ambience_ready() if comfy.is_local(s.comfy_url) else True


def available(s: Settings) -> bool:
    return bool(s.ambience_enabled) and installed(s)


async def compose(s: Settings, k: str, client: ComfyClient | None = None, words: str = "") -> Path:
    """Record the loop for one kind of place or weather and add it to the library. ``words``: the player's direction."""
    client = client or ComfyClient(s.comfy_url, timeout=TIMEOUT)
    if not await client.has_model("CheckpointLoaderSimple", "ckpt_name", CHECKPOINT):
        raise ArtError(f"The sound model isn't in ComfyUI's checkpoints folder ({CHECKPOINT}). Open Setup and press Add generated ambience.")
    saver = "SaveAudioMP3" if await client.has_node("SaveAudioMP3") else "SaveAudioAdvanced"
    text = prompt(k, words)
    seed = random.getrandbits(48)
    began = time.time()
    try:
        with oplog.doing("sound", f"Recording {describe(k)}"):
            audio = await run_sound(client, lambda piece: graph(text, SECONDS, seed, saver, piece), PIECES, "ambience")
    except ArtError as e:
        oplog.error("sound", f"Recording {describe(k)} failed: {e}", {"told": text, "model": "Stable Audio Open"})
        raise
    oplog.record("sound", f"Recorded {describe(k)} ({SECONDS} s of sound)", time.time() - began, {"told": text, "model": "Stable Audio Open", "key": k})
    n = 1 + max([int(_NAME.match(x).group(2)) for x in tracks().get(k, [])], default=0)
    path = library() / f"{k}-{n}.mp3"
    path.write_bytes(audio)
    path.with_suffix(".json").write_text(json.dumps({"key": k, "prompt": text, "seconds": SECONDS, "made": time.time(),
                                                     "model": "Stable Audio Open 1.0"}, indent=1), encoding="utf-8")
    return path
