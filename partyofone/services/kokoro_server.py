"""A small OpenAI-style speech server around Kokoro (the kokoro-onnx package).

Party of One copies this file into its voices folder and runs it with that
folder's own Python environment, so the game itself needs none of the speech
libraries. Standard library only, apart from Kokoro and numpy.

    python kokoro_server.py --model kokoro-v1.0.onnx --voices voices-v1.0.bin --port 8880
"""
from __future__ import annotations

import argparse
import io
import json
import threading
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LANGS = {"a": "en-us", "b": "en-gb", "e": "es", "f": "fr-fr", "h": "hi", "i": "it", "p": "pt-br"}
MAX_CHARS = 6000


def to_wav(samples, rate: int) -> bytes:
    try:
        import numpy as np
        pcm = (np.clip(np.asarray(samples, dtype="float32"), -1.0, 1.0) * 32767.0).astype("<i2").tobytes()
    except ImportError:                      # plain sequences work too, just more slowly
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


class Engine:
    def __init__(self, model: str, voices: str):
        from kokoro_onnx import Kokoro
        self.kokoro = Kokoro(model, voices)
        self.voices = sorted(self.kokoro.get_voices())
        self.lock = threading.Lock()

    def speak(self, text: str, voice: str, speed: float) -> bytes:
        lang = LANGS.get(voice[:1], "en-us")
        with self.lock:                      # one line at a time keeps the CPU for the game
            samples, rate = self.kokoro.create(text, voice=voice, speed=speed, lang=lang)
        return to_wav(samples, rate)


def make_handler(engine):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):   # quiet: the game keeps its own log
            pass

        def _send(self, code: int, body: bytes, kind: str = "application/json"):
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, data) -> None:
            self._send(code, json.dumps(data).encode("utf-8"))

        def do_GET(self):
            path = self.path.split("?")[0].rstrip("/")
            if path in ("/v1/audio/voices", "/audio/voices"):
                self._json(200, {"voices": engine.voices})
            elif path in ("/health", ""):
                self._json(200, {"status": "ok", "engine": "kokoro-onnx", "voices": len(engine.voices)})
            elif path in ("/v1/models", "/models"):
                self._json(200, {"object": "list", "data": [{"id": "kokoro", "object": "model"}]})
            else:
                self._json(404, {"error": "not found"})

        def do_POST(self):
            path = self.path.split("?")[0].rstrip("/")
            if path not in ("/v1/audio/speech", "/audio/speech"):
                return self._json(404, {"error": "not found"})
            try:
                length = int(self.headers.get("Content-Length") or 0)
                if not 0 < length <= 200_000:
                    return self._json(400, {"error": "missing or oversized request body"})
                req = json.loads(self.rfile.read(length))
                text = str(req.get("input") or "").strip()[:MAX_CHARS]
                voice = str(req.get("voice") or "")
                speed = min(2.0, max(0.5, float(req.get("speed") or 1.0)))
            except (ValueError, TypeError, AttributeError):
                return self._json(400, {"error": "the request body must be JSON with input and voice"})
            if not text:
                return self._json(400, {"error": "input is empty"})
            if voice not in engine.voices:
                return self._json(400, {"error": f"unknown voice '{voice}'"})
            try:
                audio = engine.speak(text, voice, speed)
            except Exception as e:          # keep serving whatever one line did
                return self._json(500, {"error": f"{type(e).__name__}: {e}"})
            self._send(200, audio, "audio/wav")

    return Handler


def main() -> None:
    ap = argparse.ArgumentParser(description="Kokoro speech server for Party of One")
    ap.add_argument("--model", required=True)
    ap.add_argument("--voices", required=True)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8880)
    args = ap.parse_args()
    engine = Engine(args.model, args.voices)
    server = ThreadingHTTPServer((args.host, args.port), make_handler(engine))
    server.daemon_threads = True
    print(f"Kokoro is listening on http://{args.host}:{args.port}/v1 with {len(engine.voices)} voices", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
