"""What the scene should sound like: a place sound, weather over it, day or night, and a mood
for the music. The Dungeon Master can name the place sound and the mood when it sets a scene;
when it doesn't, they are read from the scene's own words. A fight always plays as a fight."""
from __future__ import annotations

import re

from .state import Campaign

AMBIENCES = ("tavern", "town", "forest", "plains", "mountain", "swamp", "sea", "river", "ship",
             "cave", "crypt", "camp", "indoors")
WEATHERS = ("rain", "storm", "wind", "snow")
MOODS = ("calm", "merry", "wonder", "tense", "eerie", "sombre", "battle")

# first match wins, so the more particular places come first
_PLACES = [
    ("crypt", r"crypt|tomb|catacomb|mausoleum|grave|ossuary|barrow|sepulch|necropolis|undercroft"),
    ("cave", r"cave|cavern|mine\b|mines|tunnel|grotto|sewer|dungeon|underdark|cellar|vault|pit\b|warren|lair"),
    ("ship", r"\bship|aboard|deck\b|galley|schooner|sloop|longship|below ?decks|\bhold\b"),
    ("tavern", r"tavern|\binn\b|alehouse|taproom|\bpub\b|common room|feast hall|mead hall"),
    ("camp", r"camp|campfire|bonfire|bivouac"),
    ("swamp", r"swamp|marsh|bog\b|fen\b|mire|bayou"),
    ("sea", r"\bsea\b|ocean|beach|shore|coast|harbou?r|dock|wharf|pier|quay|cove|cliff|tide|lighthouse"),
    ("river", r"river|stream|brook|waterfall|ford\b|creek|spring\b|lake|pond|canal"),
    ("mountain", r"mountain|peak|summit|ridge|crag|glacier|high pass|alpine"),
    ("forest", r"forest|wood\b|woods|grove|jungle|thicket|glade|copse|orchard"),
    ("town", r"town|city|village|market|street|square|bazaar|plaza|alley|gate\b|bridge|hamlet|fair\b"),
    ("plains", r"road|plain|field|meadow|moor|heath|steppe|desert|hill|trail|path\b|farm|wastes?"),
    ("indoors", r"hall|room|chamber|tower|castle|keep\b|temple|shrine|chapel|library|shop|house|manor|study|"
                r"workshop|smithy|forge|prison|cell\b|palace|court|guild|barracks|abbey|church|cottage|hut\b|stable"),
]
_WEATHER = [
    ("storm", r"storm|thunder|lightning|tempest|gale|squall|hurricane"),
    ("snow", r"snow|blizzard|sleet|frost|ice\b|frozen"),
    ("rain", r"rain|drizzle|downpour|shower|wet through|dripping eaves"),
    ("wind", r"\bwinds?\b|windy|windswept|gust|breez|blustery|howling"),      # not "window"
]
_MOODS = [
    ("eerie", r"eerie|uncanny|haunt|dread|creep|sinister|ominous|ghost|unsettl|forebod|macabre|spooky|chill"),
    ("tense", r"tense|danger|threat|suspens|wary|urgent|stealth|hunted|nervous|anxious|hostile|fear|peril|desperat"),
    ("sombre", r"sombre|somber|sad|mourn|grief|melanchol|bleak|solemn|funer|sorrow|lonely|desolat|grim"),
    ("merry", r"merry|festiv|jovial|cheer|lively|rowdy|celebrat|boisterous|bustl|joy|revel|raucous|warm"),
    ("wonder", r"wonder|awe|majest|magic|myst|serene|beautiful|ancient|grand|sacred|dream|enchant|adventur"),
    ("calm", r"calm|peace|quiet|restful|tranquil|gentle|still|sleepy|cozy|cosy|safe"),
]
_NIGHT = r"night|midnight|dusk|evening|moonl|after dark|small hours|starlit|twilight"
_OUTDOORS = {"town", "forest", "plains", "mountain", "swamp", "sea", "river", "ship", "camp"}
_DEFAULT_MOOD = {"tavern": "merry", "town": "calm", "forest": "wonder", "plains": "calm", "mountain": "wonder",
                 "swamp": "eerie", "sea": "wonder", "river": "calm", "ship": "wonder", "cave": "tense",
                 "crypt": "eerie", "camp": "calm", "indoors": "calm"}


def _first(table: list[tuple[str, str]], text: str) -> str:
    return next((name for name, pattern in table if re.search(pattern, text)), "")


def ambience_for(location: str, description: str = "", given: str = "") -> str:
    """The place sound: the one the Dungeon Master named, or the one the words suggest.
    The name is trusted before the description, which may mention things that are only nearby."""
    given = (given or "").strip().lower()
    if given in AMBIENCES:
        return given
    return _first(_PLACES, location.lower()) or _first(_PLACES, description.lower()) or "indoors"


def auto(c: Campaign) -> tuple[dict, dict]:
    """What the game itself would choose for the scene as it stands, and for each choice, why."""
    sc = c.scene
    if not sc.location:
        return {"ambience": "", "weather": "", "night": False, "music": ""}, {}
    words = f"{sc.location}. {sc.description}".lower()
    why = {}
    ambience = ambience_for(sc.location, sc.description, sc.sound)
    why["ambience"] = ("the Dungeon Master chose it" if (sc.sound or "").strip().lower() in AMBIENCES
                       else "from the place's name" if _first(_PLACES, sc.location.lower())
                       else "from how the place is described" if _first(_PLACES, sc.description.lower())
                       else "nothing in the scene says, so a plain room")
    heard_inside = re.search(r"outside|(against|on) the (shutters|windows?|roof|panes?|glass|eaves)|through the (roof|thatch|rafters)", words)
    weather = _first(_WEATHER, words) if ambience in _OUTDOORS or heard_inside else ""
    why["weather"] = "from the scene's words" if weather else "nothing in the scene says so"
    night = bool(re.search(_NIGHT, f"{sc.time} {words}".lower()))
    why["night"] = "from the scene's words"
    from . import clock
    if clock.on():                                   # the game is keeping the hour and the sky: go by those
        night = clock.part(c.minutes) in ("night", "evening")
        why["night"] = f"the game's clock says {clock.part(c.minutes)}"
        sky = {"rain": "rain", "storm": "storm", "wind": "wind"}.get(c.weather, "")
        if ambience in _OUTDOORS:
            if sky:
                why["weather"] = "the game's weather"
            weather = sky or weather
        elif ambience in ("tavern", "indoors") and sky in ("rain", "storm"):
            weather = sky                            # heard on the roof
            why["weather"] = "the game's weather, heard on the roof"
        elif sky and not weather:
            why["weather"] = "the weather can't be heard in here"
    if c.combat is not None:
        music, why["music"] = "battle", "a fight is on"
    else:
        said = (sc.mood or "").lower()
        if said in MOODS and said != "battle":
            music, why["music"] = said, "the Dungeon Master set the mood"
        elif _first(_MOODS, said):
            music, why["music"] = _first(_MOODS, said), f"from the scene's mood ({sc.mood.strip()[:40]})"
        else:
            music, why["music"] = _DEFAULT_MOOD.get(ambience, "calm"), _usual(ambience)
    return {"ambience": ambience, "weather": weather, "night": night, "music": music}, why


def _usual(ambience: str) -> str:
    return f"the usual for {'a ' + ambience if ambience not in ('indoors', 'plains') else 'this kind of place'}"


def _settled(c: Campaign):
    """The game's choices once the player's choice of place sound is taken into account: when nothing in
    the story sets the mood, the music goes by the kind of place, and that follows the sound they picked."""
    from . import direction
    chosen, why = auto(c)
    d = direction.load(c.id)
    st = d.here(c)
    if st.ambience in AMBIENCES and st.ambience != chosen.get("ambience") and str(why.get("music", "")).startswith("the usual for"):
        chosen = {**chosen, "music": _DEFAULT_MOOD.get(st.ambience, "calm")}
        why = {**why, "music": _usual(st.ambience) + ", the sound you chose"}
    return chosen, why, d, st


def of(c: Campaign) -> dict:
    """The soundscape for the scene as it stands: the game's choice, with the player's put over it where
    they have made one. ``loop`` and ``track`` name the recorded ambience and the composed music it would
    use (they carry a mark when the player has given the generators words of their own)."""
    from . import direction
    from ..media import music as composer
    chosen, _, d, st = _settled(c)
    if not c.scene.location:
        return chosen
    ambience = "" if st.ambience == "none" else st.ambience or chosen["ambience"]
    weather = "" if st.weather == "fair" else st.weather or chosen["weather"]
    night = {"day": False, "night": True}.get(st.time, chosen["night"])
    if c.combat is not None:
        music = "" if d.fight == "none" else d.fight or "battle"
    else:
        pick = st.music or d.music
        music = "" if pick == "none" else pick or chosen["music"]
    out = {"ambience": ambience, "weather": weather, "night": night, "music": music}
    if ambience:
        out["loop"] = ambience + direction.tag(st.sound_words)
        out["sound_words"] = st.sound_words
    if music:
        out["track"] = composer.key(ambience or "indoors", music) + direction.tag(d.music_words)
        out["music_words"] = d.music_words
    return out


def explain(c: Campaign) -> dict:
    """For the Audio tab: what the game would choose and why, beside what is playing."""
    chosen, why, _, _ = _settled(c)
    return {"auto": chosen, "why": why, "now": of(c)}
