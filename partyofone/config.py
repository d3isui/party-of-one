"""User settings, stored as JSON in the config directory."""
from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel, Field

from .paths import config_path


class Settings(BaseModel):
    # language model
    backend: str = "openai"                      # openai (any OpenAI-compatible server) | demo
    base_url: str = "http://127.0.0.1:11434/v1"  # Ollama's default
    model: str = ""
    dm_base: str = ""                            # when Setup made the model: the Ollama model it is a copy of
    api_key: str = ""
    temperature: float = 0.8
    context_tokens: int = 12000                  # prompt budget; keep below the server's context window
    max_reply_tokens: int = 1600                 # room for the answer; room for thinking is added when the model thinks
    thinking: bool = False                       # let a reasoning model think before the Dungeon Master's turns
    extra_params: dict[str, Any] = Field(default_factory=dict)   # merged into every request
    companion_model: str = ""                    # optional lighter model for party members
    # table preferences
    show_enemy_hp: bool = False
    track_time: bool = True                      # the game keeps the hour and the weather, and the rules that follow from them
    # art and maps: a local ComfyUI
    art_enabled: bool = False
    comfy_url: str = "http://127.0.0.1:8188"
    art_auto: bool = True                        # paint new scenes, maps and portraits without being asked
    art_auto_skip: list[str] = Field(default_factory=list)    # ...except these kinds: scene | map | char | npc | monster
    art_unload_llm: bool = True                  # ask the model server to free the GPU before painting
    art_style: str = "painterly fantasy illustration, rich natural light, muted earthy palette, detailed"
    art_workflow: str = ""                       # path to your own ComfyUI API-format workflow (optional)
    # voices: any OpenAI-compatible speech server (Kokoro-FastAPI by default)
    voice_enabled: bool = False
    tts_url: str = "http://127.0.0.1:8880/v1"
    tts_model: str = "kokoro"
    narrator_voice: str = ""                     # empty = chosen from the server's list
    voice_auto: bool = True
    voice_engine: str = "kokoro"                 # kokoro: quick, on the processor | premium: a voice made for each character, on the GPU
    narrator_style: str = ""                     # premium: the narrator's voice in words (empty: a warm storyteller)
    voice_batch: bool = True                     # premium voices: make a turn's sentences side by side (much faster)
    listen_enabled: bool = False                 # speak your turn: show the Speak button (an optional extra in Setup)
    listen_send: bool = False                    # ...and send what was said without waiting for Send
    ambience_enabled: bool = False               # record ambience for new places with Stable Audio Open (an optional extra in Setup)
    music_enabled: bool = False                  # compose music for new places with ACE Music v1 Flash (an optional extra in Setup)
    narrator_script: str = ""                    # premium: what the player reads aloud to record the narrator's sample (empty: the usual passage)


def load_settings() -> Settings:
    path = config_path()
    if path.is_file():
        try:
            return Settings.model_validate(json.loads(path.read_text(encoding="utf-8")))
        except (ValueError, OSError):
            pass
    return Settings()


def save_settings(s: Settings) -> None:
    path = config_path()
    path.write_text(s.model_dump_json(indent=2), encoding="utf-8")


def make_client(s: Settings, role: str = "dm"):
    """The language-model client for a role ('dm' or 'companion')."""
    if s.backend == "demo":
        from .llm.mock import DemoNarrator
        return DemoNarrator()
    from .llm.client import LLMClient
    model = s.companion_model if (role == "companion" and s.companion_model) else s.model
    return LLMClient(s.base_url, model, s.api_key, s.temperature, s.extra_params,
                     think=bool(s.thinking) and role == "dm")
