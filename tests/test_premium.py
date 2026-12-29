"""Premium voices (Qwen3-TTS), against a stand-in for the qwen-tts package: voices made from
descriptions, the narrator's own voice, the batch recording after a turn, and the GPU hand-off."""
import asyncio
import base64
import io
import json
import math
import shutil
import struct
import sys
import threading
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from partyofone.config import Settings, load_settings, save_settings
from partyofone.game import voicing
from partyofone.game.engine import Engine
from partyofone.game.state import Campaign, save_campaign
from partyofone.media.speech import VoiceError
from partyofone.paths import data_dir, media_dir
from partyofone.services import comfy, placement, premium, system
from partyofone.services.manager import CORE, ORDER, Manager, manager

from fake_server import FakeLLM
from test_engine import party
from test_services import fake_sysfs, free_port

STAND_INS = Path(__file__).parent / "stand_ins"


def wav_bytes(seconds: float, rate: int = 24000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        n = int(seconds * rate)
        w.writeframes(struct.pack(f"<{n}h", *[int(9000 * math.sin(i / 20)) for i in range(n)]))
    return buf.getvalue()


def calls(log: Path) -> list[dict]:
    return [json.loads(line) for line in log.read_text().splitlines()] if log.is_file() else []


@pytest.fixture
def studio(tmp_path, monkeypatch):
    """A machine where premium voices are 'installed': the real server script, run with stand-in libraries."""
    monkeypatch.setenv("PARTYOFONE_HOME", str(tmp_path / "home"))
    log = tmp_path / "qwen.log"
    monkeypatch.setenv("FAKE_QWEN_LOG", str(log))
    monkeypatch.setattr(premium, "PORT", free_port())
    monkeypatch.setattr(premium, "URL", f"http://127.0.0.1:{premium.PORT}")
    home = premium.home()
    (home / ".venv" / "bin").mkdir(parents=True)
    (home / ".venv" / "bin" / "python").symlink_to(sys.executable)
    for kind in premium.MODELS:
        premium.model_dir(kind).mkdir(parents=True)
        (premium.model_dir(kind) / "config.json").write_text("{}")
    premium.marker().write_text("ok")
    shutil.copyfile(STAND_INS / "qwen_tts.py", home / "qwen_tts.py")            # found beside the server script
    shutil.copyfile(STAND_INS / "torch_stub" / "torch.py", home / "torch.py")
    assert premium.installed()
    llm = FakeLLM()
    placement._is_ollama.clear()
    s = Settings(backend="openai", base_url=llm.url, model="fake-27b", voice_enabled=True, voice_engine="premium",
                 comfy_url="http://127.0.0.1:9")
    save_settings(s)
    import random
    camp = Campaign(party=party(random.Random(3)))
    eng = Engine(camp)
    eng.set_scene("The Gilded Eel", "A low tavern on stilts.")
    eng.introduce_npc("Granny Wren", "herb-seller", "A frail old woman, bent almost double, with bright eyes.",
                      voice="a frail, thin, slightly shaky old woman's voice, kind and slow")
    save_campaign(camp)
    yield {"llm": llm, "log": log, "settings": s, "camp": camp}
    manager.stop_all()
    llm.stop()


def test_voices_are_described_from_the_story():
    import random
    camp = Campaign(party=party(random.Random(3)))
    eng = Engine(camp)
    eng.introduce_npc("Granny Wren", "herb-seller", "A frail old woman, bent almost double.",
                      voice="a frail, thin, slightly shaky old woman's voice, kind and slow")
    eng.introduce_npc("Captain Ost", "harbour guard", "Broad, sunburnt, missing two fingers.")
    s = Settings()
    assert voicing.describe(camp, s, "Granny Wren") == (
        "a frail, thin, slightly shaky old woman's voice, kind and slow. This is the voice of Granny Wren, "
        "herb-seller: A frail old woman, bent almost double.")
    assert voicing.describe(camp, s, "granny") == voicing.describe(camp, s, "Granny Wren")     # by first name too
    ost = voicing.describe(camp, s, "Captain Ost")                                              # no voice note from the DM
    assert ost.startswith("The voice of Captain Ost, harbour guard: Broad, sunburnt") and "age, build and manner" in ost
    hero = camp.party[0]
    hero.persona.voice, hero.persona.appearance = "low and dry, unhurried", "Broad-shouldered, a scar through one eyebrow."
    assert voicing.describe(camp, s, hero.name).startswith(f"low and dry, unhurried. This is the voice of {hero.name}, a human fighter")
    assert "fantasy adventure" in voicing.describe(camp, s, "A Stranger")
    assert voicing.describe(camp, s, "") == voicing.DEFAULT_NARRATOR
    assert voicing.describe(camp, Settings(narrator_style="A brisk young woman, amused."), "") == "A brisk young woman, amused."
    assert voicing.voice_id(camp, "") == "narrator" and voicing.voice_id(camp, "Granny Wren") == f"{camp.id}-granny-wren"


def test_the_voice_server_designs_keeps_and_speaks(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(STAND_INS))
    monkeypatch.syspath_prepend(str(STAND_INS / "torch_stub"))
    log = tmp_path / "log"
    monkeypatch.setenv("FAKE_QWEN_LOG", str(log))
    from partyofone.services import qwen_tts_server as srv
    engine = srv.Engine("VoiceDesign", "Base", str(tmp_path / "voices"))
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), srv.make_handler(engine))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    import httpx
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        assert httpx.get(base + "/health").json() == {"status": "ok", "engine": "qwen3-tts", "device": "cpu", "loaded": [], "held": 0, "free": 0}
        r = httpx.post(base + "/v1/voices/design", json={"id": "granny", "description": "a frail old woman"})
        assert r.json() == {"id": "granny", "seconds": 4.0}
        kept = json.loads((tmp_path / "voices" / "granny.json").read_text())
        assert kept == {"kind": "design", "text": srv.SAMPLE_TEXT, "description": "a frail old woman"}
        assert httpx.get(base + "/v1/audio/voices").json() == {"voices": ["granny"]}
        a = httpx.post(base + "/v1/audio/speech", json={"input": "Sit down, dear.", "voice": "granny"})
        assert a.headers["content-type"] == "audio/wav" and a.content[:4] == b"RIFF"
        httpx.post(base + "/v1/audio/speech", json={"input": "Tea?", "voice": "granny"})
        # a recording the player supplied, with no transcript: cloned from the voice alone
        (tmp_path / "voices" / "narrator.wav").write_bytes(wav_bytes(5))
        httpx.post(base + "/v1/audio/speech", json={"input": "Once upon a time.", "voice": "narrator"})
        assert httpx.post(base + "/v1/audio/speech", json={"input": "x", "voice": "nobody"}).status_code == 404
        assert httpx.post(base + "/v1/voices/design", json={"id": "../x", "description": "y"}).status_code == 400
        assert httpx.get(base + "/health").json()["loaded"] == ["clone"]            # one model at a time
        assert httpx.post(base + "/unload").json() == {"status": "ok", "held": 0}
        assert httpx.get(base + "/health").json()["loaded"] == []
    finally:
        httpd.shutdown()
    seen = [(c["call"], c.get("model") or c.get("instruct") or c.get("ref") or c.get("text")) for c in calls(log)]
    assert seen == [("load", "VoiceDesign"), ("design", "a frail old woman"), ("load", "Base"), ("prompt", "granny.wav"),
                    ("speak", "Sit down, dear."), ("speak", "Tea?"), ("prompt", "narrator.wav"), ("speak", "Once upon a time.")]
    prompts = [c for c in calls(log) if c["call"] == "prompt"]
    assert prompts[0]["ref_text"] == srv.SAMPLE_TEXT and prompts[0]["x_vector_only"] is False
    assert prompts[1]["ref_text"] is None and prompts[1]["x_vector_only"] is True


def test_a_turn_is_recorded_in_voices_made_for_each_speaker(studio):
    llm, log, s, camp = studio["llm"], studio["log"], studio["settings"], studio["camp"]
    llm.loaded["fake-27b"] = [20 * 1024 ** 3, 20 * 1024 ** 3]                  # the Dungeon Master is on the card
    segments = [{"speaker": "", "text": "Rain ticks on the shutters."},
                {"speaker": "Granny Wren", "text": "Sit down, dear, before you fall down."},
                {"speaker": "", "text": "She pours something green."}]
    seen = []

    async def emit(ev):
        seen.append(ev)

    async def a_turn():
        await voicing.speak_premium(camp, s, segments, emit)
        gone = "fake-27b" not in llm.loaded
        await asyncio.gather(*voicing._warming)                 # ...and is put back while the player listens
        return gone

    assert asyncio.run(a_turn())                                # the Dungeon Master stepped off the card
    assert llm.unloads == [{"model": "fake-27b", "keep_alive": 0}] and "fake-27b" in llm.loaded
    assert [e["index"] for e in seen if e["type"] == "spoken"] == [0, 1, 2]
    said = [e["text"] for e in seen if e["type"] == "status"]
    assert said == ["Clearing the GPU for the voices…", "Waking the voice engine…",
                    "Finding a voice for the narrator and Granny Wren…", "Recording the narrator and Granny Wren…"]
    done = calls(log)
    designs = [c for c in done if c["call"] == "design"]
    assert [c["instruct"] for c in designs] == [voicing.DEFAULT_NARRATOR, voicing.describe(camp, s, "Granny Wren")] and "frail" in designs[1]["instruct"]
    assert all(c["together"] == 2 for c in designs)             # both new voices in one go
    spoken = [c for c in done if c["call"] == "speak"]
    assert [c["text"] for c in spoken] == [x["text"] for x in segments]
    assert [c["voice"] for c in spoken] == ["narrator.wav", f"{camp.id}-granny-wren.wav", "narrator.wav"]
    assert all(c["together"] == 3 for c in spoken) and all(90 < c["limit"] < 200 for c in spoken)   # one batch, and it can't run on
    assert [c["model"] for c in done if c["call"] == "load"] == ["Qwen3-TTS-12Hz-1.7B-VoiceDesign", "Qwen3-TTS-12Hz-1.7B-Base"]
    timing = next(e for e in seen if e["type"] == "voice_timing")
    assert timing["pieces"] == 3 and timing["audio"] > 0.7 and timing["device"] == "cpu" and timing["total"] >= timing["speak"]
    assert timing["text"].startswith("Voices took ") and "on the processor" in timing["text"] and voicing.last_timing["pieces"] == 3
    assert json.loads((data_dir() / "logs" / "voices-timing.log").read_text().splitlines()[-1])["pieces"] == 3
    for seg in segments:
        rec = voicing.premium_recording(camp, seg["speaker"], seg["text"])
        assert rec and rec.read_bytes()[:4] == b"RIFF" and rec.parent == media_dir(camp.id)
    health = asyncio.run(premium.health())
    assert health["loaded"] == []                                             # and the voice engine gave the card back

    # the same lines again cost nothing: no hand-off, no new recordings
    seen.clear()
    asyncio.run(voicing.speak_premium(camp, s, segments, emit))
    assert [e["type"] for e in seen] == ["spoken"] * 3 and len(llm.unloads) == 1 and len(calls(log)) == len(done)

    # the narrator in the player's own voice: their lines are recorded again, Granny's are not
    voicing.save_sample(voicing.NARRATOR, wav_bytes(8), "The road ran north through the pines.")
    assert voicing.premium_recording(camp, "", segments[0]["text"]) is None
    assert voicing.premium_recording(camp, "Granny Wren", segments[1]["text"]) is not None
    asyncio.run(voicing.speak_premium(camp, s, segments, emit))
    later = calls(log)[len(done):]
    assert [c["call"] for c in later] == ["load", "prompt", "speak", "speak"] and all(c.get("call") != "design" for c in later)
    assert later[1]["ref_text"] == "The road ran north through the pines." and later[1]["x_vector_only"] is False
    # a description typed in Settings never replaces a recording
    assert not voicing.needs_design(voicing.NARRATOR, "A brisk young woman.")
    voicing.forget(voicing.NARRATOR)
    assert voicing.needs_design(voicing.NARRATOR, "A brisk young woman.")


def test_samples_must_be_usable():
    with pytest.raises(VoiceError, match="isn't a WAV"):
        voicing.save_sample("x", b"not audio at all")
    with pytest.raises(VoiceError, match="1 seconds long"):
        voicing.save_sample("x", wav_bytes(1))
    with pytest.raises(VoiceError, match="60 seconds long"):
        voicing.save_sample("x", wav_bytes(60, rate=8000))


def test_narrator_and_recording_over_http(studio):
    from partyofone.server.app import app
    camp = studio["camp"]
    client = TestClient(app)
    st = client.get("/api/voices/narrator").json()
    assert st["kind"] == "none" and st["installed"] and st["description"] == voicing.DEFAULT_NARRATOR and st["read_aloud"]
    sample = base64.b64encode(wav_bytes(6)).decode()
    r = client.post("/api/voices/narrator", json={"mode": "sample", "audio_b64": sample, "transcript": "Hello there."})
    assert r.status_code == 400 and "your own voice" in r.json()["error"]                    # no box ticked, no clone
    r = client.post("/api/voices/narrator", json={"mode": "sample", "audio_b64": sample, "transcript": "Hello there.", "consent": True})
    assert r.json()["kind"] == "clone" and r.json()["seconds"] == 6.0
    assert client.post("/api/voices/narrator", json={"mode": "sample", "audio_b64": "@@@", "consent": True}).status_code == 400
    assert client.post("/api/voices/narrator", json={"mode": "sample", "audio_b64": sample, "consent": True},
                       headers={"Host": "evil.example"}).status_code == 403            # only from this computer
    assert client.delete("/api/voices/narrator").json()["kind"] == "none"
    r = client.post("/api/voices/narrator", json={"mode": "describe", "description": "A brisk young woman, amused."})
    assert r.json()["description"] == "A brisk young woman, amused." and load_settings().narrator_style == "A brisk young woman, amused."

    # the browser asks for a turn's lines to be recorded, and hears about each as it is ready
    body = {"segments": [{"speaker": "", "text": "The door creaks."}, {"speaker": "Granny Wren", "text": "Who's there?"}]}
    evs = [json.loads(line) for line in client.post(f"/api/campaigns/{camp.id}/voices/prepare", json=body).text.splitlines() if line.strip()]
    assert [e["index"] for e in evs if e["type"] == "spoken"] == [0, 1] and evs[-1]["type"] == "done"
    a = client.post(f"/api/campaigns/{camp.id}/speak", json={"speaker": "Granny Wren", "text": "Who's there?"})
    assert a.status_code == 200 and a.headers["content-type"] == "audio/wav" and a.headers["x-voice"] == f"{camp.id}-granny-wren"
    assert [c["instruct"] for c in calls(studio["log"]) if c["call"] == "design"][0] == "A brisk young woman, amused."
    b = client.post(f"/api/campaigns/{camp.id}/speak", json={"speaker": "", "text": "A line nobody recorded yet."})
    assert b.status_code == 200 and b.content[:4] == b"RIFF"                                # a Listen button: made on demand
    p = client.post("/api/voices/narrator/preview")
    assert p.status_code == 200 and p.content[:4] == b"RIFF"
    assert client.post("/api/settings/test-voice", json={}).json()["detail"].startswith("Premium voices are installed")
    # with the quick engine chosen, the batch endpoint says so
    s = load_settings(); s.voice_engine = "kokoro"; save_settings(s)
    assert client.post(f"/api/campaigns/{camp.id}/voices/prepare", json=body).status_code == 400


class HuggingFace:
    """A stand-in model hub: a file list per repository, and the files."""

    def __init__(self):
        outer = self
        self.requests: list[str] = []
        self.files = ["config.json", "model.safetensors", "speech_tokenizer/config.json", "speech_tokenizer/model.safetensors", ".gitattributes"]

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                outer.requests.append(self.path)
                if self.path.startswith("/api/models/"):
                    body = json.dumps({"siblings": [{"rfilename": f} for f in outer.files]}).encode()
                elif "/resolve/main/" in self.path:
                    body = b"x" * 2048
                else:
                    self.send_response(404); self.send_header("Content-Length", "0"); self.end_headers(); return
                self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers()
                self.wfile.write(body)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()


def test_setup_installs_premium_voices_only_when_asked(tmp_path, monkeypatch):
    monkeypatch.setenv("PARTYOFONE_HOME", str(tmp_path / "home"))
    bins = tmp_path / "bin"; bins.mkdir()
    (bins / "uv").write_text("#!/bin/sh\nexit 0\n"); (bins / "uv").chmod(0o755)
    monkeypatch.setenv("PATH", f"{bins}:/usr/bin:/bin")
    monkeypatch.setattr(system, "DRM", fake_sysfs(tmp_path / "drm", [("0x1002", 24 * system.GB)]))
    hub = HuggingFace()
    monkeypatch.setattr(premium, "HF", hub.url)
    monkeypatch.setattr(premium, "PORT", free_port())
    monkeypatch.setattr(premium, "URL", f"http://127.0.0.1:{premium.PORT}")
    ran: list[list[str]] = []

    async def fake_run(argv, rep, cwd=None, env=None):
        ran.append([str(a) for a in argv])
        if argv[1:2] == ["venv"]:
            (Path(str(argv[-1])) / "bin").mkdir(parents=True)
            (Path(str(argv[-1])) / "bin" / "python").symlink_to(sys.executable)

    monkeypatch.setattr(premium, "run_cmd", fake_run)
    assert "premium" in ORDER and "premium" not in CORE                      # "Install everything" leaves it out
    m = Manager()

    async def go():
        before = (await m.status())["parts"]["premium"]
        assert before["optional"] and not before["installed"] and before["blocked"] == ""
        m.begin(["premium"])
        while m.busy():
            await asyncio.sleep(0.05)
        return m.reports["premium"].snapshot(), (await m.status())["parts"]["premium"]

    rep, after = asyncio.run(go())
    assert rep["state"] == "done", rep
    assert after["installed"] and after["enabled"] and "made from their description" in after["detail"]
    s = load_settings()
    assert s.voice_engine == "premium" and s.voice_enabled
    cmds = [" ".join(c) for c in ran]
    assert any("pip install" in c and f"torch torchaudio --index-url {comfy.ROCM_FALLBACK}" in c for c in cmds)   # the card's own PyTorch
    assert any("pip install" in c and c.endswith("qwen-tts") for c in cmds)
    for kind, (repo, _) in premium.MODELS.items():
        d = premium.model_dir(kind)
        assert (d / "speech_tokenizer" / "model.safetensors").read_bytes() == b"x" * 2048 and not (d / ".gitattributes").exists()
        assert f"/api/models/{repo}" in hub.requests
    monkeypatch.setattr(system, "DRM", tmp_path / "no-card")                     # without a usable card it isn't offered
    assert asyncio.run(Manager().status())["parts"]["premium"]["blocked"] == "Needs an AMD or NVIDIA graphics card."
    hub.httpd.shutdown()


def test_narrator_reading_passage(studio):
    """The player can choose what they read aloud when recording the narrator's sample."""
    from partyofone.server.app import app
    client = TestClient(app)
    form = client.get("/api/settings").json()                      # the Settings page, loaded before anything below
    st = client.get("/api/voices/narrator").json()
    assert st["read_aloud"] == voicing.READ_ALOUD == st["default_read_aloud"] and not st["own_read_aloud"]
    mine = "Come closer, little ones.\n  Mind the  candle. I have a story about the old mill, and it is not a kind one."
    tidy = " ".join(mine.split())
    r = client.post("/api/voices/narrator", json={"mode": "script", "script": mine})
    assert r.status_code == 200 and r.json()["read_aloud"] == tidy and r.json()["own_read_aloud"]
    assert r.json()["default_read_aloud"] == voicing.READ_ALOUD and load_settings().narrator_script == tidy
    assert client.get("/api/voices/narrator").json()["read_aloud"] == tidy
    # changing the passage leaves a kept voice alone
    sample = base64.b64encode(wav_bytes(6)).decode()
    client.post("/api/voices/narrator", json={"mode": "sample", "audio_b64": sample, "transcript": tidy, "consent": True})
    r = client.post("/api/voices/narrator", json={"mode": "script", "script": "A different passage, long enough to be worth reading aloud."})
    assert r.json()["kind"] == "clone" and voicing.profile(voicing.NARRATOR)["text"] == tidy
    # too long is refused with a reason; from another machine it is refused outright; a made-up mode changes nothing
    r = client.post("/api/voices/narrator", json={"mode": "script", "script": "word " * 200})
    assert r.status_code == 400 and "characters" in r.json()["error"]
    assert client.post("/api/voices/narrator", json={"mode": "script", "script": "x"}, headers={"Host": "evil.example"}).status_code == 403
    assert client.post("/api/voices/narrator", json={"mode": "nonsense", "description": "x"}).status_code == 400
    assert load_settings().narrator_script.startswith("A different passage")
    # the Settings form, saved from a page that loaded earlier, doesn't undo what the narrator's panel set
    client.delete("/api/voices/narrator")
    client.post("/api/voices/narrator", json={"mode": "describe", "description": "A brisk young woman, amused."})
    assert client.put("/api/settings", json=form).status_code == 200
    now = load_settings()
    assert now.narrator_style == "A brisk young woman, amused." and now.narrator_script.startswith("A different passage")
    # empty goes back to the usual passage
    r = client.post("/api/voices/narrator", json={"mode": "script", "script": "   "})
    assert r.json()["read_aloud"] == voicing.READ_ALOUD and not r.json()["own_read_aloud"] and load_settings().narrator_script == ""


def test_the_player_can_describe_a_characters_voice(studio, monkeypatch):
    """The player rewrites how a character sounds; the voice is made again from their words,
    and the one before is kept to go back to."""
    from partyofone.game.state import LogEntry, load_campaign
    from partyofone.server.app import app
    camp, client = studio["camp"], TestClient(app)
    camp.log.append(LogEntry(role="dm", text='The door opens a crack.\n\nGranny Wren: "Mind the step, dear. It bites."\n\nShe waits.'))
    save_campaign(camp)
    url = f"/api/campaigns/{camp.id}/voices"
    vid = f"{camp.id}-granny-wren"
    story = "a frail, thin, slightly shaky old woman's voice, kind and slow"
    who = "This is the voice of Granny Wren, herb-seller: A frail old woman, bent almost double, with bright eyes."
    said = lambda kind: [c for c in calls(studio["log"]) if c["call"] == kind]

    # everyone who can speak is listed, with the words their voice is made from
    cast = client.get(url).json()
    assert cast["premium"] and {v["speaker"] for v in cast["voices"]} == {ch.name for ch in camp.party} | {"Granny Wren"}
    wren = next(v for v in cast["voices"] if v["speaker"] == "Granny Wren")
    assert (wren["kind"], wren["made"], wren["note"], wren["story"], wren["can_undo"]) == ("npc", False, "", story, False)
    assert [v["you"] for v in cast["voices"]].count(True) == 1

    # the story sometimes calls her just "Granny": the same person, so the same voice
    assert voicing.voice_id(camp, "Granny") == voicing.voice_id(camp, "granny wren") == vid
    client.post(url + "/prepare", json={"segments": [{"speaker": "Granny", "text": "Who's there?"}]})
    assert [c["instruct"] for c in said("design")] == [f"{story}. {who}"]
    first = voicing.version(vid)
    assert voicing.premium_recording(camp, "Granny Wren", "Who's there?") is not None

    # "she should sound gruffer": made again from the player's words, and heard saying her own latest line
    gruff = "A gruff old woman, hoarse from pipe smoke. She should sound gruffer than she looks."
    r = client.post(url + "/remake", json={"speaker": "Granny Wren", "note": gruff})
    assert r.status_code == 200 and r.headers["content-type"] == "audio/wav" and r.content[:4] == b"RIFF"
    assert said("design")[-1]["instruct"] == f"{gruff[:-1]}. {who}"
    assert said("speak")[-1]["text"] == "Mind the step, dear. It bites."
    second = voicing.version(vid)
    now = load_campaign(camp.id)
    assert second != first and now.voice_notes == {"granny-wren": gruff}
    assert voicing.premium_recording(now, "Granny", "Who's there?") is None          # old recordings aren't passed off as the new voice
    wren = next(v for v in client.get(url).json()["voices"] if v["speaker"] == "Granny Wren")
    assert (wren["made"], wren["note"], wren["can_undo"], wren["made_from"]) == (True, gruff, True, f"{gruff[:-1]}. {who}")

    # hearing her again makes nothing new; another take does, from the same words
    n = len(said("design"))
    assert client.post(url + "/hear", json={"speaker": "Granny Wren"}).content[:4] == b"RIFF" and len(said("design")) == n
    assert client.post(url + "/remake", json={"speaker": "Granny Wren"}).status_code == 200
    assert len(said("design")) == n + 1 and said("design")[-1]["instruct"] == f"{gruff[:-1]}. {who}"
    third = voicing.version(vid)
    assert third != second and load_campaign(camp.id).voice_notes == {"granny-wren": gruff}

    # going back swaps in the voice before, exactly as it was, and going back again returns
    r = client.post(url + "/undo", json={"speaker": "Granny Wren"})
    assert r.status_code == 200 and voicing.version(vid) == second
    assert client.post(url + "/undo", json={"speaker": "Granny Wren"}).status_code == 200 and voicing.version(vid) == third

    # the story's own description again
    client.post(url + "/remake", json={"speaker": "Granny Wren", "note": ""})
    assert said("design")[-1]["instruct"] == f"{story}. {who}" and load_campaign(camp.id).voice_notes == {}
    client.post(url + "/undo", json={"speaker": "Granny Wren"})                        # ...and back to the gruff one, with its words
    assert load_campaign(camp.id).voice_notes == {"granny-wren": gruff} and voicing.version(vid) == third

    # a party member who hasn't spoken yet gets their first voice the same way
    hero = camp.party[0].name
    assert client.post(url + "/remake", json={"speaker": hero, "note": "Low and dry, never in a hurry."}).status_code == 200
    assert said("design")[-1]["instruct"].startswith(f"Low and dry, never in a hurry. This is the voice of {hero}")
    assert not next(v for v in client.get(url).json()["voices"] if v["speaker"] == hero)["can_undo"]

    # refusals: someone who isn't here, the narrator, too many words
    assert client.post(url + "/remake", json={"speaker": "Nobody Atall", "note": "x"}).status_code == 404
    r = client.post(url + "/remake", json={"speaker": "", "note": "x"})
    assert r.status_code == 400 and "Settings" in r.json()["error"]
    r = client.post(url + "/remake", json={"speaker": "Granny Wren", "note": "very " * 80})
    assert r.status_code == 400 and "characters" in r.json()["error"]
    assert client.post(url + "/undo", json={"speaker": hero}).status_code == 400

    # if the engine fails, she keeps the voice and the words she had
    async def broken(path, body, timeout=300.0):
        raise VoiceError("The voice engine stopped answering (ConnectError). Open Setup to see why.")
    real = voicing._post
    monkeypatch.setattr(voicing, "_post", broken)
    r = client.post(url + "/remake", json={"speaker": "Granny Wren", "note": "Squeaky."})
    assert r.status_code == 502 and voicing.version(vid) == third and load_campaign(camp.id).voice_notes["granny-wren"] == gruff
    assert client.post(url + "/undo", json={"speaker": "Granny Wren"}).status_code == 200      # and the step back she had is still there
    assert voicing.version(vid) != third and client.post(url + "/undo", json={"speaker": "Granny Wren"}).status_code == 200
    assert voicing.version(vid) == third
    monkeypatch.setattr(voicing, "_post", real)

    # with the quick engine there is nothing to describe
    s = load_settings(); s.voice_engine = "kokoro"; save_settings(s)
    assert not client.get(url).json()["premium"]
    assert client.post(url + "/remake", json={"speaker": "Granny Wren", "note": "x"}).status_code == 400


# --------------------------------------------------------------------------- speed: batches, both models, limits
def test_lines_are_cut_into_sentences_and_given_a_limit():
    from partyofone.services.qwen_tts_server import PIECE, budget, pieces
    line = ('Rain ticks on the shutters. "Aye," says Marta. "The bell rang twice last night, and nobody in this town, not the '
            'reeve, not the priest, not the harbourmaster with his ledgers and his locked drawers, will tell you why it rang or '
            'who it was that went down to answer it before dawn." She looks at you. Well?')
    cut = pieces(line)
    assert cut[0] == 'Rain ticks on the shutters. "Aye," says Marta.' and cut[-1] == "She looks at you. Well?" and len(cut) == 3
    assert " ".join(cut) == line                                         # nothing lost, nothing added
    assert pieces("Aye.") == ["Aye."] and pieces("  ") == []
    long = "word " * 200
    assert all(len(p) <= PIECE for p in pieces(long)) and " ".join(pieces(long)) == long.strip()
    with_commas = pieces("At the gate, " * 40)
    assert all(p.endswith(",") for p in with_commas[:-1]) and all(len(p) <= PIECE for p in with_commas)
    # the limit is about twice what the text needs (12.5 tokens to a second of speech), and never the library's 2048
    assert budget(["Aye."]) == 96 and 300 < budget(["x" * 240]) < 400 and budget(["x" * 5000]) == 2048


def voice_engine(tmp_path, monkeypatch, card: str = ""):
    monkeypatch.syspath_prepend(str(STAND_INS))
    monkeypatch.syspath_prepend(str(STAND_INS / "torch_stub"))
    log = tmp_path / "log"
    monkeypatch.setenv("FAKE_QWEN_LOG", str(log))
    if card:
        monkeypatch.setenv("FAKE_TORCH_CARD", card)
    else:
        monkeypatch.delenv("FAKE_TORCH_CARD", raising=False)
    sys.modules.pop("torch", None)
    from partyofone.services import qwen_tts_server as srv
    return srv, srv.Engine("VoiceDesign", "Base", str(tmp_path / "voices")), log


def test_a_turn_is_spoken_in_batches_and_joined_up(tmp_path, monkeypatch):
    srv, engine, log = voice_engine(tmp_path, monkeypatch)
    made = engine.design_many([{"id": "narrator", "description": "a calm storyteller"}, {"id": "marta", "description": "an old fishwife"}])
    assert [v["id"] for v in made["voices"]] == ["narrator", "marta"] and made["timing"]["design"] >= 0
    assert json.loads((tmp_path / "voices" / "marta.json").read_text())["text"] == srv.SAMPLE_TEXT and len(srv.SAMPLE_TEXT) < 90
    lines = [{"text": "Rain ticks on the shutters. The harbour bell is silent, for once, and the gulls have gone inland.", "voice": "narrator"},
             {"text": "Sit down, dear, before you fall down. You look like the tide went out and forgot you.", "voice": "marta"},
             {"text": "She pours something green.", "voice": "narrator"}]
    out = engine.speak_many(lines)
    said = [c for c in calls(log) if c["call"] == "speak"]
    cut = [srv.pieces(x["text"]) for x in lines]
    assert [len(c) for c in cut] == [1, 2, 1]                                   # a short opening sentence rides with the next
    assert [c["text"] for c in said] == cut[0] + cut[1] + cut[2] and {c["together"] for c in said} == {4}   # four pieces, one batch
    assert [c["voice"] for c in said] == ["narrator.wav"] + ["marta.wav"] * 2 + ["narrator.wav"]
    assert len([c for c in calls(log) if c["call"] == "prompt"]) == 2           # each voice worked out once
    assert out["timing"]["pieces"] == 4 and out["timing"]["batches"] == 1 and len(out["audio"]) == 3
    secs = [(len(a) - 44) / 2 / 24000 for a in out["audio"]]
    tone = lambda text: 0.25 + len(text) / 400                                  # how long the stand-in "speaks" a text
    two = tone(cut[1][0]) + tone(cut[1][1]) + srv.GAP                           # two sentences and the quiet between them
    assert abs(secs[1] - two) < 0.01 and abs(secs[2] - tone(cut[2][0])) < 0.01 and abs(out["timing"]["audio"] - sum(secs)) < 0.05
    # more than a batch's worth: several batches, in reading order
    log.write_text("")
    many = engine.speak_many([{"text": f"This is sentence number {i}, spoken plainly.", "voice": "marta"} for i in range(11)])
    assert [c["together"] for c in calls(log) if c["call"] == "speak"] == [8] * 8 + [3] * 3 and many["timing"]["batches"] == 2
    with pytest.raises(LookupError):
        engine.speak_many([{"text": "Hello.", "voice": "nobody"}])


def test_when_batches_fail_the_lines_are_still_spoken(tmp_path, monkeypatch):
    srv, engine, log = voice_engine(tmp_path, monkeypatch)
    monkeypatch.setenv("FAKE_QWEN_NO_BATCH", "1")
    engine.design_many([{"id": "a", "description": "one"}, {"id": "b", "description": "two"}])
    out = engine.speak_many([{"text": "The first of them speaks at some length.", "voice": "a"}, {"text": "And then the second answers in kind.", "voice": "b"}])
    done = calls(log)
    assert [c["together"] for c in done if c["call"] == "design"] == [1, 1] and [c["together"] for c in done if c["call"] == "speak"] == [1, 1]
    assert len(out["audio"]) == 2 and all(a[:4] == b"RIFF" for a in out["audio"])


def test_both_models_stay_on_the_card_when_there_is_room(tmp_path, monkeypatch):
    srv, engine, log = voice_engine(tmp_path, monkeypatch, card="20")           # the Dungeon Master has stepped off: 20 GB free
    assert engine.device == "cuda:0"
    engine.design("a", "one"); engine.speak("Hello there, traveller.", "a"); engine.design("b", "two"); engine.speak("And to you.", "b")
    assert [c["model"] for c in calls(log) if c["call"] == "load"] == ["VoiceDesign", "Base"] and sorted(engine.models) == ["clone", "design"]
    engine.unload()
    assert engine.models == {}
    monkeypatch.setenv("FAKE_TORCH_CARD", "3")                                  # a crowded card: one at a time, as before
    log.write_text("")
    engine.design("c", "three"); engine.speak("Hello.", "a"); engine.design("d", "four")
    assert [c["model"] for c in calls(log) if c["call"] == "load"] == ["VoiceDesign", "Base", "VoiceDesign"] and sorted(engine.models) == ["design"]
    sys.modules.pop("torch", None)


def test_long_turns_are_recorded_a_batch_at_a_time_in_reading_order(studio):
    log, s, camp = studio["log"], studio["settings"], studio["camp"]
    segments = [{"speaker": "", "text": f"Paragraph {i}. " + "The road goes on and the rain with it. " * 3} for i in range(5)]
    asyncio.run(voicing.speak_premium(camp, s, segments[1:2], None))            # one of them is already on file
    log.write_text("")
    seen = []

    async def emit(ev):
        seen.append(ev)

    asyncio.run(voicing.speak_premium(camp, s, segments, emit))
    order = [(e["type"], e.get("index")) for e in seen if e["type"] in ("spoken", "status") and (e["type"] == "spoken" or e["text"].startswith("Recording"))]
    # three pieces to a paragraph, eight to a batch: two paragraphs are recorded and announced with the one on file, then the next two
    assert order == [("status", None), ("spoken", 0), ("spoken", 1), ("spoken", 2), ("status", None), ("spoken", 3), ("spoken", 4)]
    assert [c["together"] for c in calls(log) if c["call"] == "speak"] == [6] * 12


def test_setup_mends_a_voice_engine_that_cannot_see_the_card(tmp_path, monkeypatch):
    monkeypatch.setenv("PARTYOFONE_HOME", str(tmp_path / "home"))
    bins = tmp_path / "bin"; bins.mkdir()
    (bins / "uv").write_text("#!/bin/sh\nexit 0\n"); (bins / "uv").chmod(0o755)
    monkeypatch.setenv("PATH", f"{bins}:/usr/bin:/bin")
    monkeypatch.delenv("MIOPEN_FIND_MODE", raising=False)
    monkeypatch.setattr(system, "DRM", fake_sysfs(tmp_path / "drm", [("0x1002", 24 * system.GB)]))
    hub = HuggingFace()
    monkeypatch.setattr(premium, "HF", hub.url)
    ran, envs, mended = [], [], []

    async def fake_run(argv, rep, cwd=None, env=None):
        ran.append(" ".join(str(a) for a in argv))
        if argv[1:2] == ["venv"]:
            (Path(str(argv[-1])) / "bin").mkdir(parents=True)
            (Path(str(argv[-1])) / "bin" / "python").symlink_to(sys.executable)
        if "--reinstall-package" in argv:
            mended.append(True)
        if "import torch, qwen_tts" in ran[-1]:
            envs.append(env)
            if not mended:                                                      # installing Qwen3-TTS swapped PyTorch for the ordinary build
                raise premium.SetupError("exit status 3")

    monkeypatch.setattr(premium, "run_cmd", fake_run)
    m = Manager()

    async def go(parts):
        m.begin(parts)
        while m.busy():
            await asyncio.sleep(0.05)
        return m.reports["premium"].snapshot(), (await m.status())["parts"]["premium"]

    rep, after = asyncio.run(go(["premium"]))
    assert rep["state"] == "done" and premium.card_seen() is True and after["card"] is True
    mend = next(c for c in ran if "--reinstall-package" in c)
    assert mend.endswith(f"--reinstall-package torch --reinstall-package torchaudio torch torchaudio --index-url {comfy.ROCM_FALLBACK}")
    assert all(e.get("MIOPEN_FIND_MODE") == "FAST" for e in envs) and len(envs) == 2          # AMD: pick convolutions quickly
    assert premium.card_env("amd") == {"MIOPEN_FIND_MODE": "FAST"} and premium.card_env("nvidia") == {}
    monkeypatch.setenv("MIOPEN_FIND_MODE", "NORMAL")
    assert premium.card_env("amd") == {}                                                      # the player's own choice stands
    # a card that still can't be seen is said plainly, and Setup offers the repair again
    mended.clear(); ran.clear()
    premium.state_file().unlink()

    async def never(argv, rep, cwd=None, env=None):
        ran.append(" ".join(str(a) for a in argv))
        if "import torch, qwen_tts" in ran[-1]:
            raise premium.SetupError("exit status 3")

    monkeypatch.setattr(premium, "run_cmd", never)
    rep, after = asyncio.run(go(["premium"]))
    assert premium.card_seen() is False and after["card"] is False and "runs on the processor" in after["detail"]
    assert "can't see the graphics card" in json.dumps(rep)
    premium.note_device("cuda:0")                                                             # the running engine knows best
    assert premium.card_seen() is True
    hub.httpd.shutdown()


def test_batching_can_be_switched_off(tmp_path, monkeypatch):
    monkeypatch.setenv("PARTYOFONE_HOME", str(tmp_path / "home"))
    premium.home().mkdir(parents=True)
    assert load_settings().voice_batch is True
    argv = [str(a) for a in premium.launcher().argv]
    assert argv[argv.index("--batch") + 1] == "8"
    s = load_settings(); s.voice_batch = False; save_settings(s)
    argv = [str(a) for a in premium.launcher().argv]
    assert argv[argv.index("--batch") + 1] == "1"
    srv, engine, log = voice_engine(tmp_path, monkeypatch)
    one = srv.Engine("VoiceDesign", "Base", str(tmp_path / "voices"), batch=1)
    one.design("a", "one")
    one.speak_many([{"text": "The first of them speaks at some length.", "voice": "a"}, {"text": "And then the second answers in kind.", "voice": "a"}])
    assert [c["together"] for c in calls(log) if c["call"] == "speak"] == [1, 1]
