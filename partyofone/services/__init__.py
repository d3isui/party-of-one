"""Installing and running the helper programs (Ollama, ComfyUI, Kokoro) for the player."""
from . import placement
from .core import SetupError
from .manager import CORE, ORDER, manager

__all__ = ["manager", "SetupError", "ORDER", "CORE", "placement"]
