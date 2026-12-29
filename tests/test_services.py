"""Setup and the helper programs, exercised against stand-ins: a fake `ollama`
binary, a fake ComfyUI, a fake Kokoro package and a local download server."""
import asyncio
import json
import os
import shutil
import socket
import stat
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from partyofone.config import Settings, load_settings, save_settings
from partyofone.media.images import ComfyClient
from partyofone.media.speech import SpeechClient
from partyofone.services import comfy, core, ollama, system, voices
from partyofone.services.core import Reporter, SetupError, download
from partyofone.services.manager import CORE as ORDER, Manager

STAND_INS = Path(__file__).parent / "stand_ins"
PAYLOAD = bytes(range(256)) * 4096          # about 1 MB


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class FileServer:
    """Serves PAYLOAD for any path. Honours Range. Can cut the first reply short."""

    def __init__(self, cut_first: bool = False):
        outer = self
        self.requests: list[dict] = []
        self.cut = cut_first

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                rng = self.headers.get("Range")
                outer.requests.append({"path": self.path, "range": rng})
                if "missing" in self.path:
                    self.send_response(404)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                start = int(rng.split("=")[1].split("-")[0]) if rng else 0
                data = PAYLOAD[start:]
                self.send_response(206 if rng else 200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                if outer.cut:
                    outer.cut = False
                    self.wfile.write(data[: len(data) // 3])
                    self.wfile.flush()
                    self.connection.close()
                    return
                self.wfile.write(data)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def stop(self):
        self.httpd.shutdown()


# --------------------------------------------------------------------------- small pieces
def test_download_resumes_after_an_interruption(tmp_path):
    server = FileServer(cut_first=True)
    try:
        rep, dest = Reporter("art"), tmp_path / "models" / "big.safetensors"
        asyncio.run(download(server.url + "/big.safetensors", dest, rep))
        assert dest.read_bytes() == PAYLOAD and not dest.with_name("big.safetensors.part").exists()
        kept = (len(PAYLOAD) // 3) // core.CHUNK * core.CHUNK
        assert kept > 0 and [r["range"] for r in server.requests] == [None, f"bytes={kept}-"]   # picked up where it stopped
        assert (rep.done, rep.total) == (len(PAYLOAD), len(PAYLOAD))
        asyncio.run(download(server.url + "/big.safetensors", dest, rep))                       # already there: no request
        assert len(server.requests) == 2
        with pytest.raises(SetupError, match="404"):
            asyncio.run(download(server.url + "/missing.bin", tmp_path / "missing.bin", rep))
    finally:
        server.stop()


def test_the_pytorch_build_comes_from_comfyuis_readme(monkeypatch):
    monkeypatch.delenv("PARTYOFONE_TORCH_INDEX", raising=False)
    readme = ("AMD: ```pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/rocm9.1```\n"
              "nightly: ```pip install --pre torch --index-url https://download.pytorch.org/whl/nightly/rocm9.2```\n"
              "NVIDIA: ```pip install torch --extra-index-url https://download.pytorch.org/whl/cu140```")
    assert comfy.torch_args("amd", readme) == ["--index-url", "https://download.pytorch.org/whl/rocm9.1"]
    assert comfy.torch_args("amd", "") == ["--index-url", comfy.ROCM_FALLBACK]
    assert comfy.torch_args("nvidia", readme) == ["--extra-index-url", "https://download.pytorch.org/whl/cu140"]
    assert comfy.torch_args("nvidia", "") == []
    with pytest.raises(SetupError, match="AMD or NVIDIA"):
        comfy.torch_args("intel", readme)
    monkeypatch.setenv("PARTYOFONE_TORCH_INDEX", "https://example.test/whl")
    assert comfy.torch_args("amd", readme) == ["--index-url", "https://example.test/whl"]


def fake_sysfs(root: Path, cards: list[tuple[str, int]]) -> Path:
    for i, (vendor, vram) in enumerate(cards):
        dev = root / f"card{i}" / "device"
        dev.mkdir(parents=True)
        (dev / "vendor").write_text(vendor + "\n")
        if vram:
            (dev / "mem_info_vram_total").write_text(str(vram) + "\n")
        (root / f"card{i}-DP-1").mkdir()
    return root


def test_graphics_card_detection_and_model_defaults(tmp_path, monkeypatch):
    monkeypatch.setattr(system, "DRM", fake_sysfs(tmp_path / "a", [("0x1002", 512 * 1024 ** 2), ("0x1002", 24 * system.GB)]))
    gpu = system.best_gpu()
    assert gpu["vendor"] == "amd" and gpu["vram"] == 24 * system.GB and "24 GB" in gpu["label"]
    assert system.default_dm_model(gpu["vram"]) == "qwen3.8:27b"
    assert [s["tag"] for s in system.dm_suggestions(gpu["vram"])] == ["qwen3.8:27b", "gemma4:26b"]
    assert system.default_dm_model(12 * system.GB) == "gemma4:12b" and system.default_dm_model(0) == "qwen3.5:9b"
    monkeypatch.setattr(system, "DRM", tmp_path / "none")
    assert system.best_gpu()["vendor"] == ""


def test_the_voice_server_speaks_wav(monkeypatch):
    monkeypatch.syspath_prepend(str(STAND_INS))
    from partyofone.services import kokoro_server
    engine = kokoro_server.Engine("model.onnx", "voices.bin")
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), kokoro_server.make_handler(engine))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        client = SpeechClient(f"http://127.0.0.1:{httpd.server_address[1]}/v1")
        assert "bm_george" in asyncio.run(client.voices())
        audio = asyncio.run(client.speak("Roll for initiative.", "bm_george", 1.1))
        assert audio[:4] == b"RIFF" and audio[8:12] == b"WAVE" and len(audio) == 44 + 2400 * 2
        from partyofone.media.speech import VoiceError
        with pytest.raises(VoiceError, match="unknown voice"):
            asyncio.run(client.speak("Hello", "zz_nobody"))
    finally:
        httpd.shutdown()


# --------------------------------------------------------------------------- the whole setup
@pytest.fixture
def stand_in_world(tmp_path, monkeypatch):
    """An empty machine with an AMD card, a fake `ollama`, `uv` and `git`, and a local download server."""
    home = tmp_path / "home"
    monkeypatch.setenv("PARTYOFONE_HOME", str(home))
    bins = tmp_path / "bin"
    bins.mkdir()
    state = tmp_path / "ollama-state.json"
    monkeypatch.setenv("FAKE_OLLAMA_STATE", str(state))
    (bins / "ollama").write_text(f'#!/bin/sh\nexec "{sys.executable}" "{STAND_INS / "fake_ollama.py"}" "$@"\n')
    for name in ("uv", "git"):
        (bins / name).write_text("#!/bin/sh\nexit 0\n")
    for f in bins.iterdir():
        f.chmod(f.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{bins}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setattr(system, "DRM", fake_sysfs(tmp_path / "drm", [("0x1002", 24 * system.GB)]))

    for mod in (ollama, comfy, voices):
        monkeypatch.setattr(mod, "PORT", free_port())
    monkeypatch.setattr(ollama, "ROOT", f"http://127.0.0.1:{ollama.PORT}")
    monkeypatch.setattr(ollama, "URL", ollama.ROOT + "/v1")
    monkeypatch.setattr(comfy, "URL", f"http://127.0.0.1:{comfy.PORT}")
    monkeypatch.setattr(voices, "URL", f"http://127.0.0.1:{voices.PORT}/v1")
    # point the game at those ports, so nothing really running on this machine can answer instead
    save_settings(Settings(base_url=ollama.URL, comfy_url=comfy.URL, tts_url=voices.URL))
    files = FileServer()
    monkeypatch.setattr(comfy, "HF", files.url + "/hf")
    monkeypatch.setattr(comfy, "HF_ROOT", files.url + "/hub")
    monkeypatch.setattr(voices, "RELEASE", files.url + "/kokoro")

    commands: list[list[str]] = []
    world = {"commands": commands, "files": files, "state": state, "torch_sees_gpu": True}

    async def fake_run(argv, rep, cwd=None, env=None):
        argv = [str(a) for a in argv]
        commands.append(argv)
        rep.log("$ " + " ".join(argv))
        if argv[1:2] == ["clone"]:                              # git clone ... <folder>
            root = Path(argv[-1])
            root.mkdir(parents=True)
            shutil.copyfile(STAND_INS / "fake_comfy_main.py", root / "main.py")
            (root / "requirements.txt").write_text("")
            (root / "README.md").write_text("pip install torch --index-url https://download.pytorch.org/whl/rocm9.1\n")
        elif argv[1:2] == ["venv"]:                             # uv venv --python X <folder>
            (Path(argv[-1]) / "bin").mkdir(parents=True)
            (Path(argv[-1]) / "bin" / "python").symlink_to(sys.executable)
        elif "kokoro-onnx" in argv:                             # uv pip install ... kokoro-onnx
            shutil.copyfile(STAND_INS / "kokoro_onnx.py", voices.home() / "kokoro_onnx.py")
        elif argv[1:2] == ["-c"] and not world["torch_sees_gpu"]:
            raise SetupError("torch can't see the card")

    monkeypatch.setattr(comfy, "run_cmd", fake_run)
    monkeypatch.setattr(voices, "run_cmd", fake_run)
    made: list[Manager] = []
    world["manager"] = lambda: made.append(Manager()) or made[-1]
    yield world
    for m in made:
        m.stop_all()
    files.stop()


async def run_setup(m: Manager, parts, model=""):
    m.begin(parts, model)
    while m.busy():
        await asyncio.sleep(0.05)
    return {p: m.reports[p].snapshot() for p in ORDER}


def test_one_press_installs_starts_and_switches_on_everything(stand_in_world):
    w = stand_in_world
    m = w["manager"]()

    async def go():
        before = await m.status()
        assert before["first_run"] and not before["ready"] and before["system"]["missing"] == []
        assert before["defaults"]["dm_model"] == "qwen3.8:27b"
        assert not any(before["parts"][p]["installed"] or before["parts"][p]["running"] for p in ORDER)

        reports = await run_setup(m, list(ORDER))
        assert {p: r["state"] for p, r in reports.items()} == {"voices": "done", "dm": "done", "art": "done"}, reports

        after = await m.status()
        assert after["ready"] and not after["first_run"]
        assert all(after["parts"][p]["installed"] and after["parts"][p]["running"] and after["parts"][p]["ours"] for p in ORDER)
        assert after["parts"]["dm"]["detail"] == "qwen3.8:27b"

        # the helpers it started really answer the game's own clients
        png = await ComfyClient(comfy.URL).generate("a goblin", 64, 64, seed=1)
        assert png[:8] == b"\x89PNG\r\n\x1a\n"
        wav = await SpeechClient(voices.URL).speak("Well met.", "bm_george")
        assert wav[:4] == b"RIFF"

    asyncio.run(go())
    s = load_settings()
    assert (s.backend, s.base_url, s.model, s.dm_base) == ("openai", ollama.URL, "partyofone-dm:latest", "qwen3.8:27b")
    assert s.art_enabled and s.comfy_url == comfy.URL and s.voice_enabled and s.tts_url == voices.URL

    state = json.loads(w["state"].read_text())
    assert state["env_ctx"] == "16384"                                   # Ollama was started with room for a campaign
    assert state["created"] == [{"model": "partyofone-dm", "from": "qwen3.8:27b",
                                 "parameters": {"num_ctx": 16384}, "stream": False}]
    cmds = [" ".join(c) for c in w["commands"]]
    assert any("git clone --depth 1 https://github.com/Comfy-Org/ComfyUI" in c for c in cmds)
    assert any("pip install" in c and "torch torchvision torchaudio --index-url https://download.pytorch.org/whl/rocm9.1" in c for c in cmds)
    assert any("pip install" in c and c.endswith("requirements.txt") for c in cmds)
    assert any("pip install" in c and "kokoro-onnx" in c for c in cmds)
    fetched = sorted(r["path"] for r in w["files"].requests)
    assert fetched == ["/hf/diffusion_models/z_image_turbo_bf16.safetensors", "/hf/text_encoders/qwen_3_4b.safetensors",
                       "/hf/vae/ae.safetensors",
                       "/hub/Comfy-Org/flux2-dev/resolve/main/split_files/vae/flux2-vae.safetensors",       # the scene painter
                       "/hub/black-forest-labs/FLUX.2-klein-4b-fp8/resolve/main/flux-2-klein-4b-fp8.safetensors",
                       "/kokoro/kokoro-v1.0.onnx", "/kokoro/voices-v1.0.bin"]
    assert comfy.scene_ready() and asyncio.run(m.status())["parts"]["art"]["scene"] is True
    assert comfy.model_path("vae", "ae.safetensors").read_bytes() == PAYLOAD

    # closing the game stops what it started ...
    m.stop_all()
    assert asyncio.run(m.status())["parts"]["art"]["running"] is False
    # ... and opening it again brings everything back without reinstalling
    n_cmds, n_files = len(w["commands"]), len(w["files"].requests)
    m2 = w["manager"]()

    async def again():
        await m2.autostart()
        st = await m2.status()
        assert st["ready"] and all(st["parts"][p]["ours"] for p in ORDER)
        reports = await run_setup(m2, list(ORDER))                      # pressing Install again is harmless
        assert all(r["state"] == "done" for r in reports.values())

    asyncio.run(again())
    assert len(w["commands"]) == n_cmds and len(w["files"].requests) == n_files


def test_setup_explains_what_went_wrong(stand_in_world, monkeypatch):
    w = stand_in_world
    m = w["manager"]()

    async def go():
        with pytest.raises(SetupError, match="model name"):
            m.begin(["dm"], "rm -rf /")
        with pytest.raises(SetupError, match="Nothing to install"):
            m.begin(["nonsense"])

        bad = await run_setup(m, ["dm"], "missing:model")
        assert bad["dm"]["state"] == "failed" and "missing:model" in bad["dm"]["error"] and "ollama.com/library" in bad["dm"]["error"]
        assert load_settings().model == ""                                # nothing half-configured

        w["torch_sees_gpu"] = False
        art = await run_setup(m, ["art"])
        assert art["art"]["state"] == "done" and "can't see the graphics card" in art["art"]["warning"]

        monkeypatch.setattr(system, "disk_free", lambda path: 2 * system.GB)
        shutil.rmtree(voices.home(), ignore_errors=True)
        low = await run_setup(m, ["voices"])
        assert low["voices"]["state"] == "done"                           # 2 GB is enough for the voices
        shutil.rmtree(comfy.home())
        low = await run_setup(m, ["art"])
        assert low["art"]["state"] == "failed" and "Not enough disk space" in low["art"]["error"]

        monkeypatch.setattr(system, "DRM", Path("/nonexistent-drm"))
        monkeypatch.setattr(system, "disk_free", lambda path: 500 * system.GB)
        none = await run_setup(m, ["art"])
        assert none["art"]["state"] == "failed" and "AMD or NVIDIA" in none["art"]["error"]
        assert not comfy.home().exists()                                  # it refused before downloading anything

        m.begin(["dm"], "qwen3.8:27b")
        with pytest.raises(SetupError, match="already running"):
            m.begin(["voices"])
        await m.cancel()
        assert m.reports["dm"].state == "failed" and "Stopped" in m.reports["dm"].error

    asyncio.run(go())


def test_a_model_without_tool_calling_is_flagged_and_old_ollama_still_works(stand_in_world, monkeypatch):
    w = stand_in_world
    m = w["manager"]()
    rep = asyncio.run(run_setup(m, ["dm"], "notools:7b"))["dm"]
    assert rep["state"] == "done" and "plain text" in rep["warning"]
    m.stop_all()
    monkeypatch.setenv("FAKE_OLLAMA_NO_CREATE", "1")                      # an Ollama that can't make the tuned copy
    m2 = w["manager"]()
    rep = asyncio.run(run_setup(m2, ["dm"], "plain:7b"))["dm"]
    assert rep["state"] == "done" and "OLLAMA_CONTEXT_LENGTH" in rep["warning"] and "plain text" not in rep["warning"]
    s = load_settings()
    assert s.model == "plain:7b" and s.dm_base == "plain:7b"


# --------------------------------------------------------------------------- the web API around it
def test_setup_api_is_for_this_computer_only(tmp_path, monkeypatch):
    monkeypatch.setenv("PARTYOFONE_HOME", str(tmp_path))
    for mod in (ollama, comfy, voices):                  # unused ports: nothing on this machine answers there
        monkeypatch.setattr(mod, "PORT", free_port())
    monkeypatch.setattr(ollama, "ROOT", f"http://127.0.0.1:{ollama.PORT}")
    monkeypatch.setattr(ollama, "URL", ollama.ROOT + "/v1")
    monkeypatch.setattr(comfy, "URL", f"http://127.0.0.1:{comfy.PORT}")
    monkeypatch.setattr(voices, "URL", f"http://127.0.0.1:{voices.PORT}/v1")
    monkeypatch.setenv("PATH", str(tmp_path))            # and no ollama, uv or git to find
    save_settings(Settings(base_url=ollama.URL, comfy_url=comfy.URL, tts_url=voices.URL))
    from partyofone.server.app import app
    client = TestClient(app)
    st = client.get("/api/setup").json()
    assert st["system"]["missing"] == ["uv", "git", "ollama"] and st["parts"]["voices"]["blocked"] == "Needs uv."
    assert set(ORDER) < set(st["parts"]) and st["parts"]["premium"]["optional"] and st["first_run"] and "disk_free" in st["system"]
    assert client.post("/api/setup/install", json={"parts": ["nonsense"]}).status_code == 409
    # another web site open in the same browser can't drive the game
    r = client.post("/api/setup/install", json={"parts": ["voices"]}, headers={"Origin": "http://evil.example"})
    assert r.status_code == 403 and "Cross-site" in r.json()["error"]
    # nor can a page that points its own name at this machine
    r = client.post("/api/setup/voices/start", headers={"Host": "evil.example:7860"})
    assert r.status_code == 403
    assert client.post("/api/setup/voices/explode").status_code == 404

    # the Settings tests now say what to do instead of naming an exception
    r = client.post("/api/settings/test-art", json={}).json()
    assert not r["ok"] and r["fix"] == "setup" and "isn't installed yet. Open Setup" in r["detail"]
    r = client.post("/api/settings/test-voice", json={}).json()
    assert not r["ok"] and r["fix"] == "setup" and "isn't installed yet. Open Setup" in r["detail"]
    # a server of the player's own that isn't up gets a different, accurate message
    theirs = Settings(comfy_url="http://127.0.0.1:9").model_dump()
    r = client.post("/api/settings/test-art", json={"settings": theirs}).json()
    assert not r["ok"] and "Nothing is answering at http://127.0.0.1:9. Start your own server" in r["detail"]


def test_a_server_the_player_already_runs_is_used_not_duplicated(stand_in_world):
    """Someone who set up ComfyUI by hand shouldn't be asked to download 27 GB again."""
    import subprocess
    proc = subprocess.Popen([sys.executable, str(STAND_INS / "fake_comfy_main.py"), "--port", str(comfy.PORT)],
                            stdout=subprocess.DEVNULL)
    try:
        m = stand_in_world["manager"]()

        async def go():
            for _ in range(50):
                if await comfy.running(comfy.URL):
                    break
                await asyncio.sleep(0.1)
            st = await m.status()
            art = st["parts"]["art"]
            assert art["installed"] and art["running"] and art["external"] and not art["ours"]
            assert "already running" in art["detail"]
            assert await m.ensure("art") and "art" not in m.procs          # nothing started, nothing installed
            assert not comfy.home().exists()

        asyncio.run(go())
    finally:
        proc.kill()
        proc.wait()


def test_a_refused_scene_painter_download_leaves_the_rest_working(stand_in_world, monkeypatch):
    """If Hugging Face wants a login for the scene painter's file, art still installs and says what to do."""
    monkeypatch.setattr(comfy, "SCENE_MODELS", [("diffusion_models", "flux-2-klein-4b-fp8.safetensors", "missing/klein.safetensors", "the scene painter")])
    m = stand_in_world["manager"]()
    rep = asyncio.run(run_setup(m, ["art"]))["art"]
    assert rep["state"] == "done" and comfy.installed() and not comfy.scene_ready()
    assert "scene painter that uses portraits isn't installed" in rep["warning"] and "painted from descriptions alone" in rep["warning"]
    assert asyncio.run(m.status())["parts"]["art"]["scene"] is False
    # pressing "Add the scene painter" later fetches only what is missing
    monkeypatch.setattr(comfy, "SCENE_MODELS", [("diffusion_models", "flux-2-klein-4b-fp8.safetensors", "ok/klein.safetensors", "the scene painter")])
    n = len(stand_in_world["commands"])
    rep = asyncio.run(run_setup(m, ["art"]))["art"]
    assert rep["state"] == "done" and comfy.scene_ready() and not rep["warning"] and len(stand_in_world["commands"]) == n
