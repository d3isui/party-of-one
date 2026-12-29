import random

import pytest

from partyofone.rules import character as C
from partyofone.rules import dice
from partyofone.srd import get_srd, tables as T


def test_dice_parsing_and_bounds():
    rng = random.Random(1)
    for _ in range(200):
        r = dice.roll("2d6+3", rng)
        assert 5 <= r.total <= 15
        k = dice.roll("4d6kh3", rng)
        assert 3 <= k.total <= 18 and len(k.terms[0].kept) == 3
    crit = dice.roll("1d8+2", rng, crit=True)
    assert len(crit.terms[0].rolls) == 2 and crit.modifier == 2
    assert dice.roll("7", rng).total == 7
    assert dice.roll("1d4 - 1", rng).total in range(0, 4)
    for bad in ("", "abc", "2d", "1d6 1d4", "999d6", "2d6+", "1d0"):
        with pytest.raises(dice.DiceError):
            dice.parse(bad)


def test_advantage_and_disadvantage_cancel():
    assert dice.combine_mode("advantage", "disadvantage") == "normal"
    assert dice.combine_mode("advantage", None) == "advantage"
    assert dice.combine_mode(None, adv=0, dis=2) == "disadvantage"
    rng = random.Random(3)
    for _ in range(100):
        d = dice.d20(2, "advantage", rng)
        assert d.natural == max(d.rolls) and d.total == d.natural + 2


def test_srd_data_is_complete():
    srd = get_srd()
    assert len(srd.monsters) > 300 and len(srd.spells) > 300
    assert {c["key"] for c in srd.classes} == set(T.CLASSES)
    assert {r["key"] for r in srd.races} == set(T.RACES)
    assert srd.monsters.find("goblins")["name"] == "Goblin"
    assert srd.weapons.find("light crossbow")["name"] == "Crossbow, Light"
    assert srd.spells.find("fire ball")["name"] == "Fireball"
    goblin = srd.monsters.get("goblin")
    assert goblin["actions"][0]["attack"] == {"to_hit": 4, "kind": "melee", "reach": 5,
                                              "damage": [{"dice": "1d6+2", "type": "slashing"}]}
    assert "paladin" in srd.spells.get("bless")["classes"]
    for cls, (cantrips, spells) in T.SUGGESTED_SPELLS.items():
        for key in cantrips + spells:
            assert cls in srd.spells.get(key)["classes"], (cls, key)


def test_every_class_and_race_builds_at_many_levels():
    rng = random.Random(7)
    for cls in T.CLASSES:
        for race in T.RACES:
            for level in (1, 4, 9, 20):
                spec = C.random_spec(rng, cls, race)
                spec.level = level
                ch = C.build_character(spec, rng=rng)
                sh = C.sheet(ch)
                assert ch.level == level and ch.hp == ch.max_hp > 0
                assert sh["prof_bonus"] == 2 + (level - 1) // 4
                if ch.spellcasting:
                    assert sh["spellcasting"]["pending"] == {"cantrips": 0, "spells": 0, "prepared": 0}
                assert all(a["score"] <= 20 for a in sh["abilities"].values())


def test_known_level_one_numbers():
    spec = C.CharacterSpec(
        name="Test Fighter", race="human", cls="fighter", background="acolyte", ability_method="standard",
        base_abilities={"str": 15, "con": 14, "dex": 13, "wis": 12, "cha": 10, "int": 8},
        class_skills=["athletics", "perception"], languages=["Elvish", "Dwarvish", "Giant"],
        fighting_style="Defense", equipment=[0, 0, 0, 0], equipment_picks={"c1.0": "Longsword"})
    ch = C.build_character(spec)
    sh = C.sheet(ch)
    assert ch.abilities == {"str": 16, "con": 15, "dex": 14, "wis": 13, "cha": 11, "int": 9}
    assert ch.max_hp == 12                         # d10 + CON 2
    assert sh["ac"] == 19                          # chain mail 16 + shield 2 + Defense 1
    sword = next(a for a in sh["attacks"] if a["name"] == "Longsword")
    assert sword["to_hit"] == 5 and sword["damage"] == "1d8+3"
    skills = {s["key"]: s["bonus"] for s in sh["skills"]}
    assert skills["athletics"] == 5 and skills["insight"] == 3 and skills["stealth"] == 2
    assert sh["passive_perception"] == 13
    assert set(ch.save_profs) == {"str", "con"}


def test_wizard_spellcasting_numbers():
    spec = C.random_spec(random.Random(2), "wizard", "gnome")
    ch = C.build_character(spec)
    sh = C.sheet(ch)
    intel = ch.abilities["int"]
    assert intel == 17 and sh["spellcasting"]["dc"] == 13 and sh["spellcasting"]["attack"] == 5
    assert sh["spellcasting"]["slots"] == [{"level": 1, "max": 2, "used": 0}]
    assert len(ch.spellcasting.cantrips) == 3 and len(ch.spellcasting.spells) == 6
    assert len(ch.spellcasting.prepared) == 4       # INT mod 3 + level 1


def test_strict_build_rejects_incomplete_choices():
    with pytest.raises(ValueError):
        C.build_character(C.CharacterSpec(name="", race="half-elf", cls="rogue"))
    spec, problems = C.normalize_spec(C.CharacterSpec(name="X", race="half-elf", cls="rogue"), random.Random(1))
    assert problems
    _, again = C.normalize_spec(spec, random.Random(1))
    assert again == []
    over = C.CharacterSpec(name="X", ability_method="pointbuy", base_abilities={a: 15 for a in T.ABILITIES})
    assert any("budget" in p for p in C.normalize_spec(over)[1])


def test_level_up_and_rests():
    rng = random.Random(5)
    ch = C.build_character(C.random_spec(rng, "fighter", "dwarf"))
    hp1 = ch.max_hp
    gained = C.level_up(ch, rng=rng)
    assert ch.level == 2 and ch.max_hp == hp1 + gained["hp"] and "Action Surge" in ch.resources
    for _ in range(2):
        C.level_up(ch, rng=rng)
    assert ch.level == 4 and ch.subclass == "Champion"
    ch.hp = 3
    ch.resources["Second Wind"]["used"] = 1
    C.short_rest(ch, 2, rng)
    assert ch.hp > 3 and ch.resources["Second Wind"]["used"] == 0
    ch.hp = 1
    C.long_rest(ch)
    assert ch.hp == ch.max_hp


def test_spell_slot_tables():
    assert C.spell_slots("wizard", 3) == {"1": 4, "2": 2}
    assert C.spell_slots("paladin", 1) == {} and C.spell_slots("paladin", 5) == {"1": 4, "2": 2}
    assert C.spell_slots("warlock", 5) == {"3": 2}
    assert C.spell_slots("fighter", 10) == {}
