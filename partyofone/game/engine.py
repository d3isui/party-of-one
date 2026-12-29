"""The rules referee: every dice roll and every change to hit points goes through here.

The language model never decides a mechanical outcome. It calls a tool, the
engine resolves it against the character sheets and stat blocks, and the model
narrates the result it is handed back.
"""
from __future__ import annotations

import difflib
import random
import re
from dataclasses import dataclass, field
from typing import Any

from ..rules import character as C
from ..rules import dice
from ..rules.character import Character
from ..srd import brief, get_srd, norm, tables as T
from . import clock, places, soundscape
from .state import Campaign, Combat, Combatant, JournalEntry, Memory, NPC

AUTO_FAIL_STR_DEX = {"paralyzed", "stunned", "unconscious", "petrified"}


@dataclass
class Result:
    ok: bool
    text: str                         # what the DM model reads
    card: dict | None = None          # what the player sees in the log
    changed: bool = False             # did visible state change?
    extra: dict[str, Any] = field(default_factory=dict)


def fail(text: str) -> Result:
    return Result(False, "ERROR: " + text)


def card(kind: str, title: str, lines: list[str] | None = None, outcome: str = "",
         big: Any = None, who: str = "") -> dict:
    return {"kind": kind, "title": title, "lines": lines or [], "outcome": outcome, "big": big, "who": who}


class Actor:
    """One creature at the table: a party member or a monster in the current fight."""

    def __init__(self, ch: Character | None = None, cb: Combatant | None = None):
        self.ch, self.cb = ch, cb

    @property
    def is_pc(self) -> bool:
        return self.ch is not None

    @property
    def name(self) -> str:
        return self.ch.name if self.ch else self.cb.name

    @property
    def side(self) -> str:
        return "party" if self.ch else self.cb.side

    @property
    def hp(self) -> int:
        return self.ch.hp if self.ch else self.cb.hp

    @hp.setter
    def hp(self, v: int):
        if self.ch:
            self.ch.hp = v
        else:
            self.cb.hp = v

    @property
    def max_hp(self) -> int:
        return self.ch.max_hp if self.ch else self.cb.max_hp

    @property
    def temp_hp(self) -> int:
        return self.ch.temp_hp if self.ch else self.cb.temp_hp

    @temp_hp.setter
    def temp_hp(self, v: int):
        if self.ch:
            self.ch.temp_hp = v
        else:
            self.cb.temp_hp = v

    @property
    def ac(self) -> int:
        return C.armor_class(self.ch)[0] if self.ch else self.cb.ac

    @property
    def conditions(self) -> list[str]:
        return self.ch.conditions if self.ch else self.cb.conditions

    @property
    def dead(self) -> bool:
        return self.ch.dead if self.ch else self.cb.status == "dead"

    @property
    def alive(self) -> bool:
        if self.ch:
            return not self.ch.dead and self.ch.hp > 0
        return self.cb.status == "ok" and self.cb.hp > 0

    def ability_mod(self, a: str) -> int:
        if self.ch:
            return C.mod(self.ch.abilities[a])
        return C.mod(self.cb.stat.get("abilities", {}).get(a, 10))

    def save_bonus(self, a: str) -> int:
        if self.ch:
            return C.save_bonus(self.ch, a)
        saves = self.cb.stat.get("saves", {})
        return saves[a] if a in saves else self.ability_mod(a)

    def check(self, name: str) -> tuple[int, str] | None:
        if self.ch:
            return C.check_bonus(self.ch, name)
        r = C.resolve_check(name)
        if not r:
            return None
        kind, key = r
        if kind == "skill":
            skills = self.cb.stat.get("skills", {})
            bonus = skills[key] if key in skills else self.ability_mod(T.SKILLS[key])
            return bonus, C.skill_label(key)
        return self.ability_mod(key), T.ABILITY_NAMES[key]

    def traits(self, kind: str) -> list[str]:
        if self.ch:
            return self.ch.resist if kind == "resist" else []
        return self.cb.stat.get(kind, [])

    def health_word(self) -> str:
        if self.dead:
            return "dead"
        if self.hp <= 0:
            return "down"
        frac = self.hp / max(1, self.max_hp)
        return "unhurt" if frac >= 1 else "lightly wounded" if frac > 0.6 else "bloodied" if frac > 0.25 else "near death"

    def hp_text(self) -> str:
        t = f" (+{self.temp_hp} temp)" if self.temp_hp else ""
        return f"{max(0, self.hp)}/{self.max_hp} HP{t}"


class Engine:
    def __init__(self, campaign: Campaign, rng: random.Random | None = None):
        self.c = campaign
        self.rng = rng or random.Random()
        self.srd = get_srd()

    # ------------------------------------------------------------------ finding creatures
    def party_actors(self) -> list[Actor]:
        return [Actor(ch=c) for c in self.c.party]

    def monster_actors(self, alive_only: bool = False) -> list[Actor]:
        if not self.c.combat:
            return []
        out = [Actor(cb=cb) for cb in self.c.combat.combatants.values() if cb.kind == "monster"]
        return [a for a in out if a.alive] if alive_only else out

    def names_here(self) -> list[str]:
        return [a.name for a in self.party_actors()] + [a.name for a in self.monster_actors()]

    def find(self, name: str) -> Actor:
        """Resolve a name the model or the player typed to a creature at the table."""
        raw = str(name or "").strip()
        n = norm(raw)
        if not n:
            raise LookupError("No creature name given. " + self._valid_names())
        try:
            return self._find(n)
        except LookupError:
            for lead in ("the ", "a ", "an "):   # "the goblin" -> "goblin"
                if n.startswith(lead) and n[len(lead):]:
                    try:
                        return self._find(n[len(lead):])
                    except LookupError:
                        break
        raise LookupError(f"No creature called '{raw}' is here. " + self._valid_names())

    def _find(self, n: str) -> Actor:
        party = self.party_actors()
        monsters = self.monster_actors()
        if n in ("player", "pc", "player character", "hero", "you") and self.c.player:
            return Actor(ch=self.c.player)
        for a in party:
            if n in (norm(a.name), norm(a.ch.id), norm(a.name.split()[0])):
                return a
        for a in monsters:
            if n in (norm(a.name), norm(a.cb.id)):
                return a
        # "goblin" when there are several: the first one still standing
        same_type = [a for a in monsters
                     if norm(a.cb.stat.get("name", "")) == n or norm(re.sub(r"\s+\d+$", "", a.name)) == n
                     or C.norm(a.cb.stat.get("name", "")).rstrip("s") == n.rstrip("s")]
        if same_type:
            return next((a for a in same_type if a.alive), same_type[0])
        pool = {norm(a.name): a for a in party + monsters}
        for key, a in pool.items():
            if key.startswith(n) or n.startswith(key):
                return a
        close = difflib.get_close_matches(n, list(pool), n=1, cutoff=0.72)
        if close:
            return pool[close[0]]
        raise LookupError(n)

    def _valid_names(self) -> str:
        return "Valid names: " + ", ".join(self.names_here()) + "."

    def _targets(self, names) -> list[Actor]:
        if isinstance(names, str):
            names = [names]
        out: list[Actor] = []
        for nm in names or []:
            key = norm(str(nm))
            if key in ("party", "the party", "everyone", "all", "whole party", "group"):
                out += [a for a in self.party_actors() if not a.dead]
            elif key in ("enemies", "all enemies", "the enemies", "monsters"):
                out += self.monster_actors(alive_only=True)
            else:
                out.append(self.find(nm))
        seen, uniq = set(), []
        for a in out:
            if id(a.ch or a.cb) not in seen:
                seen.add(id(a.ch or a.cb))
                uniq.append(a)
        return uniq

    # ------------------------------------------------------------------ d20 helpers
    def _d20(self, actor: Actor | None, bonus: int, mode: str) -> tuple[dice.D20, list[str]]:
        notes = []
        roll = dice.d20(bonus, mode, self.rng)
        if actor and actor.ch and actor.ch.race == "halfling" and roll.natural == 1:
            again = self.rng.randint(1, 20)
            notes.append(f"Lucky: rerolled a natural 1 → {again}")
            roll = dice.D20(roll.rolls + [again], again, bonus, roll.mode)
        return roll, notes

    @staticmethod
    def _mode(value: str | None) -> str:
        v = norm(value or "")
        if v.startswith("adv"):
            return "advantage"
        if v.startswith("dis"):
            return "disadvantage"
        return "normal"

    # ------------------------------------------------------------------ free rolls
    def roll(self, expression: str, reason: str = "", who: str = "") -> Result:
        try:
            r = dice.roll(expression, self.rng)
        except dice.DiceError as e:
            return fail(str(e))
        label = reason or "Roll"
        text = f"{label}: {r.detail()}"
        return Result(True, text, card("roll", label, [r.detail()], big=r.total, who=who))

    # ------------------------------------------------------------------ checks and saves
    def check(self, character: str, check: str, dc: int | None = None, advantage: str | None = None,
              modifier: int | None = None, reason: str = "") -> Result:
        try:
            actors = self._targets(character)
        except LookupError as e:
            if modifier is None:
                return fail(f"{e} For a creature without a sheet, pass `modifier`.")
            actors = []
        results, cards_lines, passed = [], [], 0
        label = check
        if not actors:
            d, _ = self._d20(None, int(modifier or 0), self._mode(advantage))
            ok = None if dc is None else d.total >= dc
            verdict = "" if ok is None else (" → SUCCESS" if ok else " → FAILURE")
            text = f"{character} — {check} check: {d.detail()}" + (f" vs DC {dc}" if dc else "") + verdict
            return Result(True, text, card("check", f"{character}: {check}", [d.detail() + (f" vs DC {dc}" if dc else "")],
                                           outcome="" if ok is None else ("success" if ok else "failure"),
                                           big=d.total, who=str(character)))
        for a in actors:
            got = a.check(check)
            if got is None and modifier is None:
                return fail(f"Unknown skill or ability '{check}'. Use an ability (STR, DEX, CON, INT, WIS, CHA) "
                            f"or a skill such as {', '.join(C.skill_label(s) for s in T.ALL_SKILLS)}.")
            bonus, label = got if got else (int(modifier), check)
            if modifier is not None and got:
                bonus += int(modifier)
            adv = dis = 0
            notes = []
            if {"poisoned", "frightened"} & set(a.conditions):
                dis += 1
                notes.append("disadvantage from condition")
            if a.ch and C.resolve_check(check) == ("skill", "stealth") and a.ch.armor:
                piece = self.srd.armor_piece(a.ch.armor)
                if piece and piece["stealth_disadvantage"]:
                    dis += 1
                    notes.append(f"disadvantage from {a.ch.armor}")
            mode = dice.combine_mode(self._mode(advantage), adv=adv, dis=dis)
            d, extra = self._d20(a, bonus, mode)
            notes += extra
            ok = None if dc is None else d.total >= dc
            passed += 1 if ok else 0
            verdict = "" if ok is None else (" → SUCCESS" if ok else " → FAILURE")
            line = f"{a.name} — {label} check: {d.detail()}" + (f" vs DC {dc}" if dc else "") + verdict
            if notes:
                line += f" ({'; '.join(notes)})"
            results.append(line)
            cards_lines.append((a, d, ok, notes))
        if len(actors) == 1:
            a, d, ok, notes = cards_lines[0]
            lines = [d.detail() + (f" vs DC {dc}" if dc else "")] + notes
            if reason:
                lines.append(reason)
            return Result(True, results[0], card("check", f"{a.name}: {label}", lines,
                                                 outcome="" if ok is None else ("success" if ok else "failure"),
                                                 big=d.total, who=a.name))
        group = ""
        outcome = ""
        if dc is not None:
            won = passed * 2 >= len(actors)
            group = f" Group result: {passed}/{len(actors)} succeeded → {'SUCCESS' if won else 'FAILURE'} as a group."
            outcome = "success" if won else "failure"
        lines = [f"{a.name}: {d.total}" + ("" if ok is None else (" ✓" if ok else " ✗")) for a, d, ok, _ in cards_lines]
        return Result(True, "\n".join(results) + group,
                      card("check", f"Group {label}" + (f" (DC {dc})" if dc else ""), lines, outcome=outcome))

    def save(self, targets, ability: str, dc: int, advantage: str | None = None, damage: str | None = None,
             damage_type: str = "", half_on_success: bool = True, modifier: int | None = None,
             reason: str = "") -> Result:
        r = C.resolve_check(ability)
        if not r or r[0] != "ability":
            return fail(f"'{ability}' is not an ability. Use STR, DEX, CON, INT, WIS or CHA.")
        ab = r[1]
        try:
            actors = self._targets(targets)
        except LookupError as e:
            if modifier is None:
                return fail(f"{e} For a creature without a sheet, pass `modifier`.")
            d, _ = self._d20(None, int(modifier), self._mode(advantage))
            ok = d.total >= dc
            who = targets if isinstance(targets, str) else ", ".join(targets)
            text = f"{who} — {T.ABILITY_NAMES[ab]} save: {d.detail()} vs DC {dc} → {'SUCCESS' if ok else 'FAILURE'}"
            return Result(True, text, card("save", f"{who}: {T.ABILITY_NAMES[ab]} save", [f"{d.detail()} vs DC {dc}"],
                                           outcome="success" if ok else "failure", big=d.total, who=str(who)))
        if not actors:
            return fail("No targets given.")
        dmg_roll = None
        if damage not in (None, ""):
            try:
                dmg_roll = dice.roll(str(damage), self.rng)
            except dice.DiceError as e:
                return fail(str(e))
        texts, lines = [], []
        if dmg_roll is not None:
            texts.append(f"Damage rolled once for all targets: {dmg_roll.detail()} {damage_type}".rstrip())
        any_fail = False
        last_total = None
        for a in actors:
            notes = []
            if a.dead:
                texts.append(f"{a.name} is already defeated — no save.")
                continue
            if ab in ("str", "dex") and AUTO_FAIL_STR_DEX & set(a.conditions):
                ok, shown = False, "automatic failure (" + ", ".join(sorted(AUTO_FAIL_STR_DEX & set(a.conditions))) + ")"
                total = None
            else:
                adv = dis = 0
                if ab == "dex" and "restrained" in a.conditions:
                    dis += 1
                    notes.append("restrained")
                if ab == "dex" and "dodging" in a.conditions:
                    adv += 1
                    notes.append("dodging")
                d, extra = self._d20(a, a.save_bonus(ab) + int(modifier or 0),
                                     dice.combine_mode(self._mode(advantage), adv=adv, dis=dis))
                notes += extra
                ok, shown, total = d.total >= dc, f"{d.detail()} vs DC {dc}", d.total
            any_fail = any_fail or not ok
            last_total = total
            line = f"{a.name} — {T.ABILITY_NAMES[ab]} save: {shown} → {'SUCCESS' if ok else 'FAILURE'}"
            if notes:
                line += f" ({'; '.join(notes)})"
            if dmg_roll is not None:
                amount = dmg_roll.total if not ok else (dmg_roll.total // 2 if half_on_success else 0)
                if amount > 0:
                    line += ". " + self._apply_damage(a, amount, damage_type)
                else:
                    line += ". No damage."
            texts.append(line)
            mark = "✓" if ok else "✗"
            lines.append(f"{a.name}: {total if total is not None else 'auto-fail'} {mark}"
                         + (f" — {a.hp_text()}" if dmg_roll is not None else ""))
        title = f"{T.ABILITY_NAMES[ab]} save (DC {dc})"
        if len(actors) == 1:
            title = f"{actors[0].name}: {title}"
        if dmg_roll is not None:
            lines.insert(0, f"{dmg_roll.detail()} {damage_type}".rstrip())
        if reason:
            lines.append(reason)
        return Result(True, "\n".join(texts),
                      card("save", title, lines, outcome="failure" if any_fail and len(actors) == 1 else
                           ("success" if len(actors) == 1 else ""), who=actors[0].name if len(actors) == 1 else "",
                           big=last_total if len(actors) == 1 else None),
                      changed=dmg_roll is not None)

    # ------------------------------------------------------------------ damage and healing
    def _apply_damage(self, a: Actor, amount: int, dtype: str = "", crit: bool = False,
                      magical: bool = True) -> str:
        """Apply damage with resistances, temp HP, dying rules. Returns a sentence for the DM."""
        dtype = norm(dtype)
        note = ""
        if dtype:
            if dtype in a.traits("immune"):
                return f"{a.name} is immune to {dtype} damage — no damage. {a.name}: {a.hp_text()}."
            physical = dtype in ("bludgeoning", "piercing", "slashing")
            if not a.is_pc and physical and not magical:
                if a.cb.stat.get("nonmagical_immune"):
                    return f"{a.name} is immune to nonmagical weapons — no damage."
                if a.cb.stat.get("nonmagical_resist"):
                    amount //= 2
                    note = " (resisted: nonmagical weapon)"
            if dtype in a.traits("resist"):
                amount //= 2
                note = f" (resists {dtype}: halved)"
            elif dtype in a.traits("vulnerable"):
                amount *= 2
                note = f" (vulnerable to {dtype}: doubled)"
        amount = max(0, amount)
        absorbed = min(a.temp_hp, amount)
        if absorbed:
            a.temp_hp -= absorbed
        rest = amount - absorbed
        typed = f" {dtype}" if dtype else ""
        head = f"{a.name} takes {amount}{typed} damage{note}"
        if absorbed:
            head += f" ({absorbed} absorbed by temporary HP)"

        if not a.is_pc:
            a.hp = max(0, a.hp - rest)
            if a.hp <= 0:
                a.cb.status = "dead"
                a.cb.conditions.clear()
                return f"{head}. {a.name} is at 0 HP — DEFEATED."
            return f"{head}. {a.name}: {a.hp_text()} ({a.health_word()})."

        ch = a.ch
        if ch.dead:
            return f"{a.name} is already dead."
        if ch.hp <= 0:   # already dying: damage causes death-save failures
            if rest >= ch.max_hp:
                self._died(ch)
                return f"{head} while down — massive damage. {a.name} DIES."
            if rest > 0:
                ch.stable = False
                ch.death_saves["failures"] = min(3, ch.death_saves["failures"] + (2 if crit else 1))
                if ch.death_saves["failures"] >= 3:
                    self._died(ch)
                    return f"{head} while down — a third failed death save. {a.name} DIES."
                return f"{head} while down: death save failures {ch.death_saves['failures']}/3."
            return head + "."
        overflow = rest - ch.hp
        ch.hp = max(0, ch.hp - rest)
        if ch.hp > 0:
            text = f"{head}. {a.name}: {a.hp_text()}."
            if ch.concentrating and rest > 0:
                text += " " + self._concentration_check(a, rest)
            return text
        if overflow >= ch.max_hp:
            self._died(ch)
            ch.concentrating = ""
            return f"{head} — massive damage. {a.name} DIES instantly."
        relentless = ch.resources.get("Relentless Endurance")
        if relentless and relentless.get("used", 0) < relentless["max"]:
            relentless["used"] += 1
            ch.hp = 1
            return f"{head}, which would drop them — Relentless Endurance: {a.name} stays up at 1 HP."
        ch.death_saves = {"successes": 0, "failures": 0}
        ch.stable = False
        for cond in ("unconscious", "prone"):
            if cond not in ch.conditions:
                ch.conditions.append(cond)
        lost = f" Concentration on {ch.concentrating} ends." if ch.concentrating else ""
        ch.concentrating = ""
        return f"{head}. {a.name} drops to 0 HP — UNCONSCIOUS and dying.{lost}"

    def _concentration_check(self, a: Actor, damage: int) -> str:
        dc = max(10, damage // 2)
        d, _ = self._d20(a, a.save_bonus("con"), "normal")
        if d.total >= dc:
            return f"Concentration ({a.ch.concentrating}): CON save {d.detail()} vs DC {dc} → held."
        spell = a.ch.concentrating
        a.ch.concentrating = ""
        return f"Concentration: CON save {d.detail()} vs DC {dc} → FAILED, {spell} ends."

    def _heal(self, a: Actor, amount: int) -> str:
        if a.dead:
            return f"{a.name} is dead; ordinary healing does nothing."
        was_down = a.hp <= 0
        a.hp = min(a.max_hp, max(0, a.hp) + max(0, amount))
        if a.is_pc and was_down and a.hp > 0:
            a.ch.death_saves = {"successes": 0, "failures": 0}
            a.ch.stable = False
            if "unconscious" in a.ch.conditions:
                a.ch.conditions.remove("unconscious")
            return f"{a.name} regains {amount} HP and is conscious again (still prone): {a.hp_text()}."
        return f"{a.name} regains {amount} HP: {a.hp_text()}."

    def update_hp(self, target, amount, kind: str = "damage", damage_type: str = "", reason: str = "") -> Result:
        try:
            actors = self._targets(target)
        except LookupError as e:
            return fail(str(e))
        if not actors:
            return fail("No target given.")
        try:
            r = dice.roll(str(amount).replace(" ", ""), self.rng)
        except dice.DiceError as e:
            return fail(f"{e}. `amount` must be a number or dice such as 2d6+3.")
        kind = norm(kind)
        value = max(0, r.total)
        texts, lines = [], []
        rolled = "" if str(amount).strip().lstrip("-").isdigit() else f"{r.detail()}. "
        for a in actors:
            if kind.startswith("heal"):
                t = self._heal(a, value)
            elif kind.startswith("temp"):
                if a.dead:
                    t = f"{a.name} is dead."
                else:
                    a.temp_hp = max(a.temp_hp, value)
                    t = f"{a.name} has {a.temp_hp} temporary HP: {a.hp_text()}."
            else:
                t = self._apply_damage(a, value, damage_type)
            texts.append(t)
            lines.append(f"{a.name}: {a.hp_text()}")
        verb = "Healing" if kind.startswith("heal") else "Temporary HP" if kind.startswith("temp") else "Damage"
        title = f"{verb}: {value}" + (f" {damage_type}" if damage_type and verb == "Damage" else "")
        if not str(amount).strip().isdigit():
            lines.insert(0, r.detail())
        if reason:
            lines.append(reason)
        return Result(True, rolled + " ".join(texts),
                      card("heal" if verb != "Damage" else "damage", title, lines, big=value,
                           who=actors[0].name if len(actors) == 1 else ""), changed=True)

    def set_condition(self, target: str, condition: str, active: bool = True) -> Result:
        try:
            actors = self._targets(target)
        except LookupError as e:
            return fail(str(e))
        cond = norm(condition)
        known = set(T.CONDITION_NAMES) | {"dodging", "hidden", "raging", "concentrating", "blessed", "hasted", "slowed"}
        if cond not in known:
            close = difflib.get_close_matches(cond, sorted(known), n=1, cutoff=0.7)
            if not close:
                return fail(f"Unknown condition '{condition}'. Conditions: {', '.join(T.CONDITION_NAMES)}, dodging, hidden.")
            cond = close[0]
        out = []
        for a in actors:
            if not a.is_pc and cond in a.cb.stat.get("condition_immune", []) and active:
                out.append(f"{a.name} is immune to being {cond}.")
                continue
            has = cond in a.conditions
            if active and not has:
                a.conditions.append(cond)
            elif not active and has:
                a.conditions.remove(cond)
            out.append(f"{a.name} is {'now' if active else 'no longer'} {cond}.")
        rule = ""
        row = self.srd.conditions.get(cond)
        if active and row:
            rule = " Rule: " + row["desc"].replace("\n", " ").replace("* ", "")[:420]
        return Result(True, " ".join(out) + rule,
                      card("info", f"{', '.join(a.name for a in actors)}: {'' if active else 'no longer '}{cond}"),
                      changed=True)

    # ------------------------------------------------------------------ attacks
    def _attack_profile(self, a: Actor, name: str | None) -> dict | None:
        if a.is_pc:
            atk = C.find_attack(a.ch, name)
            if not atk:
                return None
            magical = atk["kind"] == "spell" or bool(re.search(r"[+]\d+\s*$", atk["name"]))
            return {"name": atk["name"], "to_hit": atk["to_hit"], "kind": atk["kind"],
                    "parts": [{"dice": atk["damage"], "type": atk["damage_type"]}],
                    "reroll_below": atk.get("reroll_below", 0), "magical": magical,
                    "range": atk.get("range") or 0, "reach": 10 if "reach" in atk.get("properties", []) else 5}
        actions = [x for x in a.cb.stat.get("actions", []) if x.get("attack")]
        if not actions:
            return None
        pick = None
        if name:
            n = norm(name)
            pick = next((x for x in actions if norm(x["name"]) == n), None) or \
                next((x for x in actions if n in norm(x["name"]) or norm(x["name"]) in n), None)
            if not pick:
                return None
        pick = pick or actions[0]
        atk = pick["attack"]
        return {"name": pick["name"], "to_hit": atk["to_hit"], "kind": "ranged" if atk["kind"].startswith("ranged") else "melee",
                "parts": [dict(p) for p in atk["damage"]], "reroll_below": 0, "magical": True, "rider": pick["desc"],
                "range": atk.get("range") or 0, "reach": atk.get("reach") or 5}

    @staticmethod
    def _condition_modifiers(att: Actor | None, tgt: Actor, kind: str) -> tuple[int, int, list[str], bool]:
        adv = dis = 0
        notes: list[str] = []
        melee = kind == "melee"
        if att:
            ac = set(att.conditions)
            for cond in ("blinded", "frightened", "poisoned", "prone", "restrained"):
                if cond in ac:
                    dis += 1
                    notes.append(f"attacker {cond}")
            if "invisible" in ac or "hidden" in ac:
                adv += 1
                notes.append("attacker unseen")
        tc = set(tgt.conditions)
        for cond in ("blinded", "paralyzed", "petrified", "restrained", "stunned", "unconscious"):
            if cond in tc:
                adv += 1
                notes.append(f"target {cond}")
        if "prone" in tc and "unconscious" not in tc:
            if melee:
                adv += 1
                notes.append("target prone")
            else:
                dis += 1
                notes.append("target prone (ranged)")
        if "invisible" in tc:
            dis += 1
            notes.append("target invisible")
        if "dodging" in tc:
            dis += 1
            notes.append("target dodging")
        auto_crit = melee and bool({"paralyzed", "unconscious"} & tc)
        return adv, dis, notes, auto_crit

    def attack(self, attacker: str, target: str, attack_name: str | None = None, advantage: str | None = None,
               to_hit: int | None = None, damage: str | None = None, damage_type: str | None = None,
               extra_damage: str | None = None, extra_damage_type: str | None = None) -> Result:
        try:
            tgt = self.find(target)
        except LookupError as e:
            return fail(str(e))
        att: Actor | None = None
        try:
            att = self.find(attacker)
        except LookupError as e:
            if to_hit is None or not damage:
                return fail(f"{e} (For a trap or a creature without a sheet, pass both `to_hit` and `damage`.)")
        att_name = att.name if att else str(attacker)
        prof = self._attack_profile(att, attack_name) if att else None
        if att and prof is None and (to_hit is None or not damage):
            if att.is_pc:
                opts = ", ".join(o["name"] for o in C.attack_options(att.ch))
                spells = [self.srd.spells.get(k)["name"] for k in C.known_spell_keys(att.ch)
                          if self.srd.spells.get(k) and self.srd.spells.get(k).get("attack_roll")]
                if spells:
                    opts += "; spell attacks: " + ", ".join(spells)
            else:
                opts = ", ".join(x["name"] for x in att.cb.stat.get("actions", []) if x.get("attack")) or "none"
            return fail(f"{att_name} has no attack called '{attack_name}'. Available: {opts}. "
                        "For anything else pass `to_hit` and `damage` yourself.")
        prof = prof or {"name": attack_name or "attack", "to_hit": 0, "kind": "melee", "parts": [],
                        "reroll_below": 0, "magical": True}
        if to_hit is not None:
            prof["to_hit"] = int(to_hit)
        if damage:
            if not dice.is_valid(str(damage)):
                return fail(f"Can't read damage '{damage}'. Use dice such as 1d8+3.")
            prof["parts"] = [{"dice": str(damage).replace(" ", ""),
                              "type": damage_type or (prof["parts"][0]["type"] if prof["parts"] else "")}]
        elif damage_type and prof["parts"]:
            prof["parts"][0]["type"] = damage_type
        if extra_damage:
            if not dice.is_valid(str(extra_damage)):
                return fail(f"Can't read extra_damage '{extra_damage}'. Use dice such as 1d6.")
            prof["parts"].append({"dice": str(extra_damage).replace(" ", ""),
                                  "type": extra_damage_type or (prof["parts"][0]["type"] if prof["parts"] else "")})
        if tgt.dead:
            return fail(f"{tgt.name} is already dead. " + self._valid_names())
        if att and not att.alive:
            return fail(f"{att.name} is {'defeated' if not att.is_pc or att.dead else 'unconscious at 0 HP'} and cannot attack.")

        adv, dis, notes, auto_crit = self._condition_modifiers(att, tgt, prof["kind"])
        if att and self.c.combat:   # keep the map honest: melee attackers close in, long shots are harder
            a_id, t_id = self._combat_id(att), self._combat_id(tgt)
            gap = self.distance_ft(a_id, t_id) if a_id and t_id else None
            if gap is not None:
                if prof["kind"] == "melee" and gap > max(5, prof.get("reach", 5)):
                    self._step_toward(a_id, t_id)
                    notes.append(f"closes {gap - 5} ft to reach the target")
                elif prof["kind"] == "ranged" and gap <= 5 and not any(n.startswith("attacker") for n in notes):
                    dis += 1
                    notes.append("ranged attack with an enemy adjacent")
                elif prof["kind"] == "ranged" and prof.get("range") and gap > prof["range"]:
                    dis += 1
                    notes.append(f"long range ({gap} ft)")
        mode = dice.combine_mode(self._mode(advantage), adv=adv, dis=dis)
        d, extra = self._d20(att, prof["to_hit"], mode)
        notes += extra
        crit_min = 20
        if att and att.ch and att.ch.cls == "fighter" and att.ch.subclass == "Champion":
            crit_min = 18 if att.ch.level >= 15 else 19
        crit = d.natural >= crit_min
        hit = crit or (d.natural != 1 and d.total >= tgt.ac)
        if hit and auto_crit:
            crit = True
            notes.append("automatic critical: target helpless")
        head = f"{att_name} attacks {tgt.name} with {prof['name']}: {d.detail()} vs AC {tgt.ac}"
        lines = [f"{d.detail()} vs AC {tgt.ac}"]
        if not hit:
            why = " (natural 1)" if d.natural == 1 else ""
            text = f"{head} → MISS{why}."
            if notes:
                text += f" ({'; '.join(notes)})"
            return Result(True, text, card("attack", f"{att_name} → {tgt.name}: {prof['name']}", lines + notes,
                                           outcome="miss", big=d.total, who=att_name))
        dmg_texts = []
        total = 0
        for part in prof["parts"]:
            r = dice.roll(part["dice"], self.rng, crit=crit, reroll_below=prof.get("reroll_below", 0))
            amount = max(0, r.total)
            total += amount
            lines.append(f"{r.detail()} {part['type']}".rstrip())
            dmg_texts.append(self._apply_damage(tgt, amount, part["type"], crit=crit, magical=prof.get("magical", True)))
        if not prof["parts"]:
            dmg_texts.append("No damage dice for this attack; apply its effect per its description.")
        text = f"{head} → {'CRITICAL HIT' if crit else 'HIT'}. " + " ".join(dmg_texts)
        if notes:
            text += f" ({'; '.join(notes)})"
        rider = prof.get("rider", "")
        if rider and re.search(r"saving throw|grappled|must succeed|is poisoned|knocked prone", rider):
            text += f" Rider on hit — {rider.split('Hit:', 1)[-1].strip()}"
        return Result(True, text, card("attack", f"{att_name} → {tgt.name}: {prof['name']}", lines + notes,
                                       outcome="crit" if crit else "hit", big=d.total, who=att_name), changed=True)

    # ------------------------------------------------------------------ spells and features
    def cast_spell(self, caster: str, spell: str, slot_level: int | None = None) -> Result:
        row = self.srd.spells.find(spell)
        if not row:
            close = ", ".join(s["name"] for s in self.srd.spells.search(spell, 5))
            return fail(f"No spell called '{spell}'." + (f" Did you mean: {close}?" if close else ""))
        try:
            a = self.find(caster)
        except LookupError as e:
            return fail(str(e))
        if not a.is_pc:
            return Result(True, f"{a.name} casts {row['name']} (monsters don't track slots).\n" + brief("spells", row)[:1400])
        ch = a.ch
        if row["key"] not in C.known_spell_keys(ch):
            known = [self.srd.spells.get(k)["name"] for k in C.known_spell_keys(ch) if self.srd.spells.get(k)]
            return fail(f"{ch.name} doesn't have {row['name']} available. "
                        + (f"{ch.name} can cast: {', '.join(known)}." if known else f"{ch.name} has no spells."))
        ability = C.spell_ability_for(ch, row["key"])
        nums = C.spell_numbers(ch, ability)
        used_slot = None
        if row["level"] > 0:
            sc = ch.spellcasting
            want = max(int(slot_level or 0), row["level"])
            free = [int(k) for k, v in sc.slots.items() if int(k) >= want and sc.used.get(k, 0) < v]
            if not free:
                state = ", ".join(f"L{k}: {v - sc.used.get(k, 0)}/{v}" for k, v in sorted(sc.slots.items())) or "none"
                return fail(f"{ch.name} has no spell slot of level {want}+ left (slots: {state}).")
            used_slot = min(free)
            sc.used[str(used_slot)] = sc.used.get(str(used_slot), 0) + 1
        extra = []
        if row["concentration"]:
            if ch.concentrating and ch.concentrating != row["name"]:
                extra.append(f"Concentration on {ch.concentrating} ends.")
            ch.concentrating = row["name"]
            extra.append(f"{ch.name} is now concentrating on {row['name']}.")
        dmg = C.spell_damage(row, ch.level, used_slot)
        how = []
        if row.get("attack_roll"):
            how.append(f"Spell attack {dice.fmt_mod(nums['attack'])}: resolve with the attack tool "
                       f"(attacker={ch.name}, attack_name=\"{row['name']}\"" + (f", damage=\"{dmg}\"" if dmg and used_slot and used_slot > row["level"] else "") + ").")
        if row.get("save"):
            half = "half as much" in row["desc"]
            how.append(f"Targets make a {T.ABILITY_NAMES[row['save']]} save, DC {nums['dc']}: use saving_throw"
                       + (f" with damage=\"{dmg}\", damage_type=\"{(row.get('damage_types') or [''])[0]}\", "
                          f"half_on_success={'true' if half else 'false'}" if dmg else "") + ".")
        if dmg and not row.get("damage_types") and re.search(r"regain|hit points", row["desc"]):
            m = C.mod(ch.abilities[ability])
            bonus = f"{'+' if m >= 0 else '-'}{abs(m)}" if "spellcasting ability modifier" in row["desc"] and m else ""
            how.append(f"Healing: update_hp kind=heal amount=\"{dmg}{bonus}\".")
        elif dmg and not row.get("attack_roll") and not row.get("save"):
            how.append(f"Damage: {dmg} {' / '.join(row.get('damage_types') or [])} (update_hp).")
        slot_text = "cantrip" if used_slot is None else f"level-{used_slot} slot spent"
        if used_slot is not None:
            sc = ch.spellcasting
            left = ", ".join(f"L{k}: {v - sc.used.get(k, 0)}/{v}" for k, v in sorted(sc.slots.items()))
            slot_text += f"; slots left {left}"
        text = (f"{ch.name} casts {row['name']} ({slot_text}). " + " ".join(extra + how) + "\n"
                + brief("spells", row)[:1500])
        lines = [f"{row['casting_time'].replace('-', ' ')}, range {row['range'].lower()}, {row['duration']}"]
        if used_slot is not None:
            lines.append(f"Level-{used_slot} slot spent")
        if row.get("save"):
            lines.append(f"{T.ABILITY_NAMES[row['save']]} save DC {nums['dc']}")
        return Result(True, text, card("spell", f"{ch.name} casts {row['name']}", lines, who=ch.name), changed=True)

    def use_feature(self, character: str, feature: str, amount: int = 1) -> Result:
        try:
            a = self.find(character)
        except LookupError as e:
            return fail(str(e))
        if not a.is_pc:
            return Result(True, f"{a.name} uses {feature} (monster features aren't tracked; apply the stat block).")
        ch = a.ch
        names = list(ch.resources)
        n = norm(feature)
        key = next((k for k in names if norm(k) == n), None) or \
            next((k for k in names if n in norm(k) or norm(k).split(" (")[0] in n), None)
        if not key:
            close = difflib.get_close_matches(n, [norm(k) for k in names], n=1, cutoff=0.6)
            key = next((k for k in names if close and norm(k) == close[0]), None)
        if not key:
            have = ", ".join(names) or "none"
            return fail(f"{ch.name} has no limited-use feature called '{feature}'. Tracked features: {have}. "
                        "Features without limited uses need no tool call.")
        res = ch.resources[key]
        amount = max(1, int(amount or 1))
        left = res["max"] - res.get("used", 0)
        if amount > left:
            return fail(f"{ch.name} has only {left} of {res['max']} {key} left (recharges on a {res['recharge']} rest).")
        res["used"] = res.get("used", 0) + amount
        left -= amount
        text = f"{ch.name} uses {key}" + (f" ×{amount}" if amount > 1 else "") + f" ({left}/{res['max']} left)."
        lines = [f"{left}/{res['max']} left · recharges on a {res['recharge']} rest"]
        if key == "Second Wind":
            r = dice.roll(f"1d10+{ch.level}", self.rng)
            text += " " + self._heal(a, r.total) + f" (rolled {r.detail()})"
            lines.insert(0, f"Heals {r.detail()}")
        elif key == "Rage":
            if "raging" not in ch.conditions:
                ch.conditions.append("raging")
            text += (f" While raging: advantage on STR checks and saves, +{T.rage_damage(ch.level)} melee damage "
                     "(pass it as extra_damage), resistance to bludgeoning, piercing and slashing damage.")
        return Result(True, text, card("info", f"{ch.name}: {key}", lines, who=ch.name), changed=True)

    # ------------------------------------------------------------------ combat
    def _spawn(self, combat: Combat, row: dict, name: str, side: str) -> Combatant:
        base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or row["key"]
        cid, i = base, 2
        while cid in combat.combatants or any(cid == c.id for c in self.c.party):
            cid = f"{base}-{i}"
            i += 1
        stat = {k: row[k] for k in ("name", "type", "size", "cr", "xp", "abilities", "saves", "skills", "resist",
                                    "immune", "vulnerable", "condition_immune", "nonmagical_resist",
                                    "nonmagical_immune", "actions", "traits", "speed", "senses", "languages")}
        cb = Combatant(id=cid, name=name, side=side, kind="monster", ref=row["key"],
                       hp=row["hp"], max_hp=row["hp"], ac=row["ac"], stat=stat)
        combat.combatants[cid] = cb
        return cb

    def _monster_specs(self, specs: list[dict], combat: Combat, side: str) -> tuple[list[Combatant], str | None]:
        made: list[Combatant] = []
        for spec in specs or []:
            if isinstance(spec, str):
                spec = {"monster": spec}
            mname = str(spec.get("monster") or spec.get("name") or "")
            row = self.srd.monsters.find(mname)
            if not row:
                close = ", ".join(m["name"] for m in self.srd.monsters.search(mname, 6))
                return [], (f"No SRD monster called '{mname}'." + (f" Closest: {close}." if close else "")
                            + " Use the lookup tool or pick a similar SRD creature and rename it with `name`.")
            count = max(1, min(12, int(spec.get("count") or 1)))
            custom = str(spec.get("name") or "").strip() if spec.get("monster") else ""
            existing = sum(1 for c in combat.combatants.values() if c.ref == row["key"])
            for i in range(count):
                if custom and count == 1:
                    name = custom
                elif custom:
                    name = f"{custom} {i + 1}"
                elif count > 1 or existing:
                    name = f"{row['name']} {existing + i + 1}"
                else:
                    name = row["name"]
                made.append(self._spawn(combat, row, name, side))
        return made, None

    def start_combat(self, enemies: list[dict], surprise: str = "none", allies: list[dict] | None = None) -> Result:
        joining = self.c.combat is not None
        combat = self.c.combat or Combat()
        new, err = self._monster_specs(enemies, combat, "enemy")
        if err:
            return fail(err)
        friends, err = self._monster_specs(allies or [], combat, "party")
        if err:
            return fail(err)
        if not new and not joining:
            return fail("start_combat needs at least one enemy, e.g. enemies=[{\"monster\": \"goblin\", \"count\": 2}].")
        sur = norm(surprise or "none")
        lines = []
        group_roll: dict[str, tuple[int, str]] = {}
        for cb in new + friends:
            if cb.ref not in group_roll:   # one initiative roll per kind of monster
                d = dice.d20(C.mod(cb.stat["abilities"]["dex"]), "normal", self.rng)
                group_roll[cb.ref] = (d.total, d.detail())
            cb.initiative, cb.init_detail = group_roll[cb.ref]
            cb.surprised = sur in ("enemies", "enemy", "monsters") and cb.side == "enemy"
        if not joining:
            for ch in self.c.party:
                if ch.dead:
                    continue
                d, _ = self._d20(Actor(ch=ch), C.mod(ch.abilities["dex"]), "normal")
                combat.combatants[ch.id] = Combatant(
                    id=ch.id, name=ch.name, side="party", kind="pc", ref=ch.id, initiative=d.total,
                    init_detail=d.detail(), surprised=sur in ("party", "players", "pcs"))

        def sort_key(cid: str):
            cb = combat.combatants[cid]
            dex = cb.stat["abilities"]["dex"] if cb.kind == "monster" else self.c.character(cb.ref).abilities["dex"]
            return (-cb.initiative, -dex, 0 if cb.side == "party" else 1, cb.name)

        current_id = combat.current().id if joining and combat.current() else None
        combat.order = sorted(combat.combatants, key=sort_key)
        self.c.combat = combat
        self._place_tokens(list(combat.combatants))
        if joining:
            combat.turn = combat.order.index(current_id) if current_id in combat.order else 0
            self.c.combat = combat
            names = ", ".join(cb.name for cb in new + friends)
            return Result(True, f"Reinforcements join the fight: {names}. " + self._order_text(),
                          card("initiative", "Reinforcements", [f"{cb.name}: {cb.initiative}" for cb in new + friends]),
                          changed=True)
        combat.round, combat.turn = 1, -1
        self.c.combat = combat
        for cid in combat.order:
            cb = combat.combatants[cid]
            lines.append(f"{cb.initiative:>2}  {cb.name}" + (" (surprised)" if cb.surprised else ""))
        events = self._advance()
        stats = []
        for ref in dict.fromkeys(cb.ref for cb in new):
            cb = next(c for c in new if c.ref == ref)
            atks = "; ".join(f"{x['name']} {dice.fmt_mod(x['attack']['to_hit'])} "
                             f"({' + '.join(p['dice'] + ' ' + p['type'] for p in x['attack']['damage']) or 'special'})"
                             for x in cb.stat["actions"] if x.get("attack")) or "see stat block (use lookup)"
            stats.append(f"{cb.stat['name']}: AC {cb.ac}, HP {cb.max_hp}, attacks: {atks}")
        text = ("COMBAT BEGINS. " + self._order_text() + "\nEnemy stats — " + " | ".join(stats) + "\n" + " ".join(events))
        return Result(True, text, card("initiative", "Roll for initiative!", lines), changed=True)

    def _order_text(self) -> str:
        cb = self.c.combat
        parts = []
        for cid in cb.order:
            c = cb.combatants[cid]
            if c.status != "ok":
                continue
            parts.append(f"{c.name} ({c.initiative})")
        return f"Initiative order (round {cb.round}): " + " → ".join(parts) + "."

    def _advance(self) -> list[str]:
        """Move to the next combatant able to act; handles surprise, death saves, round changes."""
        cb = self.c.combat
        events: list[str] = []
        for _ in range(len(cb.order) * 3 + 3):
            cb.turn += 1
            if cb.turn >= len(cb.order):
                cb.turn = 0
                cb.round += 1
                events.append(f"— Round {cb.round} —")
            cur = cb.current()
            if cur.status != "ok":
                continue
            actor = self._actor_of(cur)
            if "dodging" in actor.conditions:
                actor.conditions.remove("dodging")
            if "prone" in actor.conditions and actor.alive and not (
                    {"grappled", "restrained", "paralyzed", "stunned", "unconscious", "petrified"} & set(actor.conditions)):
                actor.conditions.remove("prone")
                events.append(f"{cur.name} gets back up (half their movement).")
            if cur.surprised:
                cur.surprised = False
                events.append(f"{cur.name} is surprised and loses this turn.")
                continue
            if cur.kind == "pc":
                ch = actor.ch
                if ch.dead:
                    continue
                if ch.hp <= 0:
                    if ch.stable:
                        events.append(f"{ch.name} is unconscious but stable.")
                        continue
                    events.append(self._death_save(ch))
                    if ch.hp <= 0:
                        continue
            elif cur.hp <= 0:
                cur.status = "dead"
                continue
            break
        cur = cb.current()
        actor = self._actor_of(cur)
        who = "the player's character" if (actor.ch and actor.ch.kind == "pc") else \
            "a companion" if actor.ch else f"an {cur.side} creature" if cur.side == "enemy" else "an allied creature"
        line = f"It is now {cur.name}'s turn ({who}; {actor.hp_text()}"
        if actor.conditions:
            line += "; " + ", ".join(actor.conditions)
        line += ")."
        if not actor.ch:
            atks = "; ".join(f"{x['name']} {dice.fmt_mod(x['attack']['to_hit'])}" for x in cur.stat.get("actions", [])
                             if x.get("attack"))
            if atks:
                line += f" Its attacks: {atks}."
            other = [x["name"] for x in cur.stat.get("actions", []) if not x.get("attack") and x["type"] == "action"]
            if other:
                line += f" Other actions: {', '.join(other)} (lookup for details)."
        events.append(line)
        if not any(a.alive for a in self.monster_actors() if a.side == "enemy"):
            events.append("No enemies are left standing — call end_combat.")
        if not any(a.alive for a in self.party_actors()):
            events.append("Every party member is down — call end_combat with outcome='defeat' and narrate what happens to them.")
        return events

    def _actor_of(self, cb: Combatant) -> Actor:
        if cb.kind == "pc":
            return Actor(ch=self.c.character(cb.ref))
        return Actor(cb=cb)

    def _death_save(self, ch: Character) -> str:
        roll = self.rng.randint(1, 20)
        ds = ch.death_saves
        if roll == 20:
            ch.hp = 1
            ch.death_saves = {"successes": 0, "failures": 0}
            if "unconscious" in ch.conditions:
                ch.conditions.remove("unconscious")
            return f"{ch.name} death save: natural 20 — back on their feet with 1 HP!"
        if roll == 1:
            ds["failures"] = min(3, ds["failures"] + 2)
        elif roll >= 10:
            ds["successes"] += 1
        else:
            ds["failures"] += 1
        if ds["failures"] >= 3:
            self._died(ch)
            return f"{ch.name} death save: {roll} — third failure. {ch.name} DIES."
        if ds["successes"] >= 3:
            ch.stable = True
            return f"{ch.name} death save: {roll} — third success, now stable at 0 HP."
        return (f"{ch.name} death save: {roll} → {'success' if roll >= 10 else 'failure'} "
                f"({ds['successes']} successes, {ds['failures']} failures).")

    def death_save(self, character: str) -> Result:
        try:
            a = self.find(character)
        except LookupError as e:
            return fail(str(e))
        if not a.is_pc or a.ch.dead or a.ch.hp > 0 or a.ch.stable:
            return fail(f"{a.name} is not dying.")
        text = self._death_save(a.ch)
        return Result(True, text, card("save", f"{a.name}: death save", [text.split(': ', 1)[-1]], who=a.name), changed=True)

    def next_turn(self) -> Result:
        if not self.c.combat:
            return fail("There is no combat running.")
        events = self._advance()
        cur = self.c.combat.current()
        return Result(True, " ".join(events), card("turn", f"{cur.name}'s turn", [e for e in events[:-1] if e][:4],
                                                   big=self.c.combat.round, who=cur.name), changed=True)

    def _died(self, ch: Character) -> None:
        ch.dead = True
        places.note(self.c, "death", f"{ch.name} died here.")

    def end_combat(self, outcome: str = "victory", summary: str = "") -> Result:
        cb = self.c.combat
        if not cb:
            return fail("There is no combat running.")
        out = norm(outcome or "victory")
        enemies = [c for c in cb.combatants.values() if c.kind == "monster" and c.side == "enemy"]
        places.note(self.c, "fight", places.fight_line([e.name for e in enemies], outcome, summary))
        if out.startswith(("vic", "win", "won", "truce", "peace", "surrender")):
            earned = sum(c.stat.get("xp", 0) for c in enemies)
        else:
            earned = sum(c.stat.get("xp", 0) for c in enemies if c.status == "dead")
        self.c.combat = None
        for ch in self.c.party:
            for cond in ("dodging", "raging", "hidden") + (("prone",) if ch.hp > 0 else ()):
                if cond in ch.conditions:
                    ch.conditions.remove(cond)
        text = f"Combat ends ({outcome})."
        lines = []
        if earned:
            res = self.award_xp(earned, "combat")
            text += " " + res.text
            lines = res.card["lines"] if res.card else []
        down = [ch for ch in self.c.party if not ch.dead and ch.hp <= 0]
        if down and any(ch.hp > 0 and not ch.dead for ch in self.c.party):
            for ch in down:   # with the fight over, someone can get to them
                ch.stable = True
                ch.death_saves = {"successes": 0, "failures": 0}
            names = ", ".join(ch.name for ch in down)
            text += f" {names}: stabilised by the party but still unconscious at 0 HP (healing or a rest will wake them)."
            lines.append(f"Unconscious, stable: {names}")
        elif down:
            text += f" Dying with no one to help: {', '.join(ch.name for ch in down)}."
        clock.advance(self.c, clock.FIGHT)
        return Result(True, text, card("info", f"Combat over — {outcome}", lines), changed=True)

    # ------------------------------------------------------------------ the battle map
    def _free_cell(self, x: int, y: int, ignore: str = "") -> tuple[int, int]:
        """The open square nearest to (x, y)."""
        cb = self.c.combat
        taken = {tuple(p) for cid, p in cb.positions.items()
                 if cid != ignore and cb.combatants.get(cid) and cb.combatants[cid].status == "ok"}
        best, best_d = (x, y), None
        for radius in range(0, max(cb.cols, cb.rows)):
            for dx in range(-radius, radius + 1):
                for dy in range(-radius, radius + 1):
                    if max(abs(dx), abs(dy)) != radius:
                        continue
                    cx, cy = x + dx, y + dy
                    if 0 <= cx < cb.cols and 0 <= cy < cb.rows and (cx, cy) not in taken:
                        d = dx * dx + dy * dy
                        if best_d is None or d < best_d:
                            best, best_d = (cx, cy), d
            if best_d is not None:
                return best
        return best

    def _place_tokens(self, ids: list[str]):
        """Set newcomers on the map: the party on the left, enemies on the right."""
        cb = self.c.combat
        mid = cb.rows // 2
        for side, column in (("party", 3), ("enemy", cb.cols - 4), ("neutral", cb.cols // 2)):
            group = [i for i in ids if cb.combatants[i].side == side and i not in cb.positions]
            for n, cid in enumerate(group):
                offset = ((n + 1) // 2) * (2 if n % 2 else -2)
                col = column + (-1 if side == "party" else 1) * (n // 5)
                cb.positions[cid] = list(self._free_cell(col, max(0, min(cb.rows - 1, mid + offset)), cid))

    def distance_ft(self, a_id: str, b_id: str) -> int | None:
        cb = self.c.combat
        if not cb or a_id not in cb.positions or b_id not in cb.positions:
            return None
        (ax, ay), (bx, by) = cb.positions[a_id], cb.positions[b_id]
        return max(abs(ax - bx), abs(ay - by)) * 5

    def _combat_id(self, a: Actor) -> str | None:
        if not self.c.combat:
            return None
        cid = a.ch.id if a.ch else a.cb.id
        return cid if cid in self.c.combat.combatants else None

    def _step_toward(self, mover: str, target: str, feet: int | None = None, away: bool = False) -> int:
        """Move a token toward (or away from) another, up to `feet`. Returns feet moved."""
        cb = self.c.combat
        (mx, my), (tx, ty) = cb.positions[mover], cb.positions[target]
        steps = 10 ** 6 if feet is None else max(0, int(feet) // 5)
        moved = 0
        while moved < steps:
            dist = max(abs(mx - tx), abs(my - ty))
            if not away and dist <= 1:
                break
            sx = (tx > mx) - (tx < mx)
            sy = (ty > my) - (ty < my)
            if away:
                sx, sy = -sx or (1 if mx < cb.cols // 2 else -1), -sy
            nx, ny = mx + sx, my + sy
            if not (0 <= nx < cb.cols and 0 <= ny < cb.rows):
                break
            mx, my = nx, ny
            moved += 1
        cb.positions[mover] = list(self._free_cell(mx, my, mover))
        return moved * 5

    def move_token(self, creature: str, toward: str = "", feet: int | None = None, away: bool = False) -> Result:
        cb = self.c.combat
        if not cb:
            return fail("There is no battle map outside combat.")
        try:
            mover = self._combat_id(self.find(creature))
            target = self._combat_id(self.find(toward)) if toward else None
        except LookupError as e:
            return fail(str(e))
        if not mover or mover not in cb.positions:
            return fail(f"{creature} is not on the map.")
        if not target or target not in cb.positions:
            return fail("Say who to move toward or away from (`toward`).")
        went = self._step_toward(mover, target, feet, away)
        gap = self.distance_ft(mover, target)
        name, other = cb.combatants[mover].name, cb.combatants[target].name
        return Result(True, f"{name} moves {went} ft {'away from' if away else 'toward'} {other}; now {gap} ft apart.",
                      None, changed=True)

    def set_position(self, cid: str, x: int, y: int) -> Result:
        cb = self.c.combat
        if not cb or cid not in cb.combatants:
            return fail("That token is not on the map.")
        x, y = max(0, min(cb.cols - 1, int(x))), max(0, min(cb.rows - 1, int(y)))
        cb.positions[cid] = list(self._free_cell(x, y, cid))
        return Result(True, "", None, changed=True)

    def positions_text(self) -> str:
        """Where everyone stands, for the Dungeon Master."""
        cb = self.c.combat
        if not cb or not cb.positions:
            return ""
        cur = cb.current()
        lines = []
        if cur and cur.id in cb.positions:
            others = []
            for cid in cb.order:
                c = cb.combatants[cid]
                if cid == cur.id or c.status != "ok" or cid not in cb.positions:
                    continue
                others.append(f"{c.name} {self.distance_ft(cur.id, cid)} ft")
            if others:
                lines.append(f"Distances from {cur.name}: " + ", ".join(others) + ".")
        return " ".join(lines)

    # ------------------------------------------------------------------ rewards, items, rests
    def award_xp(self, amount: int, reason: str = "") -> Result:
        living = [ch for ch in self.c.party if not ch.dead]
        if not living:
            return fail("Nobody is alive to gain experience.")
        amount = max(0, int(amount))
        each = amount // len(living)
        ready = []
        for ch in living:
            ch.xp += each
            if C.can_level_up(ch):
                ready.append(ch.name)
        text = f"Awarded {amount} XP ({each} each)" + (f" for {reason}" if reason else "") + "."
        lines = [f"{each} XP each"]
        if ready:
            text += f" Ready to level up: {', '.join(ready)}."
            lines.append("Level up ready: " + ", ".join(ready))
        return Result(True, text, card("reward", f"+{amount} XP", lines), changed=True)

    def inventory(self, character: str, action: str = "add", item: str = "", quantity: int = 1,
                  gold: float | None = None) -> Result:
        try:
            actors = self._targets(character)
        except LookupError as e:
            return fail(str(e))
        actors = [a for a in actors if a.is_pc]
        if not actors:
            return fail("Items can only be given to party members.")
        act = norm(action or "add")
        remove = act.startswith(("rem", "take", "lose", "spend", "use", "drop"))
        out = []
        qty = max(1, int(quantity or 1))
        for a in actors:
            ch = a.ch
            if gold:
                delta = -abs(float(gold)) if remove else float(gold)
                if ch.gold + delta < 0:
                    return fail(f"{ch.name} only has {ch.gold:g} gp.")
                ch.gold = round(ch.gold + delta, 2)
                out.append(f"{ch.name} {'pays' if delta < 0 else 'gains'} {abs(delta):g} gp (now {ch.gold:g} gp).")
            if item:
                if remove:
                    found = next((it for it in ch.inventory if norm(it.name) == norm(item)), None) or \
                        next((it for it in ch.inventory if norm(item) in norm(it.name)), None)
                    if not found:
                        return fail(f"{ch.name} isn't carrying '{item}'. Carrying: {', '.join(i.name for i in ch.inventory)}.")
                    found.qty -= qty
                    if found.qty <= 0:
                        ch.inventory.remove(found)
                        if norm(ch.armor) == norm(found.name):
                            ch.armor = ""
                        if norm(found.name) == "shield":
                            ch.shield = False
                    out.append(f"{ch.name} no longer has {qty} × {found.name}.")
                else:
                    C._add_item(ch, item.strip(), qty)
                    out.append(f"{ch.name} receives {qty} × {item.strip()}.")
        if not out:
            return fail("Give an `item` and/or a `gold` amount.")
        title = ("Lost: " if remove else "Gained: ") + (f"{qty} × {item}" if item else f"{abs(float(gold)):g} gp")
        if not remove:
            got = " and ".join(x for x in (f"{qty} × {item.strip()}" if item else "", f"{abs(float(gold)):g} gp" if gold else "") if x)
            places.note(self.c, "reward", f"Gained {got}.")
        return Result(True, " ".join(out), card("reward", title, [", ".join(a.name for a in actors)]), changed=True)

    def rest(self, kind: str = "short", hit_dice: dict[str, int] | None = None) -> Result:
        if self.c.combat:
            return fail("The party can't rest in the middle of combat.")
        long = norm(kind).startswith("long")
        if clock.on():
            since = self.c.minutes - self.c.last_long_rest
            if long and since < 16 * 60:              # SRD: no more than one long rest in any 24 hours
                return fail(f"The party finished a long rest only {since // 60} hours ago. A character can't benefit from more than one "
                            "long rest in 24 hours: they can take a short rest, or carry on for a while first.")
            clock.advance(self.c, 480 if long else 60)
            if long:
                self.c.last_long_rest = self.c.minutes
        lines = []
        for ch in self.c.party:
            woke = ""
            if not ch.dead and ch.hp <= 0:   # tended by the party during the rest
                ch.hp, ch.stable = 1, False
                ch.death_saves = {"successes": 0, "failures": 0}
                for cond in ("unconscious", "prone"):
                    if cond in ch.conditions:
                        ch.conditions.remove(cond)
                woke = f"{ch.name} is tended to and wakes with 1 HP. "
            if woke:
                lines.append(woke.strip())
            if long:
                lines.append(C.long_rest(ch))
            else:
                if hit_dice and ch.id in hit_dice:
                    spend = hit_dice[ch.id]
                else:   # spend dice while clearly worth it
                    spend, missing = 0, ch.max_hp - ch.hp
                    avg = ch.hit_die / 2 + 0.5 + C.mod(ch.abilities["con"])
                    while spend < ch.hit_dice_left and missing >= max(1, avg):
                        spend += 1
                        missing -= avg
                lines.append(C.short_rest(ch, spend, self.rng))
        places.note(self.c, "rest", f"Took a {'long' if long else 'short'} rest.")
        return Result(True, " ".join(lines), card("info", "Long rest" if long else "Short rest", lines), changed=True)

    # ------------------------------------------------------------------ world bookkeeping
    def lookup(self, category: str, name: str) -> Result:
        try:
            col = self.srd.collection(norm(category).replace(" ", "_"))
        except KeyError:
            return fail("category must be one of: monster, spell, item, weapon, armor, magic_item, condition, rule.")
        row = col.find(name)
        if not row and col.kind == "gear":
            for other in ("weapons", "armor", "magic_items"):
                row = self.srd.collection(other).find(name, fuzzy=False)
                if row:
                    col = self.srd.collection(other)
                    break
        if not row:
            close = ", ".join(r["name"] for r in col.search(name, 8))
            return fail(f"Nothing called '{name}' in {col.kind}." + (f" Closest matches: {close}." if close else ""))
        return Result(True, brief(col.kind, row)[:2400], card("lookup", "The DM consults the rules", []))

    def set_scene(self, location: str, description: str = "", time: str = "", mood: str = "",
                  recap: str = "", sound: str = "") -> Result:
        sc = self.c.scene
        travelled = bool(sc.location)                    # a first scene is where the story opens, not somewhere they walked to
        moved = bool(location.strip()) and places.place_key(location) != places.place_key(sc.location)
        if moved and recap.strip():                      # what they did at the place they are leaving
            places.note(self.c, "story", recap)
        sc.location = location.strip() or sc.location
        if description:
            sc.description = description.strip()
        elif moved:
            sc.description = ""
        if time and not clock.on():                      # with the clock on, the hour is the engine's to say
            sc.time = time.strip()
        if clock.on():
            clock.advance(self.c, clock.TRAVEL if moved and travelled else 0)
            clock.stamp(self.c)
        if mood:
            sc.mood = mood.strip()
        if moved:
            sc.image, sc.map, sc.sound = "", "", ""
        sound = sound.strip().lower()
        if sound in soundscape.AMBIENCES:                # how the place sounds, when the Dungeon Master says
            sc.sound = sound
        place, returning = places.enter(self.c, moved)
        if place and sc.sound:
            place.sound = sc.sound
        text = f"Scene set: {sc.location}."
        if place and moved and returning:                # a place they know: its pictures and its history come back
            sc.image, sc.map = place.image, place.map
            sc.sound = sc.sound or place.sound
            if not sc.description:
                sc.description = place.description
            before = places.recent(place)
            text += f" The party has been here before (visit {place.visits})." + \
                (f" Earlier here: {before}" if before else "")
        return Result(True, text, card("scene", sc.location, [sc.description] if sc.description else []),
                      changed=True, extra={"scene_changed": moved})

    def pass_time(self, minutes: int = 0, hours: float = 0, weather: str = "") -> Result:
        """Move the clock on (a journey, a wait, a long task), and optionally say what the weather turns to."""
        if not clock.on():
            return fail("Time isn't being tracked in this game.")
        if self.c.combat:
            return fail("Time in a fight is counted in rounds; call this after it ends.")
        total = int(max(0, minutes) + max(0, hours) * 60)
        if total > 14 * 24 * 60:
            return fail("That is more than two weeks. Pass time in smaller steps.")
        clock.advance(self.c, total)
        turned = clock.set_weather(self.c, weather) if weather else False
        t = clock.now(self.c)
        text = f"It is now {t['text']}. Weather: {clock.WORDS[self.c.weather]}."
        return Result(True, text, card("info", "Time passes", [t["text"] + ("" if not turned and self.c.weather == "clear" else f", {clock.WORDS[self.c.weather]}")]), changed=True)

    def npc_remember(self, name: str, note: str, kind: str = "note", attitude: str = "") -> Result:
        """Something a person will remember about the party: a promise, a favor, a slight, a debt, or how one of those ended."""
        key, note, kind = norm(name), " ".join((note or "").split()), (kind or "note").strip().lower()
        npc = next((n for n in self.c.npcs if norm(n.name) == key), None)
        if npc is None and key:                           # "Marta" for Old Marta, when that picks out one person
            near = [n for n in self.c.npcs if key in norm(n.name).split() or norm(n.name) in key]
            npc = near[0] if len(near) == 1 else None
        if npc is None:
            return fail(f"No NPC called {name!r} has been introduced. Call introduce_npc first.")
        if not note:
            return fail("Say what they will remember, in a sentence.")
        if kind not in ("promise", "kept", "broken", "favor", "slight", "debt", "note"):
            kind = "note"
        title = f"{npc.name} will remember that"
        if kind in ("kept", "broken"):                    # the end of a promise or a debt: close the latest one still open
            owed = next((m for m in reversed(npc.memories) if m.open), None)
            if owed:
                owed.open, owed.outcome = False, kind
            npc.memories.append(Memory(kind="favor" if kind == "kept" else "slight", text=note))
            title = f"{npc.name} will remember you kept your word" if kind == "kept" else f"{npc.name} won't forget that"
        else:
            npc.memories.append(Memory(kind=kind, text=note, open=kind in ("promise", "debt")))
            if kind == "slight":
                title = f"{npc.name} won't forget that"
        del npc.memories[:-12]
        attitude = (attitude or "").strip().lower()
        if attitude in ("friendly", "neutral", "wary", "hostile"):
            npc.attitude = attitude
        return Result(True, f"Remembered by {npc.name} ({npc.attitude or 'neutral'}): {note}", card("memory", title, [note], who=npc.name), changed=True)

    def introduce_npc(self, name: str, role: str = "", description: str = "", personality: str = "",
                      voice: str = "", attitude: str = "") -> Result:
        name = name.strip()
        if not name:
            return fail("The NPC needs a name.")
        npc = next((n for n in self.c.npcs if norm(n.name) == norm(name)), None)
        new = npc is None
        if new:
            npc = NPC(name=name)
            self.c.npcs.append(npc)
        first_meeting = not npc.met
        npc.met = True
        for attr, val in (("role", role), ("description", description), ("personality", personality),
                          ("voice", voice), ("attitude", attitude)):
            if val:
                setattr(npc, attr, val.strip())
        if first_meeting:
            places.note(self.c, "met", f"Met {npc.name}" + (f", {npc.role}" if npc.role else "") + ".")
        known = f" Known details — role: {npc.role or '?'}; personality: {npc.personality or '?'}" + \
            (f"; secret (DM only): {npc.secret}" if npc.secret else "") + "."
        return Result(True, f"NPC {'recorded' if new else 'updated'}: {npc.name}.{known}",
                      card("npc", npc.name, [x for x in (npc.role, npc.description) if x]) if first_meeting else None,
                      changed=True, extra={"npc_new": first_meeting, "npc_id": npc.id})

    def journal(self, title: str, text: str = "", kind: str = "note", status: str = "active") -> Result:
        title = title.strip()
        if not title:
            return fail("The journal entry needs a title.")
        kind = norm(kind) if norm(kind) in ("quest", "clue", "note") else "note"
        status = norm(status) if norm(status) in ("active", "done", "failed") else \
            ("done" if norm(status) in ("complete", "completed", "finished", "resolved") else "active")
        entry = next((j for j in self.c.journal if norm(j.title) == norm(title)), None)
        if entry:
            changed = entry.status != status
            if text:
                entry.text = text.strip()
            entry.status = status
            verb = "updated"
            line = places.journal_line(entry.kind, entry.title, status, new=False) if changed else ""
        else:
            entry = JournalEntry(kind=kind, title=title, text=text.strip(), status=status)
            self.c.journal.append(entry)
            verb = "added"
            line = places.journal_line(kind, title, status)
        if line:
            places.note(self.c, entry.kind, line)
        label = {"quest": "Quest", "clue": "Clue", "note": "Note"}[entry.kind]
        tail = "" if status == "active" else f" — {status}"
        return Result(True, f"Journal {verb}: [{label}] {entry.title}{tail}.",
                      card("journal", f"{label} {verb}: {entry.title}{tail}", [entry.text] if entry.text else []),
                      changed=True)
