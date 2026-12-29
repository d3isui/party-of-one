"""Ollama: the program that runs the Dungeon Master's language model.

The game can't install Ollama itself (that needs your system's package manager;
start.sh does it), but it can start it, download a model, and make a copy of the
model with a context window large enough for a campaign.
"""
from __future__ import annotations

import json
import os
import shutil

import httpx

from .core import Managed, Reporter, SetupError, clean_env

PORT = 11434
ROOT = f"http://127.0.0.1:{PORT}"
URL = ROOT + "/v1"
TUNED = "partyofone-dm"
CONTEXT = 16384
NEED = 20 * 1024 ** 3


def is_local(base_url: str) -> bool:
    return any(h in base_url for h in (f"127.0.0.1:{PORT}", f"localhost:{PORT}"))


def binary() -> str:
    return shutil.which("ollama") or ""


async def running() -> bool:
    try:
        async with httpx.AsyncClient(timeout=3) as http:
            r = await http.get(ROOT + "/api/version")
            return r.status_code == 200 and "version" in (r.json() or {})
    except (httpx.HTTPError, ValueError):
        return False


async def tags() -> list[str]:
    """Models Ollama already has."""
    try:
        async with httpx.AsyncClient(timeout=8) as http:
            r = await http.get(ROOT + "/api/tags")
            r.raise_for_status()
            return [m.get("name", "") for m in (r.json() or {}).get("models", []) if m.get("name")]
    except (httpx.HTTPError, ValueError):
        return []


def has(tag: str, have: list[str]) -> bool:
    return tag in have or (":" not in tag and f"{tag}:latest" in have)


async def pull(tag: str, rep: Reporter) -> None:
    layers: dict[str, tuple[int, int]] = {}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(None, connect=10)) as http:
            async with http.stream("POST", ROOT + "/api/pull", json={"model": tag, "stream": True}) as r:
                if r.status_code >= 400:
                    body = (await r.aread()).decode("utf-8", "replace")[:300]
                    raise SetupError(f"Ollama couldn't fetch '{tag}' ({r.status_code}): {body}")
                async for line in r.aiter_lines():
                    if not line.strip():
                        continue
                    try:
                        ev = json.loads(line)
                    except ValueError:
                        continue
                    if ev.get("error"):
                        raise SetupError(f"Ollama couldn't fetch '{tag}': {ev['error']}. "
                                         "Check the model name on ollama.com/library.")
                    if ev.get("digest") and ev.get("total"):
                        layers[ev["digest"]] = (int(ev.get("completed") or 0), int(ev["total"]))
                        rep.progress(sum(c for c, _ in layers.values()), sum(t for _, t in layers.values()))
                    elif ev.get("status"):
                        rep.log(str(ev["status"]))
    except httpx.HTTPError as e:
        raise SetupError(f"Lost the connection to Ollama while downloading '{tag}' ({type(e).__name__}). "
                         "Press Install again to resume.") from e


async def create_tuned(base: str) -> str:
    """A copy of the model (no extra disk) whose context window fits a campaign,
    however Ollama itself was started. Returns its name, or '' if Ollama refused."""
    try:
        async with httpx.AsyncClient(timeout=120) as http:
            r = await http.post(ROOT + "/api/create", json={
                "model": TUNED, "from": base, "parameters": {"num_ctx": CONTEXT}, "stream": False})
            if r.status_code == 200 and (r.json() or {}).get("status") == "success":
                return f"{TUNED}:latest"
    except (httpx.HTTPError, ValueError):
        pass
    return ""


def launcher() -> Managed:
    extra = {}
    if PORT != 11434:                                   # only when told to use another port
        extra["OLLAMA_HOST"] = f"127.0.0.1:{PORT}"
    if not os.environ.get("OLLAMA_CONTEXT_LENGTH"):
        extra["OLLAMA_CONTEXT_LENGTH"] = str(CONTEXT)
    return Managed("ollama", [binary(), "serve"], env=clean_env(extra))
