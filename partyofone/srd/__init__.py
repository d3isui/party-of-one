"""Read-only access to the bundled SRD 5.1 content (sourced from Open5e)."""
from __future__ import annotations

import difflib
import json
import re
from functools import cached_property
from importlib import resources
from pathlib import Path
from typing import Any

from . import tables

KINDS = [
    "monsters", "spells", "weapons", "armor", "gear", "magic_items",
    "classes", "races", "backgrounds", "conditions", "feats", "rules",
]
# what the DM's lookup tool calls them
ALIASES = {
    "monster": "monsters", "creature": "monsters", "spell": "spells", "weapon": "weapons",
    "item": "gear", "equipment": "gear", "magic_item": "magic_items", "magic item": "magic_items",
    "condition": "conditions", "rule": "rules", "class": "classes", "race": "races",
    "background": "backgrounds", "feat": "feats",
}


def norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(text).lower()).strip()


def _singular(word: str) -> str:
    if word.endswith("ves"):
        return word[:-3] + "f"
    if word.endswith("ies"):
        return word[:-3] + "y"
    if word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def _bag(text: str) -> frozenset[str]:
    return frozenset(_singular(w) for w in norm(text).split())


class Collection:
    """A searchable list of SRD entries of one kind."""

    def __init__(self, kind: str, rows: list[dict]):
        self.kind = kind
        self.rows = rows
        self.by_key = {r["key"]: r for r in rows}
        self.by_norm: dict[str, dict] = {}
        self.by_bag: dict[frozenset[str], dict] = {}
        for r in rows:
            self.by_norm.setdefault(norm(r["name"]), r)
            self.by_bag.setdefault(_bag(r["name"]), r)

    def __iter__(self):
        return iter(self.rows)

    def __len__(self):
        return len(self.rows)

    def get(self, key: str) -> dict | None:
        return self.by_key.get(key)

    def find(self, name: str, fuzzy: bool = True) -> dict | None:
        """Best single match for a name a human or a model might type."""
        if not name:
            return None
        if name in self.by_key:
            return self.by_key[name]
        n = norm(name)
        key = n.replace(" ", "-")
        if key in self.by_key:
            return self.by_key[key]
        if n in self.by_norm:
            return self.by_norm[n]
        bag = _bag(name)
        if bag in self.by_bag:  # "light crossbow" -> "Crossbow, Light"; "goblins" -> "Goblin"
            return self.by_bag[bag]
        if not fuzzy:
            return None
        starts = [r for k, r in self.by_norm.items() if k.startswith(n)]
        if len(starts) == 1:
            return starts[0]
        close = difflib.get_close_matches(n, list(self.by_norm), n=1, cutoff=0.82)
        if close:
            return self.by_norm[close[0]]
        if starts:
            return min(starts, key=lambda r: len(r["name"]))
        return None

    def search(self, query: str, limit: int = 12) -> list[dict]:
        n = norm(query)
        if not n:
            return self.rows[:limit]
        words = n.split()
        scored = []
        for k, r in self.by_norm.items():
            if k == n:
                score = 0
            elif k.startswith(n):
                score = 1
            elif all(w in k for w in words):
                score = 2
            else:
                ratio = difflib.SequenceMatcher(None, n, k).ratio()
                if ratio < 0.72:
                    continue
                score = 3 + (1 - ratio)
            scored.append((score, len(k), r))
        scored.sort(key=lambda t: (t[0], t[1]))
        return [r for _, _, r in scored[:limit]]


class SRD:
    """Lazy loader for the data pack, plus any extra packs in the user's data dir."""

    def __init__(self, extra_dirs: list[Path] | None = None):
        self.extra_dirs = extra_dirs or []
        self._cache: dict[str, Collection] = {}

    def _load_rows(self, kind: str) -> list[dict]:
        base = resources.files("partyofone.srd") / "data" / f"{kind}.json"
        rows = json.loads(base.read_text(encoding="utf-8"))
        seen = {r["key"] for r in rows}
        for d in self.extra_dirs:
            path = Path(d) / f"{kind}.json"
            if path.is_file():
                try:
                    for r in json.loads(path.read_text(encoding="utf-8")):
                        if r.get("key") and r["key"] not in seen:
                            r.setdefault("source", Path(d).name)
                            rows.append(r)
                            seen.add(r["key"])
                except (OSError, ValueError):
                    continue
        return rows

    def collection(self, kind: str) -> Collection:
        kind = ALIASES.get(kind, kind)
        if kind not in KINDS:
            raise KeyError(f"unknown SRD category: {kind}")
        if kind not in self._cache:
            rows = self._load_rows(kind)
            if kind == "spells":
                pal = set(tables.PALADIN_SPELLS)
                for r in rows:
                    if r["key"] in pal and "paladin" not in r["classes"]:
                        r["classes"] = sorted(r["classes"] + ["paladin"])
            self._cache[kind] = Collection(kind, rows)
        return self._cache[kind]

    def __getattr__(self, name: str) -> Any:
        if name in KINDS:
            return self.collection(name)
        raise AttributeError(name)

    @cached_property
    def meta(self) -> dict:
        path = resources.files("partyofone.srd") / "data" / "meta.json"
        return json.loads(path.read_text(encoding="utf-8"))

    # --- convenience ------------------------------------------------------
    def weapon(self, name: str) -> dict | None:
        base = re.sub(r"\s*[+]\d+\s*$", "", name).strip()
        return self.weapons.find(base, fuzzy=False)

    def armor_piece(self, name: str) -> dict | None:
        base = re.sub(r"\s*[+]\d+\s*$", "", name).strip()
        found = self.armor.find(base, fuzzy=False)
        if not found and not norm(base).endswith("armor"):
            found = self.armor.find(base + " armor", fuzzy=False)
        return found

    def class_spells(self, cls: str, level: int | None = None) -> list[dict]:
        return [s for s in self.spells if cls in s["classes"] and (level is None or s["level"] == level)]

    def weapons_in(self, token: str) -> list[dict]:
        """Weapons matching a kit placeholder such as @martial_melee."""
        simple = token.startswith("@simple")
        melee_only = token.endswith("_melee")
        return [
            w for w in self.weapons
            if w["simple"] == simple and not (melee_only and w["ranged"])
            and w["name"] not in ("Staff", "Wooden Staff", "Net")
        ]


_srd: SRD | None = None


def get_srd() -> SRD:
    global _srd
    if _srd is None:
        from ..paths import pack_dirs
        _srd = SRD(pack_dirs())
    return _srd


def brief(kind: str, row: dict) -> str:
    """Compact text version of an entry, for handing to the language model."""
    kind = ALIASES.get(kind, kind)
    if kind == "monsters":
        ab = row["abilities"]
        lines = [
            f"{row['name']} — {row['size']} {row['type']}, CR {row['cr']} ({row['xp']} XP)",
            f"AC {row['ac']}, HP {row['hp']} ({row['hit_dice']}), speed "
            + ", ".join(f"{k} {v} ft" for k, v in row["speed"].items()),
            "STR {str} DEX {dex} CON {con} INT {int} WIS {wis} CHA {cha}".format(**ab),
        ]
        for label, field in (("Resist", "resist"), ("Immune", "immune"), ("Vulnerable", "vulnerable"),
                             ("Condition immune", "condition_immune")):
            if row.get(field):
                lines.append(f"{label}: {', '.join(row[field])}")
        if row.get("languages"):
            lines.append(f"Languages: {row['languages']}")
        for t in row.get("traits", []):
            lines.append(f"* {t['name']}: {t['desc']}")
        for a in row.get("actions", []):
            tag = "" if a["type"] == "action" else f" [{a['type'].replace('_', ' ')}]"
            lines.append(f"- {a['name']}{tag}: {a['desc']}")
        return "\n".join(lines)
    if kind == "spells":
        lvl = "cantrip" if row["level"] == 0 else f"level {row['level']}"
        head = (f"{row['name']} — {lvl} {row['school']}; cast: {row['casting_time']}; range: {row['range']}; "
                f"components: {row['components']}; duration: {row['duration']}"
                + ("; concentration" if row["concentration"] else "") + ("; ritual" if row["ritual"] else ""))
        text = head + "\n" + row["desc"]
        if row.get("higher_level"):
            text += "\nAt higher levels: " + row["higher_level"]
        return text
    if kind == "weapons":
        props = ", ".join(row["properties"]) or "none"
        rng = f"; range {row['range']}/{row['long_range']} ft" if row["range"] else ""
        return (f"{row['name']} — {'simple' if row['simple'] else 'martial'} "
                f"{'ranged' if row['ranged'] else 'melee'} weapon; {row['damage']} {row['damage_type']}"
                f"{rng}; properties: {props}; {row['cost']} gp")
    if kind == "armor":
        dex = " + DEX" + (f" (max {row['dex_cap']})" if row["dex_cap"] else "") if row["dex"] else ""
        return (f"{row['name']} — {row['category']} armor; AC {row['ac']}{dex}"
                + ("; stealth disadvantage" if row["stealth_disadvantage"] else "") + f"; {row['cost']} gp")
    if kind == "magic_items":
        return (f"{row['name']} — {row['category']}, {row['rarity']}"
                + (" (requires attunement)" if row["attunement"] else "") + "\n" + row["desc"])
    if kind == "rules":
        sec = f" ({row['section']})" if row.get("section") else ""
        return f"{row['name']}{sec}\n{row['desc']}"
    desc = row.get("desc", "")
    extra = ""
    if kind == "gear" and row.get("cost") is not None:
        extra = f" — {row['cost']} gp"
    return f"{row['name']}{extra}\n{desc}".strip()
