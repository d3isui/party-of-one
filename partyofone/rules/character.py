"""Characters: building them from choices, deriving their numbers, levelling up."""
from __future__ import annotations

import random
import re
import uuid
from typing import Any

from pydantic import BaseModel, Field

from ..srd import get_srd, norm, tables as T
from . import dice

SKIP_TRAITS = {
    "Ability Score Increase", "Age", "Alignment", "Size", "Speed", "Languages",
    "Draconic Ancestry table",
}


# --------------------------------------------------------------------------- models
class InvItem(BaseModel):
    name: str
    qty: int = 1
    note: str = ""


class Persona(BaseModel):
    personality: str = ""
    appearance: str = ""
    backstory: str = ""
    speech: str = ""   # how they talk; drives the companion's lines
    voice: str = ""    # how they sound; the voices are made from it
    ideal: str = ""
    bond: str = ""
    flaw: str = ""
    gender: int | None = None   # 0 masculine … 50 androgynous … 100 feminine; None when nobody has said
    sex: str = ""               # a key of SEXES, or "" when not stated
    pronouns: str = ""          # he | she | they | name; "" follows the gender slider


SEXES = {   # the choices the builder offers
    "male": "Male (♂)", "female": "Female (♀)", "male_f": "Male (♀)", "female_m": "Female (♂)",
    "intersex": "Intersex", "transgender": "Transgender",
}
PRONOUNS = {"he": "he/him/his", "she": "she/her/her", "they": "they/them/their", "name": "no pronouns: use the name"}


def presentation(gender: int | None) -> str:
    """Where someone sits between masculine and feminine, in a word or two ('' when nobody has said)."""
    if gender is None:
        return ""
    g = max(0, min(100, int(gender)))
    return ("very masculine" if g <= 12 else "masculine" if g <= 37 else "androgynous" if g <= 62
            else "feminine" if g <= 87 else "very feminine")


def pronoun_key(p: Persona) -> str:
    if p.pronouns in PRONOUNS:
        return p.pronouns
    if p.gender is None:
        return ""
    return "he" if p.gender <= 37 else "she" if p.gender >= 63 else "they"


def identity(p: Persona) -> str:
    """Gender, sex and pronouns as one line for the Dungeon Master, the companions and the sheet."""
    bits = []
    look = presentation(p.gender)
    if look:
        bits.append(f"{look} in look and manner")
    if p.sex in SEXES:
        bits.append(f"sex: {SEXES[p.sex]}")
    key = pronoun_key(p)
    if key:
        bits.append(PRONOUNS[key])
    return "; ".join(bits)


def voice_hint(p: Persona) -> str:
    """What the gender slider says about a voice, for the engines that make or choose one."""
    if p.gender is None:
        return ""
    g = p.gender
    return ("a man's voice, deep" if g <= 12 else "a man's voice" if g <= 37
            else "an androgynous voice, neither clearly a man's nor a woman's" if g <= 62
            else "a woman's voice" if g <= 87 else "a woman's voice, light")


class Spellcasting(BaseModel):
    ability: str
    kind: str   # full | half | pact
    mode: str   # known | prepared | spellbook
    cantrips: list[str] = Field(default_factory=list)
    spells: list[str] = Field(default_factory=list)     # known spells / spellbook
    prepared: list[str] = Field(default_factory=list)   # prepared & spellbook casters
    always: list[str] = Field(default_factory=list)     # domain spells and the like
    slots: dict[str, int] = Field(default_factory=dict)
    used: dict[str, int] = Field(default_factory=dict)


class Character(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:8])
    name: str
    kind: str = "pc"   # pc | companion
    race: str
    race_label: str
    cls: str
    class_name: str
    subclass: str = ""
    level: int = 1
    xp: int = 0
    background: str = ""
    alignment: str = "Neutral"
    abilities: dict[str, int]
    save_profs: list[str] = Field(default_factory=list)
    skill_profs: list[str] = Field(default_factory=list)
    expertise: list[str] = Field(default_factory=list)
    armor_profs: list[str] = Field(default_factory=list)
    weapon_profs: list[str] = Field(default_factory=list)
    tool_profs: list[str] = Field(default_factory=list)
    languages: list[str] = Field(default_factory=list)
    max_hp: int = 1
    hp: int = 1
    temp_hp: int = 0
    hit_die: int = 8
    hit_dice_left: int = 1
    hp_per_level: int = 0
    speed: int = 30
    size: str = "Medium"
    darkvision: int = 0
    resist: list[str] = Field(default_factory=list)
    inventory: list[InvItem] = Field(default_factory=list)
    gold: float = 0
    armor: str = ""
    shield: bool = False
    fighting_style: str = ""
    spellcasting: Spellcasting | None = None
    extra_cantrips: list[dict] = Field(default_factory=list)   # [{key, ability}] from race
    features: list[dict] = Field(default_factory=list)          # [{name, source, desc}]
    resources: dict[str, dict] = Field(default_factory=dict)    # name -> {max, used, recharge}
    conditions: list[str] = Field(default_factory=list)
    concentrating: str = ""
    death_saves: dict[str, int] = Field(default_factory=lambda: {"successes": 0, "failures": 0})
    stable: bool = False
    dead: bool = False
    ac_bonus: int = 0
    persona: Persona = Field(default_factory=Persona)
    notes: str = ""
    choices: dict[str, Any] = Field(default_factory=dict)
    portrait: str = ""      # media file, filled by the image provider
    tts_voice: str = ""     # the speech voice cast for them


class CharacterSpec(BaseModel):
    """Every choice a player makes in the character builder."""
    name: str = ""
    race: str = "human"
    cls: str = "fighter"
    level: int = 1
    background: str = "acolyte"          # "acolyte" or "custom"
    background_name: str = ""            # label for a custom background
    alignment: str = "Neutral Good"
    ability_method: str = "standard"     # standard | pointbuy | rolled | manual
    base_abilities: dict[str, int] = Field(default_factory=dict)
    race_ability_bonuses: list[str] = Field(default_factory=list)   # half-elf
    race_skills: list[str] = Field(default_factory=list)            # half-elf
    race_cantrip: str = ""                                          # high elf
    race_ancestry: str = ""                                         # dragonborn
    race_tool: str = ""                                             # dwarf
    class_skills: list[str] = Field(default_factory=list)
    background_skills: list[str] = Field(default_factory=list)      # custom background
    expertise: list[str] = Field(default_factory=list)
    languages: list[str] = Field(default_factory=list)              # chosen extras
    fighting_style: str = ""
    equipment: list[int] = Field(default_factory=list)              # option index per kit choice
    equipment_picks: dict[str, str] = Field(default_factory=dict)   # "c1.0" / "f1" -> weapon name
    cantrips: list[str] = Field(default_factory=list)
    spells: list[str] = Field(default_factory=list)
    persona: Persona = Field(default_factory=Persona)


# --------------------------------------------------------------------------- basics
def mod(score: int) -> int:
    return (score - 10) // 2


def prof_bonus(level: int) -> int:
    return 2 + (max(1, level) - 1) // 4


def mods(ch: Character) -> dict[str, int]:
    return {a: mod(ch.abilities.get(a, 10)) for a in T.ABILITIES}


def skill_label(skill: str) -> str:
    return skill.replace("_", " ").title().replace(" Of ", " of ")


def parse_item(text: str) -> tuple[str, int]:
    m = re.match(r"^(.*?)\s+x(\d+)$", text.strip())
    return (m.group(1), int(m.group(2))) if m else (text.strip(), 1)


def spell_slots(cls: str, level: int) -> dict[str, int]:
    caster = T.CLASSES[cls].get("caster")
    if not caster:
        return {}
    if caster["type"] == "pact":
        n, slot_level = T.PACT_SLOTS[level - 1]
        return {str(slot_level): n}
    table = T.FULL_SLOTS if caster["type"] == "full" else T.HALF_SLOTS
    return {str(i + 1): n for i, n in enumerate(table[level - 1])}


def spell_limits(cls: str, level: int, abilities: dict[str, int]) -> dict[str, Any]:
    """How many cantrips / spells a class may have at a level."""
    caster = T.CLASSES[cls].get("caster")
    if not caster:
        return {"cantrips": 0, "spells": 0, "prepared": 0, "max_level": 0, "mode": ""}
    slots = spell_slots(cls, level)
    max_level = max((int(k) for k in slots), default=0)
    amod = mod(abilities.get(caster["ability"], 10))
    out = {"cantrips": T.CANTRIPS_KNOWN.get(cls, [0] * 20)[level - 1], "spells": 0, "prepared": 0,
           "max_level": max_level, "mode": caster["mode"], "ability": caster["ability"]}
    if caster["mode"] == "known":
        out["spells"] = T.SPELLS_KNOWN[cls][level - 1]
    elif caster["mode"] == "spellbook":
        out["spells"] = 6 + 2 * (level - 1)
        out["prepared"] = max(1, amod + level)
    elif max_level:
        half = caster["type"] == "half"
        out["prepared"] = max(1, amod + (level // 2 if half else level))
    return out


# --------------------------------------------------------------------------- spec handling
def _default_weapon(token: str, cls: str) -> str:
    dex_first = T.CLASSES[cls]["priority"][0] == "dex"
    if token == "@instrument":
        return "Flute"
    if token.startswith("@martial"):
        return "Rapier" if dex_first else "Longsword"
    if cls in ("wizard", "sorcerer", "warlock", "bard"):
        return "Dagger" if token == "@simple_melee" else "Quarterstaff"
    return "Shortbow" if (dex_first and token == "@simple") else "Spear" if not dex_first else "Dagger"


def _pick(seq, count, rng, prefer=()):
    """Up to `count` distinct picks: preferred ones first, then random."""
    chosen = [p for p in prefer if p in seq][:count]
    pool = [x for x in seq if x not in chosen]
    rng.shuffle(pool)
    return chosen + pool[: max(0, count - len(chosen))]


def normalize_spec(spec: CharacterSpec, rng: random.Random | None = None) -> tuple[CharacterSpec, list[str]]:
    """Check every choice; replace anything missing or illegal with a sensible default.

    Returns the completed spec and a list of human-readable problems found.
    """
    rng = rng or random.Random()
    srd = get_srd()
    s = spec.model_copy(deep=True)
    problems: list[str] = []

    if s.race not in T.RACES:
        problems.append(f"Unknown race '{s.race}'.")
        s.race = "human"
    if s.cls not in T.CLASSES:
        problems.append(f"Unknown class '{s.cls}'.")
        s.cls = "fighter"
    race, cm = T.RACES[s.race], T.CLASSES[s.cls]
    s.level = min(20, max(1, s.level))
    if not s.name.strip():
        problems.append("Your character needs a name.")
    if s.alignment not in T.ALIGNMENTS:
        s.alignment = "Neutral"

    # abilities
    base = {a: s.base_abilities.get(a) for a in T.ABILITIES}
    ok = all(isinstance(v, int) for v in base.values())
    if s.ability_method == "standard":
        if not ok or sorted(base.values()) != sorted(T.STANDARD_ARRAY):
            if any(v is not None for v in base.values()):
                problems.append("Assign each standard-array score (15, 14, 13, 12, 10, 8) to one ability.")
            else:
                problems.append("Assign your ability scores.")
            ok = False
    elif s.ability_method == "pointbuy":
        if not ok or any(v not in T.POINT_BUY_COST for v in base.values()):
            problems.append("Point-buy scores must each be between 8 and 15.")
            ok = False
        elif sum(T.POINT_BUY_COST[v] for v in base.values()) > T.POINT_BUY_BUDGET:
            problems.append(f"Point buy is over the {T.POINT_BUY_BUDGET}-point budget.")
            ok = False
    else:
        if not ok or any(not 3 <= v <= 18 for v in base.values()):
            problems.append("Ability scores must each be between 3 and 18.")
            ok = False
    if not ok:
        s.ability_method = "standard"
        base = dict(zip(cm["priority"], T.STANDARD_ARRAY))
    s.base_abilities = base

    # race choices
    ch = race.get("choices", {})
    if "ability_bonuses" in ch:
        picks = [a for a in dict.fromkeys(s.race_ability_bonuses) if a in T.ABILITIES and a not in race["bonuses"]]
        if len(picks) != ch["ability_bonuses"]:
            problems.append(f"Choose {ch['ability_bonuses']} different abilities for your +1 bonuses.")
            picks = _pick([a for a in cm["priority"] if a not in race["bonuses"]], ch["ability_bonuses"], rng,
                          prefer=picks + cm["priority"])
        s.race_ability_bonuses = picks
    else:
        s.race_ability_bonuses = []
    if "ancestry" in ch:
        if s.race_ancestry not in ch["ancestry"]:
            problems.append("Choose a draconic ancestry.")
            s.race_ancestry = rng.choice(ch["ancestry"])
    else:
        s.race_ancestry = ""
    if "tool" in ch:
        if s.race_tool not in ch["tool"]:
            s.race_tool = ch["tool"][0]
    else:
        s.race_tool = ""
    if "cantrip" in ch:
        options = [sp["key"] for sp in srd.class_spells(ch["cantrip"], 0)]
        if s.race_cantrip not in options:
            problems.append("Choose your bonus wizard cantrip.")
            s.race_cantrip = _pick(options, 1, rng, prefer=["prestidigitation", "light", "mage-hand"])[0]
    else:
        s.race_cantrip = ""

    # skills: background first, then race, then class (no duplicates anywhere)
    taken: list[str] = list(race.get("skills", []))
    if s.background == "acolyte":
        bg_skills = ["insight", "religion"]
    else:
        s.background = "custom"
        bg_skills = [k for k in dict.fromkeys(s.background_skills) if k in T.SKILLS and k not in taken][:2]
        if len(bg_skills) != 2:
            problems.append("Choose two skills for your background.")
            bg_skills = _pick([k for k in T.ALL_SKILLS if k not in taken], 2, rng, prefer=bg_skills)
        if not s.background_name.strip():
            s.background_name = "Wanderer"
    s.background_skills = bg_skills
    taken += bg_skills
    if "skills" in ch:
        rs = [k for k in dict.fromkeys(s.race_skills) if k in T.SKILLS and k not in taken][: ch["skills"]]
        if len(rs) != ch["skills"]:
            problems.append(f"Choose {ch['skills']} skills from your ancestry.")
            rs = _pick([k for k in T.ALL_SKILLS if k not in taken], ch["skills"], rng, prefer=rs + ["perception", "persuasion"])
        s.race_skills = rs
        taken += rs
    else:
        s.race_skills = []
    count, options = cm["skills"]
    cs = [k for k in dict.fromkeys(s.class_skills) if k in options and k not in taken][:count]
    if len(cs) != count:
        problems.append(f"Choose {count} class skills.")
        cs = _pick([k for k in options if k not in taken], count, rng,
                   prefer=cs + ["perception", "stealth", "athletics", "arcana", "insight", "persuasion"])
    s.class_skills = cs
    all_skills = taken + cs
    n_exp = cm.get("expertise", {}).get(1, 0)
    if n_exp:
        ex = [k for k in dict.fromkeys(s.expertise) if k in all_skills or k == "thieves_tools"][:n_exp]
        if len(ex) != n_exp:
            problems.append(f"Choose {n_exp} skills for Expertise.")
            ex = _pick(all_skills, n_exp, rng, prefer=ex + ["stealth", "perception"])
        s.expertise = ex
    else:
        s.expertise = []

    # languages
    n_lang = ch.get("languages", 0) + (2 if s.background in ("acolyte", "custom") else 0)
    known = set(race.get("languages", []))
    langs = [l for l in dict.fromkeys(s.languages) if l in T.LANGUAGES and l not in known][:n_lang]
    if len(langs) != n_lang:
        problems.append(f"Choose {n_lang} extra language{'s' if n_lang != 1 else ''}.")
        langs = _pick([l for l in T.LANGUAGES if l not in known], n_lang, rng, prefer=langs)
    s.languages = langs

    # fighting style
    if cm.get("fighting_style") == 1:
        if s.fighting_style not in T.FIGHTING_STYLES:
            problems.append("Choose a fighting style.")
            s.fighting_style = "Archery" if cm["priority"][0] == "dex" else "Defense"
    elif cm.get("fighting_style") and s.level >= cm["fighting_style"]:
        if s.fighting_style not in T.FIGHTING_STYLES:
            s.fighting_style = "Archery" if cm["priority"][0] == "dex" else "Defense"
    else:
        s.fighting_style = ""

    # equipment
    kit = cm["kit"]
    picks = list(s.equipment[: len(kit["choices"])])
    while len(picks) < len(kit["choices"]):
        picks.append(0)
    for i, group in enumerate(kit["choices"]):
        if not 0 <= picks[i] < len(group):
            picks[i] = 0
    s.equipment = picks
    valid_picks: dict[str, str] = {}

    def check_token(slot: str, token: str):
        choice = s.equipment_picks.get(slot, "")
        if token == "@instrument":
            valid = T.INSTRUMENTS
        else:
            valid = [w["name"] for w in srd.weapons_in(token)]
        valid_picks[slot] = choice if choice in valid else _default_weapon(token, s.cls)

    for i, group in enumerate(kit["choices"]):
        for j, item in enumerate(group[picks[i]]):
            if item.startswith("@"):
                check_token(f"c{i}.{j}", item)
    for j, item in enumerate(kit["fixed"]):
        if item.startswith("@"):
            check_token(f"f{j}", item)
    s.equipment_picks = valid_picks

    # spells
    final = dict(base)
    for a, n in race["bonuses"].items():
        final[a] += n
    for a in s.race_ability_bonuses:
        final[a] += 1
    lim = spell_limits(s.cls, 1, final)
    if lim["cantrips"] or lim["spells"] or lim["prepared"]:
        sug_c, sug_s = T.SUGGESTED_SPELLS.get(s.cls, ([], []))
        c_opts = [sp["key"] for sp in srd.class_spells(s.cls, 0)]
        cans = [k for k in dict.fromkeys(s.cantrips) if k in c_opts][: lim["cantrips"]]
        if len(cans) != lim["cantrips"]:
            problems.append(f"Choose {lim['cantrips']} cantrips.")
            cans = _pick(c_opts, lim["cantrips"], rng, prefer=cans + sug_c)
        s.cantrips = cans
        if s.race_cantrip and s.race_cantrip in cans:   # don't take the same cantrip twice
            spare = [sp["key"] for sp in srd.class_spells("wizard", 0) if sp["key"] not in cans]
            s.race_cantrip = _pick(spare, 1, rng, prefer=["prestidigitation", "light", "mage-hand", "minor-illusion"])[0]
        want = lim["spells"] or lim["prepared"]
        s_opts = [sp["key"] for sp in srd.class_spells(s.cls, 1)]
        always = T.CLASSES[s.cls].get("always_prepared", {}).get(1, [])
        s_opts = [k for k in s_opts if k not in always]
        sps = [k for k in dict.fromkeys(s.spells) if k in s_opts][:want]
        if len(sps) != want:
            what = {"known": "spells you know", "spellbook": "spells for your spellbook"}.get(lim["mode"], "spells to prepare")
            problems.append(f"Choose {want} level-1 {what}.")
            sps = _pick(s_opts, want, rng, prefer=sps + sug_s)
        s.spells = sps
    else:
        s.cantrips, s.spells = [], []
    p = s.persona                                  # who they are: nothing to complain about, only to tidy
    if p.gender is not None:
        p.gender = max(0, min(100, int(p.gender)))
    if p.sex not in SEXES:
        p.sex = ""
    if p.pronouns not in PRONOUNS:
        p.pronouns = ""
    return s, problems


def random_spec(rng: random.Random | None = None, cls: str | None = None, race: str | None = None,
                name: str = "") -> CharacterSpec:
    rng = rng or random.Random()
    cls = cls if cls in T.CLASSES else rng.choice(sorted(T.CLASSES))
    race = race if race in T.RACES else rng.choice(sorted(T.RACES))
    cm = T.CLASSES[cls]
    spec = CharacterSpec(
        name=name or random_name(rng, race), race=race, cls=cls,
        background="custom", background_name=rng.choice(BACKGROUND_LABELS),
        alignment=rng.choice(["Lawful Good", "Neutral Good", "Chaotic Good", "Lawful Neutral", "Neutral", "Chaotic Neutral"]),
        ability_method="standard", base_abilities=dict(zip(cm["priority"], T.STANDARD_ARRAY)),
        equipment=[rng.randrange(len(g)) if rng.random() < 0.3 else 0 for g in cm["kit"]["choices"]],
    )
    filled, _ = normalize_spec(spec, rng)
    return filled


BACKGROUND_LABELS = [
    "Caravan Guard", "Dockhand", "Ferrier", "Hedge Scholar", "Wandering Healer", "Tavern Cook",
    "Runaway Apprentice", "Mapmaker", "Shepherd", "Gravedigger", "Smuggler", "Temple Ward",
    "Trapper", "Street Performer", "Deserter", "Lamplighter",
]
_NAMES = {
    "dwarf": (["Brakka", "Dorn", "Hildi", "Korrin", "Thessa", "Orsik", "Vonda", "Rurik"], ["Stonehand", "Emberforge", "Deepdelve", "Ironmantle"]),
    "elf": (["Aelar", "Sariel", "Thia", "Varis", "Ielenia", "Rolen", "Lia", "Quarion"], ["Moonwhisper", "Galanodel", "Liadon", "Siannodel"]),
    "halfling": (["Pip", "Merla", "Corrin", "Bree", "Tobin", "Nedda", "Wellby", "Seraphina"], ["Tealeaf", "Underbough", "Goodbarrel", "Thorngage"]),
    "human": (["Mara", "Jorun", "Isolde", "Tam", "Rhea", "Edric", "Nadia", "Bram"], ["Vance", "Halloran", "Aldermoor", "Castellan", "Quill"]),
    "dragonborn": (["Kriv", "Sora", "Rhogar", "Nala", "Balasar", "Akra", "Medrash", "Harann"], ["Kerrhylon", "Myastan", "Daardendrian", "Yarjerit"]),
    "gnome": (["Fizz", "Nyx", "Boddynock", "Ellyjobell", "Zook", "Carlin", "Wrenn", "Orla"], ["Nackle", "Timbers", "Garrick", "Raulnor"]),
    "half-elf": (["Kestrel", "Dav", "Ilyana", "Rowan", "Sable", "Therin", "Lys", "Corvin"], ["Ashgrove", "Vey", "Marrow", "Brightwater"]),
    "half-orc": (["Grusk", "Shautha", "Dench", "Emen", "Holg", "Kansif", "Thokk", "Vola"], ["Redmaw", "Ashhide", "Stormbrow", "Ironjaw"]),
    "tiefling": (["Zevlor", "Nemeia", "Damakos", "Orianna", "Skamos", "Rieta", "Ekemon", "Kallista"], ["Ashenveil", "Morrow", "Nightbloom", "Cindergrace"]),
}


def random_name(rng: random.Random, race: str = "human") -> str:
    first, last = _NAMES.get(race, _NAMES["human"])
    return f"{rng.choice(first)} {rng.choice(last)}"


# --------------------------------------------------------------------------- building
def _add_item(ch: Character, name: str, qty: int = 1, note: str = ""):
    for it in ch.inventory:
        if norm(it.name) == norm(name):
            it.qty += qty
            return
    ch.inventory.append(InvItem(name=name, qty=qty, note=note))


def _feature(name: str, source: str, desc: str) -> dict:
    return {"name": name, "source": source, "desc": desc}


def _class_features(cls: str, level: int, subclass: bool) -> list[dict]:
    srd = get_srd()
    row = srd.classes.get(cls)
    out = []
    blocks = [(row["name"], row["features"])]
    if subclass and row["subclasses"]:
        sub = row["subclasses"][0]
        blocks.append((sub["name"], sub["features"]))
    for source, feats in blocks:
        for f in feats:
            if level in f["levels"]:
                desc = f["desc"]
                detail = f.get("details", {}).get(str(level))
                name = f["name"] + (f" ({detail})" if detail else "")
                out.append(_feature(name, f"{source} {level}", desc))
    return out


def build_character(spec: CharacterSpec, kind: str = "pc", rng: random.Random | None = None,
                    strict: bool = True) -> Character:
    """Turn builder choices into a playable level-1 character (then level it up if asked)."""
    rng = rng or random.Random()
    s, problems = normalize_spec(spec, rng)
    if strict and problems:
        raise ValueError("; ".join(problems))
    srd = get_srd()
    race, cm = T.RACES[s.race], T.CLASSES[s.cls]
    crow = srd.classes.get(s.cls)
    rrow = srd.races.get(s.race)

    abilities = dict(s.base_abilities)
    for a, n in race["bonuses"].items():
        abilities[a] += n
    for a in s.race_ability_bonuses:
        abilities[a] += 1

    ch = Character(
        name=s.name.strip() or random_name(rng, s.race), kind=kind,
        race=s.race, race_label=race["label"], cls=s.cls, class_name=crow["name"],
        background="Acolyte" if s.background == "acolyte" else s.background_name.strip() or "Wanderer",
        alignment=s.alignment, abilities=abilities,
        save_profs=list(crow["saves"]),
        skill_profs=sorted(set(race.get("skills", [])) | set(s.background_skills) | set(s.race_skills) | set(s.class_skills)),
        expertise=list(s.expertise),
        armor_profs=list(cm["armor"]),
        weapon_profs=sorted(set(cm["weapons"]) | set(race.get("weapons", []))),
        tool_profs=list(cm["tools"]) + list(race.get("tools", [])) + ([s.race_tool] if s.race_tool else []),
        languages=list(race.get("languages", [])) + list(s.languages),
        hit_die=crow["hit_die"], speed=race["speed"], size=race["size"],
        darkvision=race.get("darkvision", 0), resist=list(race.get("resist", [])),
        hp_per_level=race.get("hp_per_level", 0) + cm.get("hp_per_level", 0),
        fighting_style=s.fighting_style, persona=s.persona,
        choices={"ancestry": s.race_ancestry} if s.race_ancestry else {},
    )
    ch.max_hp = ch.hp = max(1, ch.hit_die + mod(abilities["con"]) + ch.hp_per_level)

    # race features
    blocks = [(rrow["name"], rrow["traits"])]
    if race.get("subrace"):
        sub = next((x for x in rrow["subraces"] if x["key"] == race["subrace"]), None)
        if sub:
            blocks.append((sub["name"], sub["traits"]))
    for source, traits in blocks:
        for t in traits:
            if t["name"] not in SKIP_TRAITS:
                ch.features.append(_feature(t["name"], source, t["desc"]))
    if s.race_ancestry:
        dtype = T.DRACONIC_ANCESTRY[s.race_ancestry]
        ch.resist.append(dtype)
        ch.features.append(_feature(
            f"Draconic Ancestry: {s.race_ancestry.title()}", "Dragonborn",
            f"Your breath weapon and damage resistance are {dtype}. Breath weapon: DC "
            f"{8 + mod(abilities['con']) + prof_bonus(1)} save, 2d6 {dtype} damage (half on success), once per rest."))
        ch.resources["Breath Weapon"] = {"max": 1, "used": 0, "recharge": "short"}
    if s.race_cantrip:
        ch.extra_cantrips.append({"key": s.race_cantrip, "ability": "int"})
    for key in race.get("cantrips", []):
        ch.extra_cantrips.append({"key": key, "ability": "cha"})

    # background
    if s.background == "acolyte":
        bg = srd.backgrounds.get("acolyte")
        feat = next((b for b in bg["benefits"] if b["type"] == "feature"), None)
        if feat:
            ch.features.append(_feature(feat["name"], "Acolyte", feat["desc"]))
        for item in ("Holy Symbol", "Prayer Book", "Incense x5", "Vestments", "Common Clothes"):
            _add_item(ch, *parse_item(item))
        ch.gold = 15
    else:
        _add_item(ch, "Common Clothes")
        _add_item(ch, "Belt Pouch")
        ch.gold = 10

    # class features, subclass, fighting style
    if cm["subclass_level"] <= 1 and crow["subclasses"]:
        ch.subclass = crow["subclasses"][0]["name"]
    ch.features += _class_features(s.cls, 1, bool(ch.subclass))
    if ch.fighting_style:
        for f in ch.features:
            if f["name"] == "Fighting Style":
                f["name"] = f"Fighting Style: {ch.fighting_style}"
                f["desc"] = T.FIGHTING_STYLES[ch.fighting_style]

    # equipment
    kit = cm["kit"]
    for i, group in enumerate(kit["choices"]):
        for j, item in enumerate(group[s.equipment[i]]):
            name, qty = parse_item(s.equipment_picks[f"c{i}.{j}"] if item.startswith("@") else item)
            _add_item(ch, name, qty)
    for j, item in enumerate(kit["fixed"]):
        name, qty = parse_item(s.equipment_picks[f"f{j}"] if item.startswith("@") else item)
        _add_item(ch, name, qty)
    for it in ch.inventory:
        if it.name in T.PACKS:
            it.note = T.PACKS[it.name]
    auto_equip(ch)

    # spellcasting
    caster = cm.get("caster")
    if caster:
        ch.spellcasting = Spellcasting(ability=caster["ability"], kind=caster["type"], mode=caster["mode"],
                                       cantrips=list(s.cantrips))
        sc = ch.spellcasting
        if caster["mode"] == "known":
            sc.spells = list(s.spells)
        elif caster["mode"] == "spellbook":
            sc.spells = list(s.spells)
            sc.prepared = sc.spells[: spell_limits(s.cls, 1, abilities)["prepared"]]
        else:
            sc.prepared = list(s.spells)
        sc.slots = spell_slots(s.cls, 1)
        sc.always = list(cm.get("always_prepared", {}).get(1, []))
    ch.resources.update({k: {**v, "used": 0} for k, v in T.class_resources(s.cls, 1, mods(ch)).items()})

    for _ in range(s.level - 1):
        level_up(ch, rng=rng, auto=True)
    return ch


def auto_equip(ch: Character):
    """Wear the best armour the character is proficient with, and a shield if carried."""
    srd = get_srd()
    best, best_ac = "", 10 + mod(ch.abilities["dex"])
    for it in ch.inventory:
        piece = srd.armor_piece(it.name)
        if piece and piece["category"] in ch.armor_profs and ch.cls != "monk":
            ac = _armor_ac(ch, piece)
            if ac > best_ac:
                best, best_ac = it.name, ac
    ch.armor = best
    has_shield = any(norm(it.name) == "shield" for it in ch.inventory)
    two_handed_only = False
    weapons = [w for w in (srd.weapon(it.name) for it in ch.inventory) if w]
    melee = [w for w in weapons if not w["ranged"]]
    if melee and all("two-handed" in w["properties"] for w in melee):
        two_handed_only = True
    ch.shield = has_shield and "shield" in ch.armor_profs and ch.cls != "monk" and not two_handed_only


def _armor_ac(ch: Character, piece: dict) -> int:
    ac = piece["ac"]
    if piece["dex"]:
        d = mod(ch.abilities["dex"])
        ac += min(d, piece["dex_cap"]) if piece["dex_cap"] else d
    return ac


# --------------------------------------------------------------------------- derived numbers
def armor_class(ch: Character) -> tuple[int, str]:
    srd = get_srd()
    m = mods(ch)
    piece = srd.armor_piece(ch.armor) if ch.armor else None
    if piece:
        ac, how = _armor_ac(ch, piece), ch.armor
        magic = re.search(r"[+](\d+)\s*$", ch.armor)
        if magic:
            ac += int(magic.group(1))
        if ch.fighting_style == "Defense":
            ac, how = ac + 1, how + ", Defense"
    else:
        options = [(10 + m["dex"], "unarmored")]
        if ch.cls == "barbarian":
            options.append((10 + m["dex"] + m["con"], "Unarmored Defense"))
        if ch.cls == "monk" and not ch.shield:
            options.append((10 + m["dex"] + m["wis"], "Unarmored Defense"))
        if ch.cls == "sorcerer":
            options.append((13 + m["dex"], "Draconic Resilience"))
        ac, how = max(options)
    if ch.shield:
        ac, how = ac + 2, how + ", shield"
    if ch.ac_bonus:
        ac, how = ac + ch.ac_bonus, how + f", {dice.fmt_mod(ch.ac_bonus)} bonus"
    return ac, how


def save_bonus(ch: Character, ability: str) -> int:
    return mod(ch.abilities[ability]) + (prof_bonus(ch.level) if ability in ch.save_profs else 0)


def skill_bonus(ch: Character, skill: str) -> int:
    base = mod(ch.abilities[T.SKILLS[skill]])
    pb = prof_bonus(ch.level)
    if skill in ch.expertise:
        return base + 2 * pb
    if skill in ch.skill_profs:
        return base + pb
    if ch.cls == "bard" and ch.level >= 2:   # Jack of All Trades
        return base + pb // 2
    return base


def resolve_check(name: str) -> tuple[str, str] | None:
    """'Stealth' -> ('skill', 'stealth'); 'DEX' / 'dexterity' -> ('ability', 'dex')."""
    n = norm(name).replace(" check", "").replace(" saving throw", "").replace(" save", "").strip()
    key = n.replace(" ", "_")
    if key in T.SKILLS:
        return "skill", key
    for short, long in T.ABILITY_NAMES.items():
        if n in (short, long.lower()):
            return "ability", short
    for skill in T.SKILLS:   # "sleight" -> sleight_of_hand, "animal" -> animal_handling
        if skill.startswith(key) or key.startswith(skill):
            return "skill", skill
    if n in ("initiative",):
        return "ability", "dex"
    return None


def check_bonus(ch: Character, name: str) -> tuple[int, str] | None:
    r = resolve_check(name)
    if not r:
        return None
    kind, key = r
    if kind == "skill":
        return skill_bonus(ch, key), skill_label(key)
    return mod(ch.abilities[key]), T.ABILITY_NAMES[key]


def _proficient(ch: Character, weapon: dict) -> bool:
    profs = [norm(p) for p in ch.weapon_profs]
    if ("simple" if weapon["simple"] else "martial") in profs:
        return True
    n = norm(weapon["name"])
    return n in profs or n.rstrip("s") in profs


def _monk_weapon(weapon: dict) -> bool:
    if weapon["name"] == "Shortsword":
        return True
    return weapon["simple"] and not weapon["ranged"] and not {"two-handed", "heavy"} & set(weapon["properties"])


def weapon_attack(ch: Character, item_name: str) -> dict | None:
    """To-hit and damage for a weapon the character is holding."""
    srd = get_srd()
    w = srd.weapon(item_name)
    if not w:
        return None
    m = mods(ch)
    props = set(w["properties"])
    use_dex = w["ranged"] or ("finesse" in props and m["dex"] > m["str"])
    if ch.cls == "monk" and _monk_weapon(w) and m["dex"] > m["str"]:
        use_dex = True
    ability = "dex" if use_dex else "str"
    magic = re.search(r"[+](\d+)\s*$", item_name)
    bonus = int(magic.group(1)) if magic else 0
    to_hit = m[ability] + bonus + (prof_bonus(ch.level) if _proficient(ch, w) else 0)
    dmg_bonus = m[ability] + bonus
    damage = w["damage"]
    notes = []
    if "versatile" in props and w["versatile"] and not ch.shield:
        damage = w["versatile"]
        notes.append("two-handed grip")
    if ch.cls == "monk" and _monk_weapon(w):
        die = T.martial_arts_die(ch.level)
        if dice.average(damage) < (die + 1) / 2:
            damage = f"1d{die}"
    if ch.fighting_style == "Archery" and w["ranged"]:
        to_hit += 2
        notes.append("Archery")
    if ch.fighting_style == "Dueling" and not w["ranged"] and "two-handed" not in props and damage == w["damage"]:
        dmg_bonus += 2
        notes.append("Dueling")
    if damage in ("0", "1"):
        expr = damage
    else:
        expr = damage + (f"{'+' if dmg_bonus >= 0 else '-'}{abs(dmg_bonus)}" if dmg_bonus else "")
    return {
        "name": item_name, "kind": "ranged" if w["ranged"] else "melee", "to_hit": to_hit,
        "damage": expr, "damage_type": w["damage_type"], "properties": sorted(props),
        "range": w["range"], "long_range": w["long_range"], "ability": ability,
        "proficient": _proficient(ch, w), "notes": notes,
        "reroll_below": 2 if (ch.fighting_style == "Great Weapon Fighting" and not w["ranged"]
                              and ("two-handed" in props or "two-handed grip" in notes)) else 0,
    }


def unarmed_attack(ch: Character) -> dict:
    m = mods(ch)
    if ch.cls == "monk":
        a = "dex" if m["dex"] > m["str"] else "str"
        damage = f"1d{T.martial_arts_die(ch.level)}" + (f"{'+' if m[a] >= 0 else '-'}{abs(m[a])}" if m[a] else "")
    else:
        a, damage = "str", str(max(0, 1 + m["str"]))
    return {"name": "Unarmed Strike", "kind": "melee", "to_hit": m[a] + prof_bonus(ch.level), "damage": damage,
            "damage_type": "bludgeoning", "properties": [], "range": 0, "long_range": 0, "ability": a,
            "proficient": True, "notes": [], "reroll_below": 0}


def spell_numbers(ch: Character, ability: str | None = None) -> dict:
    ability = ability or (ch.spellcasting.ability if ch.spellcasting else "int")
    m = mod(ch.abilities[ability])
    pb = prof_bonus(ch.level)
    return {"ability": ability, "dc": 8 + pb + m, "attack": pb + m}


def spell_ability_for(ch: Character, spell_key: str) -> str | None:
    for extra in ch.extra_cantrips:
        if extra["key"] == spell_key:
            return extra["ability"]
    return ch.spellcasting.ability if ch.spellcasting else None


def spell_damage(spell: dict, char_level: int, slot_level: int | None = None) -> str:
    """Damage dice for a spell at this caster level / slot (cantrips scale with level)."""
    dmg = spell.get("damage") or ""
    sc = spell.get("scaling") or {}
    if spell["level"] == 0:
        for lv in sorted((int(k) for k in sc.get("level", {})), reverse=True):
            if char_level >= lv:
                return sc["level"][str(lv)] if str(lv) in sc["level"] else sc["level"][lv]
    elif slot_level and slot_level > spell["level"]:
        slots = {int(k): v for k, v in sc.get("slot", {}).items()}
        best = [lv for lv in slots if lv <= slot_level]
        if best:
            return slots[max(best)]
    return dmg


def known_spell_keys(ch: Character) -> list[str]:
    """Everything the character can cast right now."""
    keys = [e["key"] for e in ch.extra_cantrips]
    sc = ch.spellcasting
    if sc:
        keys += sc.cantrips + sc.always
        keys += sc.spells if sc.mode == "known" else sc.prepared
    return list(dict.fromkeys(keys))


def spell_attack(ch: Character, spell: dict, slot_level: int | None = None) -> dict | None:
    if not spell.get("attack_roll"):
        return None
    ability = spell_ability_for(ch, spell["key"])
    if not ability:
        return None
    nums = spell_numbers(ch, ability)
    types = spell.get("damage_types") or [""]
    return {"name": spell["name"], "kind": "spell", "to_hit": nums["attack"],
            "damage": spell_damage(spell, ch.level, slot_level) or "0", "damage_type": types[0],
            "properties": [], "range": 0, "long_range": 0, "ability": ability, "proficient": True,
            "notes": [], "reroll_below": 0}


def attack_options(ch: Character) -> list[dict]:
    out = []
    for it in ch.inventory:
        atk = weapon_attack(ch, it.name)
        if atk:
            out.append(atk)
    out.append(unarmed_attack(ch))
    return out


def find_attack(ch: Character, name: str | None) -> dict | None:
    """Match an attack by (loose) name; falls back to the first weapon."""
    srd = get_srd()
    options = attack_options(ch)
    if not name:   # "I attack": the hardest-hitting melee weapon, else whatever is first
        melee = [o for o in options[:-1] if o["kind"] == "melee"]
        if melee:
            return max(melee, key=lambda o: (o["to_hit"] >= 0, dice.average(o["damage"]) + o["to_hit"] * 0.5))
        return options[0]
    n = norm(name)
    for o in options:
        if norm(o["name"]) == n:
            return o
    for o in options:
        on = norm(o["name"])
        if n in on or on in n or set(n.split()) == set(on.split()):
            return o
    spell = srd.spells.find(name, fuzzy=False)
    if spell and spell["key"] in known_spell_keys(ch):
        return spell_attack(ch, spell)
    if n in ("unarmed", "punch", "kick", "fist", "unarmed strike"):
        return options[-1]
    return None


def xp_for_next(level: int) -> int | None:
    return T.XP_LEVELS[level] if level < 20 else None


def can_level_up(ch: Character) -> bool:
    nxt = xp_for_next(ch.level)
    return nxt is not None and ch.xp >= nxt


def next_level_grants_asi(ch: Character) -> bool:
    row = get_srd().classes.get(ch.cls)
    return any(f["name"] == "Ability Score Improvement" and ch.level + 1 in f["levels"] for f in row["features"])


def status(ch: Character) -> str:
    if ch.dead:
        return "dead"
    if ch.hp <= 0:
        return "stable" if ch.stable else "dying"
    return "ok"


def sheet(ch: Character) -> dict:
    """Everything the UI (and the DM prompt) needs, with numbers worked out."""
    srd = get_srd()
    m = mods(ch)
    pb = prof_bonus(ch.level)
    ac, ac_how = armor_class(ch)
    out: dict[str, Any] = {
        "id": ch.id, "name": ch.name, "kind": ch.kind,
        "race": ch.race, "race_label": ch.race_label, "cls": ch.cls, "class_name": ch.class_name,
        "subclass": ch.subclass, "level": ch.level, "xp": ch.xp, "xp_next": xp_for_next(ch.level),
        "can_level_up": can_level_up(ch), "next_level_asi": ch.level < 20 and next_level_grants_asi(ch),
        "background": ch.background, "alignment": ch.alignment,
        "abilities": {a: {"score": ch.abilities[a], "mod": m[a], "name": T.ABILITY_NAMES[a]} for a in T.ABILITIES},
        "prof_bonus": pb,
        "saves": [{"key": a, "name": T.ABILITY_NAMES[a], "bonus": save_bonus(ch, a), "proficient": a in ch.save_profs}
                  for a in T.ABILITIES],
        "skills": [{"key": k, "name": skill_label(k), "ability": T.SKILLS[k], "bonus": skill_bonus(ch, k),
                    "proficient": k in ch.skill_profs, "expertise": k in ch.expertise} for k in T.ALL_SKILLS],
        "ac": ac, "ac_detail": ac_how, "hp": ch.hp, "max_hp": ch.max_hp, "temp_hp": ch.temp_hp,
        "hit_die": ch.hit_die, "hit_dice_left": ch.hit_dice_left,
        "initiative": m["dex"], "speed": ch.speed, "size": ch.size, "darkvision": ch.darkvision,
        "passive_perception": 10 + skill_bonus(ch, "perception"),
        "resist": ch.resist, "conditions": ch.conditions, "concentrating": ch.concentrating,
        "death_saves": ch.death_saves, "status": status(ch),
        "attacks": attack_options(ch),
        "armor": ch.armor, "shield": ch.shield,
        "inventory": [it.model_dump() for it in ch.inventory], "gold": ch.gold,
        "proficiencies": {"armor": ch.armor_profs, "weapons": ch.weapon_profs, "tools": ch.tool_profs},
        "languages": ch.languages, "features": ch.features,
        "resources": ch.resources, "fighting_style": ch.fighting_style,
        "persona": ch.persona.model_dump(), "identity": identity(ch.persona), "notes": ch.notes,
        "spellcasting": None,
    }
    if ch.cls == "rogue":
        out["sneak_attack"] = T.sneak_attack_dice(ch.level)
    if ch.cls == "barbarian":
        out["rage_damage"] = T.rage_damage(ch.level)

    def spell_view(key: str, ability: str, tag: str = "") -> dict | None:
        sp = srd.spells.get(key)
        if not sp:
            return None
        nums = spell_numbers(ch, ability)
        view = {"key": key, "name": sp["name"], "level": sp["level"], "school": sp["school"],
                "casting_time": sp["casting_time"], "range": sp["range"], "duration": sp["duration"],
                "concentration": sp["concentration"], "ritual": sp["ritual"], "components": sp["components"],
                "desc": sp["desc"], "higher_level": sp.get("higher_level", ""), "tag": tag}
        dmg = spell_damage(sp, ch.level)
        if sp.get("attack_roll"):
            view["attack"] = nums["attack"]
        if sp.get("save"):
            view["save"] = {"ability": sp["save"], "dc": nums["dc"]}
        if dmg:
            view["damage"] = dmg
            view["damage_type"] = (sp.get("damage_types") or [""])[0]
        return view

    spells: list[dict] = []
    for extra in ch.extra_cantrips:
        v = spell_view(extra["key"], extra["ability"], "ancestry")
        if v:
            spells.append(v)
    sc = ch.spellcasting
    if sc:
        lim = spell_limits(ch.cls, ch.level, ch.abilities)
        nums = spell_numbers(ch)
        for key in sc.cantrips:
            v = spell_view(key, sc.ability)
            if v:
                spells.append(v)
        for key in sc.always:
            v = spell_view(key, sc.ability, "always prepared")
            if v:
                spells.append(v)
        castable = sc.spells if sc.mode == "known" else sc.prepared
        for key in castable:
            if key not in sc.always:
                v = spell_view(key, sc.ability)
                if v:
                    spells.append(v)
        unprepared = []
        if sc.mode == "spellbook":
            for key in sc.spells:
                if key not in sc.prepared:
                    sp = srd.spells.get(key)
                    if sp:
                        unprepared.append({"key": key, "name": sp["name"], "level": sp["level"]})
        have_spells = len(sc.spells)
        out["spellcasting"] = {
            "ability": sc.ability, "ability_name": T.ABILITY_NAMES[sc.ability], "dc": nums["dc"],
            "attack": nums["attack"], "mode": sc.mode, "kind": sc.kind,
            "slots": [{"level": int(k), "max": v, "used": min(v, sc.used.get(k, 0))}
                      for k, v in sorted(sc.slots.items(), key=lambda kv: int(kv[0]))],
            "limits": lim, "unprepared": unprepared,
            "pending": {
                "cantrips": max(0, lim["cantrips"] - len(sc.cantrips)),
                "spells": max(0, lim["spells"] - have_spells) if lim["spells"] else 0,
                "prepared": max(0, lim["prepared"] - len(sc.prepared)) if lim["prepared"] else 0,
            },
        }
    spells.sort(key=lambda v: (v["level"], v["name"]))
    out["spells"] = spells
    return out


def summary_line(ch: Character) -> str:
    ac, _ = armor_class(ch)
    return (f"{ch.name} — level {ch.level} {ch.race_label} {ch.class_name}"
            f" | HP {ch.hp}/{ch.max_hp} | AC {ac}")


# --------------------------------------------------------------------------- advancement and rests
def level_up(ch: Character, hp: str = "average", asi: dict[str, int] | None = None,
             rng: random.Random | None = None, auto: bool = False) -> dict:
    """Advance one level. Returns a summary of what was gained."""
    if ch.level >= 20:
        raise ValueError(f"{ch.name} is already level 20.")
    rng = rng or random.Random()
    srd = get_srd()
    cm = T.CLASSES[ch.cls]
    crow = srd.classes.get(ch.cls)
    old_con = mod(ch.abilities["con"])
    ch.level += 1
    gained: dict[str, Any] = {"level": ch.level, "features": [], "hp": 0}

    if not ch.subclass and ch.level >= cm["subclass_level"] and crow["subclasses"]:
        ch.subclass = crow["subclasses"][0]["name"]
        gained["subclass"] = ch.subclass
        if ch.cls == "cleric":
            pass
    new_feats = _class_features(ch.cls, ch.level, bool(ch.subclass))
    got_asi = any(f["name"].startswith("Ability Score Improvement") for f in new_feats)
    for f in new_feats:
        if f["name"].startswith("Ability Score Improvement"):
            continue
        ch.features.append(f)
        gained["features"].append(f["name"])
    if cm.get("fighting_style") == ch.level:
        if not ch.fighting_style:
            ch.fighting_style = "Archery" if cm["priority"][0] == "dex" else "Defense"
        for f in ch.features:
            if f["name"] == "Fighting Style":
                f["name"] = f"Fighting Style: {ch.fighting_style}"
                f["desc"] = T.FIGHTING_STYLES[ch.fighting_style]

    if got_asi:
        applied = {}
        want = dict(asi or {})
        if sum(want.values()) != 2 or any(a not in T.ABILITIES or n not in (1, 2) for a, n in want.items()) \
                or any(ch.abilities[a] + n > 20 for a, n in want.items()):
            want = {}
            budget = 2
            for a in cm["priority"]:
                while budget and ch.abilities[a] + want.get(a, 0) < 20:
                    want[a] = want.get(a, 0) + 1
                    budget -= 1
                if not budget:
                    break
        for a, n in want.items():
            ch.abilities[a] += n
            applied[a] = n
        gained["asi"] = applied

    roll = (ch.hit_die // 2 + 1) if hp != "roll" else rng.randint(1, ch.hit_die)
    con = mod(ch.abilities["con"])
    gain = max(1, roll + con + ch.hp_per_level) + (con - old_con) * (ch.level - 1)
    ch.max_hp += gain
    ch.hp += gain
    ch.hit_dice_left = min(ch.level, ch.hit_dice_left + 1)
    gained["hp"] = gain

    sc = ch.spellcasting
    caster = cm.get("caster")
    if caster and sc is None:
        sc = ch.spellcasting = Spellcasting(ability=caster["ability"], kind=caster["type"], mode=caster["mode"])
    if sc:
        sc.slots = spell_slots(ch.cls, ch.level)
        for lvl, keys in cm.get("always_prepared", {}).items():
            if ch.level >= lvl:
                for k in keys:
                    if k not in sc.always and srd.spells.get(k):
                        sc.always.append(k)
        if auto:
            auto_pick_spells(ch, rng)
    current = T.class_resources(ch.cls, ch.level, mods(ch))
    for name, spec in current.items():
        used = ch.resources.get(name, {}).get("used", 0)
        ch.resources[name] = {**spec, "used": min(used, spec["max"])}
    return gained


def auto_pick_spells(ch: Character, rng: random.Random | None = None):
    """Fill any open cantrip / spell / preparation choices (used for AI companions)."""
    rng = rng or random.Random()
    srd = get_srd()
    sc = ch.spellcasting
    if not sc:
        return
    lim = spell_limits(ch.cls, ch.level, ch.abilities)
    sug_c, sug_s = T.SUGGESTED_SPELLS.get(ch.cls, ([], []))
    need = lim["cantrips"] - len(sc.cantrips)
    if need > 0:
        opts = [s["key"] for s in srd.class_spells(ch.cls, 0) if s["key"] not in sc.cantrips]
        sc.cantrips += _pick(opts, need, rng, prefer=sug_c)
    pool = [s for s in srd.class_spells(ch.cls) if 1 <= s["level"] <= lim["max_level"] and s["key"] not in sc.always]
    by_level = sorted(pool, key=lambda s: -s["level"])

    def grow(target: list[str], count: int, source: list[dict]):
        need = count - len(target)
        if need <= 0:
            return
        opts = [s["key"] for s in source if s["key"] not in target]
        preferred = [k for k in sug_s if k in opts]
        if lim["max_level"] <= 1:
            target += _pick(opts, need, rng, prefer=preferred)
            return
        # favour the best-known spells of the highest levels available, then fill at random
        strong = [k for k in T.SUGGESTED_HIGHER.get(ch.cls, []) if k in opts]
        strong.sort(key=lambda k: -srd.spells.get(k)["level"])
        top = [s["key"] for s in source if s["level"] >= lim["max_level"] - 1 and s["key"] not in target]
        rng.shuffle(top)
        target += _pick(opts, need, rng, prefer=strong + top)

    if sc.mode == "known":
        grow(sc.spells, lim["spells"], by_level)
    elif sc.mode == "spellbook":
        grow(sc.spells, lim["spells"], by_level)
        book = [s for s in by_level if s["key"] in sc.spells]
        sc.prepared = [k for k in sc.prepared if k in sc.spells]
        grow(sc.prepared, lim["prepared"], book)
    else:
        grow(sc.prepared, lim["prepared"], by_level)


def set_spells(ch: Character, cantrips: list[str] | None = None, spells: list[str] | None = None,
               prepared: list[str] | None = None) -> list[str]:
    """Player edits to spell choices. Returns problems; applies nothing if there are any."""
    srd = get_srd()
    sc = ch.spellcasting
    if not sc:
        return [f"{ch.name} is not a spellcaster."]
    lim = spell_limits(ch.cls, ch.level, ch.abilities)
    problems = []

    def check(keys, level_zero: bool, label: str, cap: int):
        keys = list(dict.fromkeys(keys))
        for k in keys:
            sp = srd.spells.get(k)
            if not sp or ch.cls not in sp["classes"]:
                problems.append(f"{k} is not on the {ch.class_name} spell list.")
            elif level_zero != (sp["level"] == 0):
                problems.append(f"{sp['name']} is {'not ' if level_zero else ''}a cantrip.")
            elif sp["level"] > lim["max_level"]:
                problems.append(f"{sp['name']} is too high level to learn yet.")
        if len(keys) > cap:
            problems.append(f"Too many {label}: {len(keys)} chosen, limit {cap}.")
        return keys

    new_c = check(cantrips, True, "cantrips", lim["cantrips"]) if cantrips is not None else sc.cantrips
    new_s = sc.spells
    if spells is not None:
        if sc.mode == "prepared":
            problems.append(f"{ch.class_name}s prepare spells rather than learning them.")
        else:
            new_s = check(spells, False, "spells", lim["spells"])
    new_p = sc.prepared
    if prepared is not None:
        if sc.mode == "known":
            problems.append(f"{ch.class_name}s don't prepare spells.")
        else:
            new_p = check(prepared, False, "prepared spells", lim["prepared"])
            if sc.mode == "spellbook":
                for k in new_p:
                    if k not in new_s:
                        problems.append(f"{k} isn't in the spellbook.")
    elif sc.mode == "spellbook":
        new_p = [k for k in sc.prepared if k in new_s]
    if problems:
        return problems
    sc.cantrips, sc.spells, sc.prepared = list(new_c), list(new_s), [k for k in new_p if k not in sc.always]
    return []


def long_rest(ch: Character) -> str:
    if ch.dead:
        return f"{ch.name} is dead."
    ch.hp = ch.max_hp
    ch.temp_hp = 0
    ch.hit_dice_left = min(ch.level, ch.hit_dice_left + max(1, ch.level // 2))
    ch.death_saves = {"successes": 0, "failures": 0}
    ch.stable = False
    ch.concentrating = ""
    ch.conditions = [c for c in ch.conditions if c not in ("unconscious", "prone")]
    if ch.spellcasting:
        ch.spellcasting.used = {}
    for r in ch.resources.values():
        r["used"] = 0
    return f"{ch.name} finishes a long rest: HP {ch.hp}/{ch.max_hp}, spell slots and features restored."


def short_rest(ch: Character, hit_dice: int = 0, rng: random.Random | None = None) -> str:
    if ch.dead:
        return f"{ch.name} is dead."
    rng = rng or random.Random()
    spend = max(0, min(hit_dice, ch.hit_dice_left))
    healed, rolls = 0, []
    if ch.hp > 0:
        for _ in range(spend):
            if ch.hp + healed >= ch.max_hp:
                break
            r = rng.randint(1, ch.hit_die)
            rolls.append(r)
            healed += max(0, r + mod(ch.abilities["con"]))
        ch.hit_dice_left -= len(rolls)
        ch.hp = min(ch.max_hp, ch.hp + healed)
    if ch.spellcasting and ch.spellcasting.kind == "pact":
        ch.spellcasting.used = {}
    for r in ch.resources.values():
        if r.get("recharge") == "short":
            r["used"] = 0
    text = f"{ch.name} takes a short rest"
    if rolls:
        text += f", spending {len(rolls)} hit dice ({', '.join(map(str, rolls))}) to regain {healed} HP"
    return text + f": HP {ch.hp}/{ch.max_hp}."
