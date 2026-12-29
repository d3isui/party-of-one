"""Premium voices: Qwen3-TTS (Apache 2.0) on the graphics card.

It makes a voice for each character from their description and can speak in a
voice taken from a short recording. Like the painter, it lives in its own folder
with its own Python environment, and the game starts it when it is needed.
"""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import httpx

from ..paths import data_dir, services_dir
from . import comfy
from .core import Managed, Reporter, SetupError, clean_env, download, run_cmd

PORT = 8881
URL = f"http://127.0.0.1:{PORT}"
PYTHON = "3.12"
HF = "https://huggingface.co"
MODELS = {      # what it is for -> (repository, what to call it)
    "design": ("Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign", "the model that invents voices, 4.5 GB"),
    "clone": ("Qwen/Qwen3-TTS-12Hz-1.7B-Base", "the model that speaks in them, 4.5 GB"),
}
SIZE = "about 10 GB, plus PyTorch"
NEED = 16 * 1024 ** 3


def home() -> Path:
    return services_dir() / "voices-premium"


def python() -> Path:
    return home() / ".venv" / "bin" / "python"


def marker() -> Path:
    return home() / ".partyofone-ready"


def model_dir(kind: str) -> Path:
    return home() / "models" / MODELS[kind][0].split("/")[-1]


def voices_dir() -> Path:
    """Kept voices: <id>.wav and <id>.json. Shared by the game and the speech server."""
    d = data_dir() / "voice-profiles"
    d.mkdir(parents=True, exist_ok=True)
    return d


def state_file() -> Path:
    return home() / "card.json"


def card_seen() -> bool | None:
    """Whether the voice engine's PyTorch could see the graphics card when last checked (None: never checked)."""
    try:
        return bool(json.loads(state_file().read_text(encoding="utf-8")).get("card"))
    except (OSError, ValueError):
        return None


def note_device(device: str) -> None:
    """What the running engine says it is on: remembered, so Setup can show it."""
    if device and home().is_dir():
        try:
            state_file().write_text(json.dumps({"card": not str(device).startswith("cpu")}), encoding="utf-8")
        except OSError:
            pass


def wants_card() -> bool:
    """True when this computer has a card the voice engine should be running on."""
    from . import system
    return system.best_gpu().get("vendor") in ("amd", "nvidia")


def installed() -> bool:
    return marker().is_file() and python().is_file() and all((model_dir(k) / "config.json").is_file() for k in MODELS)


async def health() -> dict | None:
    try:
        async with httpx.AsyncClient(timeout=4) as http:
            r = await http.get(f"http://127.0.0.1:{PORT}/health")
            return r.json() if r.status_code == 200 else None
    except (httpx.HTTPError, ValueError):
        return None


async def running() -> bool:
    return await health() is not None


async def snapshot(repo: str, dest: Path, rep: Reporter, label: str) -> None:
    """Download every file of a Hugging Face model repository, resuming where it stopped."""
    try:
        async with httpx.AsyncClient(timeout=30, follow_redirects=True) as http:
            r = await http.get(f"{HF}/api/models/{repo}")
            if r.status_code != 200:
                raise SetupError(f"Hugging Face answered {r.status_code} for {repo}.")
            files = [f.get("rfilename", "") for f in (r.json() or {}).get("siblings") or []]
    except (httpx.HTTPError, ValueError) as e:
        raise SetupError(f"Couldn't reach Hugging Face for {repo} ({type(e).__name__}). Press Install again to retry.") from e
    files = [f for f in files if f and not f.startswith(".") and ".." not in f and not f.startswith("/")]
    if not files:
        raise SetupError(f"Hugging Face lists no files for {repo}.")
    for i, name in enumerate(sorted(files, key=lambda f: f.endswith(".safetensors"))):   # the big ones last
        rep.say(f"Downloading {label} (file {i + 1} of {len(files)})")
        await download(f"{HF}/{repo}/resolve/main/{name}", dest / name, rep)


async def install(rep: Reporter, vendor: str) -> None:
    uv = shutil.which("uv")
    if not uv:
        raise SetupError("The 'uv' tool is missing. Run ./start.sh once, or install uv, then try again.")
    try:
        readme = (comfy.home() / "README.md").read_text(encoding="utf-8", errors="replace")
    except OSError:
        readme = ""
    index = comfy.torch_args(vendor, readme)       # the same PyTorch build the painter uses (raises without a usable card)
    home().mkdir(parents=True, exist_ok=True)
    if not python().is_file():
        rep.say("Creating the voice engine's Python environment")
        await run_cmd([uv, "venv", "--python", PYTHON, home() / ".venv"], rep, env=clean_env())
    if not marker().is_file():
        rep.say("Installing PyTorch for your graphics card")
        await run_cmd([uv, "pip", "install", "--python", python(), "torch", "torchaudio", *index], rep, env=clean_env())
        rep.say("Installing Qwen3-TTS")
        await run_cmd([uv, "pip", "install", "--python", python(), "qwen-tts"], rep, env=clean_env())
    # Installing Qwen3-TTS can swap the card's PyTorch for the ordinary one, which only sees NVIDIA cards.
    # The engine then runs on the processor without a word, minutes to a line. So: look, mend once, look again.
    async def sees_card() -> bool:
        try:
            await run_cmd([python(), "-c", "import torch, qwen_tts; raise SystemExit(0 if torch.cuda.is_available() else 3)"],
                          rep, env=clean_env(card_env(vendor)))
            return True
        except SetupError:
            return False

    if not marker().is_file() or card_seen() is not True:
        rep.say("Checking that PyTorch can see your graphics card")
        ok = await sees_card()
        if not ok:
            rep.say("Putting back the PyTorch build for your graphics card")
            await run_cmd([uv, "pip", "install", "--python", python(), "--reinstall-package", "torch",
                           "--reinstall-package", "torchaudio", "torch", "torchaudio", *index], rep, env=clean_env())
            ok = await sees_card()
        state_file().write_text(json.dumps({"card": ok}), encoding="utf-8")
        if not ok:
            rep.warn("The voice engine is installed, but its PyTorch can't see the graphics card, so every line would take "
                     "minutes. See Troubleshooting in the README; the quick voices work in the meantime.")
    for kind, (repo, label) in MODELS.items():
        if not (model_dir(kind) / ".complete").is_file():
            await snapshot(repo, model_dir(kind), rep, label)
            (model_dir(kind) / ".complete").write_text("ok\n", encoding="utf-8")
    marker().write_text("qwen-tts\n", encoding="utf-8")


def card_env(vendor: str) -> dict[str, str]:
    """Settings for the card's libraries. On AMD cards the convolution library tunes itself afresh for every
    new input size unless told to pick quickly, and every line of speech is a new size."""
    env = {}
    if vendor == "amd" and not os.environ.get("MIOPEN_FIND_MODE"):
        env["MIOPEN_FIND_MODE"] = "FAST"
    return env


def launcher() -> Managed:
    from . import system
    script = home() / "qwen_tts_server.py"
    shutil.copyfile(Path(__file__).with_name("qwen_tts_server.py"), script)
    from ..config import load_settings
    return Managed("voices-premium", [python(), script, "--port", PORT, "--design-model", model_dir("design"),
                                      "--clone-model", model_dir("clone"), "--voices-dir", voices_dir(),
                                      "--batch", 8 if load_settings().voice_batch else 1],
                   cwd=home(), env=clean_env(card_env(system.best_gpu().get("vendor", ""))))
