"""A scripted stand-in for a language model.

Lets you click through the whole game loop — world creation, dice, combat,
companions — before any model is installed, and lets the test-suite run the
real orchestration code deterministically. It follows keywords; it is not a
storyteller. Connect a real model in Settings for that.
"""
from __future__ import annotations

import asyncio
import json
import random
import re
import time
import uuid
from typing import Any, AsyncIterator

from .. import oplog
from .client import Final, ToolCall, purpose_of

DEMO_CAMPAIGN = {
    "title": "The Drowned Bell",
    "pitch": "Saltmere's harbour bell has rung every dusk for two hundred years. Three nights ago it rang from "
             "under the water — and people have started walking into the sea to answer it.",
    "setting": "Saltmere is a marsh-edge fishing town of stilt houses, eel smoke and tar. The tide swallows the "
               "lower streets twice a day, and everyone keeps a lantern lit against the fog. Folk are practical, "
               "superstitious and behind on their debts to the Tidewardens who keep the sea walls.",
    "tone": "eerie, with gallows humour",
    "hook": "A ferryman the party owes a favour has vanished, leaving wet footprints that lead off the end of the pier.",
    "opening": {
        "location": "The Gilded Eel",
        "description": "A low tavern on stilts, floorboards damp, lamps hissing. Rain ticks on the shutters and the "
                       "whole room smells of smoked eel and wet wool.",
        "situation": "As dusk falls, a bell tolls — muffled, from beneath the harbour. Every local in the room goes "
                     "silent, and one old man stands up and walks for the door with his eyes rolled white.",
    },
    "truth": "The bell was cast around a bound tide-spirit. The Tidewardens' captain cut it loose to collect on the "
             "town's debts; now the spirit calls the townsfolk down to drown as payment.",
    "villain": {"name": "Captain Ysolde Marrow", "what": "commander of the Tidewardens",
                "wants": "to own Saltmere outright", "methods": "debt, the bell, and hired cutthroats",
                "weakness": "the spirit resents her and can be bargained with"},
    "acts": [
        {"title": "The Bell Below", "goal": "Stop tonight's sleepwalkers and learn where the bell went.",
         "beats": ["Save the old man at the pier", "Goblin scavengers pick over the tide flats",
                   "The bell-keeper's flooded cottage"], "twist": "The bell rope was cut, not snapped."},
        {"title": "Debts", "goal": "Trace the cut rope to the Tidewardens.",
         "beats": ["The ledger house", "A warden deserter in hiding", "Ambush on the sea wall"],
         "twist": "Half the town council is on the ledger."},
        {"title": "Low Tide", "goal": "Reach the bell at the lowest tide and deal with what is bound to it.",
         "beats": ["The drowned chapel", "Bargain or battle with the spirit", "Marrow's last play"],
         "twist": "Freeing the spirit floods the lower town unless someone takes up the bell-keeper's duty."},
    ],
    "locations": [
        {"name": "The Gilded Eel", "description": "Stilt tavern and rumour mill.", "danger": "sleepwalkers"},
        {"name": "The Tide Flats", "description": "Mud, wrecks and scavengers at low water.", "danger": "goblins, quickmud"},
        {"name": "The Ledger House", "description": "The Tidewardens' counting house.", "danger": "guards"},
        {"name": "The Drowned Chapel", "description": "Bell tower half sunk in the harbour.", "danger": "the spirit"},
    ],
    "npcs": [
        {"name": "Old Marta", "role": "keeper of the Gilded Eel", "description": "Wiry, sharp-eyed, never without a rag.",
         "personality": "blunt, protective of regulars", "voice": "gravelly older woman, slow coastal drawl",
         "attitude": "wary", "secret": "She owes the Tidewardens more than the tavern is worth."},
        {"name": "Pell", "role": "bell-keeper's apprentice", "description": "Lanky youth with rope-burned hands.",
         "personality": "guilty, eager to help", "voice": "young man, quick and breathless, voice cracks",
         "attitude": "friendly", "secret": "He saw who cut the rope."},
        {"name": "Captain Ysolde Marrow", "role": "commander of the Tidewardens", "description": "Immaculate oilskin coat, ledger always in hand.",
         "personality": "courteous, patient, merciless", "voice": "low, measured woman, clipped city accent",
         "attitude": "neutral", "secret": "She cut the bell loose."},
    ],
    "encounters": [
        {"where": "The pier", "monsters": "none — a rescue", "note": "Athletics to pull the old man from the water"},
        {"where": "The Tide Flats", "monsters": "3 goblins", "note": "They fight from behind a wrecked skiff"},
        {"where": "The sea wall", "monsters": "2 bandits and 1 thug", "note": "Marrow's hired knives"},
        {"where": "The Drowned Chapel", "monsters": "1 water elemental (bargain possible)", "note": "The bound spirit"},
    ],
    "rewards": ["A pouch of 40 gp from the grateful ferry guild", "A potion of water breathing",
                "The bell-keeper's silver whistle"],
    "first_quest": {"title": "The Bell Below", "text": "Find out why Saltmere's bell is ringing from under the harbour."},
}

DEMO_PERSONAS = [
    {"personality": "dry, unflappable, counts exits", "speech": "short sentences; calls everyone 'friend'",
     "voice": "low and even, unhurried", "appearance": "weathered cloak, careful hands",
     "backstory": "Left a comfortable post after refusing an order. Has been repaying that choice ever since.",
     "bond": "You pulled them out of a river once and never mentioned it again.", "flaw": "won't ask for help"},
    {"personality": "warm, curious, talks to animals and locks alike", "speech": "rambling, full of questions",
     "voice": "bright and quick, laughs easily", "appearance": "ink-stained fingers, too many pouches",
     "backstory": "Ran from an apprenticeship with a satchel of unfinished ideas.",
     "bond": "You are the first person who listened to the end of one of their plans.", "flaw": "touches things"},
    {"personality": "gruff, devout, soft under the armour", "speech": "proverbs, grumbling, sudden kindness",
     "voice": "deep, rough, slow", "appearance": "dented gear polished to a shine",
     "backstory": "Buried a whole company and swore to keep the next one alive.",
     "bond": "They have decided you are their responsibility.", "flaw": "stubborn as a gatepost"},
]

SKILL_WORDS = [
    (r"\b(sneak|hide|creep|quietly|tiptoe)", "Stealth"),
    (r"\b(search|examine|inspect|investigate|study)", "Investigation"),
    (r"\b(look|listen|watch|scan|peer|notice)", "Perception"),
    (r"\b(climb|jump|leap|swim|push|pull|lift|break|force|shove|grab|haul)", "Athletics"),
    (r"\b(persuade|convince|plead|bargain|negotiate|ask)", "Persuasion"),
    (r"\b(lie|bluff|deceive|pretend)", "Deception"),
    (r"\b(threaten|intimidate|menace|glare)", "Intimidation"),
    (r"\b(pick the lock|pickpocket|palm|sleight)", "Sleight of Hand"),
    (r"\b(recall|remember|history|legend)", "History"),
    (r"\b(track|forage|trail|follow the)", "Survival"),
    (r"\b(rune|arcane|magic|sigil|spell)", "Arcana"),
    (r"\b(bandage|tend|treat|diagnose)", "Medicine"),
    (r"\b(balance|tumble|dodge past|roll under)", "Acrobatics"),
]
ATTACK_WORDS = r"\b(attack|strike|swing|stab|slash|shoot|fire|hit|smash|cut|lunge|charge|fight|kill)\b"


class DemoNarrator:
    name = "demo"
    model = "demo-narrator"

    def __init__(self, delay: float = 0.012, seed: int | None = None):
        self.delay = delay
        self.rng = random.Random(seed)

    async def list_models(self) -> list[str]:
        return [self.model]

    async def probe(self) -> dict:
        return {"ok": True, "model": self.model, "tools": True,
                "detail": "Demo narrator: a keyword-driven script for trying the game without a model."}

    # ------------------------------------------------------------------ streaming plumbing
    async def stream_chat(self, messages: list[dict], tools: list[dict] | None = None,
                          temperature: float | None = None, max_tokens: int | None = None,
                          json_mode: bool = False, meta: dict | None = None,
                          think: bool | None = None, on_think=None) -> AsyncIterator[tuple[str, Any]]:
        meta = meta or {}
        purpose = meta.get("purpose", "dm")
        sent = list(messages)                      # as it stood when asked: the table adds to this list afterwards
        if purpose == "campaign":
            text, calls = json.dumps(self._campaign(meta)), []
        elif purpose == "companion":
            text, calls = self._companion(meta), []
        elif purpose == "summary":
            text, calls = self._summary(messages), []
        elif purpose in ("recap", "persona"):
            text, calls = "", []                   # the demo has no storyteller for this: the plain recap is used
        else:
            text, calls = self._dm(messages, tools, meta)
        began = time.time()
        for piece in re.findall(r"\S+\s*", text):
            if self.delay:
                await asyncio.sleep(self.delay)
            yield "text", piece
        # in the game's log like any other narrator, so the Logs page shows what the demo was given and what it did
        oplog.record("model", f"{purpose_of(meta)}: the demo narrator (a script, no model) answered: {len(text):,} characters"
                     + (f", {len(calls)} tool call{'s' if len(calls) != 1 else ''} ({', '.join(n for n, _ in calls)})" if calls else ""),
                     time.time() - began,
                     {"model": "demo narrator", "purpose": purpose, "messages": sent,
                      "tools_offered": [t["function"]["name"] for t in tools or []], "reply": text,
                      "tool_calls": [{"name": n, "arguments": a} for n, a in calls]})
        yield "final", Final(content=text, tool_calls=[
            ToolCall(f"call_{uuid.uuid4().hex[:10]}", name, args) for name, args in calls])

    think_room = 0

    async def complete(self, messages, temperature=None, max_tokens=None, json_mode=False, meta=None, on_text=None,
                       think=False, on_think=None, info=None) -> str:
        text = ""
        async for kind, val in self.stream_chat(messages, None, temperature, max_tokens, json_mode, meta):
            if kind == "text" and on_text:
                await on_text(val)
            elif kind == "final":
                text = val.content
        return text

    # ------------------------------------------------------------------ scripted roles
    def _campaign(self, meta: dict) -> dict:
        out = json.loads(json.dumps(DEMO_CAMPAIGN))
        comps = meta.get("companions") or []
        out["companions"] = [{"name": name, **DEMO_PERSONAS[i % len(DEMO_PERSONAS)]} for i, name in enumerate(comps)]
        return out

    def _summary(self, messages: list[dict]) -> str:
        body = messages[-1]["content"]
        lines = [l for l in body.splitlines() if l.startswith(("DM:", "(engine)"))]
        return "So far: " + " ".join(l.split(":", 1)[-1].strip()[:140] for l in lines[-6:])

    def _companion(self, meta: dict) -> str:
        c, ch, mode = meta.get("campaign"), meta.get("character"), meta.get("mode", "react")
        first = ch.name.split()[0] if ch else "I"
        if c is not None and c.combat and mode in ("turn", "act"):
            foes = [x for x in c.combat.combatants.values() if x.kind == "monster" and x.side == "enemy" and x.status == "ok"]
            hurt = [p for p in c.party if not p.dead and p.hp <= p.max_hp // 2 and p.id != ch.id]
            from ..rules import character as C
            known = C.known_spell_keys(ch)
            if hurt and "cure-wounds" in known and ch.spellcasting and any(
                    ch.spellcasting.used.get(k, 0) < v for k, v in ch.spellcasting.slots.items()):
                return f'"Hold still, {hurt[0].name.split()[0]}." I cast Cure Wounds on {hurt[0].name}.'
            if foes:
                target = min(foes, key=lambda x: x.hp)
                for key, label in (("fire-bolt", "Fire Bolt"), ("sacred-flame", "Sacred Flame"), ("eldritch-blast", "Eldritch Blast")):
                    if key in known:
                        return f'"Mind your heads!" I cast {label} at {target.name}.'
                weapon = C.attack_options(ch)[0]["name"]
                return f'"This one\'s mine." I attack {target.name} with my {weapon}.'
            return '"Is that all of them?" I keep my guard up and watch the shadows.'
        if mode.startswith("talk_"):               # a few words between companions, for the demo
            other = mode.split(":", 1)[-1].split()[0]
            pc = c.player.name.split()[0] if c is not None and c.player else "you"
            return self.rng.choice({
                "talk_open": [f'"{other}, you never did say where you learned to do what you do."',
                              f'"Tell me something true, {other}. We have the time, and I have run out of things to sharpen."',
                              f'"{other}. Back there, were you frightened? I was. I should like to know I was not alone in it."'],
                "talk_reply": [f'"The usual place, {other}. Somewhere I was not welcome, from someone who is not proud of me."',
                               f'"Ask me again when this is over, {other}. If I am still in one piece, I will even answer."',
                               f'"Frightened? Constantly, {other}. It keeps the hands steady, they tell me."'],
                "talk_close": [f'"Hm. Fair enough. {pc}, you have gone quiet. What do you make of it?"',
                               '"That is more than I expected, and less than I wanted. It will do."',
                               f'"Then we understand each other. {pc}, tell us what happens next."'],
            }[mode.split(":", 1)[0]])
        if mode == "react" and self.rng.random() < 0.25:
            return "..."
        lines = [
            '"I don\'t like this. Which is usually a sign we\'re in the right place."',
            '"Lead on. I\'ll watch our backs."',
            '"Whatever you decide, decide it before the tide does."',
            '"I\'ve seen worse. Not often, mind."',
            f'"{first} has a bad feeling. {first} is usually right about those."',
        ]
        if mode == "act":
            return '"Let me try something." I step forward and take a careful look around for anything we missed.'
        return self.rng.choice(lines)

    # ------------------------------------------------------------------ the scripted DM
    def _dm(self, messages: list[dict], tools: list[dict] | None, meta: dict) -> tuple[str, list]:
        c = meta.get("campaign")
        names = {t["function"]["name"] for t in tools or []}
        # what has happened since the table last spoke
        turn_tools: list[tuple[str, str]] = []
        last_user = ""
        for m in reversed(messages):
            if m["role"] == "user":
                last_user = m.get("content") or ""
                break
        idx = max(i for i, m in enumerate(messages) if m["role"] == "user")
        pending: dict[str, str] = {}
        for m in messages[idx + 1:]:
            if m["role"] == "assistant":
                for tc in m.get("tool_calls") or []:
                    pending[tc["id"]] = tc["function"]["name"]
            elif m["role"] == "tool":
                turn_tools.append((pending.get(m.get("tool_call_id"), ""), m.get("content") or ""))
        said = last_user.split("[TABLE STATE")[0].strip()
        instruction = last_user.split("[TABLE STATE")[-1]
        low = said.lower().split("\n")[-1] if said else ""
        last_tool, last_result = turn_tools[-1] if turn_tools else ("", "")
        if c is None or not tools:
            return self._after(last_tool, last_result, c) if turn_tools else ("The dice settle. What do you do?"), []
        player = c.player

        if "just whispered to you" in instruction:       # a word from the player, out of character
            answer = self._whisper(said, c, names, last_tool, last_result)
            if answer is not None:
                return answer

        if "[Session start]" in instruction and not turn_tools:
            op = c.bible.get("opening") or {}
            text = (f"{op.get('description', 'The adventure begins.')}\n\n{op.get('situation', '')}\n\n"
                    f"What do you do, {player.name.split()[0]}?")
            if "set_scene" in names and not c.scene.location:
                return "", [("set_scene", {"location": op.get("location", "The road"), "description": op.get("description", "")})]
            return text, []

        if c.combat:
            cb = c.combat
            foes = [x for x in cb.combatants.values() if x.kind == "monster" and x.side == "enemy" and x.status == "ok"]
            cur = cb.current()
            if not foes:
                if last_tool == "end_combat":
                    return "Silence returns, broken only by ragged breathing. The way ahead is clear. What now?", []
                return "The last of them falls.", [("end_combat", {"outcome": "victory"})]
            if last_result.startswith("ERROR"):
                return "The moment passes in a blur.", [("next_turn", {})]
            if cur.kind == "monster":
                if last_tool == "attack" and f"{cur.name} attacks" in last_result:
                    verdict = "finds its mark" if ("HIT" in last_result) else "goes wide"
                    return f"{cur.name}'s blow {verdict}.", [("next_turn", {})]
                targets = [p for p in c.party if not p.dead and p.hp > 0]
                if not targets:
                    return "The enemy stands over the fallen.", [("end_combat", {"outcome": "defeat"})]
                return "", [("attack", {"attacker": cur.name, "target": self.rng.choice(targets).name})]
            actor = c.character(cur.ref)
            if last_tool in ("attack", "cast_spell", "update_hp", "saving_throw", "set_condition", "use_feature"):
                if last_tool == "cast_spell" and "Healing: update_hp" in last_result:
                    m = re.search(r'amount="([^"]+)"', last_result)
                    tgt = re.search(r"on ([A-Z][\w' -]+?)[.!\n]", said)
                    hurt = min((p for p in c.party if not p.dead), key=lambda p: p.hp / max(1, p.max_hp))
                    return "", [("update_hp", {"target": tgt.group(1) if tgt else hurt.name,
                                               "amount": m.group(1) if m else "1d8", "kind": "heal"})]
                if last_tool == "cast_spell" and "resolve with the attack tool" in last_result:
                    sp = re.search(r'attack_name="([^"]+)"', last_result)
                    return "", [("attack", {"attacker": actor.name, "target": self._named(foes, said).name,
                                            "attack_name": sp.group(1) if sp else None})]
                if last_tool == "cast_spell" and "use saving_throw" in last_result:
                    dc = re.search(r"DC (\d+)", last_result)
                    ab = re.search(r"make a (\w+) save", last_result)
                    dmg = re.search(r'damage="([^"]+)"', last_result)
                    args = {"targets": [self._named(foes, said).name], "ability": (ab.group(1)[:3].upper() if ab else "DEX"),
                            "dc": int(dc.group(1)) if dc else 12}
                    if dmg:
                        args["damage"] = dmg.group(1)
                        args["half_on_success"] = "half_on_success=true" in last_result
                        dt = re.search(r'damage_type="([^"]*)"', last_result)
                        if dt and dt.group(1):
                            args["damage_type"] = dt.group(1)
                    return "", [("saving_throw", args)]
                return self._after(last_tool, last_result, c), [("next_turn", {})]
            if last_tool in ("next_turn", "start_combat") or (not said and not turn_tools):
                if actor and actor.kind == "pc":
                    return f"The fight swirls around you. {', '.join(f.name for f in foes)} still stand{'s' if len(foes) == 1 else ''}. It's your turn — what do you do?", []
                return "", []
            # a party member has declared an action
            who = actor.name if actor else player.name
            cast = re.search(r"\bcast(?:s|ing)?\s+([A-Za-z' ]+?)(?:\s+(?:at|on|upon|against|toward)\b|[.!,]|$)", said, re.I)
            if cast:
                return "", [("cast_spell", {"caster": who, "spell": cast.group(1).strip()})]
            if re.search(r"\b(second wind)\b", low):
                return "", [("use_feature", {"character": who, "feature": "Second Wind"})]
            if re.search(r"\bdodge\b", low):
                return "", [("set_condition", {"target": who, "condition": "dodging", "active": True})]
            if re.search(ATTACK_WORDS, low) or True:
                target = self._named(foes, said)
                weapon = re.search(r"with (?:my |the |his |her |their )?([A-Za-z' ,]+?)(?:[.!]|$)", said)
                args = {"attacker": who, "target": target.name}
                if weapon:
                    args["attack_name"] = weapon.group(1).strip()
                return "", [("attack", args)]

        # exploration ------------------------------------------------------
        if turn_tools:
            if last_tool == "attack" and "no attack called" in last_result:
                return "You improvise with what you have.", []
            return self._after(last_tool, last_result, c), []
        if re.search(r"\b(long rest|sleep|make camp|camp for the night)\b", low):
            return "", [("rest", {"kind": "long"})]
        if re.search(r"\b(short rest|catch (my|our) breath|rest)\b", low):
            return "", [("rest", {"kind": "short"})]
        if re.search(ATTACK_WORDS, low) or re.search(r"\b(ambush|draw (my|our) (sword|weapon|blade)s?)\b", low):
            return "Shapes burst from cover — blades out, eyes bright with greed.", [
                ("start_combat", {"enemies": [{"monster": "goblin", "count": 2}]})]
        vow = re.search(r"\b(promise|swear|give (you )?my word|i will help|i'll help|we will help|we'll help)\b", low)
        if vow and c is not None and any(x.met for x in c.npcs) and "remember" in names:
            n = [x for x in c.npcs if x.met][-1]
            hero = c.player.name.split()[0] if c.player else "The stranger"
            return "", [("remember", {"name": n.name, "note": f"{hero} gave their word to help.", "kind": "promise", "attitude": "friendly"})]
        talk = re.search(r"\b(talk|speak|say|ask|greet|call out|question)\b", low)
        if talk:
            for n in c.bible.get("npcs") or []:
                if not any(x.name == n["name"] and x.met for x in c.npcs):
                    return "", [("introduce_npc", {k: n.get(k, "") for k in ("name", "role", "description", "personality", "voice", "attitude")})]
            met = [x for x in c.npcs if x.met]
            if met:
                n = self.rng.choice(met)
                return f'{n.name} considers you for a long moment.\n\n{n.name}: "Ask plainly, and maybe I\'ll answer plainly."\n\nWhat do you say?', []
        if re.search(r"\b(go|walk|head|travel|enter|leave|follow|run|climb down|descend)\b", low):
            locs = [l for l in c.bible.get("locations") or [] if l.get("name") != c.scene.location]
            if locs:
                l = self.rng.choice(locs)
                return "", [("set_scene", {"location": l["name"], "description": l.get("description", ""),
                                           "recap": f"The party took stock of {c.scene.location or 'the place'} and pressed on."})]
        for pattern, skill in SKILL_WORDS:
            if re.search(pattern, low):
                return "", [("ability_check", {"character": player.name, "check": skill, "dc": 12, "reason": self._own_words(said)[:60]})]
        return ("The moment hangs. (Demo narrator: I only follow simple keywords — try looking around, talking to "
                "someone, sneaking, or picking a fight. Connect a model in Settings for a real Dungeon Master.)"), []

    def _whisper(self, said: str, c, names: set, last_tool: str, last_result: str):
        """Act on a whisper the way a Dungeon Master would, as far as keywords allow. None: carry on as usual."""
        m = re.search(r"\[Whisper to you, the Dungeon Master, from .*?, out of character: (.*)\]\s*$", said, re.S)
        words = (m.group(1) if m else said).strip()
        low = words.lower()
        player = c.player
        people = [(n.name, True) for n in c.npcs if n.met] + [(n["name"], False) for n in c.bible.get("npcs") or []
                                                                 if not any(x.name == n["name"] and x.met for x in c.npcs)]
        asked = next(((name, met) for name, met in people if name.lower() in low or name.split()[0].lower() in low.split()), None)
        line = re.search(r'["“]([^"”]{2,300})["”]', words) or re.search(r"\b(?:say|says|tell (?:me|us|him|her|them))\b[:,]?\s+(?:that\s+|this(?: to \w+(?: \w+)?)?[:,]?\s+)?(.{2,300}?)[.!]?$", words, re.I | re.S)
        speaks = bool(re.search(r"\b(say|says|tell|tells|speak|speaks|answer|reply)\b", low))
        if last_tool == "start_combat":
            return "Hands go to hilts on every side. Nobody is talking any more.", []
        if last_tool == "ability_check":
            return self._after(last_tool, last_result, c), []
        if last_tool == "introduce_npc" or (speaks and (asked or people) and last_tool == ""):
            name, met = asked or people[0]
            if not met and last_tool == "":
                n = next(x for x in c.bible.get("npcs") or [] if x["name"] == name)
                return "", [("introduce_npc", {k: n.get(k, "") for k in ("name", "role", "description", "personality", "voice", "attitude")})]
            if last_tool == "introduce_npc":
                name = [x for x in c.npcs if x.met][-1].name
            said_line = (line.group(1).strip() if line else "There's something you ought to hear.")
            said_line = said_line[0].upper() + said_line[1:]
            return f'{name} turns to {player.name.split()[0]}.\n\n{name}: "{said_line}"\n\nWhat do you say?', []
        if last_tool:
            return None
        if re.search(r"\b(initiative|start (the |a )?(fight|combat|battle)|drew (their|his|her) (weapon|sword|blade)s?|they attack|ambush)\b", low):
            if c.combat:
                return "[We're already in initiative: the order is on the left.]\n\nThe fight goes on.", []
            return "Steel clears leather.", [("start_combat", {"enemies": [{"monster": "goblin", "count": 2}]})]
        for pattern, skill in SKILL_WORDS:
            if re.search(r"\b(roll|check)\b", low) and (re.search(pattern, low) or skill.lower() in low):
                return "", [("ability_check", {"character": player.name, "check": skill, "dc": 12, "reason": "at the player's asking"})]
        if words.rstrip().endswith("?"):
            return ("[Demo narrator: I can't answer questions, I only follow keywords. A real model answers a whispered "
                    "question here, in brackets, and then carries on.]\n\nThe moment hangs. What do you do?"), []
        return ("[Demo narrator: I heard the whisper, but I only act on a few kinds: rolling initiative, a skill check, "
                "or having someone say a line. A real model follows any direction you give it.]\n\nThe moment hangs. What do you do?"), []

    @staticmethod
    def _own_words(said: str) -> str:
        """What the player typed, without the names and the companions' lines around it."""
        mine = re.findall(r"\(the player\): (.*)", said)
        return mine[-1] if mine else said

    @staticmethod
    def _named(foes: list, said: str):
        low = said.lower()
        for f in foes:
            if f.name.lower() in low:
                return f
        return foes[0]

    def _after(self, tool: str, result: str, c) -> str:
        first = result.split("\n")[0]
        if tool == "ability_check":
            if "SUCCESS" in first:
                return "It works. You catch a detail the others missed — fresh scrapes, a draught, a way forward. What next?"
            return "Not this time. Something shifts in the dark, and you have the feeling you've been noticed. What do you do?"
        if tool == "set_scene" and c is not None:
            return f"{c.scene.description or 'You arrive.'}\n\nThe place seems to hold its breath. What do you do?"
        if tool == "introduce_npc" and c is not None and c.npcs:
            n = [x for x in c.npcs if x.met][-1]
            return (f"{n.description}\n\n{n.name}: \"You're not from Saltmere. Good. Locals have stopped asking "
                    f"questions.\"\n\nWhat do you say?")
        if tool == "remember" and c is not None and c.npcs:
            n = [x for x in c.npcs if x.met][-1]
            return f'{n.name} studies your face, as if weighing the words.\n\n{n.name}: "I\'ll hold you to that."\n\nWhat do you do?'
        if tool == "rest":
            return "Time passes. Fires burn low, wounds are bound, and nothing comes out of the dark — this time."
        if tool == "attack":
            return "Steel answers steel." if "HIT" in first else "The blow whistles through empty air."
        if tool == "update_hp" and "regains" in first:
            return "Warm light knits torn flesh."
        if tool == "start_combat":
            return "Blades are drawn. There is no talking your way out of this one."
        return "The dice have spoken."
