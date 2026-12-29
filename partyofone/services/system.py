"""What this machine has: graphics card, disk space, and the helper programs setup needs."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

DRM = Path("/sys/class/drm")
VENDORS = {"0x1002": "amd", "0x10de": "nvidia", "0x8086": "intel"}
NAMES = {"amd": "AMD Radeon", "nvidia": "NVIDIA", "intel": "Intel", "other": "Unrecognised", "": "No"}
GB = 1024 ** 3


def _nvidia_vram() -> int:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return 0
    try:
        out = subprocess.run([exe, "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=6).stdout
        return max((int(x) for x in out.split() if x.isdigit()), default=0) * 1024 * 1024
    except (OSError, subprocess.SubprocessError, ValueError):
        return 0


def gpus() -> list[dict]:
    """Graphics cards the kernel knows about: [{vendor, vram}] (vram in bytes, 0 when unknown)."""
    found = []
    if DRM.is_dir():
        for card in sorted(DRM.glob("card[0-9]*")):
            if "-" in card.name:          # connectors such as card0-DP-1
                continue
            dev = card / "device"
            try:
                vendor = VENDORS.get((dev / "vendor").read_text().strip().lower(), "other")
            except OSError:
                continue
            vram = 0
            try:
                vram = int((dev / "mem_info_vram_total").read_text().strip())
            except (OSError, ValueError):
                pass
            if vendor == "nvidia" and not vram:
                vram = _nvidia_vram()
            found.append({"vendor": vendor, "vram": vram})
    return found


_seen: dict = {}


def best_gpu() -> dict:
    """The card the models will run on: the one with the most memory, discrete vendors first."""
    import time
    hit = _seen.get(str(DRM))
    if hit and time.time() - hit[0] < 60:      # the Setup screen asks every second; the card doesn't change
        return dict(hit[1])
    card = _best_gpu()
    _seen[str(DRM)] = (time.time(), card)
    return dict(card)


def _best_gpu() -> dict:
    cards = gpus()
    if not cards:
        return {"vendor": "", "vram": 0, "label": "No graphics card found"}
    rank = {"nvidia": 2, "amd": 2, "intel": 1, "other": 0}
    card = max(cards, key=lambda c: (c["vram"], rank.get(c["vendor"], 0)))
    size = f", {card['vram'] / GB:.0f} GB" if card["vram"] else ""
    return {**card, "label": f"{NAMES[card['vendor']]} graphics{size}"}


def vram_usage() -> tuple[int, int] | None:
    """(used, total) video memory in bytes on the card the models use, when the system says."""
    best = None
    if DRM.is_dir():
        for card in sorted(DRM.glob("card[0-9]*")):
            if "-" in card.name:
                continue
            try:
                total = int((card / "device" / "mem_info_vram_total").read_text().strip())
                used = int((card / "device" / "mem_info_vram_used").read_text().strip())
            except (OSError, ValueError):
                continue
            if best is None or total > best[1]:
                best = (used, total)
    if best is None:
        exe = shutil.which("nvidia-smi")
        if exe:
            try:
                out = subprocess.run([exe, "--query-gpu=memory.used,memory.total", "--format=csv,noheader,nounits"],
                                     capture_output=True, text=True, timeout=6).stdout.strip().splitlines()
                rows = [tuple(int(x) * 1024 * 1024 for x in line.split(",")) for line in out if line.strip()]
                best = max(rows, key=lambda r: r[1]) if rows else None
            except (OSError, subprocess.SubprocessError, ValueError):
                best = None
    return best


def disk_free(path: Path) -> int:
    try:
        return shutil.disk_usage(path).free
    except OSError:
        return 0


def tools() -> dict[str, str]:
    """Paths of the programs setup relies on ('' when missing)."""
    return {name: shutil.which(name) or "" for name in ("uv", "git", "ollama")}


def default_dm_model(vram: int) -> str:
    """A tool-calling Ollama model that fits the card with room for the story's context."""
    if vram >= 22 * GB:
        return "qwen3.8:27b"
    if vram >= 10 * GB:
        return "gemma4:12b"
    return "qwen3.5:9b"


def dm_suggestions(vram: int) -> list[dict]:
    """A couple of models worth trying on this card, best starting point first."""
    if vram >= 22 * GB:
        return [{"tag": "qwen3.8:27b", "why": "dependable with the rules"},
                {"tag": "gemma4:26b", "why": "livelier prose, quick"}]
    if vram >= 10 * GB:
        return [{"tag": "gemma4:12b", "why": "fits a 12 to 16 GB card"}]
    return [{"tag": "qwen3.5:9b", "why": "fits an 8 GB card"}]


def install_hint(missing: list[str], vendor: str = "") -> str:
    """The one command that installs what's missing, for the package managers we know."""
    names = {"uv": "uv", "git": "git",
             "ollama": {"amd": "ollama-rocm", "nvidia": "ollama-cuda"}.get(vendor, "ollama")}
    if shutil.which("pacman"):
        return "sudo pacman -S --needed " + " ".join(names[m] for m in missing)
    lines = []
    if "git" in missing:
        lines.append("install git with your package manager")
    if "uv" in missing:
        lines.append("curl -LsSf https://astral.sh/uv/install.sh | sh")
    if "ollama" in missing:
        lines.append("curl -fsSL https://ollama.com/install.sh | sh")
    return "; ".join(lines)
