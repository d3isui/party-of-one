"""ComfyUI (GPL-3.0, run as a separate program) with the Z-Image Turbo model files
(Apache 2.0), installed into the game's data folder and started on demand."""
from __future__ import annotations

import os
import re
import shutil
from pathlib import Path

import httpx

from ..paths import services_dir
from .core import Managed, Reporter, SetupError, clean_env, download, run_cmd

URL = "http://127.0.0.1:8188"
PORT = 8188
PYTHON = "3.13"
REPO = "https://github.com/Comfy-Org/ComfyUI"
HF = "https://huggingface.co/Comfy-Org/z_image_turbo/resolve/main/split_files"
MODELS = [   # (folder under models/, file, what to call it)
    ("diffusion_models", "z_image_turbo_bf16.safetensors", "the Z-Image Turbo painter, 11.5 GB"),
    ("text_encoders", "qwen_3_4b.safetensors", "its text encoder, 7.5 GB"),
    ("vae", "ae.safetensors", "its image decoder, 320 MB"),
]
# The scene painter (FLUX.2 [klein] 4B, Apache 2.0): takes portraits as references. It shares the
# place painter's text encoder. Optional: without it, scenes are painted from descriptions alone.
HF_ROOT = "https://huggingface.co"
SCENE_MODELS = [   # (folder, file, where it lives on Hugging Face, what to call it)
    ("diffusion_models", "flux-2-klein-4b-fp8.safetensors",
     "black-forest-labs/FLUX.2-klein-4b-fp8/resolve/main/flux-2-klein-4b-fp8.safetensors",
     "the scene painter that uses portraits, about 4 GB"),
    ("vae", "flux2-vae.safetensors",
     "Comfy-Org/flux2-dev/resolve/main/split_files/vae/flux2-vae.safetensors",
     "its image decoder, 340 MB"),
]
ROCM_FALLBACK = "https://download.pytorch.org/whl/rocm7.2"
SIZE = "about 27 GB"
NEED = 30 * 1024 ** 3


def home() -> Path:
    return services_dir() / "ComfyUI"


def python() -> Path:
    return home() / ".venv" / "bin" / "python"


def marker() -> Path:
    return home() / ".partyofone-ready"


def model_path(folder: str, name: str) -> Path:
    return home() / "models" / folder / name


def installed() -> bool:
    return (marker().is_file() and python().is_file() and (home() / "main.py").is_file()
            and all(model_path(f, n).is_file() for f, n, _ in MODELS))


def scene_ready() -> bool:
    """Are the scene painter's own files there too?"""
    return all(model_path(f, n).is_file() for f, n, _, _ in SCENE_MODELS)


def is_local(url: str) -> bool:
    return any(h in url for h in (f"127.0.0.1:{PORT}", f"localhost:{PORT}"))


async def running(url: str = URL) -> bool:
    try:
        async with httpx.AsyncClient(timeout=3) as http:
            r = await http.get(url.rstrip("/") + "/system_stats")
            return r.status_code == 200
    except httpx.HTTPError:
        return False


def torch_args(vendor: str, readme: str = "") -> list[str]:
    """Which PyTorch build to install. ComfyUI's own README names the current one,
    so read it from there and only fall back to a known index if that fails."""
    override = os.environ.get("PARTYOFONE_TORCH_INDEX", "").strip()
    if override:
        return ["--index-url", override]
    if vendor == "amd":
        found = [u for u in re.findall(r"https://download\.pytorch\.org/whl/(?:nightly/)?rocm[0-9.]+", readme)
                 if "/nightly/" not in u]
        return ["--index-url", found[0].rstrip(".") if found else ROCM_FALLBACK]
    if vendor == "nvidia":
        found = [u for u in re.findall(r"https://download\.pytorch\.org/whl/(?:nightly/)?cu[0-9]+", readme)
                 if "/nightly/" not in u]
        return ["--extra-index-url", found[0]] if found else []
    raise SetupError("Painting needs an AMD or NVIDIA graphics card, and none was found. "
                     "Everything else works without it.")


async def install(rep: Reporter, vendor: str) -> None:
    uv, git = shutil.which("uv"), shutil.which("git")
    if not uv or not git:
        missing = " and ".join(n for n, p in (("uv", uv), ("git", git)) if not p)
        raise SetupError(f"Missing {missing}. Run ./start.sh once, or install them, then try again.")
    torch_args(vendor)                         # fail early, before any download, if no usable card
    root = home()
    if not (root / "main.py").is_file():
        rep.say("Downloading ComfyUI")
        if root.exists():                      # an interrupted download: start it again
            shutil.rmtree(root)
        await run_cmd([git, "clone", "--depth", "1", REPO, root], rep, env=clean_env())
    if not python().is_file():
        rep.say("Creating ComfyUI's Python environment")
        await run_cmd([uv, "venv", "--python", PYTHON, root / ".venv"], rep, env=clean_env())
    if not marker().is_file():
        try:
            readme = (root / "README.md").read_text(encoding="utf-8", errors="replace")
        except OSError:
            readme = ""
        index = torch_args(vendor, readme)
        rep.say("Installing PyTorch for your graphics card (several GB, the slow part)")
        await run_cmd([uv, "pip", "install", "--python", python(), "torch", "torchvision", "torchaudio", *index],
                      rep, env=clean_env())
        rep.say("Installing ComfyUI's own requirements")
        await run_cmd([uv, "pip", "install", "--python", python(), "-r", root / "requirements.txt"],
                      rep, cwd=root, env=clean_env())
        rep.say("Checking that PyTorch can see your graphics card")
        try:
            await run_cmd([python(), "-c",
                           "import torch; ok = torch.cuda.is_available(); "
                           "print('GPU:', torch.cuda.get_device_name(0) if ok else 'NOT FOUND'); "
                           "raise SystemExit(0 if ok else 3)"], rep, cwd=root, env=clean_env())
        except SetupError:
            rep.warn("PyTorch installed, but it can't see the graphics card, so painting would run on the "
                     "CPU and be very slow. See Troubleshooting in the README.")
    for folder, name, label in MODELS:
        rep.say(f"Downloading {label}")
        await download(f"{HF}/{folder}/{name}", model_path(folder, name), rep)
    marker().write_text("ready\n", encoding="utf-8")
    await install_scene(rep)


async def install_scene(rep: Reporter) -> None:
    """The extra files for paintings that use portraits. A failure here leaves the rest working."""
    for folder, name, where, label in SCENE_MODELS:
        if model_path(folder, name).is_file():
            continue
        rep.say(f"Downloading {label}")
        try:
            await download(f"{HF_ROOT}/{where}", model_path(folder, name), rep)
        except SetupError as e:
            login = " Hugging Face asked for a login for it: download the file in a browser and" if re.search(r"\b40[13]\b", str(e)) else " You can"
            rep.warn(f"The scene painter that uses portraits isn't installed ({e}).{login} put {name} in "
                     f"{model_path(folder, name).parent}. Until then, moments are painted from descriptions alone.")
            return


# ---- generated music: an optional extra, added only when the player asks for it
MUSIC_FILE = "ace_music_v1_flash_int8_convrot.safetensors"
MUSIC_WHERE = "Comfy-Org/ACE-Music-V1-Flash/resolve/main/checkpoints/" + MUSIC_FILE
MUSIC_NEED = 8 * 1024 ** 3
MUSIC_SIZE = "about 7 GB"


def music_ready() -> bool:
    return model_path("checkpoints", MUSIC_FILE).is_file()


def knows_music() -> bool:
    """Is the installed ComfyUI new enough to have the music model's nodes?"""
    try:
        return "TextEncodeAceMusicFlash" in (home() / "comfy_extras" / "nodes_ace.py").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False


async def install_music(rep: Reporter) -> bool:
    """Fetch the music model, and bring ComfyUI up to date if it predates it. Returns True if ComfyUI
    itself changed (so it has to be started again). A refused download leaves everything else working."""
    updated = False
    if installed() and not knows_music():
        git, uv = shutil.which("git"), shutil.which("uv")
        rep.say("Updating ComfyUI (the music model needs a newer one)")
        await run_cmd([git, "-C", home(), "fetch", "--depth", "1", "origin"], rep, env=clean_env())      # the copy is a shallow one,
        await run_cmd([git, "-C", home(), "reset", "--hard", "FETCH_HEAD"], rep, env=clean_env())          # so step to the newest rather than merge
        await run_cmd([uv, "pip", "install", "--python", python(), "-r", home() / "requirements.txt"], rep, env=clean_env())
        updated = True
        if not knows_music():
            rep.warn("ComfyUI was updated but still has no ACE Music nodes. Generated music will have to wait for a newer ComfyUI.")
    if not music_ready():
        rep.say("Downloading the music model (ACE Music v1 Flash)")
        try:
            await download(f"{HF_ROOT}/{MUSIC_WHERE}", model_path("checkpoints", MUSIC_FILE), rep)
        except SetupError as e:
            login = " Hugging Face asked for a login for it: download the file in a browser and" if re.search(r"\b40[13]\b", str(e)) else " You can"
            rep.warn(f"The music model isn't installed ({e}).{login} put {MUSIC_FILE} in "
                     f"{model_path('checkpoints', MUSIC_FILE).parent}. Until then the built-in music plays.")
    return updated


# ---- generated ambience: another optional extra
AMBIENCE_MODELS = [
    ("checkpoints", "stable-audio-open-1.0.safetensors", "Comfy-Org/stable-audio-open-1.0_repackaged/resolve/main/stable-audio-open-1.0.safetensors", "the sound model (Stable Audio Open 1.0)"),
    ("text_encoders", "t5-base.safetensors", "ComfyUI-Wiki/t5-base/resolve/main/t5-base.safetensors", "its text encoder"),
]
AMBIENCE_NEED = 7 * 1024 ** 3
AMBIENCE_SIZE = "about 6 GB"


def ambience_ready() -> bool:
    return all(model_path(f, n).is_file() for f, n, _, _ in AMBIENCE_MODELS)


async def install_ambience(rep: Reporter) -> None:
    """Fetch the sound model's two files. A refused download leaves everything else working."""
    for folder, name, where, label in AMBIENCE_MODELS:
        if model_path(folder, name).is_file():
            continue
        rep.say(f"Downloading {label}")
        try:
            await download(f"{HF_ROOT}/{where}", model_path(folder, name), rep)
        except SetupError as e:
            login = " Hugging Face asked for a login for it: download the file in a browser and" if re.search(r"\b40[13]\b", str(e)) else " You can"
            rep.warn(f"Generated ambience isn't installed ({e}).{login} put {name} in {model_path(folder, name).parent}. "
                     "Until then the built-in ambience plays.")
            return


def launcher() -> Managed:
    return Managed("comfyui", [python(), "main.py", "--listen", "127.0.0.1", "--port", PORT],
                   cwd=home(), env=clean_env())
