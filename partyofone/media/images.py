"""Image generation through a local ComfyUI server.

The workflow is plain ComfyUI API-format JSON with four placeholders:
%prompt%, %width%, %height% and %seed%. The bundled one mirrors ComfyUI's
official Z-Image Turbo template; export your own from ComfyUI ("Save (API
format)") to use any other image model.
"""
from __future__ import annotations

import asyncio
import copy
import json
import re
import uuid
from importlib import resources
from pathlib import Path
from typing import Any

import httpx

from .. import oplog


class ArtError(Exception):
    pass


def load_workflow(path: str = "") -> dict:
    if path:
        try:
            return json.loads(Path(path).expanduser().read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise ArtError(f"Can't read the ComfyUI workflow at {path}: {e}") from e
    return json.loads((resources.files("partyofone.media") / "comfy_zimage_turbo.json").read_text(encoding="utf-8"))


def fill_workflow(template: dict, prompt: str, width: int, height: int, seed: int) -> dict:
    values = {"%prompt%": prompt, "%width%": width, "%height%": height, "%seed%": seed}

    def walk(node: Any) -> Any:
        if isinstance(node, dict):
            return {k: walk(v) for k, v in node.items()}
        if isinstance(node, list):
            return [walk(v) for v in node]
        if isinstance(node, str):
            if node in values:
                return values[node]
            for key, val in values.items():
                if key in node:
                    node = node.replace(key, str(val))
        return node

    return walk(copy.deepcopy(template))


class ComfyClient:
    def __init__(self, url: str, workflow_path: str = "", timeout: float = 600.0):
        self.url = url.rstrip("/")
        self.workflow_path = workflow_path
        self.timeout = timeout

    async def ping(self) -> dict:
        try:
            async with httpx.AsyncClient(timeout=6) as http:
                r = await http.get(self.url + "/system_stats")
                r.raise_for_status()
                return r.json()
        except (httpx.HTTPError, ValueError) as e:
            raise ArtError(f"ComfyUI isn't answering at {self.url}. Open Setup to install or start it.") from e

    async def generate(self, prompt: str, width: int = 1024, height: int = 1024, seed: int | None = None) -> bytes:
        """Queue one image and wait for it. Returns the image file's bytes."""
        seed = seed if seed is not None else uuid.uuid4().int % (2 ** 31)
        return await self.run(fill_workflow(load_workflow(self.workflow_path), prompt, width, height, seed))

    async def upload(self, data: bytes, name: str) -> str:
        """Hand ComfyUI a picture to use as a reference. Returns the name its LoadImage node knows it by."""
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(60, connect=6)) as http:
                r = await http.post(self.url + "/upload/image", data={"overwrite": "true", "type": "input"},
                                    files={"image": (name, data, "image/png")})
                if r.status_code >= 400:
                    raise ArtError(f"ComfyUI wouldn't take the reference picture ({r.status_code}).")
                got = r.json() or {}
                return (got.get("subfolder") + "/" if got.get("subfolder") else "") + got.get("name", name)
        except httpx.ConnectError as e:
            raise ArtError(f"ComfyUI isn't answering at {self.url}. Open Setup to install or start it.") from e
        except (httpx.HTTPError, ValueError) as e:
            raise ArtError(f"ComfyUI connection failed ({type(e).__name__}).") from e

    async def has_model(self, loader: str, field: str, name: str) -> bool:
        """Does this ComfyUI have a model file by that name? (It lists them per loader node.)"""
        try:
            async with httpx.AsyncClient(timeout=8) as http:
                r = await http.get(f"{self.url}/object_info/{loader}")
                spec = (((r.json() or {}).get(loader) or {}).get("input") or {}).get("required", {}).get(field) or [[]]
                options = spec[0] if isinstance(spec[0], list) else (spec[1] or {}).get("options", []) if len(spec) > 1 else []
                return name in options
        except (httpx.HTTPError, ValueError, AttributeError, IndexError, TypeError):
            return False

    async def has_node(self, name: str) -> bool:
        """Does this ComfyUI know a kind of node? (Older builds lack the newer ones.)"""
        try:
            async with httpx.AsyncClient(timeout=8) as http:
                r = await http.get(f"{self.url}/object_info/{name}")
                return r.status_code == 200 and bool((r.json() or {}).get(name))
        except (httpx.HTTPError, ValueError, AttributeError):
            return False

    async def interrupt(self) -> None:
        """Stop the job that is running now."""
        try:
            async with httpx.AsyncClient(timeout=6) as http:
                await http.post(self.url + "/interrupt", json={})
        except httpx.HTTPError:
            pass

    async def run(self, graph: dict, what: str = "image") -> bytes:
        """Queue a finished API-format workflow and wait for what it saves: a picture, or a piece of audio."""
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(30, connect=6)) as http:
                r = await http.post(self.url + "/prompt", json={"prompt": graph, "client_id": uuid.uuid4().hex})
                if r.status_code >= 400:
                    raise ArtError(_explain(r))
                prompt_id = r.json().get("prompt_id")
                if not prompt_id:
                    raise ArtError("ComfyUI accepted the request but returned no job id.")
                waited = 0.0
                while waited < self.timeout:
                    await asyncio.sleep(0.4 if waited < 4 else 1.0)
                    waited += 0.4 if waited < 4 else 1.0
                    h = await http.get(f"{self.url}/history/{prompt_id}")
                    entry = (h.json() or {}).get(prompt_id) if h.status_code == 200 else None
                    if not entry:
                        continue
                    status = entry.get("status") or {}
                    if status.get("status_str") == "error":
                        raise ArtError("ComfyUI reported an error while rendering. " + _history_error(status))
                    for out in (entry.get("outputs") or {}).values():
                        for img in out.get("audio" if what == "audio" else "images") or []:
                            v = await http.get(self.url + "/view", params={
                                "filename": img["filename"], "subfolder": img.get("subfolder", ""),
                                "type": img.get("type", "output")})
                            v.raise_for_status()
                            return v.content
                    if status.get("completed"):
                        raise ArtError(f"ComfyUI finished but the workflow saved no {what}.")
                raise ArtError("ComfyUI took too long.")
        except httpx.ConnectError as e:
            raise ArtError(f"ComfyUI isn't answering at {self.url}. Open Setup to install or start it.") from e
        except httpx.HTTPError as e:
            raise ArtError(f"ComfyUI connection failed ({type(e).__name__}).") from e

    async def free(self) -> None:
        """Ask ComfyUI to unload its models so the language model can have the GPU back."""
        try:
            async with httpx.AsyncClient(timeout=10) as http:
                await http.post(self.url + "/free", json={"unload_models": True, "free_memory": True})
        except httpx.HTTPError:
            pass


def _explain(r: httpx.Response) -> str:
    try:
        data = r.json()
        err = data.get("error") or {}
        msg = err.get("message") if isinstance(err, dict) else str(err)
        nodes = data.get("node_errors") or {}
        detail = "; ".join(f"{v.get('class_type', k)}: " + ", ".join(e.get("details") or e.get("message", "")
                           for e in v.get("errors", [])) for k, v in list(nodes.items())[:3])
        hint = " Check that the model files named in the workflow are installed in ComfyUI." if detail else ""
        return f"ComfyUI rejected the workflow: {msg or r.status_code}. {detail}{hint}".strip()
    except ValueError:
        return f"ComfyUI rejected the workflow (HTTP {r.status_code})."


def _history_error(status: dict) -> str:
    for kind, payload in status.get("messages") or []:
        if kind == "execution_error" and isinstance(payload, dict):
            return f"{payload.get('node_type', '')}: {payload.get('exception_message', '')}".strip()[:300]
    return ""


# ---- sound: the last step of a music or ambience workflow turns the model's result into a waveform.
# ComfyUI switches the cards' convolution library off on newer AMD cards, and PyTorch's own convolution
# then lays out one huge working buffer per layer: for ACE Music's decoder, 12 GB for each five seconds
# of sound, however long the piece. ComfyUI's answer to running out of memory is to decode in pieces,
# but its pieces are bigger than the decoder's own, so nothing changes and the job fails. Asking for
# small pieces from the start (and smaller still if that fails) is what gets the piece made.
TILED = "VAEDecodeAudioTiled"
_fits: dict[str, int] = {}        # for each kind of sound, which size of piece last worked on this card


def sound_decoder(samples: list, vae: list, piece: tuple[int, int] | None) -> dict:
    """The node that decodes sound: whole, or in overlapping pieces of (size, overlap) latent frames."""
    if piece:
        return {"class_type": TILED, "inputs": {"samples": samples, "vae": vae, "tile_size": piece[0], "overlap": piece[1]}}
    return {"class_type": "VAEDecodeAudio", "inputs": {"samples": samples, "vae": vae}}


def out_of_memory(e: Exception) -> bool:
    return bool(re.search(r"out of memory|outofmemory|\bOOM\b|allocat", str(e), re.I))


async def run_sound(client: "ComfyClient", make, pieces: list[tuple[int, int]], kind: str) -> bytes:
    """Run a sound workflow. ``make(piece)`` builds it for one size of piece (None: decode whole). Pieces are
    tried from the largest that last worked down to the smallest; a ComfyUI too old to decode in pieces
    gets the whole thing in one. The seed doesn't change between tries, so only the decoding is done again."""
    if not await client.has_node(TILED):
        try:
            return await client.run(make(None), what="audio")
        except ArtError as e:
            if out_of_memory(e):
                raise ArtError("The graphics card ran out of memory turning the result into sound, and this ComfyUI is too old "
                               "to do that step in pieces. Open Setup and press the Add generated music (or ambience) button "
                               "again to update it.") from e
            raise
    start = min(_fits.get(kind, 0), len(pieces) - 1)
    last: Exception | None = None
    for i in range(start, len(pieces)):
        try:
            audio = await client.run(make(pieces[i]), what="audio")
            _fits[kind] = i
            return audio
        except ArtError as e:
            if not out_of_memory(e):
                raise
            last = e
            oplog.record("sound", f"The card ran out of memory decoding in pieces of {pieces[i][0]} frames"
                         + (f"; trying {pieces[i + 1][0]}" if i + 1 < len(pieces) else "; nothing smaller to try"), level="warn")
    raise ArtError("The graphics card ran out of memory turning the result into sound, even in the smallest pieces. "
                   "Close other programs that use the card and try again. (" + str(last)[:160] + ")") from last


async def unload_llm(base_url: str, model: str) -> bool:
    """Free the GPU held by an Ollama model. Other servers are left alone. True if a request went out."""
    if not model:
        return False
    root = base_url.rstrip("/")
    root = root[:-3] if root.endswith("/v1") else root
    try:
        async with httpx.AsyncClient(timeout=15) as http:
            if ":11434" not in root:   # not the usual Ollama port: make sure it really is Ollama
                v = await http.get(root + "/api/version")
                if v.status_code != 200 or "version" not in (v.json() or {}):
                    return False
            await http.post(root + "/api/generate", json={"model": model, "keep_alive": 0})
        return True
    except (httpx.HTTPError, ValueError):
        return False
