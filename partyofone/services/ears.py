"""Speaking your turn: a speech-to-text engine the game installs and runs (an optional extra).

Whisper small.en, run on the processor by sherpa-onnx, so it never competes for the graphics card.
The model comes from the sherpa-onnx project's releases on GitHub; only its three compact files are kept.
"""
from __future__ import annotations

import asyncio
import os
import shutil
import tarfile
from pathlib import Path

import httpx

from ..paths import services_dir
from .core import Managed, Reporter, SetupError, clean_env, download, run_cmd

PORT = 8882
URL = f"http://127.0.0.1:{PORT}"
PYTHON = "3.13"
RELEASE = "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models"
ARCHIVE = "sherpa-onnx-whisper-small.en.tar.bz2"
KEEP = ("encoder.int8.onnx", "decoder.int8.onnx", "tokens.txt")
SIZE = "about 0.7 GB"
NEED = 2 * 1024 ** 3


def home() -> Path:
    return services_dir() / "ears"


def python() -> Path:
    return home() / ".venv" / "bin" / "python"


def model_dir() -> Path:
    return home() / "model"


def marker() -> Path:
    return home() / ".installed"


def have_model() -> bool:
    names = os.listdir(model_dir()) if model_dir().is_dir() else []
    return all(any(n.endswith(end) for n in names) for end in KEEP)


def installed() -> bool:
    return marker().is_file() and python().is_file() and have_model()


async def running() -> bool:
    try:
        async with httpx.AsyncClient(timeout=3) as http:
            return (await http.get(URL + "/health")).status_code == 200
    except httpx.HTTPError:
        return False


def unpack(archive: Path, dest: Path) -> list[str]:
    """Take the three files the engine needs out of the model archive, and nothing else. Names inside
    the archive are not trusted: each kept file lands in ``dest`` under its bare name."""
    dest.mkdir(parents=True, exist_ok=True)
    kept = []
    with tarfile.open(archive) as t:
        for m in t:
            name = os.path.basename(m.name)
            if m.isfile() and name.endswith(KEEP) and name and not name.startswith("."):
                src = t.extractfile(m)
                with open(dest / name, "wb") as out:
                    shutil.copyfileobj(src, out)
                kept.append(name)
    return kept


async def install(rep: Reporter) -> None:
    uv = shutil.which("uv")
    if not uv:
        raise SetupError("The 'uv' tool is missing. Run ./start.sh once, or install uv, then try again.")
    home().mkdir(parents=True, exist_ok=True)
    if not python().is_file():
        rep.say("Creating the listening engine's Python environment")
        await run_cmd([uv, "venv", "--python", PYTHON, home() / ".venv"], rep, env=clean_env())
    if not marker().is_file():
        rep.say("Installing the speech-to-text library")
        await run_cmd([uv, "pip", "install", "--python", python(), "sherpa-onnx", "numpy"], rep, env=clean_env())
    if not have_model():
        rep.say("Downloading the speech model (Whisper small.en)")
        await download(f"{RELEASE}/{ARCHIVE}", home() / ARCHIVE, rep)
        rep.say("Unpacking the speech model")
        kept = await asyncio.to_thread(unpack, home() / ARCHIVE, model_dir())
        (home() / ARCHIVE).unlink(missing_ok=True)
        if not have_model():
            raise SetupError(f"The speech model's archive didn't hold the files expected (found: {', '.join(kept) or 'none'}).")
    marker().write_text("sherpa-onnx whisper small.en\n", encoding="utf-8")


def launcher() -> Managed:
    script = home() / "stt_server.py"
    shutil.copyfile(Path(__file__).with_name("stt_server.py"), script)      # always this game's version
    return Managed("ears", [python(), script, "--port", PORT, "--model-dir", model_dir()], cwd=home(), env=clean_env())


async def transcribe(wav: bytes) -> dict:
    """What was said in a WAV recording."""
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(120, connect=6)) as http:
            r = await http.post(URL + "/transcribe", content=wav, headers={"Content-Type": "audio/wav"})
    except httpx.HTTPError as e:
        raise SetupError(f"The listening engine stopped answering ({type(e).__name__}). Open Setup to see why.") from e
    if r.status_code != 200:
        try:
            why = r.json().get("error", r.status_code)
        except ValueError:
            why = r.status_code
        raise SetupError(f"The recording couldn't be understood: {why}.")
    return r.json()
