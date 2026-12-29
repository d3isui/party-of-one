"""Everything the language models are told: DM instructions, table state, companions, world generation."""
from __future__ import annotations

import json
import random
import re

from ..rules import character as C
from ..rules import dice
from ..srd import get_srd, tables as T
from .engine import Actor, Engine
from .state import Campaign, LogEntry

CHARS_PER_TOKEN = 3.6


def est_tokens(text: str) -> int:
    return int(len(text) / CHARS_PER_TOKEN) + 4


# --------------------------------------------------------------------------- Dungeon Master
DM_RULES = """You are the Dungeon Master (DM) of a tabletop role-playing game run with the fifth-edition SRD 5.1 rules. You run the world, its creatures and every non-player character (NPC).

THE TABLE
- {player} is played by the human player. Speak to them as "you".
- {companion_line}
- Never decide, speak, think or roll for {player_first}{companion_names_or}. They declare what they attempt; you describe how the world answers.

STYLE
- Present tense, second person, concrete sensory detail. Usually 60-160 words; shorter in combat.
- When an NPC speaks, put the line on its own, exactly in this form:  Name: "What they say."
- Plain prose only: no lists, no headings, no out-of-character remarks, and don't repeat dice numbers the table has already seen.
- End by handing the spotlight back with a question, a choice or a looming threat.
- Tone: {tone}

THE ENGINE IS THE REFEREE
- You have tools. Use them for every mechanical event. Never invent a roll, a hit, a miss or a hit-point total.
- Uncertain action by a party member: ability_check with a fitting skill and DC (5 trivial, 10 easy, 15 moderate, 20 hard, 25 very hard). No roll when there is no real risk, or no chance.
- Any attack: attack. Any spell: cast_spell first, then resolve it the way the result tells you. Harm or healing without an attack roll: update_hp, or saving_throw with damage.
- If a tool answers ERROR, read why, correct the call and try again.
- Honour the results. Failure has consequences; success matters.
- Players declare attempts, not outcomes. Gear, spells and abilities that are not on a character's sheet are not available to them; steer them in the fiction.

COMBAT
- When violence starts, call start_combat with SRD creature names. From then on the engine owns initiative and turn order.
- Enemy or NPC turn: choose what it does, resolve it with tools, narrate it in a sentence or two, then call next_turn. Carry on through consecutive enemy turns.
- When the turn belongs to {player_first} or a companion: stop and wait for them to say what they do. Once they have, resolve it with tools, narrate, then call next_turn.
- A turn is one action, possibly a bonus action, and movement. Play enemies like they want to live.
- When the fight is decided, call end_combat.
- Fair fights for this party total about CR {cr_budget}; a deadly one about CR {cr_deadly}.

BOOKKEEPING
- set_scene whenever the party arrives somewhere new. If they are leaving a place, put one sentence on what they did there in `recap`. When they return somewhere, reuse that place's exact name.
- introduce_npc the first time a named NPC appears; describe how their voice sounds.
- If the table state gives a time and weather, they are kept by the engine: describe the hour and the sky as given, apply their rules, and call pass_time when a journey, a wait or a long task takes more than a few minutes.
- remember when the party promises an NPC something, does them a favor, wrongs them or owes them; and again (kept or broken) when it is settled. NPCs act on what they remember: play it.
- journal for quests and clues. give_item and award_xp for rewards."""


def _bible_text(bible: dict) -> str:
    if not bible:
        return "No prepared notes: improvise a classic fantasy adventure that fits the party."
    parts = []

    def add(label, value):
        if value:
            parts.append(f"{label}: {value}")

    add("Title", bible.get("title"))
    add("Setting", bible.get("setting"))
    add("Hook", bible.get("hook"))
    add("The truth (secret)", bible.get("truth"))
    v = bible.get("villain") or {}
    if isinstance(v, dict) and v.get("name"):
        parts.append("Villain: " + "; ".join(f"{k}: {val}" for k, val in v.items() if val))
    op = bible.get("opening") or {}
    if isinstance(op, dict) and op:
        parts.append("Opening scene: " + "; ".join(f"{k}: {val}" for k, val in op.items() if val))
    for i, act in enumerate(bible.get("acts") or [], 1):
        if isinstance(act, dict):
            beats = "; ".join(str(b) for b in act.get("beats") or [])
            parts.append(f"Act {i} — {act.get('title', '')}: goal: {act.get('goal', '')}. Beats: {beats}."
                         + (f" Twist: {act['twist']}" if act.get("twist") else ""))
    locs = [f"{l.get('name')}: {l.get('description', '')}" + (f" (danger: {l['danger']})" if l.get("danger") else "")
            for l in bible.get("locations") or [] if isinstance(l, dict)]
    if locs:
        parts.append("Locations:\n- " + "\n- ".join(locs))
    npcs = []
    for n in bible.get("npcs") or []:
        if isinstance(n, dict) and n.get("name"):
            npcs.append(f"{n['name']} ({n.get('role', '')}): {n.get('description', '')} Personality: {n.get('personality', '')}."
                        f" Voice: {n.get('voice', '')}." + (f" Secret: {n['secret']}" if n.get("secret") else ""))
    if npcs:
        parts.append("NPCs:\n- " + "\n- ".join(npcs))
    enc = [f"{e.get('where', '')}: {e.get('monsters', '')}" + (f" — {e['note']}" if e.get("note") else "")
           for e in bible.get("encounters") or [] if isinstance(e, dict)]
    if enc:
        parts.append("Planned encounters (SRD creatures):\n- " + "\n- ".join(enc))
    if bible.get("rewards"):
        parts.append("Rewards: " + "; ".join(str(r) for r in bible["rewards"]))
    return "\n".join(parts)


def dm_system_prompt(c: Campaign) -> str:
    player = c.player
    comps = c.companions
    first = player.name.split()[0] if player else "the player"
    if comps:
        names = ", ".join(x.name for x in comps)
        comp_line = (f"{names} {'is a fellow party member' if len(comps) == 1 else 'are fellow party members'}, "
                     "played by other participants at the table.")
        names_or = " or " + " or ".join(x.name.split()[0] for x in comps)
    else:
        comp_line = "There are no other party members."
        names_or = ""
    size = max(1, len([x for x in c.party if not x.dead]))
    level = max((x.level for x in c.party), default=1)
    budget = size * level / 4
    head = DM_RULES.format(
        player=player.name if player else "The player", player_first=first, companion_line=comp_line,
        companion_names_or=names_or, tone=c.tone or c.bible.get("tone") or "adventurous, with room for humour and dread",
        cr_budget=f"{budget:g}", cr_deadly=f"{budget * 2:g}")
    text = head + "\n\n" + WHISPERS + "\n\nTHE CAMPAIGN (for your eyes only; reveal it through play, never dump it)\n" + _bible_text(c.bible)
    if c.summary:
        text += "\n\nTHE STORY SO FAR\n" + c.summary
    return text


def _char_line(ch: C.Character, role: str) -> str:
    sh = C.sheet(ch)
    bits = [f"{ch.name} ({role}) — level {ch.level} {ch.race_label} {ch.class_name}",
            f"HP {ch.hp}/{ch.max_hp}" + (f" +{ch.temp_hp} temp" if ch.temp_hp else ""),
            f"AC {sh['ac']}", f"passive Perception {sh['passive_perception']}"]
    who = C.identity(ch.persona)
    if who:
        bits.insert(1, who)
    if ch.dead:
        bits.append("DEAD")
    elif ch.hp <= 0:
        bits.append("unconscious" + (" (stable)" if ch.stable else " (dying)"))
    line = ", ".join(bits)
    atks = "; ".join(f"{a['name']} {dice.fmt_mod(a['to_hit'])} ({a['damage']} {a['damage_type']})" for a in sh["attacks"][:4])
    line += f"\n    attacks: {atks}"
    if sh["spells"]:
        sc = sh["spellcasting"]
        slots = ""
        if sc and sc["slots"]:
            slots = " | slots left " + ", ".join(f"L{s['level']}: {s['max'] - s['used']}/{s['max']}" for s in sc["slots"])
            slots += f" | save DC {sc['dc']}"
        line += "\n    spells: " + ", ".join(s["name"] for s in sh["spells"]) + slots
    res = [f"{k} {v['max'] - v.get('used', 0)}/{v['max']}" for k, v in ch.resources.items()]
    extras = []
    if res:
        extras.append("features: " + ", ".join(res))
    if ch.cls == "rogue":
        extras.append(f"Sneak Attack {sh['sneak_attack']}")
    if ch.conditions:
        extras.append("conditions: " + ", ".join(ch.conditions))
    if ch.concentrating:
        extras.append(f"concentrating on {ch.concentrating}")
    if extras:
        line += "\n    " + " | ".join(extras)
    carried = ", ".join(f"{it.name}" + (f" ×{it.qty}" if it.qty > 1 else "") for it in ch.inventory)
    line += f"\n    carrying: {carried}; {ch.gold:g} gp"
    return line


def table_state(c: Campaign) -> str:
    """Snapshot handed to the DM with each new message from the table."""
    lines = ["[TABLE STATE — maintained by the engine]"]
    sc = c.scene
    if sc.location:
        extra = ", ".join(x for x in (sc.time, sc.mood) if x)
        lines.append(f"Scene: {sc.location}" + (f" ({extra})" if extra else ""))
    from . import clock, soundscape
    if clock.on() and sc.location:
        t = clock.now(c)
        outdoors = soundscape.ambience_for(sc.location, sc.description, sc.sound) in soundscape._OUTDOORS
        lines.append(f"Time (kept by the engine): {t['text']}. Weather: {clock.WORDS[c.weather]}." + "".join(" " + r for r in clock.rules(c, outdoors)))
    elsewhere = [p.name for p in c.places if p is not c.here]
    if elsewhere:
        lines.append("Places already visited: " + "; ".join(elsewhere[-12:]))
    lines.append("Party:")
    for ch in c.party:
        lines.append("- " + _char_line(ch, "the player" if ch.kind == "pc" else "companion"))
    def recalls(n) -> str:                           # what is still owed first, then the latest things
        owed = [m for m in n.memories if m.open]
        rest = [m for m in n.memories if not m.open][-2:]
        said = [f"{m.kind} still open: {m.text}" for m in owed[-2:]] + [f"{m.kind}: {m.text}" for m in rest]
        return "; remembers " + " | ".join(said) if said else ""
    met = [f"{n.name} ({n.role or 'NPC'}{', ' + n.attitude if n.attitude else ''}{recalls(n)})" for n in c.npcs if n.met]
    if met:
        lines.append("NPCs met: " + "; ".join(met[-12:]))
    quests = [f"{j.title} [{j.status}]" for j in c.journal if j.kind == "quest"]
    if quests:
        lines.append("Quests: " + "; ".join(quests[-8:]))
    if c.combat:
        cb = c.combat
        cur = cb.current()
        eng = Engine(c)
        order = []
        for cid in cb.order:
            x = cb.combatants[cid]
            a = eng._actor_of(x)
            if x.kind == "monster":
                state = "defeated" if x.status != "ok" else f"{x.hp}/{x.max_hp} HP, AC {x.ac}"
                cond = f", {', '.join(x.conditions)}" if x.conditions else ""
                order.append(f"{x.name} [{x.side}: {state}{cond}]")
            else:
                order.append(f"{x.name} [{a.hp_text()}]")
        lines.append(f"COMBAT — round {cb.round}. Order: " + " → ".join(order))
        if cur:
            a = eng._actor_of(cur)
            whose = "the player's turn: wait for their action" if (a.ch and a.ch.kind == "pc") else \
                "a companion's turn" if a.ch else "run this creature's turn now, then call next_turn"
            lines.append(f"Current turn: {cur.name} ({whose}).")
            where = eng.positions_text()
            if where:
                lines.append(where + " Melee needs 5 ft; the engine moves attackers into reach.")
    else:
        lines.append("Not in combat.")
    return "\n".join(lines)


WHISPERS = (
    "WHISPERS. A line marked [Whisper …] is the player speaking to you privately, out of character. It is "
    "direction for you, the Dungeon Master: it is not something that happens in the story, and no character "
    "hears it. Do what it asks if you reasonably can (call for the roll, start the fight with your tools, have "
    "someone say the line, change the pace, put right a mistake), then carry the story on from where it stands. "
    "Never mention, quote or thank the player for a whisper in the narration, and never have a character react "
    "to it. The dice and the rules still decide what happens: a whisper can ask for a roll, not for its result. "
    "If it is a question for you rather than a direction, answer it in a sentence or two inside [square brackets], "
    "then go on with the story.")
WHISPER_INSTRUCTION = ("[The player has just whispered to you, out of character. Act on it now, inside the story, using "
                       "your tools where it calls for them, and carry on. Do not mention the whisper.]")


_ASIDE = re.compile(r"^\s*\[[^\[\]]{2,}\]\s*$")


def in_story(text: str) -> str:
    """The Dungeon Master's words without his asides to the player (whole lines in square brackets,
    which is how he answers a whispered question): what the characters could actually have heard."""
    return "\n".join(line for line in (text or "").split("\n") if not _ASIDE.match(line)).strip()


def _speaker(c: Campaign, e: LogEntry) -> str:
    if e.role == "whisper":
        return f"[Whisper to you, the Dungeon Master, from {e.name or 'the player'}'s player, out of character: {' '.join(e.text.split())}]"
    if e.role == "player":
        return f"{e.name or 'Player'} (the player): {e.text}"
    if e.role == "companion":
        return f"{e.name} (companion): {e.text}"
    return f"[Table] {e.text}"


def history_messages(c: Campaign, budget_tokens: int, full_results: bool = False) -> list[dict]:
    """Rebuild the chat history from the log, newest first until the budget is spent."""
    entries = [e for e in c.log if e.id > c.summarized_upto]
    msgs: list[dict] = []
    i = 0
    while i < len(entries):
        e = entries[i]
        if e.role in ("player", "companion", "table", "system", "whisper"):
            if (e.role == "system" and e.data.get("hidden_from_dm")) or (e.role == "table" and e.data.get("picture")):
                i += 1                                   # a painting in the log is for the player, not the model
                continue
            text = _speaker(c, e)
            if msgs and msgs[-1]["role"] == "user":
                msgs[-1]["content"] += "\n" + text
            else:
                msgs.append({"role": "user", "content": text})
            i += 1
        elif e.role in ("dm", "tool"):
            rnd = e.data.get("round")
            group = [e]
            j = i + 1
            while rnd is not None and j < len(entries) and entries[j].role in ("dm", "tool") \
                    and entries[j].data.get("round") == rnd:
                group.append(entries[j])
                j += 1
            text = " ".join(g.text for g in group if g.role == "dm").strip()
            calls = [g for g in group if g.role == "tool" and g.data.get("call_id")]
            if calls:
                msgs.append({"role": "assistant", "content": text or "", "tool_calls": [
                    {"id": g.data["call_id"], "type": "function",
                     "function": {"name": g.data.get("tool", ""), "arguments": json.dumps(g.data.get("args", {}))}}
                    for g in calls]})
                for g in calls:   # older results are kept to their headline: the detail mattered only when fresh
                    res = g.data.get("result", "")
                    if not full_results:
                        head = res.split("\n")[0]
                        res = head if len(head) <= 420 else head[:420] + "…"
                    msgs.append({"role": "tool", "tool_call_id": g.data["call_id"], "content": res})
            elif text:
                if msgs and msgs[-1]["role"] == "assistant" and "tool_calls" not in msgs[-1]:
                    msgs[-1]["content"] += "\n\n" + text
                else:
                    msgs.append({"role": "assistant", "content": text})
            i = j
        else:
            i += 1
    if msgs and msgs[0]["role"] != "user":   # chat templates expect the table to speak first
        msgs.insert(0, {"role": "user", "content": "[Table] The session begins."})

    # trim from the front to fit, cutting only at a user message
    def cost(m):
        return est_tokens((m.get("content") or "") + json.dumps(m.get("tool_calls", "")))
    total = sum(cost(m) for m in msgs)
    while total > budget_tokens and len(msgs) > 2:
        total -= cost(msgs.pop(0))
        while msgs and msgs[0]["role"] != "user":
            total -= cost(msgs.pop(0))
    return msgs


def dm_messages(c: Campaign, context_tokens: int, instruction: str = "") -> list[dict]:
    system = dm_system_prompt(c)
    state = table_state(c)
    budget = max(1500, context_tokens - est_tokens(system) - est_tokens(state) - 200)
    msgs = history_messages(c, budget)
    tail = state + (f"\n\n{instruction}" if instruction else "")
    if msgs and msgs[-1]["role"] == "user":
        msgs[-1] = {"role": "user", "content": msgs[-1]["content"] + "\n\n" + tail}
    else:
        msgs.append({"role": "user", "content": tail})
    return [{"role": "system", "content": system}] + msgs


OPENING_INSTRUCTION = (
    "[Session start] Open the adventure. First call set_scene for the opening location, and add the first quest "
    "to the journal if there is one. Then narrate the opening: where the party is, what they sense, and the "
    "situation that demands a response. Introduce at most one NPC. End by asking {player} what they do."
)


# --------------------------------------------------------------------------- companions
def companion_system_prompt(c: Campaign, ch: C.Character) -> str:
    sh = C.sheet(ch)
    p = ch.persona
    first = ch.name.split()[0]
    player = c.player.name if c.player else "the player"
    others = ", ".join(x.name for x in c.party if x.id != ch.id)
    atks = "; ".join(f"{a['name']} ({dice.fmt_mod(a['to_hit'])} to hit, {a['damage']} {a['damage_type']})"
                     for a in sh["attacks"][:4])
    lines = [
        f"You are playing {ch.name}, a level {ch.level} {ch.race_label} {ch.class_name}, in a tabletop role-playing "
        f"game. You are one of the adventurers in the party — not the narrator and not the Dungeon Master.",
        f"Personality: {p.personality or 'steady, curious, loyal to friends'}",
        f"How you talk: {p.speech or 'plainly and to the point'}",
    ]
    if C.identity(p):
        lines.append(f"About you: {C.identity(p)}.")
    mine = c.player.persona if c.player else None
    if mine is not None and C.pronoun_key(mine):
        lines.append(f"{player.split()[0]}: {C.PRONOUNS[C.pronoun_key(mine)]}.")
    if p.backstory:
        lines.append(f"Backstory: {p.backstory}")
    if p.bond:
        lines.append(f"Your tie to {player}: {p.bond}")
    if p.flaw:
        lines.append(f"Flaw: {p.flaw}")
    lines.append(f"Travelling with: {others}. {player} is the human player and leads the party.")
    lines.append(f"Your sheet — HP {ch.hp}/{ch.max_hp}, AC {sh['ac']}. Attacks: {atks}.")
    if sh["spells"]:
        sc = sh["spellcasting"]
        slots = ", ".join(f"L{s['level']}: {s['max'] - s['used']}/{s['max']}" for s in (sc["slots"] if sc else []))
        lines.append("Spells: " + ", ".join(s["name"] for s in sh["spells"]) + (f". Slots left: {slots}." if slots else "."))
    res = [f"{k} ({v['max'] - v.get('used', 0)} left)" for k, v in ch.resources.items()]
    if res:
        lines.append("Limited features: " + ", ".join(res) + ".")
    good = sorted((s for s in sh["skills"] if s["proficient"]), key=lambda s: -s["bonus"])[:5]
    lines.append("Best skills: " + ", ".join(s["name"] for s in good) + ".")
    lines.append(
        f"\nHow to answer:\n"
        f"- Answer only as {first}: what you say (in double quotes) and what you do, in the first person, 1-3 sentences.\n"
        f"- Never narrate results, roll dice, describe the world or speak for anyone else. The DM decides what happens.\n"
        f"- In a fight, commit to ONE concrete action with a weapon or spell you actually have, and name your target.\n"
        f"- Have opinions and a voice of your own, but leave the big decisions to {player}.")
    return "\n".join(lines)


def recent_transcript(c: Campaign, limit: int = 10, max_chars: int = 3500) -> str:
    rows = []
    for e in c.log[-60:]:
        if e.role == "dm" and in_story(e.text):
            rows.append(f"DM: {in_story(e.text)}")
        elif e.role in ("player", "companion"):
            rows.append(f"{e.name}: {e.text}")
        elif e.role == "tool" and e.data.get("card") and e.data["card"].get("kind") in ("attack", "damage", "heal", "save", "check"):
            first = (e.data.get("result") or "").split("\n")[0]
            if first and not first.startswith("ERROR"):
                rows.append(f"(dice) {first[:260]}")
    text = "\n".join(rows[-limit:])
    return text[-max_chars:]


def companion_situation(c: Campaign, ch: C.Character, mode: str) -> str:
    first = ch.name.split()[0]
    parts = [recent_transcript(c)]
    if c.combat:
        eng = Engine(c)
        foes, friends = [], []
        for cid in c.combat.order:
            x = c.combat.combatants[cid]
            a: Actor = eng._actor_of(x)
            if x.kind == "monster" and x.side == "enemy":
                if x.status == "ok":
                    foes.append(f"{x.name} ({a.health_word()})")
            elif a.ch and a.ch.id != ch.id:
                friends.append(f"{x.name} ({a.health_word()}, {a.hp}/{a.max_hp} HP)")
        parts.append(f"[Combat, round {c.combat.round}. Enemies standing: {', '.join(foes) or 'none'}. "
                     f"Allies: {', '.join(friends) or 'none'}. You have {ch.hp}/{ch.max_hp} HP.]")
    if mode == "turn":
        parts.append(f"[It is your turn in the fight, {first}. What do you do?]")
    elif mode == "act":
        parts.append(f"[{first}, take the initiative now: say what you do next.]")
    elif mode == "addressed":
        parts.append(f"[{first}, you were just spoken to or about. Answer in character.]")
    elif mode.startswith("talk_"):                    # companions talking among themselves in a quiet moment
        kind, _, other = mode.partition(":")
        pc = c.player.name if c.player else "the party's leader"
        parts.append({
            "talk_open": f"[A quiet moment. {first}, start a short conversation with {other}: ask them something personal, tease them, "
                         "or bring up your own past or what just happened. One or two sentences, spoken aloud, addressing them by name. Speech only, no actions.]",
            "talk_reply": f"[{other} has just spoken to you. {first}, answer them in character, in one or two sentences. You may turn it back on them. Speech only.]",
            "talk_close": f"[{first}, end this exchange with {other} in one short line, or draw {pc} into it with a question. Speech only.]",
        }[kind])
    else:
        parts.append(f"[{first}, react briefly to what just happened — a remark, a worry, a joke or a suggestion. "
                     "If you have nothing worth saying, answer with just: ...]")
    return "\n\n".join(p for p in parts if p)


# --------------------------------------------------------------------------- world generation
SEEDS = {
    "place": [
        "a salt-marsh town that floods twice a day", "a caravan city at the edge of a glass desert",
        "a mining village under a mountain that hums at night", "an archipelago of drifting sky-islands",
        "a river port built inside the ribs of a dead titan", "a snowbound abbey with too many bells",
        "a frontier fort the kingdom forgot it owns", "an underground market that moves every new moon",
        "a vineyard valley where it has been autumn for nine years", "a lighthouse town on a sea with no far shore",
        "a forest whose paths rearrange themselves", "a walled city under quarantine",
    ],
    "trouble": [
        "people are vanishing and coming back subtly wrong", "the dead have stopped staying buried",
        "a sealed vault has been opened from the inside", "a festival is being used to cover a ritual",
        "a debt is being collected by something that isn't human", "the local protector has turned on the people it guarded",
        "two rival guilds are a day away from open war", "a map is being sold that leads somewhere that shouldn't exist",
        "the wells have gone dry and something is drinking them", "an heir has surfaced with a claim nobody can disprove",
        "children all share the same nightmare", "a storm has been parked overhead for a month",
    ],
    "twist": [
        "the person who hires the party is behind it", "the monster is a prisoner, not the jailer",
        "the villain is trying to prevent something worse", "a trusted ally has been replaced",
        "the treasure is the thing keeping everyone alive", "it has all happened before, and someone remembers",
        "the party's own past is the reason they were chosen", "two villains are working against each other",
    ],
    "tone": ["heroic and hopeful", "grim but with gallows humour", "mysterious and eerie", "swashbuckling and fast",
             "cosy with sharp teeth", "tense and paranoid"],
}


def surprise_seed(rng: random.Random) -> str:
    return (f"Setting: {rng.choice(SEEDS['place'])}. Trouble: {rng.choice(SEEDS['trouble'])}. "
            f"Twist: {rng.choice(SEEDS['twist'])}. Tone: {rng.choice(SEEDS['tone'])}.")


def monster_menu(level: int, rng: random.Random, n: int = 70) -> str:
    srd = get_srd()
    cap = max(1, level + 2)
    pool = [m for m in srd.monsters if m["cr"] <= cap and m["type"] != "beast" or m["cr"] <= min(cap, 1) and m["hp"] > 3]
    rng.shuffle(pool)
    pool = sorted(pool[:n], key=lambda m: (m["cr"], m["name"]))
    return ", ".join(f"{m['name']} (CR {m['cr']})" for m in pool)


CAMPAIGN_SCHEMA = """{
  "title": "evocative title",
  "pitch": "two sentences the player reads before play — intriguing, no spoilers",
  "setting": "one paragraph: the place, its mood, daily life, what people fear",
  "tone": "a few words",
  "hook": "why this party is pulled in right now",
  "opening": {"location": "name of the first scene", "description": "what the party sees, hears and smells", "situation": "what is happening this minute that demands a response"},
  "truth": "DM-only: what is really going on",
  "villain": {"name": "", "what": "who or what they are", "wants": "", "methods": "", "weakness": ""},
  "acts": [{"title": "", "goal": "what the party is trying to do", "beats": ["3-4 short scene ideas"], "twist": ""}],
  "locations": [{"name": "", "description": "", "danger": ""}],
  "npcs": [{"name": "", "role": "", "description": "looks and manner", "personality": "", "voice": "how they sound: age, pitch, pace, accent", "attitude": "friendly | neutral | wary | hostile", "secret": ""}],
  "encounters": [{"where": "", "monsters": "SRD creatures with counts, e.g. '3 goblins and 1 worg'", "note": "what makes it interesting"}],
  "rewards": ["treasure, favours or magic items the party can earn"],
  "first_quest": {"title": "", "text": "one sentence"},
  "companions": [{"name": "", "personality": "", "speech": "how they talk, with a verbal habit", "voice": "how they sound", "appearance": "", "backstory": "two sentences", "bond": "their tie to the player's character", "flaw": ""}]
}"""


def campaign_messages(request: str, tone: str, party: list[C.Character], rng: random.Random) -> list[dict]:
    player = next((p for p in party if p.kind == "pc"), None)
    comps = [p for p in party if p.kind == "companion"]
    level = max((p.level for p in party), default=1)
    plines = []
    if player:
        pp = player.persona
        plines.append(f"Player character: {player.name}, level {player.level} {player.race_label} {player.class_name}, "
                      f"background {player.background}, {player.alignment}."
                      + (f" ({C.identity(pp)}.)" if C.identity(pp) else "")
                      + (f" Appearance: {pp.appearance}" if pp.appearance else "")
                      + (f" Backstory: {pp.backstory}" if pp.backstory else "")
                      + (f" Personality: {pp.personality}" if pp.personality else ""))
    for i, ch in enumerate(comps, 1):
        plines.append(f"Companion {i}: {ch.name}, {ch.race_label} {ch.class_name} "
                      f"({ch.alignment}, {ch.background}"
                      + (f"; {C.identity(ch.persona)}" if C.identity(ch.persona) else "") + ").")
    system = (
        "You are a veteran tabletop RPG adventure designer. You write tight, playable material for a Dungeon Master: "
        "specific names, sensory details, motives, secrets and choices — never vague filler. "
        "Everything must be original: do not use settings, characters or names from published games, books or films. "
        "You answer with a single JSON object and nothing else.")
    user = (
        f"Design a short campaign (three acts, a few sessions) for a party of {len(party)} at level {level}, "
        f"using the 5e SRD rules.\n\n"
        f"What the player asked for: {request}\n"
        + (f"Tone: {tone}\n" if tone else "")
        + "\nThe party:\n" + "\n".join(plines) + "\n\n"
        f"Creatures you may use in encounters (SRD stat blocks exist for these): {monster_menu(level, rng)}.\n\n"
        f"Write exactly 3 acts, 4-5 locations, 4-6 NPCs, 4-6 encounters"
        + (f", and exactly {len(comps)} companions — one persona for each companion listed above, in the same order, "
           f"keeping their names. Give each a distinct voice and a reason to care about {player.name if player else 'the hero'}."
           if comps else ', and "companions": [].')
        + "\n\nAnswer with JSON in exactly this shape:\n" + CAMPAIGN_SCHEMA)
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


SUMMARY_SYSTEM = (
    "You keep the running memory for a tabletop RPG campaign. Merge the old summary with the new events into one "
    "updated summary for the Dungeon Master: what happened, decisions the party made, promises, NPC attitudes, "
    "clues found, unresolved threads, notable loot. Past tense, plain prose, at most 300 words. Keep names exact.")


def summary_messages(old_summary: str, entries: list[LogEntry]) -> list[dict]:
    rows = []
    for e in entries:
        if e.role == "dm" and in_story(e.text):
            rows.append(f"DM: {in_story(e.text)}")
        elif e.role in ("player", "companion"):
            rows.append(f"{e.name}: {e.text}")
        elif e.role == "tool":
            first = (e.data.get("result") or "").split("\n")[0]
            if first and not first.startswith("ERROR") and e.data.get("tool") not in ("lookup",):
                rows.append(f"(engine) {first[:220]}")
    user = (f"Summary so far:\n{old_summary or '(nothing yet)'}\n\nNew events:\n" + "\n".join(rows)
            + "\n\nWrite the updated summary.")
    return [{"role": "system", "content": SUMMARY_SYSTEM}, {"role": "user", "content": user}]
