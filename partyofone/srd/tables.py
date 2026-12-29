"""Hand-encoded SRD 5.1 mechanics that Open5e only carries as prose.

Open5e gives us the text of every race trait and class feature; this module
holds the numbers the engine needs to act on them (ability bonuses, skill
lists, starting kits, spell-slot progressions).
"""
from __future__ import annotations

ABILITIES = ["str", "dex", "con", "int", "wis", "cha"]
ABILITY_NAMES = {
    "str": "Strength", "dex": "Dexterity", "con": "Constitution",
    "int": "Intelligence", "wis": "Wisdom", "cha": "Charisma",
}

SKILLS = {
    "acrobatics": "dex", "animal_handling": "wis", "arcana": "int",
    "athletics": "str", "deception": "cha", "history": "int",
    "insight": "wis", "intimidation": "cha", "investigation": "int",
    "medicine": "wis", "nature": "int", "perception": "wis",
    "performance": "cha", "persuasion": "cha", "religion": "int",
    "sleight_of_hand": "dex", "stealth": "dex", "survival": "wis",
}
ALL_SKILLS = sorted(SKILLS)

LANGUAGES = [
    "Common", "Dwarvish", "Elvish", "Giant", "Gnomish", "Goblin", "Halfling",
    "Orc", "Abyssal", "Celestial", "Draconic", "Deep Speech", "Infernal",
    "Primordial", "Sylvan", "Undercommon",
]
ALIGNMENTS = [
    "Lawful Good", "Neutral Good", "Chaotic Good", "Lawful Neutral", "Neutral",
    "Chaotic Neutral", "Lawful Evil", "Neutral Evil", "Chaotic Evil",
]

STANDARD_ARRAY = [15, 14, 13, 12, 10, 8]
POINT_BUY_COST = {8: 0, 9: 1, 10: 2, 11: 3, 12: 4, 13: 5, 14: 7, 15: 9}
POINT_BUY_BUDGET = 27

# XP needed to *be* each level (index 0 = level 1).
XP_LEVELS = [
    0, 300, 900, 2700, 6500, 14000, 23000, 34000, 48000, 64000, 85000, 100000,
    120000, 140000, 165000, 195000, 225000, 265000, 305000, 355000,
]

DAMAGE_TYPES = [
    "acid", "bludgeoning", "cold", "fire", "force", "lightning", "necrotic",
    "piercing", "poison", "psychic", "radiant", "slashing", "thunder",
]

DRACONIC_ANCESTRY = {
    "black": "acid", "blue": "lightning", "brass": "fire", "bronze": "lightning",
    "copper": "acid", "gold": "fire", "green": "poison", "red": "fire",
    "silver": "cold", "white": "cold",
}

# --- races -------------------------------------------------------------------
# key -> mechanics. Where the SRD offers exactly one subrace it is folded in.
RACES = {
    "dwarf": {
        "subrace": "hill-dwarf", "label": "Dwarf (Hill)",
        "bonuses": {"con": 2, "wis": 1}, "speed": 25, "size": "Medium", "darkvision": 60,
        "languages": ["Common", "Dwarvish"],
        "weapons": ["battleaxe", "handaxe", "light hammer", "warhammer"],
        "resist": ["poison"], "hp_per_level": 1,
        "choices": {"tool": ["Smith's Tools", "Brewer's Supplies", "Mason's Tools"]},
    },
    "elf": {
        "subrace": "high-elf", "label": "Elf (High)",
        "bonuses": {"dex": 2, "int": 1}, "speed": 30, "size": "Medium", "darkvision": 60,
        "languages": ["Common", "Elvish"], "skills": ["perception"],
        "weapons": ["longsword", "shortsword", "shortbow", "longbow"],
        "choices": {"cantrip": "wizard", "languages": 1},
    },
    "halfling": {
        "subrace": "lightfoot", "label": "Halfling (Lightfoot)",
        "bonuses": {"dex": 2, "cha": 1}, "speed": 25, "size": "Small",
        "languages": ["Common", "Halfling"],
    },
    "human": {
        "label": "Human",
        "bonuses": {a: 1 for a in ABILITIES}, "speed": 30, "size": "Medium",
        "languages": ["Common"], "choices": {"languages": 1},
    },
    "dragonborn": {
        "label": "Dragonborn",
        "bonuses": {"str": 2, "cha": 1}, "speed": 30, "size": "Medium",
        "languages": ["Common", "Draconic"],
        "choices": {"ancestry": sorted(DRACONIC_ANCESTRY)},
    },
    "gnome": {
        "subrace": "rock-gnome", "label": "Gnome (Rock)",
        "bonuses": {"int": 2, "con": 1}, "speed": 25, "size": "Small", "darkvision": 60,
        "languages": ["Common", "Gnomish"], "tools": ["Tinker's Tools"],
    },
    "half-elf": {
        "label": "Half-Elf",
        "bonuses": {"cha": 2}, "speed": 30, "size": "Medium", "darkvision": 60,
        "languages": ["Common", "Elvish"],
        "choices": {"ability_bonuses": 2, "skills": 2, "languages": 1},
    },
    "half-orc": {
        "label": "Half-Orc",
        "bonuses": {"str": 2, "con": 1}, "speed": 30, "size": "Medium", "darkvision": 60,
        "languages": ["Common", "Orc"], "skills": ["intimidation"],
    },
    "tiefling": {
        "label": "Tiefling",
        "bonuses": {"int": 1, "cha": 2}, "speed": 30, "size": "Medium", "darkvision": 60,
        "languages": ["Common", "Infernal"], "resist": ["fire"],
        "cantrips": ["thaumaturgy"],
    },
}

# --- classes -----------------------------------------------------------------
FIGHTING_STYLES = {
    "Archery": "+2 to attack rolls with ranged weapons.",
    "Defense": "+1 AC while wearing armor.",
    "Dueling": "+2 damage with a melee weapon held in one hand and no other weapon.",
    "Great Weapon Fighting": "Reroll 1s and 2s on damage dice with two-handed melee weapons.",
    "Protection": "Reaction: impose disadvantage on an attack against an adjacent ally (needs a shield).",
    "Two-Weapon Fighting": "Add your ability modifier to the damage of your off-hand attack.",
}

INSTRUMENTS = ["Lute", "Bagpipes", "Drum", "Dulcimer", "Flute", "Lyre", "Horn", "Pan Flute", "Shawm", "Viol"]

# equipment: "choices" is a list of groups; each group is a list of options;
# each option is a list of item strings. "Name xN" sets a quantity. Tokens
# starting with @ are picked by the player from a category.
CLASSES = {
    "barbarian": {
        "skills": (2, ["animal_handling", "athletics", "intimidation", "nature", "perception", "survival"]),
        "armor": ["light", "medium", "shield"], "weapons": ["simple", "martial"], "tools": [],
        "priority": ["str", "con", "dex", "wis", "cha", "int"],
        "kit": {"choices": [[["Greataxe"], ["@martial_melee"]], [["Handaxe x2"], ["@simple"]]],
                "fixed": ["Explorer's Pack", "Javelin x4"]},
        "subclass_level": 3,
    },
    "bard": {
        "skills": (3, ALL_SKILLS),
        "armor": ["light"],
        "weapons": ["simple", "crossbow, hand", "longsword", "rapier", "shortsword"],
        "tools": ["Three musical instruments"],
        "priority": ["cha", "dex", "con", "wis", "int", "str"],
        "caster": {"type": "full", "ability": "cha", "mode": "known"},
        "kit": {"choices": [[["Rapier"], ["Longsword"], ["@simple"]],
                            [["Diplomat's Pack"], ["Entertainer's Pack"]],
                            [["Lute"], ["@instrument"]]],
                "fixed": ["Leather Armor", "Dagger"]},
        "subclass_level": 3,
    },
    "cleric": {
        "skills": (2, ["history", "insight", "medicine", "persuasion", "religion"]),
        "armor": ["light", "medium", "shield", "heavy"],  # heavy from the Life domain (the SRD's only domain)
        "weapons": ["simple"], "tools": [],
        "priority": ["wis", "con", "str", "dex", "cha", "int"],
        "caster": {"type": "full", "ability": "wis", "mode": "prepared"},
        "always_prepared": {1: ["bless", "cure-wounds"], 3: ["lesser-restoration", "spiritual-weapon"],
                            5: ["beacon-of-hope", "revivify"], 7: ["death-ward", "guardian-of-faith"],
                            9: ["mass-cure-wounds", "raise-dead"]},
        "kit": {"choices": [[["Mace"], ["Warhammer"]],
                            [["Scale Mail"], ["Leather Armor"], ["Chain Mail"]],
                            [["Crossbow, Light", "Crossbow Bolts x20"], ["@simple"]],
                            [["Priest's Pack"], ["Explorer's Pack"]]],
                "fixed": ["Shield", "Holy Symbol"]},
        "subclass_level": 1,
    },
    "druid": {
        "skills": (2, ["arcana", "animal_handling", "insight", "medicine", "nature", "perception", "religion", "survival"]),
        "armor": ["light", "medium", "shield"],
        "weapons": ["club", "dagger", "dart", "javelin", "mace", "quarterstaff", "scimitar", "sickle", "sling", "spear"],
        "tools": ["Herbalism Kit"],
        "priority": ["wis", "con", "dex", "int", "cha", "str"],
        "caster": {"type": "full", "ability": "wis", "mode": "prepared"},
        "kit": {"choices": [[["Shield"], ["@simple"]], [["Scimitar"], ["@simple_melee"]]],
                "fixed": ["Leather Armor", "Explorer's Pack", "Druidic Focus"]},
        "subclass_level": 2,
    },
    "fighter": {
        "skills": (2, ["acrobatics", "animal_handling", "athletics", "history", "insight", "intimidation", "perception", "survival"]),
        "armor": ["light", "medium", "heavy", "shield"], "weapons": ["simple", "martial"], "tools": [],
        "priority": ["str", "con", "dex", "wis", "cha", "int"],
        "fighting_style": 1,
        "kit": {"choices": [[["Chain Mail"], ["Leather Armor", "Longbow", "Arrows x20"]],
                            [["@martial", "Shield"], ["@martial", "@martial"]],
                            [["Crossbow, Light", "Crossbow Bolts x20"], ["Handaxe x2"]],
                            [["Dungeoneer's Pack"], ["Explorer's Pack"]]],
                "fixed": []},
        "subclass_level": 3,
    },
    "monk": {
        "skills": (2, ["acrobatics", "athletics", "history", "insight", "religion", "stealth"]),
        "armor": [], "weapons": ["simple", "shortsword"], "tools": ["One artisan's tool or instrument"],
        "priority": ["dex", "wis", "con", "str", "int", "cha"],
        "kit": {"choices": [[["Shortsword"], ["@simple"]], [["Dungeoneer's Pack"], ["Explorer's Pack"]]],
                "fixed": ["Dart x10"]},
        "subclass_level": 3,
    },
    "paladin": {
        "skills": (2, ["athletics", "insight", "intimidation", "medicine", "persuasion", "religion"]),
        "armor": ["light", "medium", "heavy", "shield"], "weapons": ["simple", "martial"], "tools": [],
        "priority": ["str", "cha", "con", "wis", "dex", "int"],
        "caster": {"type": "half", "ability": "cha", "mode": "prepared"},
        "fighting_style": 2,
        "kit": {"choices": [[["@martial", "Shield"], ["@martial", "@martial"]],
                            [["Javelin x5"], ["@simple_melee"]],
                            [["Priest's Pack"], ["Explorer's Pack"]]],
                "fixed": ["Chain Mail", "Holy Symbol"]},
        "subclass_level": 3,
    },
    "ranger": {
        "skills": (3, ["animal_handling", "athletics", "insight", "investigation", "nature", "perception", "stealth", "survival"]),
        "armor": ["light", "medium", "shield"], "weapons": ["simple", "martial"], "tools": [],
        "priority": ["dex", "wis", "con", "str", "int", "cha"],
        "caster": {"type": "half", "ability": "wis", "mode": "known"},
        "fighting_style": 2,
        "kit": {"choices": [[["Scale Mail"], ["Leather Armor"]],
                            [["Shortsword x2"], ["@simple_melee", "@simple_melee"]],
                            [["Dungeoneer's Pack"], ["Explorer's Pack"]]],
                "fixed": ["Longbow", "Arrows x20"]},
        "subclass_level": 3,
    },
    "rogue": {
        "skills": (4, ["acrobatics", "athletics", "deception", "insight", "intimidation", "investigation",
                       "perception", "performance", "persuasion", "sleight_of_hand", "stealth"]),
        "armor": ["light"],
        "weapons": ["simple", "crossbow, hand", "longsword", "rapier", "shortsword"],
        "tools": ["Thieves' Tools"],
        "priority": ["dex", "con", "cha", "wis", "int", "str"],
        "expertise": {1: 2, 6: 2},
        "kit": {"choices": [[["Rapier"], ["Shortsword"]],
                            [["Shortbow", "Arrows x20"], ["Shortsword"]],
                            [["Burglar's Pack"], ["Dungeoneer's Pack"], ["Explorer's Pack"]]],
                "fixed": ["Leather Armor", "Dagger x2", "Thieves' Tools"]},
        "subclass_level": 3,
    },
    "sorcerer": {
        "skills": (2, ["arcana", "deception", "insight", "intimidation", "persuasion", "religion"]),
        "armor": [], "weapons": ["dagger", "dart", "sling", "quarterstaff", "crossbow, light"], "tools": [],
        "priority": ["cha", "con", "dex", "wis", "int", "str"],
        "caster": {"type": "full", "ability": "cha", "mode": "known"},
        "hp_per_level": 1,  # Draconic Resilience (the SRD's only sorcerous origin)
        "kit": {"choices": [[["Crossbow, Light", "Crossbow Bolts x20"], ["@simple"]],
                            [["Component Pouch"], ["Arcane Focus"]],
                            [["Dungeoneer's Pack"], ["Explorer's Pack"]]],
                "fixed": ["Dagger x2"]},
        "subclass_level": 1,
    },
    "warlock": {
        "skills": (2, ["arcana", "deception", "history", "intimidation", "investigation", "nature", "religion"]),
        "armor": ["light"], "weapons": ["simple"], "tools": [],
        "priority": ["cha", "con", "dex", "wis", "int", "str"],
        "caster": {"type": "pact", "ability": "cha", "mode": "known"},
        "kit": {"choices": [[["Crossbow, Light", "Crossbow Bolts x20"], ["@simple"]],
                            [["Component Pouch"], ["Arcane Focus"]],
                            [["Scholar's Pack"], ["Dungeoneer's Pack"]]],
                "fixed": ["Leather Armor", "@simple", "Dagger x2"]},
        "subclass_level": 1,
    },
    "wizard": {
        "skills": (2, ["arcana", "history", "insight", "investigation", "medicine", "religion"]),
        "armor": [], "weapons": ["dagger", "dart", "sling", "quarterstaff", "crossbow, light"], "tools": [],
        "priority": ["int", "con", "dex", "wis", "cha", "str"],
        "caster": {"type": "full", "ability": "int", "mode": "spellbook"},
        "kit": {"choices": [[["Quarterstaff"], ["Dagger"]],
                            [["Component Pouch"], ["Arcane Focus"]],
                            [["Scholar's Pack"], ["Explorer's Pack"]]],
                "fixed": ["Spellbook"]},
        "subclass_level": 2,
    },
}

PACKS = {
    "Burglar's Pack": "Backpack, bag of 1,000 ball bearings, 10 feet of string, bell, 5 candles, crowbar, hammer, 10 pitons, hooded lantern, 2 flasks of oil, 5 days of rations, tinderbox, waterskin, 50 feet of hempen rope.",
    "Diplomat's Pack": "Chest, 2 cases for maps and scrolls, fine clothes, bottle of ink, ink pen, lamp, 2 flasks of oil, 5 sheets of paper, vial of perfume, sealing wax, soap.",
    "Dungeoneer's Pack": "Backpack, crowbar, hammer, 10 pitons, 10 torches, tinderbox, 10 days of rations, waterskin, 50 feet of hempen rope.",
    "Entertainer's Pack": "Backpack, bedroll, 2 costumes, 5 candles, 5 days of rations, waterskin, disguise kit.",
    "Explorer's Pack": "Backpack, bedroll, mess kit, tinderbox, 10 torches, 10 days of rations, waterskin, 50 feet of hempen rope.",
    "Priest's Pack": "Backpack, blanket, 10 candles, tinderbox, alms box, 2 blocks of incense, censer, vestments, 2 days of rations, waterskin.",
    "Scholar's Pack": "Backpack, book of lore, bottle of ink, ink pen, 10 sheets of parchment, little bag of sand, small knife.",
}

# --- spellcasting progressions ------------------------------------------------
FULL_SLOTS = [
    [2], [3], [4, 2], [4, 3], [4, 3, 2], [4, 3, 3], [4, 3, 3, 1], [4, 3, 3, 2],
    [4, 3, 3, 3, 1], [4, 3, 3, 3, 2], [4, 3, 3, 3, 2, 1], [4, 3, 3, 3, 2, 1],
    [4, 3, 3, 3, 2, 1, 1], [4, 3, 3, 3, 2, 1, 1], [4, 3, 3, 3, 2, 1, 1, 1],
    [4, 3, 3, 3, 2, 1, 1, 1], [4, 3, 3, 3, 2, 1, 1, 1, 1], [4, 3, 3, 3, 3, 1, 1, 1, 1],
    [4, 3, 3, 3, 3, 2, 1, 1, 1], [4, 3, 3, 3, 3, 2, 2, 1, 1],
]
HALF_SLOTS = [
    [], [2], [3], [3], [4, 2], [4, 2], [4, 3], [4, 3], [4, 3, 2], [4, 3, 2],
    [4, 3, 3], [4, 3, 3], [4, 3, 3, 1], [4, 3, 3, 1], [4, 3, 3, 2], [4, 3, 3, 2],
    [4, 3, 3, 3, 1], [4, 3, 3, 3, 1], [4, 3, 3, 3, 2], [4, 3, 3, 3, 2],
]
# warlock pact magic: (number of slots, slot level)
PACT_SLOTS = [
    (1, 1), (2, 1), (2, 2), (2, 2), (2, 3), (2, 3), (2, 4), (2, 4), (2, 5), (2, 5),
    (3, 5), (3, 5), (3, 5), (3, 5), (3, 5), (3, 5), (4, 5), (4, 5), (4, 5), (4, 5),
]


def _steps(*pairs):
    """_steps((1, 2), (4, 3), (10, 4)) -> 20-entry list: 2 at L1-3, 3 at L4-9, 4 from L10."""
    out, cur = [], 0
    table = dict(pairs)
    for level in range(1, 21):
        cur = table.get(level, cur)
        out.append(cur)
    return out


CANTRIPS_KNOWN = {
    "bard": _steps((1, 2), (4, 3), (10, 4)),
    "cleric": _steps((1, 3), (4, 4), (10, 5)),
    "druid": _steps((1, 2), (4, 3), (10, 4)),
    "sorcerer": _steps((1, 4), (4, 5), (10, 6)),
    "warlock": _steps((1, 2), (4, 3), (10, 4)),
    "wizard": _steps((1, 3), (4, 4), (10, 5)),
}
SPELLS_KNOWN = {
    "bard": [4, 5, 6, 7, 8, 9, 10, 11, 12, 14, 15, 15, 16, 18, 19, 19, 20, 22, 22, 22],
    "sorcerer": [2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 12, 13, 13, 14, 14, 15, 15, 15, 15],
    "warlock": [2, 3, 4, 5, 6, 7, 8, 9, 10, 10, 11, 11, 12, 12, 13, 13, 14, 14, 15, 15],
    "ranger": [0, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8, 9, 9, 10, 10, 11, 11],
}

# Open5e's SRD fixtures carry no class tags for paladin spells; this is the SRD list.
PALADIN_SPELLS = [
    "bless", "command", "cure-wounds", "detect-evil-and-good", "detect-magic",
    "detect-poison-and-disease", "divine-favor", "heroism", "protection-from-evil-and-good",
    "purify-food-and-drink", "shield-of-faith", "aid", "branding-smite", "find-steed",
    "lesser-restoration", "locate-object", "magic-weapon", "protection-from-poison",
    "zone-of-truth", "create-food-and-water", "daylight", "dispel-magic", "magic-circle",
    "remove-curse", "revivify", "banishment", "death-ward", "locate-creature",
    "dispel-evil-and-good", "geas", "raise-dead",
]

# Sensible first picks, used by "surprise me" and for AI companions.
SUGGESTED_SPELLS = {
    "bard": (["vicious-mockery", "minor-illusion", "light"],
             ["healing-word", "faerie-fire", "charm-person", "thunderwave", "sleep", "heroism"]),
    "cleric": (["sacred-flame", "guidance", "light", "spare-the-dying"],
               ["guiding-bolt", "healing-word", "shield-of-faith", "sanctuary", "command", "detect-magic"]),
    "druid": (["produce-flame", "guidance", "druidcraft", "shillelagh"],
              ["entangle", "cure-wounds", "faerie-fire", "thunderwave", "goodberry", "healing-word"]),
    "sorcerer": (["fire-bolt", "light", "mage-hand", "prestidigitation", "ray-of-frost"],
                 ["magic-missile", "shield", "burning-hands", "sleep"]),
    "warlock": (["eldritch-blast", "mage-hand", "chill-touch"],
                ["hellish-rebuke", "charm-person", "burning-hands", "command"]),
    "wizard": (["fire-bolt", "mage-hand", "light", "prestidigitation", "ray-of-frost"],
               ["magic-missile", "shield", "mage-armor", "sleep", "detect-magic", "burning-hands",
                "thunderwave", "find-familiar"]),
    "paladin": ([], ["bless", "cure-wounds", "shield-of-faith", "divine-favor", "heroism"]),
    "ranger": ([], ["hunters-mark", "cure-wounds", "goodberry", "longstrider"]),
}

# Dependable picks above 1st level, for AI companions levelling up.
SUGGESTED_HIGHER = {
    "bard": ["hold-person", "invisibility", "shatter", "hypnotic-pattern", "dispel-magic", "dimension-door", "greater-invisibility"],
    "cleric": ["spiritual-weapon", "hold-person", "aid", "spirit-guardians", "dispel-magic", "mass-healing-word", "guardian-of-faith", "banishment", "flame-strike"],
    "druid": ["moonbeam", "pass-without-trace", "barkskin", "call-lightning", "conjure-animals", "polymorph", "ice-storm"],
    "sorcerer": ["scorching-ray", "misty-step", "mirror-image", "fireball", "haste", "counterspell", "greater-invisibility"],
    "warlock": ["hold-person", "misty-step", "invisibility", "counterspell", "fly", "banishment", "dimension-door"],
    "wizard": ["scorching-ray", "misty-step", "web", "mirror-image", "fireball", "counterspell", "haste", "fly", "greater-invisibility", "polymorph", "wall-of-force", "cone-of-cold"],
    "paladin": ["aid", "lesser-restoration", "magic-weapon", "revivify", "dispel-magic"],
    "ranger": ["pass-without-trace", "spike-growth", "conjure-animals"],
}

# Per-rest class resources: name -> (min class level, max uses by level fn, recharge)
def class_resources(cls: str, level: int, mods: dict[str, int]) -> dict[str, dict]:
    """Limited-use features a character of this class and level has."""
    out: dict[str, dict] = {}

    def add(name, uses, recharge):
        if uses and uses > 0:
            out[name] = {"max": int(uses), "recharge": recharge}

    if cls == "barbarian":
        add("Rage", next(n for lv, n in [(17, 6), (12, 5), (6, 4), (3, 3), (1, 2)] if level >= lv), "long")
    elif cls == "bard":
        add("Bardic Inspiration", max(1, mods["cha"]), "short" if level >= 5 else "long")
    elif cls == "cleric":
        if level >= 2:
            add("Channel Divinity", 3 if level >= 18 else 2 if level >= 6 else 1, "short")
    elif cls == "druid":
        if level >= 2:
            add("Wild Shape", 2, "short")
    elif cls == "fighter":
        add("Second Wind", 1, "short")
        if level >= 2:
            add("Action Surge", 2 if level >= 17 else 1, "short")
        if level >= 9:
            add("Indomitable", 3 if level >= 17 else 2 if level >= 13 else 1, "long")
    elif cls == "monk":
        if level >= 2:
            add("Ki", level, "short")
    elif cls == "paladin":
        add("Divine Sense", 1 + max(0, mods["cha"]), "long")
        add("Lay on Hands (HP pool)", 5 * level, "long")
        if level >= 3:
            add("Channel Divinity", 1, "short")
    elif cls == "sorcerer":
        if level >= 2:
            add("Sorcery Points", level, "long")
    elif cls == "wizard":
        add("Arcane Recovery", 1, "long")
    return out


def sneak_attack_dice(level: int) -> str:
    return f"{(level + 1) // 2}d6"


def martial_arts_die(level: int) -> int:
    return 4 if level < 5 else 6 if level < 11 else 8 if level < 17 else 10


def rage_damage(level: int) -> int:
    return 2 if level < 9 else 3 if level < 16 else 4


CONDITION_NAMES = [
    "blinded", "charmed", "deafened", "exhaustion", "frightened", "grappled",
    "incapacitated", "invisible", "paralyzed", "petrified", "poisoned", "prone",
    "restrained", "stunned", "unconscious",
]
