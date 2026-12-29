"""Speaking your turn: the speech-to-text helper, its installer, and the way the page reaches it."""
import asyncio
import io
import json
import struct
import sys
import tarfile
import threading
import wave
from http.server import ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from partyofone.config import load_settings, save_settings
from partyofone.server import app as server
from partyofone.services import CORE, ORDER, ears
from partyofone.services.manager import Manager

STAND_INS = Path(__file__).parent / "stand_ins"


def wav_bytes(seconds: float, rate: int = 16000, channels: int = 1) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(channels); w.setsampwidth(2); w.setframerate(rate)
        w.writeframes(struct.pack("<h", 1200) * int(seconds * rate) * channels)
    return out.getvalue()


def model_files(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    for name in ("small.en-encoder.int8.onnx", "small.en-decoder.int8.onnx", "small.en-tokens.txt"):
        (folder / name).write_bytes(b"x")
    return folder


def test_the_listening_server_writes_down_what_it_hears(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(STAND_INS / "sherpa"))
    log = tmp_path / "log"
    monkeypatch.setenv("FAKE_SHERPA_LOG", str(log))
    sys.modules.pop("sherpa_onnx", None)
    sys.modules.pop("partyofone.services.stt_server", None)
    from partyofone.services import stt_server as srv
    folder = model_files(tmp_path / "model")
    (folder / "small.en-encoder.onnx").write_bytes(b"big")              # the full-size copy is never the one picked
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), srv.make_handler(srv.Ears(str(folder), 1)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        assert httpx.get(base + "/health").json() == {"status": "ok", "engine": "whisper small.en"}
        assert json.loads(log.read_text()) == {"encoder": "small.en-encoder.int8.onnx", "decoder": "small.en-decoder.int8.onnx",
                                               "tokens": "small.en-tokens.txt", "language": "en", "task": "transcribe", "threads": 1}
        say = lambda body: httpx.post(base + "/transcribe", content=body)
        assert say(wav_bytes(3)).json() == {"text": "3.0 seconds at 16000", "seconds": 3.0}
        assert say(wav_bytes(2, rate=24000, channels=2)).json() == {"text": "2.0 seconds at 24000", "seconds": 2.0}       # stereo is mixed down
        # Whisper hears half a minute at a time: a longer turn is taken in stretches and joined
        assert say(wav_bytes(60)).json() == {"text": "28.0 seconds at 16000 28.0 seconds at 16000 4.0 seconds at 16000", "seconds": 60.0}
        assert say(wav_bytes(28.1)).json()["text"] == "28.0 seconds at 16000"                  # a sliver left over is not worth a pass
        assert say(b"RIFF" + b"\0" * 100).status_code == 400 and "isn't audio" in say(b"not a recording at all, just some words in a row").json()["error"]
        assert say(b"tiny").status_code == 400
        assert httpx.get(base + "/nothing").status_code == 404 and httpx.post(base + "/nothing", content=b"x").status_code == 404
    finally:
        httpd.shutdown()
        sys.modules.pop("sherpa_onnx", None)
        sys.modules.pop("partyofone.services.stt_server", None)


def test_only_the_three_model_files_are_taken_from_the_archive(tmp_path):
    archive = tmp_path / "model.tar.bz2"
    with tarfile.open(archive, "w:bz2") as t:
        def add(name, body=b"data", kind=tarfile.REGTYPE, link=""):
            info = tarfile.TarInfo(name); info.size = len(body) if kind == tarfile.REGTYPE else 0; info.type = kind; info.linkname = link
            t.addfile(info, io.BytesIO(body) if kind == tarfile.REGTYPE else None)
        add("sherpa-onnx-whisper-small.en/small.en-encoder.int8.onnx", b"enc")
        add("sherpa-onnx-whisper-small.en/small.en-decoder.int8.onnx", b"dec")
        add("sherpa-onnx-whisper-small.en/small.en-tokens.txt", b"tok")
        add("sherpa-onnx-whisper-small.en/small.en-encoder.onnx", b"the big one")
        add("sherpa-onnx-whisper-small.en/test_wavs/0.wav", b"RIFF")
        add("../../outside-decoder.int8.onnx", b"sneaky")                                   # lands inside, under its bare name
        add("sherpa-onnx-whisper-small.en/link-tokens.txt", kind=tarfile.SYMTYPE, link="/etc/passwd")
        add("sherpa-onnx-whisper-small.en/.hidden-tokens.txt", b"no")
    dest = tmp_path / "home" / "model"
    kept = ears.unpack(archive, dest)
    assert sorted(p.name for p in dest.iterdir()) == ["outside-decoder.int8.onnx", "small.en-decoder.int8.onnx", "small.en-encoder.int8.onnx", "small.en-tokens.txt"]
    assert sorted(kept) == sorted(p.name for p in dest.iterdir())
    assert not (tmp_path / "outside-decoder.int8.onnx").exists() and not any(p.is_symlink() for p in dest.iterdir())
    assert (dest / "small.en-encoder.int8.onnx").read_bytes() == b"enc"


class Releases:
    """Stands in for the model's download page."""
    def __init__(self, archive: bytes):
        from http.server import BaseHTTPRequestHandler
        outer = self
        self.asked: list[str] = []

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                outer.asked.append(self.path)
                self.send_response(200); self.send_header("Content-Length", str(len(archive))); self.end_headers(); self.wfile.write(archive)
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()


def free_port() -> int:
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_setup_installs_speaking_your_turn_only_when_asked(tmp_path, monkeypatch):
    monkeypatch.setenv("PARTYOFONE_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("PARTYOFONE_NO_AUTOSTART", raising=False)
    bins = tmp_path / "bin"; bins.mkdir()
    (bins / "uv").write_text("#!/bin/sh\nexit 0\n"); (bins / "uv").chmod(0o755)
    monkeypatch.setenv("PATH", f"{bins}:/usr/bin:/bin")
    packed = io.BytesIO()
    with tarfile.open(fileobj=packed, mode="w:bz2") as t:
        for name in ("small.en-encoder.int8.onnx", "small.en-decoder.int8.onnx", "small.en-tokens.txt", "small.en-decoder.onnx"):
            info = tarfile.TarInfo("sherpa-onnx-whisper-small.en/" + name); info.size = 3
            t.addfile(info, io.BytesIO(b"abc"))
    site = Releases(packed.getvalue())
    monkeypatch.setattr(ears, "RELEASE", site.url)
    monkeypatch.setattr(ears, "PORT", free_port())
    monkeypatch.setattr(ears, "URL", f"http://127.0.0.1:{ears.PORT}")
    ran: list[list[str]] = []

    async def fake_run(argv, rep, cwd=None, env=None):
        ran.append([str(a) for a in argv])
        if argv[1:2] == ["venv"]:
            (Path(str(argv[-1])) / "bin").mkdir(parents=True)
            (Path(str(argv[-1])) / "bin" / "python").symlink_to(sys.executable)

    monkeypatch.setattr(ears, "run_cmd", fake_run)
    # the helper it starts is the real script, run against the stand-in library
    monkeypatch.setattr(ears, "clean_env", lambda: {"PATH": "/usr/bin:/bin", "PYTHONPATH": str(STAND_INS / "sherpa")})
    assert "ears" in ORDER and "ears" not in CORE                             # "Install everything" leaves it out
    m = Manager()

    async def go():
        before = (await m.status())["parts"]["ears"]
        assert before["optional"] and not before["installed"] and not before["running"] and before["size"] == "about 0.7 GB"
        assert not load_settings().listen_enabled
        m.begin(["ears"])
        while m.busy():
            await asyncio.sleep(0.05)
        rep, after = m.reports["ears"].snapshot(), (await m.status())["parts"]["ears"]
        heard = await ears.transcribe(wav_bytes(2)) if after["running"] else None
        await m.stop("ears")
        return rep, after, heard, await ears.running()

    rep, after, heard, still = asyncio.run(go())
    assert rep["state"] == "done", rep
    assert after["installed"] and after["running"] and after["enabled"] and "Speak button" in after["detail"]
    assert heard == {"text": "2.0 seconds at 16000", "seconds": 2.0} and not still
    assert load_settings().listen_enabled                                     # switched on by installing it
    cmds = [" ".join(c) for c in ran]
    assert any(" venv " in c for c in cmds) and any(c.endswith("pip install --python " + str(ears.python()) + " sherpa-onnx numpy") for c in cmds)
    assert site.asked == ["/sherpa-onnx-whisper-small.en.tar.bz2"]
    assert sorted(p.name for p in ears.model_dir().iterdir()) == ["small.en-decoder.int8.onnx", "small.en-encoder.int8.onnx", "small.en-tokens.txt"]
    assert not (ears.home() / ears.ARCHIVE).exists()                          # the archive isn't kept
    site.httpd.shutdown()


@pytest.fixture
def table(monkeypatch):
    with TestClient(server.app) as client:
        yield client


def test_the_page_can_have_a_turn_written_down(table, monkeypatch):
    assert table.get("/api/listen").json() == {"installed": False, "enabled": False, "send": False, "size": "about 0.7 GB"}
    r = table.post("/api/listen", content=wav_bytes(1), headers={"Content-Type": "audio/wav"})
    assert r.status_code == 400 and "Open Setup" in r.json()["error"]
    assert table.post("/api/listen/warm").json() == {"ready": False}

    sent: list[int] = []

    async def heard(wav):
        sent.append(len(wav))
        return {"text": "  I cast   Fire Bolt\nat the goblin. ", "seconds": 2.0}

    async def up(part):
        return part == "ears"

    monkeypatch.setattr(ears, "installed", lambda: True)
    monkeypatch.setattr(server.manager, "ensure", up)
    monkeypatch.setattr(ears, "transcribe", heard)
    assert table.post("/api/listen/warm").json() == {"ready": True}
    wav = wav_bytes(2)
    assert table.post("/api/listen", content=wav, headers={"Content-Type": "audio/wav"}).json() == {"text": "I cast Fire Bolt at the goblin.", "seconds": 2.0}
    assert sent == [len(wav)]
    assert table.post("/api/listen", content=b"x" * 10).status_code == 400                       # nothing was said
    assert table.post("/api/listen", content=b"x" * 6_000_001).status_code == 400                # far more than a minute
    assert sent == [len(wav)]

    # the Speak button is shown only when it is installed and switched on
    s = load_settings()
    assert table.get("/api/listen").json()["enabled"] is False
    body = table.get("/api/settings").json(); body["listen_enabled"] = True; body["listen_send"] = True
    assert table.put("/api/settings", json=body).status_code == 200
    assert table.get("/api/listen").json() == {"installed": True, "enabled": True, "send": True, "size": "about 0.7 GB"}
    save_settings(s)

    async def down(part):
        return False

    monkeypatch.setattr(server.manager, "ensure", down)
    r = table.post("/api/listen", content=wav)
    assert r.status_code == 502 and "didn't start" in r.json()["error"]
