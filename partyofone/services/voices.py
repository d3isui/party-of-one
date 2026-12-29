"""The built-in voice engine: Kokoro (Apache 2.0) through kokoro-onnx, on the CPU.

It lives in its own folder with its own Python environment, so installing it can
never break the game, and it is started and stopped by the game.
"""
from __future__ import annotations

import shutil
from pathlib import Path

import httpx

from ..paths import services_dir
from .core import Managed, Reporter, SetupError, clean_env, download, run_cmd

URL = "http://127.0.0.1:8880/v1"
PORT = 8880
PYTHON = "3.13"
RELEASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0"
FILES = [("kokoro-v1.0.onnx", "the Kokoro voice model, 310 MB"), ("voices-v1.0.bin", "the voice pack, 27 MB")]
SIZE = "about 0.5 GB"
NEED = int(1.5 * 1024 ** 3)


def home() -> Path:
    return services_dir() / "voices"


def python() -> Path:
    return home() / ".venv" / "bin" / "python"


def marker() -> Path:
    return home() / ".partyofone-ready"


def installed() -> bool:
    return marker().is_file() and python().is_file() and all((home() / n).is_file() for n, _ in FILES)


def is_local(url: str) -> bool:
    return any(h in url for h in (f"127.0.0.1:{PORT}", f"localhost:{PORT}"))


async def running(url: str = URL) -> bool:
    try:
        async with httpx.AsyncClient(timeout=3) as http:
            r = await http.get(url.rstrip("/") + "/audio/voices")
            return r.status_code == 200
    except httpx.HTTPError:
        return False


async def install(rep: Reporter) -> None:
    uv = shutil.which("uv")
    if not uv:
        raise SetupError("The 'uv' tool is missing. Run ./start.sh once, or install uv, then try again.")
    home().mkdir(parents=True, exist_ok=True)
    if not python().is_file():
        rep.say("Creating the voice engine's Python environment")
        await run_cmd([uv, "venv", "--python", PYTHON, home() / ".venv"], rep, env=clean_env())
    if not marker().is_file():
        rep.say("Installing Kokoro")
        await run_cmd([uv, "pip", "install", "--python", python(), "kokoro-onnx"], rep, env=clean_env())
    for name, label in FILES:
        rep.say(f"Downloading {label}")
        await download(f"{RELEASE}/{name}", home() / name, rep)
    marker().write_text("kokoro-onnx\n", encoding="utf-8")


def launcher() -> Managed:
    script = home() / "kokoro_server.py"
    shutil.copyfile(Path(__file__).with_name("kokoro_server.py"), script)   # always this game's version
    return Managed("voices", [python(), script, "--port", PORT, "--model", home() / FILES[0][0],
                              "--voices", home() / FILES[1][0]], cwd=home(), env=clean_env())
