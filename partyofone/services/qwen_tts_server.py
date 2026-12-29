"""A small speech server around Qwen3-TTS (Apache 2.0, the qwen-tts package).

Party of One copies this file into its premium-voices folder and runs it with
that folder's own Python environment. It does two things Kokoro can't:

  design   make a new voice from a description in words ("a frail old woman,
           thin and a little shaky, kind") with the VoiceDesign model, and keep
           a short sample of it;
  speak    say any line in a kept voice, by cloning it from its sample with the
           Base model. A sample can also be a recording the player supplied.

Voices are files in one folder: <id>.wav (the sample) and <id>.json (what the
sample says, and how the voice was described). The game writes recordings there
itself; this server only reads them.

Speed is what this file is mostly about. The reference implementation makes sound
slower than it plays even on fast cards, so:

  * a turn's lines are cut into sentences and made side by side in one batch, which
    takes about as long as its longest sentence instead of the sum of them all;
  * both models stay on the card while there is room for both, so a turn that needs
    a new voice doesn't load one model, drop it and load the other;
  * every request is given a length limit that fits its text, so a line that fails
    to end can't run on for minutes;
  * every answer says where the time went.

/unload drops both models, so the card can go back to the language model.

    python qwen_tts_server.py --design-model DIR --clone-model DIR --voices-dir DIR --port 8881
"""
from __future__ import annotations

import argparse
import base64
import gc
import io
import json
import os
import re
import threading
import time
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SAMPLE_TEXT = "The lantern guttered as we crossed the bridge, and for a moment nobody spoke."   # about five seconds
MAX_CHARS = 1200
PIECE = 240               # the longest stretch of text made in one go, in characters
BATCH = 8                 # how many are made side by side
GAP = 0.22                # seconds of quiet between the sentences of one line
FRAMES = 12.5             # sound tokens per second of speech (the "12Hz" in the models' names)
ROOM_FOR_TWO = 7 * 1024 ** 3     # free video memory needed to load the second model beside the first


def pieces(text: str, limit: int = PIECE) -> list[str]:
    """A line cut into sentences, short ones joined to a neighbour and long ones cut at a comma."""
    text = " ".join((text or "").split())
    if not text:
        return []
    out: list[str] = []
    for sent in re.findall(r".+?(?:[.!?…]+[\"'”’)\]]*(?=\s|$)|$)", text):
        sent = sent.strip()
        while len(sent) > limit:                         # a very long sentence: cut at the last comma that fits, or a space
            cut = max(sent.rfind(c, 40, limit) for c in (", ", "; ", ": ", " — ", " - "))
            cut = cut + 1 if cut > 0 else sent.rfind(" ", 40, limit)
            cut = cut if cut > 0 else limit
            out.append(sent[:cut].strip())
            sent = sent[cut:].strip()
        if not sent:
            continue
        if out and (len(sent) < 28 or len(out[-1]) < 28) and len(out[-1]) + 1 + len(sent) <= limit:
            out[-1] += " " + sent                        # "Aye." on its own sounds clipped, and wastes a slot
        else:
            out.append(sent)
    return out


def budget(texts: list[str]) -> int:
    """The most sound tokens a batch may run to: about twice what its longest text needs to be said."""
    longest = max((len(t) for t in texts), default=0)
    return int(max(96, min(2048, (longest / 9 + 4) * FRAMES)))
VOICE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,80}$")


def to_wav(samples, rate: int) -> bytes:
    try:
        import numpy as np
        pcm = (np.clip(np.asarray(samples, dtype="float32"), -1.0, 1.0) * 32767.0).astype("<i2").tobytes()
    except ImportError:
        import struct
        vals = [int(max(-1.0, min(1.0, float(x))) * 32767.0) for x in samples]
        pcm = struct.pack(f"<{len(vals)}h", *vals)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(int(rate))
        w.writeframes(pcm)
    return buf.getvalue()


def join(parts: list, rate: int):
    """One line's sentences end to end, with a short quiet between them."""
    try:
        import numpy as np
        quiet = np.zeros(int(GAP * rate), dtype="float32")
        seq = []
        for k, part in enumerate(parts):
            seq += ([quiet] if k else []) + [np.asarray(part, dtype="float32").reshape(-1)]
        return np.concatenate(seq) if seq else quiet[:0]
    except ImportError:
        out: list = []
        for k, part in enumerate(parts):
            out += ([0.0] * int(GAP * rate) if k else []) + list(part)
        return out


class Engine:
    def __init__(self, design_model: str, clone_model: str, voices_dir: str, device: str = "auto", batch: int = BATCH):
        import torch
        self.torch = torch
        self.batch = max(1, min(16, int(batch)))        # how many sentences are made side by side (1: one after another)
        self.paths = {"design": design_model, "clone": clone_model}
        self.models: dict = {}
        self.prompts: dict = {}                 # voice id -> (file time, clone prompt), while the Base model is loaded
        self.dir = Path(voices_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()
        self.device = "cuda:0" if device != "cpu" and torch.cuda.is_available() else "cpu"
        self.clock: dict = {}                   # where the time of the request in hand has gone

    # ---------------------------------------------------------------- models
    def free(self) -> int:
        """Video memory nobody is using, in bytes (0 when that can't be told)."""
        try:
            return int(self.torch.cuda.mem_get_info()[0]) if self.device.startswith("cuda") else 0
        except Exception:
            return 0

    def _model(self, kind: str):
        if kind not in self.models:
            others = [k for k in self.models if k != kind]
            if others and self.free() < ROOM_FOR_TWO:          # no room for both: one at a time
                self._drop(others)
            from qwen_tts import Qwen3TTSModel
            want = os.environ.get("PARTYOFONE_TTS_DTYPE", "")
            dtype = getattr(self.torch, want, None) if want else None
            if dtype is None:
                dtype = self.torch.bfloat16 if self.device.startswith("cuda") else self.torch.float32
            started = time.time()
            self.models[kind] = Qwen3TTSModel.from_pretrained(self.paths[kind], device_map=self.device, dtype=dtype)
            self._spent("load", started)
        return self.models[kind]

    def _drop(self, kinds) -> None:
        for kind in list(kinds):
            self.models.pop(kind, None)
            if kind == "clone":
                self.prompts.clear()
        gc.collect()
        if self.device.startswith("cuda"):
            self.torch.cuda.empty_cache()

    def unload(self) -> None:
        with self.lock:
            self._drop(list(self.models))

    def held(self) -> int:
        """Video memory this process is holding, in bytes."""
        try:
            return int(self.torch.cuda.memory_reserved()) if self.device.startswith("cuda") else 0
        except Exception:
            return 0

    def _spent(self, what: str, started: float) -> None:
        self.clock[what] = round(self.clock.get(what, 0.0) + time.time() - started, 2)

    def _begin(self) -> None:
        self.clock = {"load": 0.0, "design": 0.0, "speak": 0.0, "audio": 0.0, "pieces": 0, "batches": 0, "device": self.device}

    # ---------------------------------------------------------------- voices
    def voices(self) -> list[str]:
        return sorted(p.stem for p in self.dir.glob("*.wav"))

    def profile(self, vid: str) -> dict:
        try:
            return json.loads((self.dir / f"{vid}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def design_many(self, wanted: list[dict], language: str = "English") -> dict:
        """Invent voices from descriptions, all in one batch, and keep a sample of each."""
        with self.lock:
            self._begin()
            model = self._model("design")
            made = []
            for i in range(0, len(wanted), self.batch):
                group = wanted[i:i + self.batch]
                started = time.time()
                try:
                    wavs, rate = model.generate_voice_design(
                        text=[SAMPLE_TEXT] * len(group), language=[language] * len(group),
                        instruct=[g["description"] for g in group], max_new_tokens=budget([SAMPLE_TEXT]))
                    if len(wavs) != len(group):
                        raise RuntimeError("the batch came back the wrong size")
                except Exception:                              # whatever went wrong with the batch, one at a time still works
                    if len(group) == 1:
                        raise
                    wavs = []
                    for g in group:
                        one, rate = model.generate_voice_design(text=SAMPLE_TEXT, language=language, instruct=g["description"],
                                                                max_new_tokens=budget([SAMPLE_TEXT]))
                        wavs.append(one[0])
                self._spent("design", started)
                for g, wav in zip(group, wavs):
                    audio = to_wav(wav, rate)
                    (self.dir / f"{g['id']}.wav").write_bytes(audio)
                    (self.dir / f"{g['id']}.json").write_text(json.dumps(
                        {"kind": "design", "text": SAMPLE_TEXT, "description": g["description"]}, indent=1), encoding="utf-8")
                    self.prompts.pop(g["id"], None)
                    made.append({"id": g["id"], "seconds": round((len(audio) - 44) / 2 / rate, 1)})
            return {"voices": made, "timing": dict(self.clock)}

    def design(self, vid: str, description: str, language: str = "English") -> dict:
        return self.design_many([{"id": vid, "description": description}], language)["voices"][0]

    def _prompt(self, model, vid: str):
        """What the Base model needs to speak as a kept voice: worked out once, then reused for every line."""
        wav = self.dir / f"{vid}.wav"
        if not wav.is_file():
            raise LookupError(f"unknown voice '{vid}'")
        stamp = wav.stat().st_mtime
        hit = self.prompts.get(vid)
        if not hit or hit[0] != stamp:
            said = (self.profile(vid).get("text") or "").strip()
            prompt = model.create_voice_clone_prompt(ref_audio=str(wav), ref_text=said or None, x_vector_only_mode=not said)
            self.prompts[vid] = hit = (stamp, prompt)
        return hit[1]

    def speak_many(self, lines: list[dict], language: str = "Auto") -> dict:
        """Say several lines, each in its own kept voice. Every line is cut into sentences and the sentences
        are made a batch at a time; each line's sentences are then joined, with a short quiet between them."""
        for line in lines:
            if not (self.dir / f"{line['voice']}.wav").is_file():
                raise LookupError(f"unknown voice '{line['voice']}'")
        with self.lock:
            self._begin()
            model = self._model("clone")
            work = []                                          # (line number, text, voice prompt)
            for n, line in enumerate(lines):
                prompt = self._prompt(model, line["voice"])
                work += [(n, piece, prompt) for piece in pieces(line["text"])]
            got: list[list] = [[] for _ in lines]
            rate = 24000
            for i in range(0, len(work), self.batch):
                group = work[i:i + self.batch]
                texts = [w[1] for w in group]
                started = time.time()
                try:
                    wavs, rate = model.generate_voice_clone(
                        text=texts, language=[language] * len(group),
                        voice_clone_prompt=[w[2][0] for w in group], max_new_tokens=budget(texts))
                    if len(wavs) != len(group):
                        raise RuntimeError("the batch came back the wrong size")
                except Exception:
                    if len(group) == 1:
                        raise
                    wavs = []
                    for _, text, prompt in group:              # the old way: one after another
                        one, rate = model.generate_voice_clone(text=text, language=language, voice_clone_prompt=prompt,
                                                               max_new_tokens=budget([text]))
                        wavs.append(one[0])
                self._spent("speak", started)
                self.clock["batches"] += 1
                self.clock["pieces"] += len(group)
                for (n, _, _), wav in zip(group, wavs):
                    got[n].append(wav)
            audio = []
            for parts in got:
                data = to_wav(join(parts, rate), rate)
                self.clock["audio"] = round(self.clock["audio"] + (len(data) - 44) / 2 / rate, 2)
                audio.append(data)
            return {"audio": audio, "timing": dict(self.clock)}

    def speak(self, text: str, vid: str, language: str = "Auto") -> bytes:
        """Say a line in a kept voice."""
        return self.speak_many([{"text": text, "voice": vid}], language)["audio"][0]


def make_handler(engine):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):
            pass

        def _send(self, code: int, body: bytes, kind: str = "application/json"):
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, data) -> None:
            self._send(code, json.dumps(data).encode("utf-8"))

        def _body(self) -> dict:
            length = int(self.headers.get("Content-Length") or 0)
            if not 0 < length <= 400_000:
                raise ValueError("missing or oversized request body")
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError("the request body must be a JSON object")
            return data

        def do_GET(self):
            path = self.path.split("?")[0].rstrip("/")
            if path in ("/v1/audio/voices", "/audio/voices"):
                self._json(200, {"voices": engine.voices()})
            elif path in ("/health", ""):
                self._json(200, {"status": "ok", "engine": "qwen3-tts", "device": engine.device,
                                 "loaded": sorted(engine.models), "held": engine.held(), "free": engine.free()})
            else:
                self._json(404, {"error": "not found"})

        def do_POST(self):
            path = self.path.split("?")[0].rstrip("/")
            try:
                if path == "/unload":
                    engine.unload()
                    return self._json(200, {"status": "ok", "held": engine.held()})
                req = self._body()
                if path in ("/v1/voices/design", "/voices/design"):
                    many = isinstance(req.get("voices"), list)
                    wanted = [{"id": str(v.get("id") or ""), "description": str(v.get("description") or "").strip()[:600]}
                              for v in (req["voices"] if many else [req]) if isinstance(v, dict)][:40]
                    if not wanted or any(not VOICE_ID.match(v["id"]) or not v["description"] for v in wanted):
                        return self._json(400, {"error": "design needs an id and a description"})
                    done = engine.design_many(wanted, str(req.get("language") or "English"))
                    return self._json(200, done if many else done["voices"][0])
                if path in ("/v1/audio/speech/batch", "/audio/speech/batch"):
                    lines = [{"text": str(x.get("text") or "").strip()[:MAX_CHARS], "voice": str(x.get("voice") or "")}
                             for x in (req.get("lines") or []) if isinstance(x, dict)][:60]
                    if not lines or any(not x["text"] or not VOICE_ID.match(x["voice"]) for x in lines):
                        return self._json(400, {"error": "each line needs text and a voice"})
                    done = engine.speak_many(lines, str(req.get("language") or "Auto"))
                    return self._json(200, {"audio": [base64.b64encode(a).decode("ascii") for a in done["audio"]],
                                            "timing": done["timing"]})
                if path in ("/v1/audio/speech", "/audio/speech"):
                    text, vid = str(req.get("input") or "").strip()[:MAX_CHARS], str(req.get("voice") or "")
                    if not text or not VOICE_ID.match(vid):
                        return self._json(400, {"error": "speech needs input and a voice"})
                    return self._send(200, engine.speak(text, vid, str(req.get("language") or "Auto")), "audio/wav")
                return self._json(404, {"error": "not found"})
            except LookupError as e:
                self._json(404, {"error": str(e)})
            except (ValueError, TypeError) as e:
                self._json(400, {"error": str(e)})
            except Exception as e:              # a failed line must not take the server down
                self._json(500, {"error": f"{type(e).__name__}: {e}"[:400]})

    return Handler


def main() -> None:
    ap = argparse.ArgumentParser(description="Qwen3-TTS speech server for Party of One")
    ap.add_argument("--design-model", required=True)
    ap.add_argument("--clone-model", required=True)
    ap.add_argument("--voices-dir", required=True)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8881)
    ap.add_argument("--device", default="auto", choices=["auto", "cpu"])
    ap.add_argument("--batch", type=int, default=BATCH, help="sentences made side by side; 1 makes them one after another")
    args = ap.parse_args()
    engine = Engine(args.design_model, args.clone_model, args.voices_dir, args.device, args.batch)
    server = ThreadingHTTPServer((args.host, args.port), make_handler(engine))
    server.daemon_threads = True
    print(f"Qwen3-TTS is listening on http://{args.host}:{args.port} (device: {engine.device})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
