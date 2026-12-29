"""Who a character is: looks, manner and past. Rolled from tables in an instant, or written by the
Dungeon Master's model when there is one. Either way the player can change every word."""
from __future__ import annotations

import random

from ..llm.client import LLMError, extract_json
from ..rules import character as C
from ..srd import tables as T

TEXT = ("personality", "appearance", "backstory", "speech", "voice", "ideal", "bond", "flaw")
LIMITS = {"personality": 300, "appearance": 320, "backstory": 600, "speech": 220, "voice": 220, "ideal": 160, "bond": 200, "flaw": 160}

BUILDS = ["Rangy and sun-browned", "Short and solid", "Tall, a little stooped", "Broad through the shoulders",
          "Slight and quick-moving", "Soft-featured and sturdy", "Lean as a fence rail", "Heavyset, and light on their feet",
          "Wiry, all elbows and knees", "Compact, built like a brawler"]
FEATURES = ["a scar through one eyebrow", "ink-stained fingers", "a nose broken at least twice", "close-cropped hair going grey early",
            "a braid down to the belt", "freckles across the nose and cheeks", "one ear notched", "eyes that never quite settle",
            "a burn mark up the left forearm", "a gap-toothed grin", "hands rough with rope burns", "a jaw set like a dare"]
OF_THE_BLOOD = {
    "dwarf": ["hair braided with copper rings", "hands like mallets", "soot worked into every knuckle"],
    "elf": ["ears nicked at the tip", "eyes the grey of rain", "a stillness that makes other people fidget"],
    "halfling": ["bare feet tough as boot leather", "curls full of straw", "cheeks that redden at the first lie"],
    "dragonborn": ["bronze scales dulled by road dust", "a frill that flares when angry", "claws filed blunt for fine work"],
    "gnome": ["wild hair that will not stay tied", "spectacles mended with wire", "pockets that clink"],
    "half-elf": ["ears just pointed enough to be asked about", "one green eye and one brown"],
    "half-orc": ["tusks capped in brass", "grey-green skin crossed with old scars", "a voice people feel in their ribs"],
    "tiefling": ["horns swept back like a ram's", "a tail that gives away every mood", "skin the red of old brick"],
}
CLOTHES = ["a coat two sizes too big", "a much-mended travelling cloak", "boots better than anything else they own",
           "a scarf in a guild's colours with the badge picked off", "gloves with the fingertips cut away",
           "a soldier's belt stamped with someone else's initials", "a hat that has been sat on", "a patched pack that never comes off"]
PERSONALITY = ["Blunt to a fault, and kinder than they let on.", "Laughs at the wrong moments and remembers every slight.",
               "Superstitious: counts crows, never whistles indoors.", "Patient with animals, short with fools.",
               "Talks to fill a silence, then listens harder than anyone.", "Keeps a tally of favours owed and paid.",
               "Cheerful before breakfast, which nobody forgives.", "Slow to trust and slower to forget a kindness.",
               "Curious about everything, careful about nothing.", "Proud of small skills: knots, bread, a clean edge.",
               "Hates waste, hoards string, shares food without being asked.", "Brave in a fight and a coward about goodbyes."]
EVENTS = ["the night the granary burned", "a debt came due that wasn't theirs", "the old master died and the shop went to a cousin",
          "they saw something on the north road they were paid to forget", "a letter arrived in a dead friend's hand",
          "the river took the lower town", "they won a wager they should have lost", "the company they marched with never came back from the pass",
          "a stranger left a sealed box in their keeping and was found in the canal a day later"]
DRIVES = ["Now they follow the work, and the questions.", "They left with a name to find and a weapon they barely knew how to use.",
          "They mean to go back once they can pay what is owed.", "They have been walking away from it ever since.",
          "Somebody out there knows why, and they intend to ask.", "The road was the only door left open, so they took it."]
VOICES = {
    "masculine": ["Low and dry, unhurried.", "A rough baritone, worn at the edges.", "Deep and even, with a farm-country drawl.",
                  "A clipped tenor, quick and precise.", "Gravelly and quiet; people lean in to hear."],
    "androgynous": ["A light, even voice that is hard to place.", "Husky and soft-spoken, midway between low and high.",
                    "Smooth and measured, neither deep nor high.", "Cool and clear, with a dry edge."],
    "feminine": ["A warm alto with a smoky edge.", "Bright and quick, with laughter close under it.", "Low for a woman, calm and level.",
                 "Clear and carrying, used to being heard across a yard.", "Soft, a little hoarse, steady as a hand on a shoulder."],
}
SPEECH = ["Short sentences. Swears by saints nobody else has heard of.", "Answers questions with questions.",
          "Calls everyone 'friend', and means it about half the time.", "Trails off when thinking, then finishes the thought an hour later.",
          "Formal when nervous, sloppy when at ease.", "Counts things aloud: steps, coins, exits.", "Says 'right, then' before anything dangerous."]
IDEALS = ["A promise is a debt.", "Nobody gets left on the road.", "Know the truth of a thing before you swing at it.",
          "Freedom, for me and whoever is standing next to me.", "Leave a place better than you found it.", "The strong owe the weak a wall to stand behind."]
BONDS = ["Carries a brass token that belongs to someone they failed.", "Owes their life to a ferryman whose name they never learned.",
         "Writes home every month and never sends the letters.", "Would cross the kingdom for their old company's cook.",
         "Keeps a child's drawing folded in a boot.", "Swore to bring one particular bell back to one particular village."]
FLAWS = ["Can't walk past a wager.", "Lies about small things for no reason.", "Holds a grudge like a miser holds coin.",
         "Freezes when someone shouts their name.", "Trusts a friendly face too quickly.", "Never asks for help until it is nearly too late."]
SPARKS = ["a harbour in fog", "a failed harvest", "a travelling show", "a border fort", "a drowned shrine", "a salt mine", "a river barge",
          "a plague year", "a famous relative", "a twin", "a stolen horse", "a bad map", "a kind jailer", "a comet", "a duel that never happened"]


def roll_identity(rng: random.Random) -> tuple[int, str]:
    """A gender on the slider, and a sex that mostly, not always, goes with it."""
    lean = rng.random()
    gender = rng.randint(4, 32) if lean < 0.42 else rng.randint(68, 96) if lean < 0.84 else rng.randint(40, 60)
    usual = "male" if gender <= 37 else "female" if gender >= 63 else rng.choice(["male", "female", "intersex"])
    sex = usual if rng.random() < 0.9 else rng.choice(sorted(C.SEXES))
    return gender, sex


def _band(gender: int | None, sex: str = "") -> str:
    """Which shelf of voices to roll from. With the slider unset, a plainly stated sex decides; otherwise the middle."""
    if gender is None:
        return {"male": "masculine", "female": "feminine"}.get(sex, "androgynous")
    return "masculine" if gender <= 37 else "feminine" if gender >= 63 else "androgynous"


def roll(rng: random.Random, spec: C.CharacterSpec, keep_identity: bool = False, keep: tuple[str, ...] = ()) -> C.Persona:
    """A whole persona from the tables. ``keep_identity`` leaves the player's gender, sex and pronouns as they
    are (when the gender slider has been set); ``keep`` names text the player wrote that must stay."""
    kept = {k: getattr(spec.persona, k) for k in keep if k in TEXT and getattr(spec.persona, k, "")}
    return _roll(rng, spec, keep_identity).model_copy(update=kept)


def _roll(rng: random.Random, spec: C.CharacterSpec, keep_identity: bool) -> C.Persona:
    old = spec.persona
    if keep_identity:           # the player's choices stand, set or not: only the words are rolled
        gender, sex, pronouns = old.gender, old.sex, old.pronouns
    else:
        gender, sex, pronouns = (*roll_identity(rng), "")
    background = (spec.background_name or spec.background or "wanderer").strip()
    a = "an" if background[:1].lower() in "aeiou" else "a"
    marks = rng.sample(FEATURES + OF_THE_BLOOD.get(spec.race, []) * 2, 2)
    return C.Persona(
        gender=gender, sex=sex, pronouns=pronouns,
        appearance=f"{rng.choice(BUILDS)}, with {marks[0]} and {marks[1]}. Wears {rng.choice(CLOTHES)}.",
        personality=" ".join(rng.sample(PERSONALITY, 2)),
        backstory=f"Was {a} {background.lower()} until {rng.choice(EVENTS)}. {rng.choice(DRIVES)}",
        voice=rng.choice(VOICES[_band(gender, sex)]), speech=rng.choice(SPEECH),
        ideal=rng.choice(IDEALS), bond=rng.choice(BONDS), flaw=rng.choice(FLAWS))


def messages(spec: C.CharacterSpec, rng: random.Random, keep: tuple[str, ...] = ()) -> list[dict]:
    race = T.RACES.get(spec.race, {}).get("name", spec.race)
    cls = T.CLASSES.get(spec.cls, {}).get("name", spec.cls)
    background = (spec.background_name or spec.background or "").strip()
    who = f"{spec.name or 'A nameless adventurer'}: level {spec.level} {race} {cls}, background {background or 'unknown'}, {spec.alignment}."
    ident = C.identity(spec.persona)
    system = ("You write player characters for a tabletop fantasy game: specific, playable people with a past, a look and a voice. "
              "Concrete details, no clichés, nothing borrowed from published games, books or films. "
              "You answer with a single JSON object and nothing else.")
    user = (f"Write the person behind this character sheet.\n\n{who}\n"
            + (f"Gender and sex, as the player set them: {ident}. Write to fit; do not comment on it.\n" if ident else "")
            + "".join(f"The player has already written their {k}; keep it in mind and do not contradict it: {getattr(spec.persona, k)}\n"
                      for k in keep if getattr(spec.persona, k, ""))
            + f"For flavour, work in one of these if it fits: {', '.join(rng.sample(SPARKS, 3))}.\n\n"
            "Answer with JSON in exactly this shape, each value plain text:\n"
            '{"appearance": "two sentences: build, face, one memorable detail, what they wear", '
            '"personality": "two short sentences", '
            '"backstory": "three or four sentences: where they come from, what went wrong, what they want now", '
            '"voice": "how they sound: pitch, pace, texture, accent", '
            '"speech": "how they talk, with one verbal habit", '
            '"ideal": "one short sentence", "bond": "one short sentence", "flaw": "one short sentence"}')
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def clean(raw: object, base: C.Persona, keep: tuple[str, ...] = ()) -> C.Persona:
    """A model's reply as a persona: only the text fields, trimmed. Identity, and anything in ``keep``
    that the player wrote, stay as they were."""
    if not isinstance(raw, dict):
        raise ValueError("the reply was not a JSON object")
    out = base.model_copy()
    got = 0
    for key in TEXT:
        val = raw.get(key)
        if key in keep and getattr(base, key):
            got += 1
        elif isinstance(val, str) and val.strip():
            text = " ".join(val.split())
            setattr(out, key, text if len(text) <= LIMITS[key] else text[:LIMITS[key]].rsplit(" ", 1)[0] + "…")
            got += 1
    if got < 3 or not (out.appearance and out.backstory):
        raise ValueError("the reply left most of the character blank")
    return out


async def write(client, spec: C.CharacterSpec, rng: random.Random, keep: tuple[str, ...] = ()) -> C.Persona | None:
    """The persona as the model writes it, or None if it couldn't (the tables' version is then used)."""
    try:
        text = await client.complete(messages(spec, rng, keep), temperature=1.0, max_tokens=700, json_mode=True, think=False,
                                     meta={"purpose": "persona"})
        return clean(extract_json(text), spec.persona, keep)
    except (LLMError, ValueError):
        return None
