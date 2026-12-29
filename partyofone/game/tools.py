"""The tools the Dungeon Master model can call, and how they map onto the engine."""
from __future__ import annotations

import json
from typing import Any

from . import clock, soundscape
from .engine import Engine, Result, fail

ADV = {"type": "string", "enum": ["normal", "advantage", "disadvantage"],
       "description": "Only set when the situation grants it; conditions are applied automatically."}


def _fn(name: str, description: str, props: dict, required: list[str]) -> dict:
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "properties": props, "required": required}}}


ALWAYS = [
    _fn("ability_check",
        "Roll an ability or skill check for a creature when the outcome of an action is uncertain. "
        "Use character='party' for a group check.",
        {"character": {"type": "string", "description": "Who rolls: a party member, a creature in the fight, or 'party'."},
         "check": {"type": "string", "description": "Skill or ability, e.g. 'Stealth', 'Perception', 'Athletics', 'STR'."},
         "dc": {"type": "integer", "description": "Difficulty: 5 very easy, 10 easy, 15 medium, 20 hard, 25 very hard."},
         "advantage": ADV,
         "modifier": {"type": "integer", "description": "Only for a creature with no sheet (e.g. an NPC): its total bonus."},
         "reason": {"type": "string", "description": "A few words on what is being attempted."}},
        ["character", "check", "dc"]),
    _fn("saving_throw",
        "Roll saving throws for one or more creatures (spell, trap, poison, breath weapon). "
        "If `damage` is given it is rolled once and applied to each target automatically.",
        {"targets": {"type": "array", "items": {"type": "string"},
                     "description": "Names of the creatures saving; ['party'] or ['enemies'] for everyone on a side."},
         "ability": {"type": "string", "enum": ["STR", "DEX", "CON", "INT", "WIS", "CHA"]},
         "dc": {"type": "integer"},
         "advantage": ADV,
         "damage": {"type": "string", "description": "Optional dice or number dealt on a failed save, e.g. '3d6'."},
         "damage_type": {"type": "string"},
         "half_on_success": {"type": "boolean", "description": "Half damage on a success (default true); false = none."},
         "reason": {"type": "string"}},
        ["targets", "ability", "dc"]),
    _fn("attack",
        "Resolve ONE attack roll and its damage: weapon attacks, monster attacks and spell attacks. "
        "The engine knows every party member's weapons and every monster's stat block.",
        {"attacker": {"type": "string"},
         "target": {"type": "string"},
         "attack_name": {"type": "string", "description": "Weapon, monster action or spell, e.g. 'Longsword', 'Bite', 'Fire Bolt'. Omit for the default attack."},
         "advantage": ADV,
         "extra_damage": {"type": "string", "description": "Bonus dice on a hit, e.g. Sneak Attack '1d6', Divine Smite '2d8', Rage '2'."},
         "extra_damage_type": {"type": "string"},
         "to_hit": {"type": "integer", "description": "Override the attack bonus (traps, improvised attacks, creatures without a sheet)."},
         "damage": {"type": "string", "description": "Override the damage dice, e.g. '1d6+2'."},
         "damage_type": {"type": "string"}},
        ["attacker", "target"]),
    _fn("update_hp",
        "Deal damage, heal, or grant temporary hit points without an attack roll (falls, automatic spell damage, potions, healing spells).",
        {"target": {"type": "string", "description": "A creature's name, or 'party'."},
         "amount": {"type": "string", "description": "A number or dice, e.g. '7' or '2d4+2'."},
         "kind": {"type": "string", "enum": ["damage", "heal", "temp"]},
         "damage_type": {"type": "string"},
         "reason": {"type": "string"}},
        ["target", "amount", "kind"]),
    _fn("cast_spell",
        "A creature casts a spell. Checks the caster knows it, spends the slot, and returns the spell's rules so you can resolve it.",
        {"caster": {"type": "string"},
         "spell": {"type": "string"},
         "slot_level": {"type": "integer", "description": "Only when casting with a higher-level slot."}},
        ["caster", "spell"]),
    _fn("use_feature",
        "Spend a use of a limited class feature (Rage, Second Wind, Action Surge, Ki, Channel Divinity, Bardic Inspiration, Lay on Hands...).",
        {"character": {"type": "string"},
         "feature": {"type": "string"},
         "amount": {"type": "integer", "description": "Points or uses to spend (default 1)."}},
        ["character", "feature"]),
    _fn("set_condition",
        "Apply or remove a condition (prone, poisoned, grappled, frightened, restrained, invisible, dodging, hidden...).",
        {"target": {"type": "string"},
         "condition": {"type": "string"},
         "active": {"type": "boolean", "description": "true to apply, false to remove."}},
        ["target", "condition", "active"]),
    _fn("roll_dice",
        "Roll any other dice (random tables, treasure, a number of creatures). Not for checks, saves or attacks.",
        {"expression": {"type": "string", "description": "e.g. '2d6+3' or '1d100'."},
         "reason": {"type": "string"}},
        ["expression", "reason"]),
    _fn("lookup",
        "Read the exact SRD text of a monster, spell, item, condition or rule before using it.",
        {"category": {"type": "string", "enum": ["monster", "spell", "item", "magic_item", "condition", "rule"]},
         "name": {"type": "string"}},
        ["category", "name"]),
    _fn("set_scene",
        "Record where the party is now. Call whenever the location changes.",
        {"location": {"type": "string", "description": "Short name, e.g. 'The Gilded Eel tavern'. Reuse the exact name of a place they have already visited."},
         "description": {"type": "string", "description": "One or two sentences on how it looks, sounds and smells."},
         "time": {"type": "string", "description": "e.g. 'dusk', 'midnight'."},
         "mood": {"type": "string", "description": "The feel of the scene, which also chooses the music: calm, merry, wonder, tense, eerie or sombre."},
         "sound": {"type": "string", "enum": list(soundscape.AMBIENCES),
                   "description": "What the place sounds like, for the ambient sound. Leave it out if none fits."},
         "recap": {"type": "string", "description": "Only when the party is leaving a place: one or two sentences, in the past tense, on what they did there. It goes in the party's record of that place."}},
        ["location", "description"]),
    _fn("introduce_npc",
        "Record a named NPC the first time they appear (or update them).",
        {"name": {"type": "string"},
         "role": {"type": "string", "description": "e.g. 'innkeeper', 'smuggler captain'."},
         "description": {"type": "string", "description": "Looks and manner in one sentence."},
         "personality": {"type": "string"},
         "voice": {"type": "string", "description": "How they sound: age, pitch, accent, pace, e.g. 'gravelly old woman, slow, coastal drawl'."},
         "attitude": {"type": "string", "enum": ["friendly", "neutral", "wary", "hostile"]}},
        ["name", "role", "description", "voice"]),
    _fn("remember",
        "Record something an NPC will remember about the party: a promise made to them, a favor done for them, a wrong, "
        "a debt, or that a promise was kept or broken. People act on what they remember.",
        {"name": {"type": "string", "description": "The NPC who will remember."},
         "note": {"type": "string", "description": "What they will remember, in one sentence, e.g. 'You promised to bring her nephew home.'"},
         "kind": {"type": "string", "enum": ["promise", "kept", "broken", "favor", "slight", "debt", "note"],
                  "description": "'kept' or 'broken' settles the promise or debt they are still waiting on."},
         "attitude": {"type": "string", "enum": ["friendly", "neutral", "wary", "hostile"], "description": "Their attitude now, if this changed it."}},
        ["name", "note", "kind"]),
    _fn("journal",
        "Add or update a quest, clue or note in the party's journal.",
        {"title": {"type": "string"},
         "text": {"type": "string"},
         "kind": {"type": "string", "enum": ["quest", "clue", "note"]},
         "status": {"type": "string", "enum": ["active", "done", "failed"]}},
        ["title", "text", "kind"]),
    _fn("give_item",
        "Give or take items and gold.",
        {"character": {"type": "string", "description": "A party member, or 'party' for everyone."},
         "action": {"type": "string", "enum": ["add", "remove"]},
         "item": {"type": "string"},
         "quantity": {"type": "integer"},
         "gold": {"type": "number", "description": "Gold pieces to add or remove."}},
        ["character", "action"]),
    _fn("award_xp",
        "Give experience points to the party for overcoming a challenge without combat or finishing a quest. (Combat XP is automatic.)",
        {"amount": {"type": "integer", "description": "Total XP, split evenly."},
         "reason": {"type": "string"}},
        ["amount", "reason"]),
]

EXPLORE = [
    _fn("start_combat",
        "Begin a fight. The engine places the enemies, rolls initiative and tracks turns from here on.",
        {"enemies": {"type": "array", "items": {"type": "object", "properties": {
            "monster": {"type": "string", "description": "An SRD creature, e.g. 'goblin', 'bandit captain', 'giant spider'."},
            "count": {"type": "integer"},
            "name": {"type": "string", "description": "Optional custom name, e.g. 'Captain Vex'."}},
            "required": ["monster"]}},
         "surprise": {"type": "string", "enum": ["none", "party", "enemies"], "description": "Which side is surprised, if any."}},
        ["enemies"]),
    _fn("rest",
        "The party takes a short rest (1 hour) or a long rest (8 hours).",
        {"kind": {"type": "string", "enum": ["short", "long"]}},
        ["kind"]),
]

COMBAT = [
    _fn("next_turn",
        "End the current creature's turn and move to the next in initiative order. Call after each turn is fully resolved.",
        {}, []),
    _fn("end_combat",
        "Finish the fight once it is decided. Combat XP is awarded automatically.",
        {"outcome": {"type": "string", "enum": ["victory", "enemies_fled", "party_fled", "truce", "defeat"]},
         "summary": {"type": "string"}},
        ["outcome"]),
    _fn("move_token",
        "Move a creature on the battle map when it repositions without attacking (retreats, takes cover, "
        "rushes to an ally). Melee attackers close in automatically, so this is not needed before an attack.",
        {"creature": {"type": "string"},
         "toward": {"type": "string", "description": "The creature it moves toward (or away from)."},
         "feet": {"type": "integer", "description": "How far, usually its speed (30)."},
         "away": {"type": "boolean", "description": "true to move away from that creature instead."}},
        ["creature", "toward"]),
    _fn("start_combat",
        "Add reinforcements to the fight already running.",
        {"enemies": {"type": "array", "items": {"type": "object", "properties": {
            "monster": {"type": "string"}, "count": {"type": "integer"}, "name": {"type": "string"}},
            "required": ["monster"]}}},
        ["enemies"]),
]


TIME = [
    _fn("pass_time",
        "Move the clock on when a journey, a wait or a long task takes more than a few minutes. The engine already counts "
        "ten minutes for each thing the party does, and the length of rests.",
        {"hours": {"type": "number", "description": "Hours that pass."},
         "minutes": {"type": "integer", "description": "Minutes that pass."},
         "weather": {"type": "string", "enum": list(clock.WEATHERS), "description": "Only if the weather changes by the story's need."}},
        []),
]


def tool_schemas(engine: Engine) -> list[dict]:
    return ALWAYS + (COMBAT if engine.c.combat else EXPLORE + (TIME if clock.on() else []))


def _int(v: Any, default: int | None = None) -> int | None:
    if v is None or v == "":
        return default
    try:
        return int(float(str(v).strip().lstrip("+")))
    except (TypeError, ValueError):
        return default


def _bool(v: Any, default: bool = True) -> bool:
    if isinstance(v, bool):
        return v
    if v is None:
        return default
    return str(v).strip().lower() in ("1", "true", "yes", "on", "apply", "add")


def _as_list(v: Any) -> list:
    if v is None:
        return []
    if isinstance(v, str):
        s = v.strip()
        if s.startswith("["):
            try:
                return json.loads(s)
            except ValueError:
                pass
        return [p.strip() for p in s.split(",") if p.strip()]
    return list(v)


def execute(engine: Engine, name: str, args: dict[str, Any]) -> Result:
    """Run one tool call. Never raises: problems come back as an ERROR result the model can read."""
    a = args if isinstance(args, dict) else {}
    try:
        if name == "roll_dice":
            return engine.roll(str(a.get("expression", "")), str(a.get("reason", "")), "DM")
        if name == "ability_check":
            who = a.get("character") or a.get("target") or a.get("who") or ""
            dc = _int(a.get("dc"))
            return engine.check(who, str(a.get("check") or a.get("skill") or a.get("ability") or ""), dc,
                                a.get("advantage"), _int(a.get("modifier")), str(a.get("reason", "")))
        if name == "saving_throw":
            targets = _as_list(a.get("targets") or a.get("target") or a.get("character"))
            dc = _int(a.get("dc"))
            if dc is None:
                return fail("saving_throw needs a `dc`.")
            return engine.save(targets, str(a.get("ability", "")), dc, a.get("advantage"),
                               a.get("damage") or None, str(a.get("damage_type") or ""),
                               _bool(a.get("half_on_success"), True), _int(a.get("modifier")), str(a.get("reason", "")))
        if name == "attack":
            return engine.attack(str(a.get("attacker", "")), str(a.get("target", "")), a.get("attack_name") or a.get("weapon"),
                                 a.get("advantage"), _int(a.get("to_hit")), a.get("damage") or None,
                                 a.get("damage_type") or None, a.get("extra_damage") or None,
                                 a.get("extra_damage_type") or None)
        if name == "update_hp":
            return engine.update_hp(a.get("target") or a.get("character") or "", a.get("amount", ""),
                                    str(a.get("kind") or "damage"), str(a.get("damage_type") or ""), str(a.get("reason", "")))
        if name == "cast_spell":
            return engine.cast_spell(str(a.get("caster") or a.get("character") or ""), str(a.get("spell", "")),
                                     _int(a.get("slot_level")))
        if name == "use_feature":
            return engine.use_feature(str(a.get("character", "")), str(a.get("feature", "")), _int(a.get("amount"), 1))
        if name == "set_condition":
            return engine.set_condition(a.get("target") or a.get("character") or "", str(a.get("condition", "")),
                                        _bool(a.get("active"), True))
        if name == "lookup":
            return engine.lookup(str(a.get("category", "")), str(a.get("name", "")))
        if name == "set_scene":
            return engine.set_scene(str(a.get("location", "")), str(a.get("description", "")),
                                    str(a.get("time") or ""), str(a.get("mood") or ""), str(a.get("recap") or ""),
                                    str(a.get("sound") or ""))
        if name == "introduce_npc":
            return engine.introduce_npc(str(a.get("name", "")), str(a.get("role") or ""), str(a.get("description") or ""),
                                        str(a.get("personality") or ""), str(a.get("voice") or ""), str(a.get("attitude") or ""))
        if name == "pass_time":
            return engine.pass_time(_int(a.get("minutes"), 0) or 0, float(a.get("hours") or 0), str(a.get("weather") or ""))
        if name == "remember":
            return engine.npc_remember(str(a.get("name", "")), str(a.get("note") or ""), str(a.get("kind") or "note"), str(a.get("attitude") or ""))
        if name == "journal":
            return engine.journal(str(a.get("title", "")), str(a.get("text") or ""), str(a.get("kind") or "note"),
                                  str(a.get("status") or "active"))
        if name == "give_item":
            gold = a.get("gold")
            try:
                gold = float(gold) if gold not in (None, "") else None
            except (TypeError, ValueError):
                gold = None
            return engine.inventory(a.get("character") or "party", str(a.get("action") or "add"),
                                    str(a.get("item") or ""), _int(a.get("quantity"), 1), gold)
        if name == "award_xp":
            return engine.award_xp(_int(a.get("amount"), 0), str(a.get("reason") or ""))
        if name == "start_combat":
            enemies = a.get("enemies")
            if isinstance(enemies, str):
                enemies = _as_list(enemies)
            return engine.start_combat(enemies or [], str(a.get("surprise") or "none"), a.get("allies"))
        if name == "move_token":
            return engine.move_token(str(a.get("creature", "")), str(a.get("toward") or a.get("target") or ""),
                                     _int(a.get("feet")), _bool(a.get("away"), False))
        if name == "next_turn":
            return engine.next_turn()
        if name == "end_combat":
            return engine.end_combat(str(a.get("outcome") or "victory"), str(a.get("summary") or ""))
        if name == "rest":
            return engine.rest(str(a.get("kind") or "short"))
        if name == "death_save":
            return engine.death_save(str(a.get("character", "")))
    except Exception as e:  # a bad argument must never take the session down
        return fail(f"{name} could not run: {type(e).__name__}: {e}")
    known = ", ".join(t["function"]["name"] for t in tool_schemas(engine))
    return fail(f"Unknown tool '{name}'. Available tools: {known}.")
