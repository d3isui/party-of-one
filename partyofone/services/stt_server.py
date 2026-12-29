"""A small speech-to-text server for Party of One: Whisper (small.en), run on the processor by sherpa-onnx.

    GET  /health       -> {"status": "ok", "engine": ...}
    POST /transcribe   a WAV file in the body -> {"text": "what was said", "seconds": 3.2}

The game starts this itself; it is not meant to be reached from anywhere but this computer.
"""
from __future__ import annotations

import argparse
import array
import io
import json
import os
import sys
import threading
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import sherpa_onnx

WINDOW = 28           # seconds: Whisper hears half a minute at a time, so longer speech is taken in stretches


def samples_of(data: bytes) -> tuple[int, list | object]:
    """Mono samples between -1 and 1, and their rate, from a 16-bit WAV file."""
    with wave.open(io.BytesIO(data)) as w:
        if w.getsampwidth() != 2:
            raise ValueError("only 16-bit WAV audio is understood")
        rate, channels, frames = w.getframerate(), w.getnchannels(), w.readframes(w.getnframes())
    pcm = array.array("h", frames)
    if sys.byteorder == "big":
        pcm.byteswap()
    if channels > 1:
        pcm = array.array("h", (sum(pcm[i:i + channels]) // channels for i in range(0, len(pcm) - channels + 1, channels)))
    try:
        import numpy as np
        return rate, np.frombuffer(pcm.tobytes(), dtype=np.int16).astype(np.float32) / 32768.0
    except ImportError:
        return rate, [x / 32768.0 for x in pcm]


class Ears:
    def __init__(self, folder: str, threads: int):
        pick = lambda end: next(os.path.join(folder, f) for f in sorted(os.listdir(folder)) if f.endswith(end))
        self.lock = threading.Lock()
        self.rec = sherpa_onnx.OfflineRecognizer.from_whisper(encoder=pick("encoder.int8.onnx"), decoder=pick("decoder.int8.onnx"),
                                                              tokens=pick("tokens.txt"), language="en", task="transcribe", num_threads=threads)

    def hear(self, data: bytes) -> dict:
        rate, samples = samples_of(data)
        step, said = rate * WINDOW, []
        with self.lock:
            for i in range(0, max(len(samples), 1), step):
                piece = samples[i:i + step]
                if len(piece) < rate // 5:
                    continue
                s = self.rec.create_stream()
                s.accept_waveform(rate, piece)
                self.rec.decode_stream(s)
                said.append(s.result.text.strip())
        return {"text": " ".join(x for x in said if x), "seconds": round(len(samples) / rate, 1)}


def make_handler(ears: Ears):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _json(self, code: int, body: dict):
            raw = json.dumps(body).encode()
            self.send_response(code); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(raw)))
            self.end_headers(); self.wfile.write(raw)

        def do_GET(self):
            self._json(200, {"status": "ok", "engine": "whisper small.en"}) if self.path == "/health" else self._json(404, {"error": "not found"})

        def do_POST(self):
            if self.path != "/transcribe":
                return self._json(404, {"error": "not found"})
            n = int(self.headers.get("Content-Length") or 0)
            if not 44 < n <= 8_000_000:
                return self._json(400, {"error": "send a WAV recording of up to four minutes"})
            try:
                self._json(200, ears.hear(self.rfile.read(n)))
            except (wave.Error, ValueError, EOFError) as e:
                self._json(400, {"error": f"that isn't audio this can read ({e})"})
    return Handler


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8882)
    ap.add_argument("--model-dir", required=True)
    ap.add_argument("--threads", type=int, default=max(2, min(8, (os.cpu_count() or 4) // 2)))
    a = ap.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", a.port), make_handler(Ears(a.model_dir, a.threads)))
    print(f"listening on 127.0.0.1:{a.port}", flush=True)
    server.serve_forever()
