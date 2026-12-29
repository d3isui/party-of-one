"""Where the game keeps its files (XDG base directories on Linux)."""
from __future__ import annotations

import os
from pathlib import Path

APP = "partyofone"


def data_dir() -> Path:
    root = os.environ.get("PARTYOFONE_HOME")
    if root:
        base = Path(root)
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / APP
    base.mkdir(parents=True, exist_ok=True)
    return base


def config_path() -> Path:
    root = os.environ.get("PARTYOFONE_HOME")
    if root:
        base = Path(root)
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / APP
    base.mkdir(parents=True, exist_ok=True)
    return base / "settings.json"


def campaigns_dir() -> Path:
    d = data_dir() / "campaigns"
    d.mkdir(parents=True, exist_ok=True)
    return d


def pack_dirs() -> list[Path]:
    """Extra content packs: one folder per pack, same JSON layout as the bundled SRD."""
    root = data_dir() / "packs"
    if not root.is_dir():
        return []
    return sorted(p for p in root.iterdir() if p.is_dir())


def media_dir(campaign_id: str) -> Path:
    """Generated images and cached speech for one campaign."""
    if not campaign_id.isalnum():
        raise ValueError("bad campaign id")
    d = data_dir() / "media" / campaign_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def services_dir() -> Path:
    """Helper programs the game installs and runs for you (ComfyUI, the voice engine)."""
    d = data_dir() / "services"
    d.mkdir(parents=True, exist_ok=True)
    return d


def logs_dir() -> Path:
    d = data_dir() / "logs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def sounds_dir() -> Path:
    """Where the player can put sound files of their own, to be used in place of the built-in sounds."""
    d = data_dir() / "sounds"
    d.mkdir(parents=True, exist_ok=True)
    return d
