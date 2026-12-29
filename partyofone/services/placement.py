"""Keeping the Dungeon Master's model on the graphics card.

The language model and the painter can't share 24 GB, so they take turns. If the
painter is still holding video memory when the model loads again, Ollama puts
the model on the processor instead, and it stays there for as long as it stays
loaded. This module checks where the model really is, makes each side let go
before the other starts, and moves the model back when it has slipped.

Only Ollama reports where a model is running (its /api/ps); for other servers
everything here quietly does nothing.
"""
from __future__ import annotations

import asyncio
import time
from typing import Awaitable, Callable

import httpx

from .. import oplog
from ..config import Settings
from . import system

Say = Callable[[str], Awaitable[None]]
GOOD = 90                         # percent on the card that counts as "on the graphics card"
PAINTER_IDLE = 1024 ** 3          # the painter holding less than this has let go
_is_ollama: dict[str, tuple[float, bool]] = {}
_gave_up: set[str] = set()        # models we already failed to move: don't try again every turn


def root_of(base_url: str) -> str:
    root = base_url.rstrip("/")
    return root[:-3] if root.endswith("/v1") else root


async def is_ollama(root: str) -> bool:
    hit = _is_ollama.get(root)
    if hit and time.time() - hit[0] < 300:
        return hit[1]
    try:
        async with httpx.AsyncClient(timeout=4) as http:
            r = await http.get(root + "/api/version")
            ok = r.status_code == 200 and "version" in (r.json() or {})
    except (httpx.HTTPError, ValueError):
        return False                                  # not answering now: ask again next time
    _is_ollama[root] = (time.time(), ok)
    return ok


async def reading(s: Settings) -> dict:
    """Where the Dungeon Master's model is right now.

    {"known": False}                     can't tell (demo narrator, or not Ollama)
    {"known": True, "loaded": False}     not in memory at the moment
    {"known": True, "loaded": True, "percent": 0..100, "size": bytes, "vram": bytes}
    """
    if s.backend == "demo" or not s.model:
        return {"known": False}
    root = root_of(s.base_url)
    if not await is_ollama(root):
        return {"known": False}
    try:
        async with httpx.AsyncClient(timeout=5) as http:
            r = await http.get(root + "/api/ps")
            if r.status_code != 200:
                return {"known": False}
            models = (r.json() or {}).get("models") or []
    except (httpx.HTTPError, ValueError):
        return {"known": False}
    want = {s.model, s.model.removesuffix(":latest"), s.model if ":" in s.model else s.model + ":latest"}
    for m in models:
        if m.get("name") in want or m.get("model") in want:
            size, vram = int(m.get("size") or 0), int(m.get("size_vram") or 0)
            return {"known": True, "loaded": True, "size": size, "vram": vram,
                    "percent": round(100 * vram / size) if size else 0}
    return {"known": True, "loaded": False}


def on_card(r: dict) -> bool:
    return not (r.get("known") and r.get("loaded") and r.get("percent", 100) < GOOD)


async def unload_dm(s: Settings, wait: float = 12.0) -> bool:
    """Ask Ollama to drop the model and wait until it really has. True if a request went out."""
    if s.backend == "demo" or not s.model:
        return False
    root = root_of(s.base_url)
    if not await is_ollama(root):
        return False
    names = [s.model] + ([s.companion_model] if s.companion_model and s.companion_model != s.model else [])
    try:
        async with httpx.AsyncClient(timeout=15) as http:
            for name in names:
                await http.post(root + "/api/generate", json={"model": name, "keep_alive": 0})
    except httpx.HTTPError:
        return False
    began = time.time()
    end = began + wait
    gone = False
    while time.time() < end:
        r = await reading(s)
        if not r.get("known") or not r.get("loaded"):
            gone = True
            break
        await asyncio.sleep(0.4)
    oplog.record("card", f"The Dungeon Master's model ({s.model}) " + ("stepped off the graphics card" if gone else "was asked to step off the card and hadn't after waiting"),
                 time.time() - began, level="info" if gone else "warn")
    return True


async def load_dm(s: Settings, timeout: float = 240.0) -> dict:
    """Load the model (an empty request does that) and say where it landed."""
    began = time.time()
    with oplog.doing("card", f"Loading the Dungeon Master's model ({s.model})"):
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=8)) as http:
                await http.post(root_of(s.base_url) + "/api/generate", json={"model": s.model})
        except httpx.HTTPError:
            pass
        r = await reading(s)
    oplog.record("card", f"The Dungeon Master's model ({s.model}) was loaded: " + (describe(r) if r.get("known") else "the server didn't say where"),
                 time.time() - began, level="info" if not r.get("known") or on_card(r) else "warn")
    return r


async def painter_held(url: str) -> int | None:
    """Video memory ComfyUI's PyTorch is holding, in bytes (None if it doesn't say)."""
    try:
        async with httpx.AsyncClient(timeout=4) as http:
            r = await http.get(url.rstrip("/") + "/system_stats")
            dev = ((r.json() or {}).get("devices") or [{}])[0]
            return int(dev["torch_vram_total"]) if "torch_vram_total" in dev else None
    except (httpx.HTTPError, ValueError, TypeError, KeyError, IndexError):
        return None


async def _release_painter(s: Settings, wait: float = 10.0) -> str:
    """Make the painter give its video memory back, and wait until it has.

    Returns "" (nothing to do), "freed", "stopped" (it wouldn't let go, so the game
    stopped it; it starts again for the next painting) or "stuck"."""
    url = s.comfy_url
    try:
        async with httpx.AsyncClient(timeout=10) as http:
            await http.post(url.rstrip("/") + "/free", json={"unload_models": True, "free_memory": True})
    except httpx.HTTPError:
        return ""
    held = await painter_held(url)
    if held is None:
        return "freed"
    end = time.time() + wait
    while held is not None and held > PAINTER_IDLE and time.time() < end:
        await asyncio.sleep(0.5)
        held = await painter_held(url)
    if held is None or held <= PAINTER_IDLE:
        return "freed"
    from .manager import manager
    if "art" in manager.procs and manager.procs["art"].alive():
        await manager.stop("art")
        return "stopped"
    return "stuck"


async def release_painter(s: Settings, wait: float = 10.0) -> str:
    """The painter (ComfyUI) gives its video memory back; what happened is noted in the game's log."""
    began = time.time()
    answer = await _release_painter(s, wait)
    if answer:
        oplog.record("card", "The painter (ComfyUI) " + {"freed": "gave its video memory back", "stopped": "wouldn't let go of its video memory, so the game stopped it",
                                          "stuck": "is still holding video memory"}.get(answer, answer),
                     time.time() - began, level="info" if answer == "freed" else "warn")
    return answer


async def _release_voices(wait: float = 8.0) -> str:
    """Make the premium voice engine give its video memory back. Same answers as release_painter."""
    from . import premium
    from .manager import manager
    try:
        async with httpx.AsyncClient(timeout=20) as http:
            r = await http.post(premium.URL + "/unload", json={})
            held = int((r.json() or {}).get("held") or 0) if r.status_code == 200 else None
    except (httpx.HTTPError, ValueError):
        return ""                                         # not running: nothing held
    end = time.time() + wait
    while held is not None and held > PAINTER_IDLE and time.time() < end:
        await asyncio.sleep(0.5)
        held = ((await premium.health()) or {}).get("held")
    if held is None or held <= PAINTER_IDLE:
        return "freed"
    if "premium" in manager.procs and manager.procs["premium"].alive():
        await manager.stop("premium")
        return "stopped"
    return "stuck"


async def release_voices(wait: float = 8.0) -> str:
    """The premium voice engine gives its video memory back; what happened is noted in the game's log."""
    began = time.time()
    answer = await _release_voices(wait)
    if answer:
        oplog.record("card", "The premium voice engine " + {"freed": "gave its video memory back", "stopped": "wouldn't let go of its video memory, so the game stopped it",
                                          "stuck": "is still holding video memory"}.get(answer, answer),
                     time.time() - began, level="info" if answer == "freed" else "warn")
    return answer


def _gb(n: int) -> str:
    return f"{n / system.GB:.1f} GB"


def describe(r: dict, used_before: tuple[int, int] | None = None) -> str:
    """A reading, in a sentence the player can act on."""
    if not r.get("known"):
        return "This model server doesn't report where the model is running."
    if not r.get("loaded"):
        return "The model isn't loaded right now. It loads with your next message."
    p = r.get("percent", 0)
    if p >= GOOD:
        return f"The Dungeon Master's model is on the graphics card ({p}%)."
    busy = ""
    if used_before and used_before[1]:
        busy = f" {_gb(used_before[0])} of {_gb(used_before[1])} of video memory was already in use before it loaded."
    if p == 0:
        return ("Ollama loaded the model on the processor only, so replies will be slow." + busy +
                " If nothing else is using the card, Ollama has lost sight of it: restart Ollama "
                "(sudo systemctl restart ollama) and check that ollama-rocm (AMD) or ollama-cuda (NVIDIA) is installed.")
    return (f"Only {p}% of the model fits on the graphics card; the rest runs on the processor, so replies will be slow."
            + busy + " Close other programs using the card, or switch to a smaller model in Setup.")


async def restore(s: Settings, say: Say | None = None) -> dict:
    """Put the model (back) on the graphics card: clear the card, then load it again.
    Returns the new reading plus "ok" and "detail"."""
    async def tell(text: str) -> None:
        if say:
            await say(text)

    first = await reading(s)
    if not first.get("known"):
        return {**first, "ok": False, "detail": describe(first)}
    await tell("Clearing the graphics card…")
    await release_painter(s)
    await release_voices()
    await unload_dm(s)
    used = system.vram_usage()
    await tell("Loading the Dungeon Master's model onto the graphics card…")
    now = await load_dm(s)
    if not on_card(now):
        from .manager import manager
        if "dm" in manager.procs and manager.procs["dm"].alive():   # our own Ollama: a restart makes it look again
            await tell("Restarting Ollama…")
            await manager.stop("dm")
            await manager.ensure("dm", s=s)
            used = system.vram_usage()
            now = await load_dm(s)
    ok = bool(now.get("loaded")) and on_card(now)
    (_gave_up.discard if ok else _gave_up.add)(s.model)
    return {**now, "ok": ok, "detail": describe(now, used)}


async def guard(s: Settings, say: Say | None = None, fix: bool = True) -> dict:
    """Called around each turn. If the model has slipped onto the processor, move it
    back once; if that doesn't work, say so and stop trying until something changes."""
    now = await reading(s)
    if on_card(now):
        if now.get("loaded"):
            _gave_up.discard(s.model)
        return {**now, "ok": True, "detail": ""}
    if fix and s.model not in _gave_up:
        return await restore(s, say)
    return {**now, "ok": False, "detail": describe(now)}
