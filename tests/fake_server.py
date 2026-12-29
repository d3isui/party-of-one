"""A tiny OpenAI-compatible server that replays scripted streaming replies."""
from __future__ import annotations

import json
import socket
import threading
import time

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse


def sse(chunks: list[dict]):
    async def gen():
        for c in chunks:
            yield f"data: {json.dumps(c)}\n\n"
        yield "data: [DONE]\n\n"
    return StreamingResponse(gen(), media_type="text/event-stream")


def text_chunks(pieces: list[str]) -> list[dict]:
    out = [{"choices": [{"index": 0, "delta": {"role": "assistant", "content": p}}]} for p in pieces]
    out.append({"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]})
    return out


def tool_chunks_llamacpp(name: str, args: dict, call_id: str = "call_abc") -> list[dict]:
    raw = json.dumps(args)
    mid = len(raw) // 2
    return [
        {"choices": [{"index": 0, "delta": {"role": "assistant", "content": None, "tool_calls": [
            {"index": 0, "id": call_id, "type": "function", "function": {"name": name, "arguments": ""}}]}}]},
        {"choices": [{"index": 0, "delta": {"tool_calls": [{"index": 0, "function": {"arguments": raw[:mid]}}]}}]},
        {"choices": [{"index": 0, "delta": {"tool_calls": [{"index": 0, "function": {"arguments": raw[mid:]}}]}}]},
        {"choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]},
    ]


def tool_chunks_ollama(calls: list[tuple[str, dict]]) -> list[dict]:
    return [
        {"choices": [{"index": 0, "delta": {"role": "assistant", "content": "", "tool_calls": [
            {"id": f"call_{i}", "index": i, "type": "function", "function": {"name": n, "arguments": json.dumps(a)}}
            for i, (n, a) in enumerate(calls)]}}]},
        {"choices": [{"index": 0, "delta": {"role": "assistant", "content": ""}, "finish_reason": "tool_calls"}]},
    ]


def thinking_model(think: int = 400, answer=("All ", "done."), style: str = "reasoning", obeys: bool = True,
                   json_goes_astray: bool = False):
    """A reasoning model behind a server, for ``FakeLLM.brain``. One piece counts as one token.

    It thinks ``think`` tokens before it answers, all of it counted against ``max_tokens`` as real
    servers do, unless it ``obeys`` a request not to (``reasoning_effort: "none"`` or the template
    switch). ``style`` is how the server hands the thinking over: in a "reasoning" field (Ollama,
    vLLM), a "reasoning_content" field (llama.cpp, LM Studio), inside <think> "tags" in the text, or
    "bare": in the text with only the closing tag. With ``json_goes_astray``, a request in JSON mode
    made while thinking is on gets its whole answer in the thinking field and none in the reply."""
    def reply(body: dict) -> list[dict]:
        quiet = obeys and (body.get("reasoning_effort") == "none"
                           or (body.get("chat_template_kwargs") or {}).get("enable_thinking") is False)
        room = body.get("max_tokens") or 10 ** 9
        said = [answer] if isinstance(answer, str) else list(answer)
        delta = lambda d: {"choices": [{"index": 0, "delta": {"role": "assistant", **d}}]}
        end = lambda why: {"choices": [{"index": 0, "delta": {}, "finish_reason": why}]}
        field = style if style in ("reasoning", "reasoning_content") else "content"
        if json_goes_astray and body.get("response_format") and not quiet:
            return [delta({"content": "", field: p}) for p in said] + [end("stop")]
        n = 0 if quiet else think
        out = []
        if n and style == "tags":
            out.append(delta({"content": "<think>"}))
        out += [delta({field: "hm "}) for _ in range(min(n, room))]
        if n >= room:
            return out + [end("length")]
        if n and style in ("tags", "bare"):
            out.append(delta({"content": "</think>\n\n"}))
        left = room - n
        out += [delta({"content": p}) for p in said[:left]]
        return out + [end("stop" if len(said) <= left else "length")]
    return reply


class FakeLLM:
    """Start with a list of replies; each request pops the next one. Or give it a ``brain``:
    a function from the request to the reply, for a server that behaves the same way every time."""

    def __init__(self):
        self.script: list = []
        self.brain = None
        self.requests: list[dict] = []
        self.app = FastAPI()

        @self.app.get("/v1/models")
        async def models():
            return {"data": [{"id": "fake-27b"}, {"id": "tiny-4b"}]}

        self.unloads: list[dict] = []

        @self.app.get("/api/version")
        async def version():
            return {"version": "0.0-fake"}

        self.loads: list[dict] = []
        self.loaded: dict[str, list[int]] = {}        # model -> [size, bytes on the card]
        self.gpu_fraction = lambda: 1.0               # how much of a model fits on the card when it loads
        self.unload_lag = 0                           # how many /api/ps polls an unloaded model lingers for
        self._lingering: dict[str, int] = {}
        size = 20 * 1024 ** 3

        def load(name: str):
            if name not in self.loaded:
                self.loaded[name] = [size, int(size * self.gpu_fraction())]

        @self.app.post("/api/generate")
        async def generate(request: Request):
            body = await request.json()
            if body.get("keep_alive") == 0:
                self.unloads.append(body)
                if body.get("model") in self.loaded:
                    self._lingering[body["model"]] = self.unload_lag
            else:
                self.loads.append(body)
                load(body.get("model", ""))
            return {"done": True}

        @self.app.get("/api/ps")
        async def ps():
            for name, left in list(self._lingering.items()):
                if left <= 0:
                    self.loaded.pop(name, None)
                    del self._lingering[name]
                else:
                    self._lingering[name] = left - 1
            return {"models": [{"name": n, "model": n, "size": v[0], "size_vram": v[1]} for n, v in self.loaded.items()]}

        @self.app.post("/v1/chat/completions")
        async def chat(request: Request):
            body = await request.json()
            self.requests.append(body)
            load(body.get("model", ""))
            if self.brain:
                item = self.brain(body)
            elif not self.script:
                return sse(text_chunks(["(script exhausted)"]))
            else:
                item = self.script.pop(0)
            if isinstance(item, tuple):   # (status, error message)
                return JSONResponse({"error": {"message": item[1]}}, status_code=item[0])
            return sse(item)

        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        self.port = sock.getsockname()[1]
        sock.close()
        config = uvicorn.Config(self.app, host="127.0.0.1", port=self.port, log_level="error")
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()
        for _ in range(100):
            if self.server.started:
                break
            time.sleep(0.05)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/v1"

    def stop(self):
        self.server.should_exit = True
        self.thread.join(timeout=3)


PNG = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
                    "0000000d49444154789c6300010000000500010d0a2db40000000049454e44ae426082")


class FakeMedia:
    """Stands in for ComfyUI (images) and a Kokoro-style speech server."""

    def __init__(self):
        self.prompts: list[dict] = []
        self.frees = 0
        self.spoken: list[dict] = []
        self.polls: dict[str, int] = {}
        self.fail_next = False
        self.app = FastAPI()

        self.held: int | None = None                  # video memory the painter holds (None: it doesn't say)
        self.sticky = False                           # True: /free doesn't release it

        @self.app.get("/system_stats")
        async def stats():
            dev = {"name": "Fake GPU 24GB"}
            if self.held is not None:
                dev.update(vram_total=24 * 1024 ** 3, torch_vram_total=self.held)
            return {"devices": [dev]}

        @self.app.post("/prompt")
        async def prompt(request: Request):
            body = await request.json()
            if self.fail_next:
                self.fail_next = False
                return JSONResponse({"error": {"message": "Prompt outputs failed validation"},
                                     "node_errors": {"1": {"class_type": "UNETLoader", "errors": [
                                         {"message": "Value not in list", "details": "unet_name: 'missing.safetensors'"}]}}},
                                    status_code=400)
            self.prompts.append(body["prompt"])
            self.jobs_seen += 1                       # its own count: tests empty ``prompts`` between steps
            pid = f"job{self.jobs_seen}"
            kinds = {n.get("class_type"): n for n in body["prompt"].values()}
            if "TextEncodeAceMusicFlash" in kinds or "EmptyLatentAudio" in kinds:
                self.music_jobs.add(pid)
            # A card like the one in the report: PyTorch's own convolution needs 12.25 GiB to decode ACE Music's
            # five-second (128-frame) chunks, and proportionally less for pieces smaller than a chunk.
            if self.card_free_gib is not None and "TextEncodeAceMusicFlash" in kinds:
                whole, tiled = kinds.get("VAEDecodeAudio"), kinds.get("VAEDecodeAudioTiled")
                frames = 128 if whole else min(128, tiled["inputs"]["tile_size"])
                need = 12.25 * frames / 128
                if need > self.card_free_gib:
                    self.failed[pid] = ("VAEDecodeAudio" if whole else "VAEDecodeAudioTiled",
                                        f"CUDA out of memory. Tried to allocate {need:.2f} GiB. GPU 0 has a total capacity of 23.98 GiB of which "
                                        f"{self.card_free_gib:.2f} GiB is free. Of the allocated memory 6.38 GiB is allocated by PyTorch, and 12.05 GiB is "
                                        "reserved by PyTorch but unallocated. If reserved but unallocated memory is large try setting")
            return {"prompt_id": pid}

        @self.app.get("/history/{pid}")
        async def history(pid: str):
            self.polls[pid] = self.polls.get(pid, 0) + 1
            if self.polls[pid] < 2:
                return {}
            if pid in self.failed:
                node, message = self.failed[pid]
                return {pid: {"status": {"status_str": "error", "completed": False, "messages": [
                    ["execution_start", {}], ["execution_error", {"node_type": node, "exception_message": message}]]}, "outputs": {}}}
            if pid in self.music_jobs:
                return {pid: {"status": {"status_str": "success", "completed": True},
                              "outputs": {"7": {"audio": [{"filename": f"{pid}.mp3", "subfolder": "partyofone", "type": "output"}]}}}}
            return {pid: {"status": {"status_str": "success", "completed": True},
                          "outputs": {"10": {"images": [{"filename": f"{pid}.png", "subfolder": "", "type": "output"}]}}}}

        @self.app.get("/view")
        async def view(filename: str = ""):
            from fastapi.responses import Response
            if filename.endswith(".mp3"):
                return Response(b"ID3" + filename.encode(), media_type="audio/mpeg")
            return Response(PNG, media_type="image/png")

        self.uploads: list[tuple[str, int]] = []       # (name, bytes) of reference pictures received
        self.unets = ["z_image_turbo_bf16.safetensors"]  # model files this ComfyUI has

        @self.app.post("/upload/image")
        async def upload(request: Request):
            form = await request.form()
            f = form["image"]
            self.uploads.append((f.filename, len(await f.read())))
            return {"name": f.filename, "subfolder": "", "type": "input"}

        self.music_jobs: set[str] = set()
        self.interrupts = 0
        self.nodes = {"UNETLoader", "CheckpointLoaderSimple", "TextEncodeAceMusicFlash", "SaveAudioMP3", "VAEDecodeAudioTiled"}   # kinds of node this ComfyUI knows
        self.card_free_gib: float | None = None          # set it, and decoding ACE Music needs room as it does on an AMD card
        self.failed: dict[str, tuple[str, str]] = {}
        self.jobs_seen = 0
        self.checkpoints = ["ace_music_v1_flash_int8_convrot.safetensors", "stable-audio-open-1.0.safetensors"]

        @self.app.get("/object_info/{node}")
        async def object_info(node: str):
            if node not in self.nodes:
                return {}
            return {node: {"input": {"required": {"unet_name": [list(self.unets)], "ckpt_name": [list(self.checkpoints)]}}}}

        @self.app.post("/interrupt")
        async def interrupt():
            self.interrupts += 1
            return {}

        @self.app.post("/free")
        async def free():
            self.frees += 1
            if self.held is not None and not self.sticky:
                self.held = 0
            return {}

        @self.app.get("/v1/audio/voices")
        async def voices():
            return {"voices": ["af_heart", "af_bella", "am_adam", "am_onyx", "bf_emma", "bm_george", "bm_lewis", "jf_alpha"]}

        @self.app.post("/v1/audio/speech")
        async def speech(request: Request):
            from fastapi.responses import Response
            body = await request.json()
            self.spoken.append(body)
            return Response(b"ID3" + body["input"].encode("utf-8"), media_type="audio/mpeg")

        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        self.port = sock.getsockname()[1]
        sock.close()
        self.server = uvicorn.Server(uvicorn.Config(self.app, host="127.0.0.1", port=self.port, log_level="error"))
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()
        for _ in range(100):
            if self.server.started:
                break
            time.sleep(0.05)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def stop(self):
        self.server.should_exit = True
        self.thread.join(timeout=3)
