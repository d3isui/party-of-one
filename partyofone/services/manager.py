"""One place that knows what is installed, what is running, and how to fix either.

Three parts make up the full table:
  dm      the Dungeon Master's language model, run by Ollama
  art     ComfyUI with Z-Image Turbo, for scenes, portraits and battle maps
  voices  Kokoro, for reading the story aloud

Setup installs them into the game's data folder; the game then starts the ones
it installed when it opens and stops them when it closes.
"""
from __future__ import annotations

import asyncio
import atexit
import logging
import re

from ..config import Settings, load_settings, save_settings
from ..paths import data_dir
from . import comfy, ears, ollama, premium, system, voices
from .core import Managed, Reporter, SetupError, wait_until

log = logging.getLogger("partyofone.services")
ORDER = ("voices", "dm", "art", "premium", "ears")   # smallest download first; premium voices are an optional extra
OPTIONAL = ("premium", "ears")
CORE = tuple(p for p in ORDER if p not in OPTIONAL)
TITLES = {"dm": "Dungeon Master", "art": "Art and maps", "voices": "Voices", "premium": "Premium voices", "ears": "Speaking your turn"}
MODEL_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/:-]{0,119}$")


class Manager:
    def __init__(self) -> None:
        self.extras: dict = {}
        self.procs: dict[str, Managed] = {}
        self.reports = {p: Reporter(p) for p in ORDER}
        self.task: asyncio.Task | None = None
        self.queue: list[str] = []
        self._locks = {p: asyncio.Lock() for p in ORDER}
        atexit.register(self.stop_all)

    # ------------------------------------------------------------------ what is there
    @staticmethod
    def managed(part: str, s: Settings) -> bool:
        """Is this part ours to run (its address is the local default), or the player's own server?"""
        if part == "dm":
            return ollama.is_local(s.base_url)
        if part == "art":
            return comfy.is_local(s.comfy_url)
        if part in ("premium", "ears"):
            return True
        return voices.is_local(s.tts_url)

    @staticmethod
    async def running(part: str, s: Settings) -> bool:
        if part == "dm":
            return await ollama.running()
        if part == "art":
            return await comfy.running(s.comfy_url)
        if part == "premium":
            return await premium.running()
        if part == "ears":
            return await ears.running()
        return await voices.running(s.tts_url)

    def busy(self) -> bool:
        return self.task is not None and not self.task.done()

    async def status(self) -> dict:
        s = load_settings()
        gpu = system.best_gpu()
        tools = system.tools()
        up = dict(zip(ORDER, await asyncio.gather(*(self.running(p, s) for p in ORDER))))
        have = await ollama.tags() if up["dm"] else []
        dm_ready = bool(s.model) and ollama.has(s.model, have)
        need_git_uv = [t for t in ("uv", "git") if not tools[t]]
        from . import placement
        where = await placement.reading(s) if up["dm"] else {"known": False}
        parts = {
            "dm": {
                "gpu": {**where, "ok": placement.on_card(where),
                        "detail": placement.describe(where) if where.get("known") and where.get("loaded") else ""},
                "installed": dm_ready if up["dm"] else bool(s.model and tools["ollama"]),
                "enabled": s.backend != "demo",
                "detail": ("The demo narrator is on (no AI model)." if s.backend == "demo"
                           else f"Using your own model server at {s.base_url}" if not ollama.is_local(s.base_url)
                           else (s.dm_base or s.model) if dm_ready
                           else f"Ollama doesn't have '{s.model}' yet." if up["dm"] and s.model
                           else "Ollama is running, but no model is chosen yet." if up["dm"]
                           else "Ollama is installed but not running." if tools["ollama"] else ""),
                "model": s.dm_base or s.model,
                "suggestions": system.dm_suggestions(gpu["vram"]),
                "blocked": "" if (tools["ollama"] or up["dm"]) else "Ollama isn't installed.",
                "size": "about 18 GB" if gpu["vram"] >= 22 * system.GB else "5 to 9 GB",
                "blurb": "The language model that tells the story and runs the world.",
                "models": have,
            },
            "art": {
                "installed": comfy.installed(), "enabled": s.art_enabled,
                "detail": "Z-Image Turbo in ComfyUI" + (", with the scene painter" if comfy.scene_ready() else "")
                          + (", and a composer for the music" if comfy.music_ready() else ""),
                "scene": comfy.scene_ready(), "music": comfy.music_ready(), "music_size": comfy.MUSIC_SIZE,
                "ambience": comfy.ambience_ready(), "ambience_size": comfy.AMBIENCE_SIZE,
                "blocked": ("Needs an AMD or NVIDIA graphics card." if gpu["vendor"] not in ("amd", "nvidia")
                            else f"Needs {' and '.join(need_git_uv)}." if need_git_uv else ""),
                "size": comfy.SIZE,
                "blurb": "Paints each new place, face, monster and battle map.",
            },
            "voices": {
                "installed": voices.installed(), "enabled": s.voice_enabled,
                "detail": "Kokoro, on the processor",
                "blocked": "Needs uv." if not tools["uv"] else "",
                "size": voices.SIZE,
                "blurb": "Reads the story aloud, with a different voice for each character.",
            },
            "premium": {
                "installed": premium.installed(), "enabled": s.voice_engine == "premium", "optional": True,
                "card": premium.card_seen() if premium.installed() else None,
                "detail": ("Its PyTorch can't see the graphics card, so it runs on the processor and every line takes minutes. Press Repair"
                           if premium.card_seen() is False else
                           "In use: every character gets a voice made from their description" if s.voice_engine == "premium"
                           else "Installed. Switch it on under Voices in Settings") if premium.installed() else "",
                "blocked": ("Needs an AMD or NVIDIA graphics card." if gpu["vendor"] not in ("amd", "nvidia")
                            else "Needs uv." if not tools["uv"] else ""),
                "size": premium.SIZE,
                "blurb": "Makes a voice for each character from how they are described (a frail old woman sounds like "
                         "one), and lets the narrator speak in a voice you describe or record. Runs on the graphics "
                         "card, taking turns with the Dungeon Master, so narration starts a little later.",
            },
        }
        parts["ears"] = {
            "installed": ears.installed(), "enabled": s.listen_enabled, "optional": True,
            "detail": ("In use: the Speak button is beside Send" if s.listen_enabled else "Installed. Switch it on in Settings") if ears.installed() else "",
            "blocked": "Needs uv." if not tools["uv"] else "",
            "size": ears.SIZE,
            "blurb": "Say what you do instead of typing it: press Speak, talk, and your words are written into the box. "
                     "Whisper, running on the processor, so it never touches the graphics card. Nothing you say leaves this computer.",
        }
        for p in ORDER:
            parts[p].update(title=TITLES[p], running=up[p], managed=self.managed(p, s),
                            ours=p in self.procs and self.procs[p].alive(),
                            progress=self.reports[p].snapshot(), queued=p in self.queue)
            url = s.comfy_url if p == "art" else s.tts_url
            if p in ("dm", "premium", "ears"):
                continue
            if not parts[p]["managed"]:
                parts[p]["detail"] = "Using your own server at " + url
            elif up[p] and not parts[p]["installed"]:
                # something the player set up themselves already answers there: use it, don't download a second copy
                parts[p].update(installed=True, external=True, detail="Using the server already running at " + url)
        if s.backend == "demo" or not ollama.is_local(s.base_url):
            parts["dm"]["installed"] = False          # offer the managed model alongside what they use now
        missing = [t for t in ("uv", "git", "ollama") if not tools[t] and not (t == "ollama" and up["dm"])]
        return {
            "system": {"gpu": gpu["label"], "vendor": gpu["vendor"], "vram": gpu["vram"],
                       "vram_used": (system.vram_usage() or (None, None))[0],
                       "disk_free": system.disk_free(data_dir()), "data_dir": str(data_dir()),
                       "missing": missing, "install_hint": system.install_hint(missing, gpu["vendor"]) if missing else ""},
            "parts": parts,
            "busy": self.busy(),
            "defaults": {"dm_model": ollama_base(s) or system.default_dm_model(gpu["vram"])},
            "first_run": s.backend != "demo" and not s.model,
            "ready": all(parts[p]["installed"] and parts[p]["running"] for p in ORDER if p not in OPTIONAL),
        }

    # ------------------------------------------------------------------ starting and stopping
    async def ensure(self, part: str, wait: float | None = None, s: Settings | None = None) -> bool:
        """Make sure a part we look after is running. True if it is answering."""
        s = s or load_settings()
        if await self.running(part, s):
            return True
        if not self.managed(part, s):
            return False
        async with self._locks[part]:
            if await self.running(part, s):
                return True
            if part == "dm":
                if not ollama.binary():
                    return False
                proc, seconds = ollama.launcher(), 25
            elif part == "art":
                if not comfy.installed():
                    return False
                proc, seconds = comfy.launcher(), 240
            elif part == "premium":
                if not premium.installed():
                    return False
                proc, seconds = premium.launcher(), 120
            elif part == "ears":
                if not ears.installed():
                    return False
                proc, seconds = ears.launcher(), 90
            else:
                if not voices.installed():
                    return False
                proc, seconds = voices.launcher(), 90
            old = self.procs.pop(part, None)
            if old:
                old.stop(2)
            proc.start()
            self.procs[part] = proc
            ok = await wait_until(lambda: self.running(part, s), wait or seconds, proc.alive)
            if not ok:
                log.warning("%s did not come up:\n%s", part, proc.tail())
            return ok

    def why_not(self, part: str) -> str:
        """The last lines a part we started wrote before it failed, for the player."""
        proc = self.procs.get(part)
        return proc.tail(6) if proc else ""

    async def stop(self, part: str) -> None:
        proc = self.procs.pop(part, None)
        if proc:
            await asyncio.to_thread(proc.stop)

    def stop_all(self) -> None:
        for part in list(self.procs):
            proc = self.procs.pop(part)
            try:
                proc.stop(4)
            except Exception:       # closing down: nothing useful to do about it
                pass

    async def autostart(self) -> None:
        """When the game opens: bring up whatever it installed and has switched on."""
        s = load_settings()
        wanted = [p for p in ORDER if self.managed(p, s) and (
            (p == "dm" and s.backend != "demo" and bool(ollama.binary())) or (p == "art" and s.art_enabled and comfy.installed())
            or (p == "voices" and s.voice_enabled and voices.installed()))]
        results = await asyncio.gather(*(self.ensure(p) for p in wanted), return_exceptions=True)
        for part, res in zip(wanted, results):
            if res is not True:
                log.warning("could not start %s: %s", part, res)

    # ------------------------------------------------------------------ installing
    def begin(self, parts: list[str], dm_model: str = "", extras: dict | None = None) -> None:
        if self.busy():
            raise SetupError("Setup is already running.")
        self.extras = dict(extras or {})               # opt-in additions, such as the composer for music
        parts = [p for p in ORDER if p in parts]
        if not parts:
            raise SetupError("Nothing to install.")
        if dm_model and not MODEL_NAME.match(dm_model):
            raise SetupError("That doesn't look like a model name. Example: qwen3.8:27b")
        self.queue = list(parts)
        for p in parts:
            rep = self.reports[p]
            rep.state, rep.step, rep.error, rep.warning = "idle", "Waiting its turn…", "", ""
        self.task = asyncio.create_task(self._run(parts, dm_model))

    async def cancel(self) -> None:
        if not self.busy():
            return
        self.task.cancel()
        try:
            await self.task
        except (asyncio.CancelledError, Exception):
            pass
        for rep in self.reports.values():       # including parts that never got their turn
            if rep.state == "working" or rep.part in self.queue:
                rep.state, rep.error = "failed", "Stopped. Press Install to carry on from here."
        self.queue = []

    async def _run(self, parts: list[str], dm_model: str) -> None:
        for part in parts:
            rep = self.reports[part]
            if part in self.queue:
                self.queue.remove(part)
            rep.begin()
            try:
                if part == "voices":
                    await self._install_voices(rep)
                elif part == "dm":
                    await self._install_dm(rep, dm_model)
                elif part == "premium":
                    await self._install_premium(rep)
                elif part == "ears":
                    await self._install_ears(rep)
                else:
                    await self._install_art(rep)
                rep.state, rep.step = "done", "Ready."
            except SetupError as e:
                rep.state, rep.error = "failed", str(e)
            except asyncio.CancelledError:
                rep.state, rep.error = "failed", "Stopped. Press Install to carry on from here."
                raise
            except Exception as e:             # never leave the screen stuck on "working"
                log.exception("setup of %s failed", part)
                rep.state, rep.error = "failed", f"{type(e).__name__}: {e}"

    def _check_disk(self, need: int, what: str) -> None:
        free = system.disk_free(data_dir())
        if free and free < need:
            raise SetupError(f"Not enough disk space for {what}: about {need / system.GB:.0f} GB needed, "
                             f"{free / system.GB:.0f} GB free on the drive holding {data_dir()}.")

    async def _install_voices(self, rep: Reporter) -> None:
        if not voices.installed():
            self._check_disk(voices.NEED, "the voices")
        await voices.install(rep)
        s = load_settings()
        s.tts_url, s.tts_model = voices.URL, "kokoro"
        save_settings(s)
        rep.say("Starting the voice engine")
        if not await self.ensure("voices"):
            raise SetupError("The voice engine installed but didn't start. " + self.why_not("voices"))
        s = load_settings()
        s.voice_enabled = True
        save_settings(s)

    async def _install_premium(self, rep: Reporter) -> None:
        if not premium.installed():
            self._check_disk(premium.NEED, "the premium voices")
        await premium.install(rep, system.best_gpu()["vendor"])
        s = load_settings()
        s.voice_enabled, s.voice_engine = True, "premium"      # it starts by itself the first time a line is spoken
        save_settings(s)

    async def _install_ears(self, rep: Reporter) -> None:
        if not ears.installed():
            self._check_disk(ears.NEED, "the speech-to-text engine")
        await ears.install(rep)
        rep.say("Starting the listening engine")
        if not await self.ensure("ears"):
            raise SetupError("The listening engine installed but didn't start. " + self.why_not("ears"))
        s = load_settings()
        s.listen_enabled = True
        save_settings(s)

    async def _install_art(self, rep: Reporter) -> None:
        if not comfy.installed():
            self._check_disk(comfy.NEED, "the art model")
        await comfy.install(rep, system.best_gpu()["vendor"])
        s = load_settings()
        s.comfy_url = comfy.URL
        save_settings(s)
        if self.extras.get("ambience"):                # recorded ambience: only when asked for
            if not comfy.ambience_ready():
                self._check_disk(comfy.AMBIENCE_NEED, "the sound model")
            await comfy.install_ambience(rep)
            if comfy.ambience_ready():
                s = load_settings()
                s.ambience_enabled = True
                save_settings(s)
        if self.extras.get("music"):                   # the composer: only when asked for
            if not comfy.music_ready():
                self._check_disk(comfy.MUSIC_NEED, "the music model")
            if await comfy.install_music(rep):
                await self.stop("art")                 # ComfyUI itself was updated: start the new one
            if comfy.music_ready():
                s = load_settings()
                s.music_enabled = True
                save_settings(s)
        rep.say("Starting ComfyUI (the first start takes a minute)")
        if not await self.ensure("art"):
            raise SetupError("ComfyUI installed but didn't start. " + self.why_not("art"))
        s = load_settings()
        s.art_enabled = True
        save_settings(s)

    async def _install_dm(self, rep: Reporter, tag: str) -> None:
        s = load_settings()
        if s.backend == "demo" or not ollama.is_local(s.base_url):
            s.backend, s.base_url = "openai", ollama.URL
            save_settings(s)
        rep.say("Starting Ollama")
        if not await self.ensure("dm"):
            if not ollama.binary():
                hint = system.install_hint(["ollama"], system.best_gpu()["vendor"])
                raise SetupError(f"Ollama isn't installed. Run ./start.sh once, or: {hint}")
            raise SetupError("Ollama is installed but didn't start. " + self.why_not("dm"))
        tag = tag or system.default_dm_model(system.best_gpu()["vram"])
        have = await ollama.tags()
        if not ollama.has(tag, have):
            self._check_disk(ollama.NEED, "the Dungeon Master's model")
            rep.say(f"Downloading {tag}")
            await ollama.pull(tag, rep)
        rep.say("Giving the model room to remember the story")
        model = await ollama.create_tuned(tag)
        if not model:
            model = tag
            rep.warn("Couldn't set the model's context window. If the Dungeon Master forgets things quickly, "
                     f"start Ollama with OLLAMA_CONTEXT_LENGTH={ollama.CONTEXT}.")
        s = load_settings()
        s.backend, s.base_url, s.model, s.dm_base = "openai", ollama.URL, model, tag
        save_settings(s)
        rep.say("Checking that the Dungeon Master can roll dice (the model loads now; this can take a minute)")
        from ..llm.client import LLMClient
        result = await LLMClient(s.base_url, s.model, s.api_key, 0, s.extra_params).probe()
        if not result.get("ok"):
            rep.warn("The model is installed, but its first test got no answer (" + str(result.get("detail", ""))[:200]
                     + "). Try Test the connection in Settings.")
        elif not result.get("tools"):
            rep.warn(f"'{tag}' answered in plain text instead of calling the dice tool. "
                     "The game needs a tool-calling model; try another one.")


def ollama_base(s: Settings) -> str:
    """The plain model name to show in the setup box (not our tuned copy's name)."""
    if s.dm_base:
        return s.dm_base
    if s.model and not s.model.startswith(ollama.TUNED):
        return s.model
    return ""


manager = Manager()
