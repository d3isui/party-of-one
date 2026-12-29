"""Dice: parsing and rolling expressions like ``2d6+3`` or ``4d6kh3``."""
from __future__ import annotations

import random
import re
from dataclasses import dataclass, field

_TERM = re.compile(
    r"\s*([+-]?)\s*(?:(\d*)d(\d+)(?:(kh|kl)(\d+))?|(\d+))\s*", re.IGNORECASE
)
MAX_DICE = 200
MAX_SIDES = 1000

_shared = random.Random()


class DiceError(ValueError):
    pass


@dataclass
class Term:
    sign: int
    count: int = 0
    sides: int = 0
    keep: str = ""
    keep_n: int = 0
    flat: int = 0
    rolls: list[int] = field(default_factory=list)
    kept: list[int] = field(default_factory=list)

    @property
    def is_dice(self) -> bool:
        return self.sides > 0

    @property
    def value(self) -> int:
        return self.sign * (sum(self.kept) if self.is_dice else self.flat)

    def label(self) -> str:
        if not self.is_dice:
            return str(self.flat)
        keep = f"{self.keep}{self.keep_n}" if self.keep else ""
        return f"{self.count}d{self.sides}{keep}"


@dataclass
class Roll:
    expression: str
    terms: list[Term]
    total: int

    @property
    def dice(self) -> list[dict]:
        return [
            {"die": t.label(), "sides": t.sides, "rolls": t.rolls, "kept": t.kept, "sign": t.sign}
            for t in self.terms if t.is_dice
        ]

    @property
    def modifier(self) -> int:
        return sum(t.value for t in self.terms if not t.is_dice)

    def detail(self) -> str:
        """Human-readable breakdown: ``2d6 (3, 5) + 3 = 11``."""
        parts = []
        for i, t in enumerate(self.terms):
            sign = "- " if t.sign < 0 else ("+ " if i else "")
            if t.is_dice:
                shown = ", ".join(str(r) for r in t.rolls)
                parts.append(f"{sign}{t.label()} ({shown})")
            else:
                parts.append(f"{sign}{t.flat}")
        return f"{' '.join(parts)} = {self.total}"

    def to_dict(self) -> dict:
        return {"expression": self.expression, "total": self.total, "dice": self.dice,
                "modifier": self.modifier, "detail": self.detail()}


def parse(expression: str) -> list[Term]:
    text = str(expression).strip().lower().replace("×", "*").replace("−", "-")
    if not text:
        raise DiceError("empty dice expression")
    pos, terms = 0, []
    while pos < len(text):
        m = _TERM.match(text, pos)
        if not m or m.end() == pos:
            raise DiceError(f"can't read dice expression {expression!r}")
        if terms and not m.group(1):
            raise DiceError(f"missing + or - in dice expression {expression!r}")
        sign = -1 if m.group(1) == "-" else 1
        if m.group(3):
            count = int(m.group(2) or 1)
            sides = int(m.group(3))
            if not 1 <= count <= MAX_DICE or not 1 <= sides <= MAX_SIDES:
                raise DiceError(f"dice out of range in {expression!r}")
            keep, keep_n = (m.group(4) or ""), int(m.group(5) or 0)
            if keep and not 1 <= keep_n <= count:
                raise DiceError(f"bad keep count in {expression!r}")
            terms.append(Term(sign, count, sides, keep, keep_n))
        else:
            terms.append(Term(sign, flat=int(m.group(6))))
        pos = m.end()
    return terms


def is_valid(expression: str) -> bool:
    try:
        parse(expression)
        return True
    except DiceError:
        return False


def roll(expression: str | int, rng: random.Random | None = None, crit: bool = False,
         reroll_below: int = 0) -> Roll:
    """Roll an expression. ``crit`` doubles the number of dice (not modifiers)."""
    rng = rng or _shared
    expression = str(expression)
    terms = parse(expression)
    for t in terms:
        if not t.is_dice:
            continue
        n = t.count * 2 if crit else t.count
        t.rolls = [rng.randint(1, t.sides) for _ in range(n)]
        if reroll_below:  # Great Weapon Fighting: reroll 1s and 2s once
            t.rolls = [rng.randint(1, t.sides) if r <= reroll_below else r for r in t.rolls]
        if t.keep == "kh":
            t.kept = sorted(t.rolls, reverse=True)[: t.keep_n * (2 if crit else 1)]
        elif t.keep == "kl":
            t.kept = sorted(t.rolls)[: t.keep_n * (2 if crit else 1)]
        else:
            t.kept = list(t.rolls)
    total = sum(t.value for t in terms)
    shown = expression if not crit else f"{expression} (crit)"
    return Roll(shown, terms, total)


@dataclass
class D20:
    rolls: list[int]
    natural: int
    modifier: int
    mode: str  # normal | advantage | disadvantage

    @property
    def total(self) -> int:
        return self.natural + self.modifier

    def detail(self) -> str:
        mod = f" {'+' if self.modifier >= 0 else '-'} {abs(self.modifier)}" if self.modifier else ""
        if self.mode == "normal":
            return f"d20 ({self.natural}){mod} = {self.total}"
        a, b = self.rolls
        return f"d20 {self.mode} ({a}, {b} → {self.natural}){mod} = {self.total}"

    def to_dict(self) -> dict:
        return {"rolls": self.rolls, "natural": self.natural, "modifier": self.modifier,
                "mode": self.mode, "total": self.total, "detail": self.detail()}


def combine_mode(*modes: str | None, adv: int = 0, dis: int = 0) -> str:
    """Advantage and disadvantage from any number of sources cancel to a normal roll."""
    for m in modes:
        if m == "advantage":
            adv += 1
        elif m == "disadvantage":
            dis += 1
    if adv and dis:
        return "normal"
    return "advantage" if adv else "disadvantage" if dis else "normal"


def d20(modifier: int = 0, mode: str = "normal", rng: random.Random | None = None) -> D20:
    rng = rng or _shared
    mode = mode if mode in ("advantage", "disadvantage") else "normal"
    if mode == "normal":
        r = rng.randint(1, 20)
        return D20([r], r, modifier, mode)
    a, b = rng.randint(1, 20), rng.randint(1, 20)
    return D20([a, b], max(a, b) if mode == "advantage" else min(a, b), modifier, mode)


def average(expression: str) -> float:
    return sum(
        t.sign * ((t.keep_n or t.count) * (t.sides + 1) / 2 if t.is_dice else t.flat)
        for t in parse(expression)
    )


def fmt_mod(n: int) -> str:
    return f"+{n}" if n >= 0 else str(n)
