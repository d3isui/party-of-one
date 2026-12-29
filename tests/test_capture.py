"""Recording what is playing on the computer, for the narrator's voice sample. A stand-in recorder
plays the part of the sound system's own (parec / pw-record)."""
import array
import io
import os
import sys
import time
import wave
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from partyofone.media import capture

RECORDERS = Path(__file__).parent / "stand_ins" / "recorders"


@pytest.fixture
def listening(monkeypatch):
    for name in ("parec", "pw-record"):
        (RECORDERS / name).chmod(0o755)
    monkeypatch.setenv("PATH", f"{RECORDERS}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_RECORDER_PYTHON", sys.executable)
    monkeypatch.setenv("FAKE_RECORDER", "tone")
    from partyofone.server.app import app
    with TestClient(app) as client:              # one server thread for the whole test, as when the game runs
        yield client
    assert capture._current is None and gone()   # closing the game drops any recording and stops the recorder


def until(client, want, seconds=8.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        st = client.get("/api/voices/capture").json()
        if want(st):
            return st
        time.sleep(0.1)
    raise AssertionError(f"never happened; last status {st}")


def sound(audio: bytes):
    with wave.open(io.BytesIO(audio)) as w:
        assert (w.getnchannels(), w.getsampwidth(), w.getframerate()) == (1, 2, capture.RATE)
        return array.array("h", w.readframes(w.getnframes()))


def folders():
    import tempfile
    return list(Path(tempfile.gettempdir()).glob("partyofone-listen-*"))


def recorders():
    """Stand-in recorders still running, as (pid, command line)."""
    found = []
    for p in Path("/proc").iterdir():
        if p.name.isdigit():
            try:
                cmd = (p / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace")
            except OSError:
                continue
            if "fake_recorder.py" in cmd:
                found.append((int(p.name), cmd))
    return found


def gone(seconds=3.0):
    end = time.monotonic() + seconds
    while recorders() and time.monotonic() < end:
        time.sleep(0.05)
    return not recorders()


@pytest.mark.parametrize("tool", ["parec", "pw-record"])
def test_record_what_is_playing(listening, monkeypatch, tool):
    client = listening
    if tool == "pw-record":                      # as on a machine without parec: the WAV-writing recorder is used
        real = capture.shutil.which
        monkeypatch.setattr(capture.shutil, "which", lambda name: None if name == "parec" else real(name))
    began = time.monotonic()
    st = client.post("/api/voices/capture/start").json()
    assert st["recording"] and st["tool"] == tool and not st["heard"] and st["seconds"] == 0
    st = until(client, lambda s: s["seconds"] >= 1.0)
    assert st["heard"] and st["level"] > 0.2 and st["recording"]
    r = client.post("/api/voices/capture/stop")
    ran = time.monotonic() - began
    assert r.status_code == 200 and r.headers["content-type"] == "audio/wav" and r.headers["cache-control"] == "no-store"
    a = sound(r.content)
    seconds = len(a) / capture.RATE
    assert 1.0 <= seconds <= ran - 1.0                        # the second and a half of quiet before the sound is cut...
    assert max(abs(x) for x in a[:capture.RATE // 10]) == 0 and max(a) > 8000   # ...but for a short lead-in
    assert gone() and not folders()
    assert client.get("/api/voices/capture").json() == {"recording": False, "finished": False, "seconds": 0, "level": 0, "heard": False}
    again = client.post("/api/voices/capture/stop")
    assert again.status_code == 400 and "no recording" in again.json()["error"]


def test_silence_and_a_recorder_that_cannot_listen(listening, monkeypatch):
    client = listening
    monkeypatch.setenv("FAKE_RECORDER", "silence")
    assert client.post("/api/voices/capture/start").status_code == 200
    until(client, lambda s: s["elapsed"] >= 1.2)
    assert not client.get("/api/voices/capture").json()["heard"]
    r = client.post("/api/voices/capture/stop")
    assert r.status_code == 400 and "Only silence" in r.json()["error"] and not folders()
    # the sound system turns the recorder away: say so, in its own words
    monkeypatch.setenv("FAKE_RECORDER", "refuse")
    r = client.post("/api/voices/capture/start")
    assert r.status_code == 400 and "Connection refused" in r.json()["error"] and "PipeWire or PulseAudio" in r.json()["error"]
    assert not folders() and not client.get("/api/voices/capture").json()["recording"]
    # no recorder on the machine at all: say what to install
    monkeypatch.setattr(capture.shutil, "which", lambda name: None)
    r = client.post("/api/voices/capture/start")
    assert r.status_code == 400 and "pacman -S libpulse" in r.json()["error"]


def test_it_stops_itself_and_one_at_a_time(listening, monkeypatch):
    client = listening
    monkeypatch.setattr(capture, "KEEP_SECONDS", 1)
    client.post("/api/voices/capture/start")
    first = capture._current.proc
    client.post("/api/voices/capture/start")                  # pressing Record again starts over
    assert first.poll() is not None and len(folders()) == 1 and len(recorders()) == 1    # the first one is really gone, not orphaned
    st = until(client, lambda s: s["finished"])
    assert "1 seconds" in st["why"] and st["seconds"] <= 1.0 and capture._current.proc.poll() is not None
    a = sound(client.post("/api/voices/capture/stop").content)
    assert 0.9 <= len(a) / capture.RATE <= 1.0
    # a recording that runs on with nothing to hear is ended too
    monkeypatch.setenv("FAKE_RECORDER", "silence")
    monkeypatch.setattr(capture, "LISTEN_SECONDS", 1)
    client.post("/api/voices/capture/start")
    st = until(client, lambda s: s["finished"])
    assert "stops after 1 seconds" in st["why"]
    assert client.delete("/api/voices/capture").json() == {"ok": True} and not folders()
    # dropped mid-recording, and closing the game mid-recording (the fixture checks that one): nothing is left listening
    monkeypatch.setattr(capture, "LISTEN_SECONDS", 90)
    client.post("/api/voices/capture/start")
    assert len(recorders()) == 1
    client.delete("/api/voices/capture")
    assert gone()
    client.post("/api/voices/capture/start")
    assert len(recorders()) == 1


def test_only_the_games_own_page_may_listen(listening):
    client = listening
    for headers in ({"Host": "evil.example"}, {"Origin": "https://evil.example"}, {"Sec-Fetch-Site": "cross-site"},
                    {"Sec-Fetch-Site": "same-site", "Origin": "http://localhost:9999"}):
        for method, path in (("post", "/api/voices/capture/start"), ("get", "/api/voices/capture"), ("post", "/api/voices/capture/stop"),
                             ("delete", "/api/voices/capture")):
            assert getattr(client, method)(path, headers=headers).status_code == 403, (headers, path)
    assert capture._current is None and not folders()
    ok = client.post("/api/voices/capture/start", headers={"Sec-Fetch-Site": "same-origin", "Origin": "http://testserver"})
    assert ok.status_code == 200
    assert client.delete("/api/voices/capture", headers={"Sec-Fetch-Site": "same-origin"}).status_code == 200
