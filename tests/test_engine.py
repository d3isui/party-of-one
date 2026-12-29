import random

from partyofone.game.engine import Engine
from partyofone.game.state import Campaign, load_campaign, save_campaign
from partyofone.game.tools import execute, tool_schemas
from partyofone.rules import character as C


class Rigged(random.Random):
    """Returns queued d20 results first, then real randomness."""

    def __init__(self, seed=0):
        super().__init__(seed)
        self.queue: list[int] = []

    def randint(self, a, b):
        if self.queue and b == 20:
            return self.queue.pop(0)
        return super().randint(a, b)


def party(rng):
    f = C.build_character(C.random_spec(rng, "fighter", "human", "Aldric Vance"), "pc", rng)
    w = C.build_character(C.random_spec(rng, "wizard", "elf", "Sariel Moonwhisper"), "companion", rng)
    c = C.build_character(C.random_spec(rng, "cleric", "dwarf", "Brakka Stonehand"), "companion", rng)
    return [f, w, c]


def make():
    rng = Rigged(11)
    camp = Campaign(party=party(rng))
    return camp, Engine(camp, rng), rng


def test_checks_and_group_checks():
    camp, eng, rng = make()
    rng.queue = [15]
    r = eng.check("Aldric", "Athletics", 12)
    assert r.ok and "SUCCESS" in r.text and r.card["outcome"] == "success"
    rng.queue = [2]
    assert "FAILURE" in eng.check("aldric vance", "athletics", 12).text
    assert not eng.check("Nobody", "stealth", 10).ok
    assert eng.check("Old Marta", "Deception", 10, modifier=3).ok
    assert not eng.check("Aldric", "juggling", 10).ok
    group = eng.check("party", "Stealth", 10)
    assert "Group result" in group.text


def test_attack_hit_miss_crit_and_death():
    camp, eng, rng = make()
    assert eng.start_combat([{"monster": "goblin", "count": 2}]).ok
    goblin = eng.find("Goblin 1")
    rng.queue = [1]
    assert "MISS (natural 1)" in eng.attack("Aldric", "Goblin 1").text
    rng.queue = [20]
    crit = eng.attack("Aldric", "Goblin 1")
    assert "CRITICAL HIT" in crit.text and crit.card["outcome"] == "crit"
    assert goblin.hp < 7
    eng.update_hp("Goblin 1", "50", "damage")
    assert goblin.cb.status == "dead"
    assert not eng.attack("Aldric", "Goblin 1").ok          # can't attack the dead
    assert not eng.attack("Goblin 1", "Aldric").ok          # and the dead don't attack
    assert eng.find("goblin").name == "Goblin 2"           # bare type name -> one still standing


def test_conditions_change_the_roll():
    camp, eng, rng = make()
    eng.start_combat([{"monster": "ogre"}])
    eng.set_condition("Aldric", "prone", True)
    rng.queue = [5, 3]
    r = eng.attack("Ogre", "Aldric", "Greatclub")
    assert "advantage" in r.text and "target prone" in r.text
    eng.set_condition("Aldric", "prone", False)
    eng.set_condition("Ogre", "paralyzed", True)
    rng.queue = [12, 12]
    r = eng.attack("Aldric", "Ogre")
    assert "CRITICAL HIT" in r.text and "target helpless" in r.text   # a hit on a paralysed target is a crit
    save = eng.save(["Ogre"], "DEX", 12)
    assert "automatic failure" in save.text
    eng.update_hp("Ogre", "200", "damage")
    assert "already defeated" in eng.save(["Ogre"], "DEX", 12).text


def test_dying_healing_and_death_saves():
    camp, eng, rng = make()
    sariel = camp.party[1]
    eng.update_hp("Sariel", str(sariel.hp), "damage")
    assert sariel.hp == 0 and "unconscious" in sariel.conditions and not sariel.dead
    eng.update_hp("Sariel", "1", "damage")
    assert sariel.death_saves["failures"] == 1
    eng.update_hp("Sariel", "4", "heal")
    assert sariel.hp == 4 and "unconscious" not in sariel.conditions and sariel.death_saves["failures"] == 0
    eng.update_hp("Sariel", str(4 + sariel.max_hp), "damage")
    assert sariel.dead                                       # massive damage
    assert "dead" in eng.update_hp("Sariel", "5", "heal").text


def test_death_saves_roll_on_turn_and_combat_awards_xp():
    camp, eng, rng = make()
    eng.start_combat([{"monster": "goblin"}])
    brakka = camp.party[2]
    brakka.hp = 0
    brakka.conditions.append("unconscious")
    seen = ""
    for _ in range(8):
        rng.queue = [12]
        seen += eng.next_turn().text
    assert "death save" in seen and (brakka.stable or brakka.death_saves["successes"] > 0)
    eng.update_hp("Goblin", "30", "damage")
    xp_before = camp.party[0].xp
    r = eng.end_combat("victory")
    assert camp.combat is None and "50 XP" in r.text
    assert camp.party[0].xp == xp_before + 50 // 3


def test_spells_slots_concentration_and_saves():
    camp, eng, rng = make()
    sariel, brakka = camp.party[1], camp.party[2]
    r = eng.cast_spell("Sariel", "magic missile")
    assert r.ok and sariel.spellcasting.used == {"1": 1}
    assert not eng.cast_spell("Sariel", "fireball").ok       # not in her book
    eng.cast_spell("Sariel", "shield")
    assert not eng.cast_spell("Sariel", "sleep").ok          # out of slots
    assert eng.cast_spell("Sariel", "fire bolt").ok          # cantrips are free
    r = eng.cast_spell("Brakka", "bless")
    assert brakka.concentrating == "Bless"
    rng.queue = [1]
    eng.update_hp("Brakka", "5", "damage")
    assert brakka.concentrating == ""                        # failed the CON save
    eng.start_combat([{"monster": "goblin", "count": 2}])
    rng.queue = [1, 20]
    r = eng.save(["enemies"], "dex", 13, damage="8", damage_type="fire", half_on_success=True)
    g1, g2 = eng.find("Goblin 1"), eng.find("Goblin 2")
    assert g1.cb.status == "dead" and g2.hp == 3             # 8 on a fail, 4 on a success


def test_resistance_and_reinforcements():
    camp, eng, rng = make()
    eng.start_combat([{"monster": "skeleton"}])
    sk = eng.find("Skeleton")
    hp = sk.hp
    eng.update_hp("Skeleton", "4", "damage", "bludgeoning")   # vulnerable
    assert sk.hp == hp - 8
    eng.update_hp("Skeleton", "9", "damage", "poison")        # immune
    assert sk.hp == hp - 8
    assert eng.start_combat([{"monster": "zombie", "name": "Old Tom"}]).ok
    assert "Old Tom" in eng.names_here()
    assert not eng.start_combat([{"monster": "flumph"}]).ok


def test_tool_layer_never_raises():
    camp, eng, rng = make()
    names = [t["function"]["name"] for t in tool_schemas(eng)]
    assert "start_combat" in names and "next_turn" not in names
    for name in names + ["nonsense"]:
        for args in ({}, {"character": None}, {"target": 7, "amount": "x"}, {"enemies": "goblin"}, "not a dict"):
            res = execute(eng, name, args)
            assert isinstance(res.text, str)
    eng2 = Engine(Campaign(party=party(random.Random(1))))
    assert execute(eng2, "start_combat", {"enemies": [{"monster": "wolf", "count": "2"}]}).ok
    assert "next_turn" in [t["function"]["name"] for t in tool_schemas(eng2)]


def test_save_and_load_round_trip():
    camp, eng, rng = make()
    eng.start_combat([{"monster": "goblin"}])
    eng.set_scene("The Gilded Eel", "Smoke and eel.")
    eng.journal("Find the bell", "It rings underwater.", "quest")
    save_campaign(camp)
    again = load_campaign(camp.id)
    assert again.model_dump() == camp.model_dump()
    assert again.public_state()["combat"]["order"]
