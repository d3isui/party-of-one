"""'Previously...': a short retelling of the story so far, for when an adventure is picked up again.

The facts come from what the game has recorded (places and what happened there, the journal, the
people met), so the recap can't invent anything. The Dungeon Master's model, when there is one,
only puts those facts into a storyteller's words; without it the plain version is used.
"""
from __future__ import annotations

import time

from ..llm.client import LLMClient, LLMError
from .state import Campaign

GAP = 20 * 60               # seconds away from the table before a recap is offered
WORDS = 110


def due(c: Campaign, now: float | None = None) -> bool:
    """Has the player been away long enough, with enough story behind them and none of it recapped yet?"""
    told = [e for e in c.log if e.role in ("dm", "player")]
    if not c.started or len(told) < 6:
        return False
    return (now or time.time()) - c.log[-1].ts > GAP and c.recap_upto != c.log[-1].id


def facts(c: Campaign) -> list[str]:
    """What is known, as plain statements, oldest first."""
    out = [f"The adventure is called {c.title}." if c.title else ""]
    names = [ch.name for ch in c.party]
    hero = c.player.name if c.player else (names[0] if names else "the hero")
    others = [n for n in names if n != hero]
    out.append(f"The player's character is {hero}" + (f", travelling with {', '.join(others)}." if others else "."))
    if c.summary:
        out.append(f"Earlier: {c.summary.strip()[:700]}")
    for p in c.places[-4:]:
        happened = "; ".join(e.text.rstrip(".") for e in p.events[-3:])
        if happened:
            out.append(f"At {p.name}: {happened}.")
    met = [n for n in c.npcs if n.met][-4:]
    if met:
        out.append("People met: " + "; ".join(f"{n.name} ({n.role})" if n.role else n.name for n in met) + ".")
    quests = [j.title for j in c.journal if j.kind == "quest" and j.status == "active"][:4]
    if quests:
        out.append("Still to do: " + "; ".join(quests) + ".")
    clues = [j.title for j in c.journal if j.kind == "clue"][-2:]
    if clues:
        out.append("Clues in hand: " + "; ".join(clues) + ".")
    if c.scene.location:
        out.append(f"Right now the party is at {c.scene.location}" + (", in the middle of a fight." if c.combat else "."))
    return [x for x in out if x]


def plain(c: Campaign) -> str:
    """The recap without a storyteller: the facts, in order, as sentences."""
    rows = facts(c)
    body = " ".join(r for r in rows[2:] if not r.startswith(("Earlier:", "People met:")))
    return (f"Previously, in {c.title}: " if c.title else "Previously: ") + (body or rows[-1])


async def tell(c: Campaign, dm: LLMClient | None) -> str:
    """The recap, in a storyteller's words where a model is there to write them."""
    text = ""
    if dm is not None:
        ask = ("Write the 'Previously...' recap that opens a new session of this fantasy adventure. Use only the facts below; "
               f"invent nothing. Address the player as 'you'. Past tense, vivid, {WORDS} words at most, one paragraph, no headings, "
               "no list. End on where they are now and what is unresolved.\n\nFACTS\n- " + "\n- ".join(facts(c)))
        try:
            text = (await dm.complete([{"role": "user", "content": ask}], temperature=0.6, max_tokens=320,
                                      meta={"purpose": "recap", "campaign": c})).strip().strip('"')
        except LLMError:
            text = ""
        if len(text.split()) > WORDS * 2 or len(text.split()) < 12:
            text = ""
    text = " ".join((text or plain(c)).split())
    c.recap, c.recap_upto = text, c.log[-1].id if c.log else 0
    return text
