"""The table: runs a turn of play by passing control between the player, the AI
Dungeon Master, the AI companions and the rules engine."""
from __future__ import annotations

import json
import random
import re
from typing import Any, Awaitable, Callable

from .. import oplog
from ..config import Settings, make_client
from ..llm.client import Final, LLMError
from ..rules import character as C
from . import clock, prompts
from .art import ArtDirector
from .engine import Engine, Result, fail
from .state import Campaign, LogEntry, save_campaign, snapshot
from .tools import execute, tool_schemas

Emit = Callable[[dict], Awaitable[None]]

MAX_STEPS = 10      # model round-trips inside one DM turn
MAX_AUTO = 14       # consecutive non-player turns the table will run on its own
BANTER_CHANCE = {"quiet": 0.0, "normal": 0.3, "lively": 0.65}
TALK_ON = {"quiet": 0.3, "normal": 0.5, "lively": 0.8}          # how often a third line follows the first two
TALK_ARRIVING = {"quiet": 0.0, "normal": 0.3, "lively": 0.6}     # how often arriving somewhere new sets them talking


def tidy(text: str) -> str:
    text = text.replace("\r", "").strip()
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text


class Table:
    def __init__(self, campaign: Campaign, settings: Settings, emit: Emit, rng: random.Random | None = None,
                 dm_client=None, companion_client=None):
        self.c = campaign
        self.s = settings
        self.emit = emit
        self.rng = rng or random.Random()
        self.engine = Engine(campaign, self.rng)
        self.dm = dm_client or make_client(settings, "dm")
        self.comp = companion_client or make_client(settings, "companion")
        self.round_id = max((e.data.get("round", 0) for e in campaign.log if e.role in ("dm", "tool")), default=0)
        self._stream = 0
        self.art = ArtDirector(campaign, settings, emit) if settings.art_enabled else None

    async def _paint(self):
        """Between turns: paint whatever is new (the scene, a map, faces)."""
        if self.art and self.s.art_auto:
            if await self.art.paint_pending():
                save_campaign(self.c)

    async def paint(self, target: str, note: str = ""):
        """Paint (or repaint) one thing on request."""
        if not self.art:
            raise ValueError("Art is switched off in Settings.")
        await self.art.paint([target], 1, note)
        save_campaign(self.c)
        await self._state()

    # ------------------------------------------------------------------ plumbing
    async def _entry(self, role: str, text: str = "", name: str = "", data: dict | None = None) -> LogEntry:
        entry = self.c.add_log(role, text, name, data)
        await self.emit({"type": "entry", "entry": entry.model_dump()})
        return entry

    async def _state(self):
        await self.emit({"type": "state", "state": self.c.public_state()})

    async def _status(self, text: str):
        await self.emit({"type": "status", "text": text})

    async def _engine_note(self, result: Result, label: str = ""):
        """Something the engine did on its own (not at the DM's request)."""
        await self._entry("table", (label + " " if label else "") + result.text.split("\n")[0],
                          data={"card": result.card} if result.card else {})
        await self._state()

    # ------------------------------------------------------------------ the Dungeon Master
    async def run_dm(self, instruction: str = "") -> bool:
        """One DM turn: the model narrates and calls tools until it has nothing left to resolve."""
        # a model that thinks first needs room for it: taken off the story it is shown, added to its reply
        messages = prompts.dm_messages(self.c, self.s.context_tokens - getattr(self.dm, "think_room", 0), instruction)
        spoke, mused = False, False

        async def musing(chars: int):
            nonlocal mused
            if not mused:
                mused = True
                await self._status("The Dungeon Master is thinking it through…")

        last_failed: tuple | None = None
        for step in range(MAX_STEPS):
            tools = tool_schemas(self.engine) if step < MAX_STEPS - 1 else None
            self.round_id += 1
            rnd = self.round_id
            self._stream += 1
            sid = self._stream
            await self._status("The Dungeon Master is thinking…" if not spoke else "…")
            text, final, mused = "", Final(), False
            async for kind, val in self.dm.stream_chat(
                    messages, tools, max_tokens=self.s.max_reply_tokens,
                    meta={"purpose": "dm", "campaign": self.c}, on_think=musing):
                if kind == "text":
                    text += val
                    await self.emit({"type": "delta", "stream": sid, "role": "dm", "name": "DM", "text": val})
                else:
                    final = val
            text = tidy(final.content if final.recalled else text)       # recalled: what streamed first was thinking
            entry = None
            if text:
                spoke = True
                entry = self.c.add_log("dm", text, "DM", {"round": rnd})
            await self.emit({"type": "stream_end", "stream": sid, "entry": entry.model_dump() if entry else None})
            if not final.tool_calls:
                break
            messages.append({"role": "assistant", "content": text or "", "tool_calls": [
                {"id": tc.id, "type": "function",
                 "function": {"name": tc.name, "arguments": json.dumps(tc.arguments)}} for tc in final.tool_calls]})
            for tc in final.tool_calls:
                if tc.error:
                    result = fail(f"{tc.name}: {tc.error}. Send the arguments as a JSON object.")
                else:
                    result = execute(self.engine, tc.name, tc.arguments)
                oplog.record("rules", f"{tc.name}({', '.join(f'{k}={v!r}' for k, v in list(tc.arguments.items())[:6])[:200]}) → "
                             + result.text.split(chr(10))[0][:240], level="info" if result.ok else "warn")
                sig = (tc.name, repr(sorted(tc.arguments.items(), key=lambda kv: kv[0])))
                if not result.ok and sig == last_failed:
                    result.text += " (Same call failed twice: do not repeat it. Narrate without it or use another tool.)"
                last_failed = None if result.ok else sig
                await self._entry("tool", data={
                    "round": rnd, "call_id": tc.id, "tool": tc.name, "args": tc.arguments,
                    "result": result.text, "ok": result.ok, "card": result.card if result.ok else None})
                messages.append({"role": "tool", "tool_call_id": tc.id, "content": result.text})
            await self._state()
            save_campaign(self.c)
        if not spoke:
            why = ("The Dungeon Master thought the turn through and ran out of room before saying anything. Press Resend. "
                   + ("If it keeps happening, switch off thinking under Settings."
                      if getattr(self.dm, "think", False) else
                      "This model thinks even when asked not to: if it keeps happening, raise Longest reply under Settings or try another model.")
                   if final.thought and not final.tool_calls else
                   "The Dungeon Master said nothing. Try rephrasing, or press Retry.")
            await self._entry("system", why, data={"hidden_from_dm": True})
        save_campaign(self.c)
        return spoke

    # ------------------------------------------------------------------ companions
    async def companion_speaks(self, ch: C.Character, mode: str) -> LogEntry | None:
        if ch.dead or ch.hp <= 0:
            return None
        self._stream += 1
        sid = self._stream
        await self._status(f"{ch.name.split()[0]} is deciding…")
        messages = [
            {"role": "system", "content": prompts.companion_system_prompt(self.c, ch)},
            {"role": "user", "content": prompts.companion_situation(self.c, ch, mode)},
        ]
        text = ""
        try:
            async for kind, val in self.comp.stream_chat(
                    messages, None, max_tokens=220, think=False,
                    meta={"purpose": "companion", "campaign": self.c, "character": ch, "mode": mode}):
                if kind == "text":
                    text += val
                    await self.emit({"type": "delta", "stream": sid, "role": "companion", "name": ch.name, "text": val})
                elif val.recalled:
                    text = val.content
        except LLMError:
            await self.emit({"type": "stream_end", "stream": sid, "entry": None})
            if mode == "turn":
                text = "I hold my ground and defend myself."
            else:
                return None
        text = tidy(text)
        text = re.sub(rf"^\**{re.escape(ch.name.split()[0])}[^:\n]{{0,30}}:\**\s*", "", text)   # drop a "Name:" prefix
        if len(text) > 600:
            text = text[:600].rsplit(" ", 1)[0] + "…"
        if not text or re.fullmatch(r"[.…\s\"']*", text):
            await self.emit({"type": "stream_end", "stream": sid, "entry": None})
            if mode != "turn":
                return None
            text = "I hold my ground and defend myself."
        entry = self.c.add_log("companion", text, ch.name, {"character": ch.id, "mode": mode})
        await self.emit({"type": "stream_end", "stream": sid, "entry": entry.model_dump()})
        return entry

    def _addressed(self, text: str) -> list[C.Character]:
        low = text.lower()
        out = []
        for ch in self.c.companions:
            first = ch.name.split()[0].lower()
            if re.search(rf"\b{re.escape(first)}\b", low):
                out.append(ch)
        return out[:2]

    async def _banter(self):
        comps = [ch for ch in self.c.companions if not ch.dead and ch.hp > 0]
        if not comps or self.c.combat:
            return
        if self.rng.random() >= BANTER_CHANCE.get(self.c.chattiness, 0.3):
            return
        pool = [ch for ch in comps if ch.id != self.c.last_banter] or comps
        ch = self.rng.choice(pool)
        entry = await self.companion_speaks(ch, "react")
        if entry:
            self.c.last_banter = ch.id

    async def banter(self, why: str = "", asked: bool = False) -> bool:
        """Companions talk among themselves: at camp, on arriving somewhere, or when the player asks them to.
        Two of them trade a line each and one may have the last word. Returns True if anything was said."""
        comps = [ch for ch in self.c.companions if not ch.dead and ch.hp > 0]
        if self.c.combat or not comps or (not asked and self.c.chattiness == "quiet"):
            return False
        if len(comps) == 1:
            return bool(await self.companion_speaks(comps[0], "react"))
        a, b = self.rng.sample(comps, 2)
        if a.id == self.c.last_banter:
            a, b = b, a
        if not await self.companion_speaks(a, f"talk_open:{b.name}"):
            return False
        self.c.last_banter = a.id
        if await self.companion_speaks(b, f"talk_reply:{a.name}") and self.rng.random() < TALK_ON.get(self.c.chattiness, 0.5):
            await self.companion_speaks(a, f"talk_close:{b.name}")
        return True

    async def party_talk(self, why: str = ""):
        """The player's 'let them talk', or the pause after a rest."""
        snapshot(self.c)
        if not await self.banter(why, asked=why != "rest"):
            await self.emit({"type": "notice", "text": "Nobody has anything to say just now." if not self.c.combat
                             else "Nobody chats in the middle of a fight."})
        save_campaign(self.c)
        await self._state()

    # ------------------------------------------------------------------ combat flow
    async def drive(self):
        """Keep the fight moving until it is the human player's turn (or the fight ends)."""
        for _ in range(MAX_AUTO):
            cb = self.c.combat
            if not cb:
                return
            foes_up = any(x.kind == "monster" and x.side == "enemy" and x.status == "ok" and x.hp > 0
                          for x in cb.combatants.values())
            party_up = any(not p.dead and p.hp > 0 for p in self.c.party)
            if not foes_up:
                await self._engine_note(self.engine.end_combat("victory"))
                await self.run_dm("[The last enemy is down and the engine has closed the fight. "
                                  "Narrate the aftermath in a few sentences and ask what the party does.]")
                return
            if not party_up:
                return
            cur = cb.current()
            actor = self.engine._actor_of(cur)
            token = (cb.round, cb.turn, cur.id)
            if actor.ch and actor.ch.kind == "pc":
                return
            if actor.ch:
                await self.companion_speaks(actor.ch, "turn")
                await self.run_dm()
            else:
                await self.run_dm(f"[It is {cur.name}'s turn. Resolve its turn now with tools, narrate it briefly, "
                                  "then call next_turn.]")
            cb = self.c.combat
            if cb and cb.current() and (cb.round, cb.turn, cb.current().id) == token:
                await self._engine_note(self.engine.next_turn())   # the DM forgot to pass the turn
        save_campaign(self.c)

    # ------------------------------------------------------------------ entry points
    async def start(self):
        player = self.c.player
        self.c.started = True
        await self.run_dm(prompts.OPENING_INSTRUCTION.format(player=player.name if player else "the player"))
        await self._state()
        await self._paint()

    async def player_turn(self, text: str):
        snapshot(self.c)
        player = self.c.player
        await self._entry("player", text.strip(), player.name if player else "Player")
        if not self.c.combat:
            for ch in self._addressed(text):
                await self.companion_speaks(ch, "addressed")
        was = self.c.scene.location
        if not self.c.combat:
            clock.advance(self.c, clock.STEP)          # (does nothing unless time is being tracked)
        await self.run_dm()
        await self.drive()
        if not self.c.combat:
            arrived = bool(was) and self.c.scene.location != was
            if not (arrived and self.rng.random() < TALK_ARRIVING.get(self.c.chattiness, 0.3) and await self.banter("arrived")):
                await self._banter()
        await self.maybe_summarize()
        save_campaign(self.c)
        await self._state()
        await self._paint()

    async def whisper(self, text: str):
        """A word in the Dungeon Master's ear, from the player and out of character. The Dungeon Master acts
        on it at once. Nobody in the story hears it: companions aren't shown it, no time passes for it, and
        it never reaches the recap or the chronicle."""
        snapshot(self.c)
        player = self.c.player
        await self._entry("whisper", text.strip(), player.name if player else "Player")
        oplog.record("whisper", f"Whispered to the Dungeon Master: {text.strip()[:300]}")
        await self.run_dm(prompts.WHISPER_INSTRUCTION)
        await self.drive()                              # if that started a fight, run it to the player's turn
        await self.maybe_summarize()
        save_campaign(self.c)
        await self._state()
        await self._paint()

    async def companion_act(self, cid: str):
        ch = self.c.character(cid)
        if not ch or ch.kind != "companion":
            raise ValueError("No such companion.")
        snapshot(self.c)
        entry = await self.companion_speaks(ch, "act")
        if entry:
            await self.run_dm()
            await self.drive()
        save_campaign(self.c)
        await self._state()
        await self._paint()

    async def end_turn(self):
        """The player ends their turn by hand (or skips a stuck one)."""
        if not self.c.combat:
            return
        await self._engine_note(self.engine.next_turn())
        await self.drive()
        save_campaign(self.c)
        await self._state()
        await self._paint()

    async def continue_story(self):
        """Ask the DM to carry on without new input from the player."""
        snapshot(self.c)
        await self.run_dm("[The party waits to see what happens next. Move the scene forward.]")
        await self.drive()
        save_campaign(self.c)
        await self._state()
        await self._paint()

    # ------------------------------------------------------------------ memory
    async def maybe_summarize(self):
        entries = [e for e in self.c.log if e.id > self.c.summarized_upto]
        size = sum(prompts.est_tokens(e.text + str(e.data.get("result", ""))) for e in entries)
        system = prompts.est_tokens(prompts.dm_system_prompt(self.c))
        room = max(2000, self.s.context_tokens - system - 800)
        if size < room * 0.75 or len(entries) < 12:
            return
        # fold the oldest half into the summary, cutting at a player message
        target = size // 2
        acc, cut = 0, None
        for i, e in enumerate(entries):
            acc += prompts.est_tokens(e.text + str(e.data.get("result", "")))
            if acc >= target and e.role == "player":
                cut = i
                break
        if not cut:
            return
        old = entries[:cut]
        await self._status("Updating the campaign memory…")
        try:
            text = await self.dm.complete(prompts.summary_messages(self.c.summary, old), temperature=0.3,
                                          max_tokens=600, meta={"purpose": "summary", "campaign": self.c})
        except LLMError:
            return
        if text.strip():
            self.c.summary = text.strip()
            self.c.summarized_upto = old[-1].id
