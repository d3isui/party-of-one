"""Time of day and weather, kept by the game (an option: Settings, "Keep track of time and weather").

With it on, the clock moves by the rules rather than by the storyteller's say-so: ten minutes for
each thing the party does outside a fight, an hour for a short rest, eight for a long one, and
whatever the Dungeon Master says a journey takes. The weather turns every few hours. Both are told
to the Dungeon Master each turn, with the rules that follow from them, and the sound, the paintings
and the side panel follow along.
"""
from __future__ import annotations

import random

from ..config import load_settings
from .state import Campaign

START = 9 * 60                    # the first morning: nine o'clock on day one
STEP, TRAVEL, FIGHT = 10, 20, 5    # minutes: one thing done, a move to another place, a fight
PARTS = ((5, "dawn"), (7, "morning"), (12, "afternoon"), (17, "dusk"), (19, "evening"), (22, "night"))
WEATHERS = ("clear", "overcast", "rain", "storm", "fog", "wind")
TURNS = {                         # what the weather tends to do next
    "clear": (("clear", 6), ("overcast", 3), ("wind", 1)),
    "overcast": (("clear", 3), ("overcast", 3), ("rain", 3), ("fog", 1)),
    "rain": (("rain", 4), ("overcast", 3), ("storm", 2), ("clear", 1)),
    "storm": (("rain", 6), ("overcast", 4)),
    "fog": (("clear", 5), ("overcast", 5)),
    "wind": (("clear", 5), ("overcast", 3), ("wind", 2)),
}
WORDS = {"clear": "clear skies", "overcast": "overcast", "rain": "rain", "storm": "a storm", "fog": "fog", "wind": "a strong wind"}


def on() -> bool:
    return bool(load_settings().track_time)


def part(minutes: int) -> str:
    hour = minutes % 1440 // 60
    return next((name for start, name in reversed(PARTS) if hour >= start), "night")


def now(c: Campaign) -> dict:
    m = c.minutes
    label = part(m)
    return {"day": m // 1440 + 1, "hour": m % 1440 // 60, "minute": m % 60, "label": label, "weather": c.weather,
            "dark": label == "night", "text": f"Day {m // 1440 + 1}, {m % 1440 // 60:02d}:{m % 60:02d}, {label}"}


def stamp(c: Campaign) -> None:
    """Write the hour and the sky into the scene, where the painter and the page read them."""
    c.scene.time = part(c.minutes) + ("" if c.weather == "clear" else f", {WORDS[c.weather]}")


def advance(c: Campaign, minutes: int) -> None:
    """Move the clock on. The weather may turn on the way."""
    if minutes <= 0 or not on():
        return
    c.minutes += int(minutes)
    while c.minutes >= c.weather_until:
        rng = random.Random(f"{c.id}:{c.weather_until}")          # the same adventure has the same weather if replayed
        names, weights = zip(*TURNS.get(c.weather, TURNS["clear"]))
        if c.weather_until:                                        # the first look just sets when it may first change
            c.weather = rng.choices(names, weights)[0]
        c.weather_until = max(c.weather_until, c.minutes - 1440) + rng.randint(180, 480)
    stamp(c)


def set_weather(c: Campaign, weather: str) -> bool:
    weather = (weather or "").strip().lower()
    if weather not in WEATHERS:
        return False
    c.weather, c.weather_until = weather, c.minutes + 240
    stamp(c)
    return True


def rules(c: Campaign, outdoors: bool) -> list[str]:
    """What the hour and the sky mean at the table (SRD 5.1: vision and light, weather)."""
    out = []
    if part(c.minutes) == "night":
        out.append("It is dark: without darkvision or a light, a creature is effectively blinded beyond its light's reach; "
                   "dim light gives disadvantage on Perception checks that rely on sight.")
    if outdoors and c.weather in ("rain", "storm", "fog"):
        out.append(f"{WORDS[c.weather].capitalize()}: the area is lightly obscured (disadvantage on Perception checks that rely on sight)"
                   + ("; rain also gives disadvantage on Perception checks that rely on hearing and puts out open flames." if c.weather != "fog" else "."))
    if outdoors and c.weather in ("wind", "storm"):
        out.append("Strong wind: disadvantage on ranged weapon attack rolls and on Perception checks that rely on hearing.")
    return out
