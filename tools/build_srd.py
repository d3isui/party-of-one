#!/usr/bin/env python3
"""Convert a document from a clone of open5e/open5e-api into the game's data format.

Rebuild the bundled SRD 5.1 pack:

    git clone --depth 1 https://github.com/open5e/open5e-api
    python3 -I tools/build_srd.py open5e-api partyofone/srd/data

Add another Open5e document as an extra content pack (monsters, spells and magic
items from packs are merged into the game at start-up):

    python3 -I tools/build_srd.py open5e-api ~/.local/share/partyofone/packs/tob kobold-press/tob

The third argument is a folder under open5e-api/data/v2/. No network access is used.
"""
from __future__ import annotations

import collections
import json
import os
import re
import sys

ABIL = {
    "strength": "str", "dexterity": "dex", "constitution": "con",
    "intelligence": "int", "wisdom": "wis", "charisma": "cha",
}
SKILLS = [
    "acrobatics", "animal_handling", "arcana", "athletics", "deception",
    "history", "insight", "intimidation", "investigation", "medicine",
    "nature", "perception", "performance", "persuasion", "religion",
    "sleight_of_hand", "stealth", "survival",
]
XP_BY_CR = {
    0: 10, 0.125: 25, 0.25: 50, 0.5: 100, 1: 200, 2: 450, 3: 700, 4: 1100,
    5: 1800, 6: 2300, 7: 2900, 8: 3900, 9: 5000, 10: 5900, 11: 7200,
    12: 8400, 13: 10000, 14: 11500, 15: 13000, 16: 15000, 17: 18000,
    18: 20000, 19: 22000, 20: 25000, 21: 33000, 22: 41000, 23: 50000,
    24: 62000, 25: 75000, 26: 90000, 27: 105000, 28: 120000, 29: 135000,
    30: 155000,
}


def clean(text):
    if text is None:
        return ""
    return str(text).replace("\r\n", "\n").replace("\r", "\n").replace("\u2019", "'").strip()


def slug(pk):
    """srd_goblin -> goblin ; srd-2014_blinded -> blinded"""
    return re.sub(r"^[a-z0-9-]+?_", "", pk, count=1)


def num(value):
    if value in (None, ""):
        return None
    f = float(value)
    return int(f) if f == int(f) else f


# "5 (1d6 + 2) slashing damage"; some third-party text drops the type on the first part
DMG_RE = re.compile(r"(\d+) \((\d+d\d+(?:\s*[+-]\s*\d+)?)\)(?: ([a-z]+)(?: or [a-z]+)? damage|(?= plus\b))")
FLAT_RE = re.compile(r"Hit: (\d+) ([a-z]+) damage")


def parse_attack(desc):
    """Pull to-hit and damage out of a stat-block attack line."""
    m = re.search(r"([+-]\d+) to hit", desc)
    if not m:
        return None
    kind = "melee"
    head = desc[:40].lower()
    if head.startswith("ranged"):
        kind = "ranged"
    elif head.startswith("melee or ranged"):
        kind = "melee_or_ranged"
    if "spell attack" in head:
        kind += "_spell"
    hit_part = desc.split("Hit:", 1)[1] if "Hit:" in desc else ""
    # only read damage up to the first sentence that starts a rider/save
    first = re.split(r"(?<=damage)[.,] (?=If|The target|and the target|Instead)", hit_part, maxsplit=1)[0]
    # "5 (1d8 + 1) slashing damage, or 6 (1d10 + 1) slashing damage if used with two hands": keep the first
    first = re.split(r",? or (?=\d+ \()", first, maxsplit=1)[0]
    damage = [
        {"dice": d.replace(" ", ""), "type": t or ""} for _, d, t in DMG_RE.findall(first)
    ]
    if not damage:
        fm = FLAT_RE.search("Hit:" + first)
        if fm:
            damage = [{"dice": fm.group(1), "type": fm.group(2)}]
    out = {"to_hit": int(m.group(1)), "kind": kind, "damage": damage}
    r = re.search(r"reach (\d+) ft", desc)
    if r:
        out["reach"] = int(r.group(1))
    r = re.search(r"range (\d+)(?:/(\d+))? ft", desc)
    if r:
        out["range"] = int(r.group(1))
        if r.group(2):
            out["long_range"] = int(r.group(2))
    return out


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    repo, out_dir = sys.argv[1], sys.argv[2]
    doc_path = sys.argv[3] if len(sys.argv) > 3 else "wizards-of-the-coast/srd-2014"
    src = os.path.join(repo, "data", "v2", doc_path)

    if not os.path.isdir(src):
        sys.exit(f"No such document folder: {src}")

    def load(name):
        path = os.path.join(src, name + ".json")
        if not os.path.exists(path):   # third-party documents carry only some kinds of content
            return []
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)

    def write(name, data):
        if not data:
            return
        os.makedirs(out_dir, exist_ok=True)
        path = os.path.join(out_dir, name + ".json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, separators=(",", ":"))
        print(f"{name:14s} {len(data):5d} entries  {os.path.getsize(path) / 1024:8.1f} KB")

    # ---- monsters ---------------------------------------------------------
    actions = collections.defaultdict(list)
    for a in sorted(load("CreatureAction"), key=lambda r: r["fields"].get("order_in_statblock") or 0):
        f = a["fields"]
        desc = clean(f["desc"])
        entry = {"name": f["name"], "desc": desc, "type": (f.get("action_type") or "ACTION").lower()}
        atk = parse_attack(desc)
        if atk:
            entry["attack"] = atk
        if f.get("uses_type"):
            entry["uses"] = f"{f['uses_type']} {f.get('uses_param') or ''}".strip()
        if f.get("legendary_action_cost"):
            entry["cost"] = f["legendary_action_cost"]
        actions[f["parent"]].append(entry)
    traits = collections.defaultdict(list)
    for t in load("CreatureTrait"):
        traits[t["fields"]["parent"]].append({"name": t["fields"]["name"], "desc": clean(t["fields"]["desc"])})

    monsters = []
    for c in load("Creature"):
        f = c["fields"]
        cr = float(f["challenge_rating"])
        speed = {k: int(f[k]) for k in ("walk", "fly", "swim", "climb", "burrow") if f.get(k)}
        senses = {}
        for key in ("darkvision", "blindsight", "tremorsense", "truesight"):
            if f.get(key + "_range"):
                senses[key] = int(f[key + "_range"])
        senses["passive_perception"] = f.get("passive_perception")
        monsters.append({
            "key": slug(c["pk"]),
            "name": f["name"],
            "size": f["size"],
            "type": f["type"],
            "alignment": f.get("alignment") or "",
            "ac": f["armor_class"],
            "ac_detail": f.get("armor_detail") or "",
            "hp": f["hit_points"],
            "hit_dice": f.get("hit_dice") or "",
            "speed": speed,
            "abilities": {short: f[f"ability_score_{long}"] for long, short in ABIL.items()},
            "saves": {short: f[f"saving_throw_{long}"] for long, short in ABIL.items()
                      if f.get(f"saving_throw_{long}") is not None},
            "skills": {s: f[f"skill_bonus_{s}"] for s in SKILLS if f.get(f"skill_bonus_{s}") is not None},
            "senses": senses,
            "languages": f.get("languages_desc") or "",
            "cr": int(cr) if cr == int(cr) else cr,
            "xp": XP_BY_CR.get(cr, 0),
            "resist": f.get("damage_resistances") or [],
            "immune": f.get("damage_immunities") or [],
            "vulnerable": f.get("damage_vulnerabilities") or [],
            "condition_immune": f.get("condition_immunities") or [],
            "nonmagical_resist": bool(f.get("nonmagical_attack_resistance")),
            "nonmagical_immune": bool(f.get("nonmagical_attack_immunity")),
            "traits": traits.get(c["pk"], []),
            "actions": actions.get(c["pk"], []),
            "environments": [e for e in (f.get("environments") or []) if not e.startswith("srd_")],
        })
    monsters.sort(key=lambda m: m["name"])
    write("monsters", monsters)

    # ---- spells -----------------------------------------------------------
    scaling = collections.defaultdict(lambda: {"slot": {}, "level": {}})
    for o in load("SpellCastingOption"):
        f = o["fields"]
        if not f.get("damage_roll"):
            continue
        kind, _, n = f["type"].rpartition("_")
        if kind == "slot_level":
            scaling[f["parent"]]["slot"][int(n)] = f["damage_roll"].replace(" ", "")
        elif kind == "player_level":
            scaling[f["parent"]]["level"][int(n)] = f["damage_roll"].replace(" ", "")
    spells = []
    for s in load("Spell"):
        f = s["fields"]
        comps = "".join(c for c, flag in (("V", f["verbal"]), ("S", f["somatic"]), ("M", f["material"])) if flag)
        entry = {
            "key": slug(s["pk"]),
            "name": f["name"],
            "level": f["level"],
            "school": f["school"],
            "casting_time": f["casting_time"],
            "range": f.get("range_text") or "",
            "components": comps,
            "material": f.get("material_specified") or "",
            "duration": f["duration"],
            "concentration": bool(f["concentration"]),
            "ritual": bool(f["ritual"]),
            "classes": sorted(slug(c) for c in f.get("classes") or []),
            "desc": clean(f["desc"]),
            "higher_level": clean(f.get("higher_level")),
            "attack_roll": bool(f.get("attack_roll")),
            "save": ABIL.get(f.get("saving_throw_ability") or "", ""),
            "damage": (f.get("damage_roll") or "").replace(" ", ""),
            "damage_types": f.get("damage_types") or [],
        }
        sc = scaling.get(s["pk"])
        if sc:
            lv = sc["level"]
            # collapse per-level cantrip scaling to its breakpoints
            brk, last = {}, None
            for n in sorted(lv):
                if lv[n] != last:
                    brk[n] = last = lv[n]
            entry["scaling"] = {"slot": sc["slot"], "level": brk}
        spells.append(entry)
    spells.sort(key=lambda x: (x["level"], x["name"]))
    write("spells", spells)

    # ---- equipment --------------------------------------------------------
    prop_names = {p["pk"]: p["fields"]["name"] for p in load("WeaponProperty")}
    props = collections.defaultdict(list)
    for a in load("WeaponPropertyAssignment"):
        f = a["fields"]
        name = prop_names[f["property"]].lower()
        props[f["weapon"]].append({"name": name, "detail": f.get("detail") or ""})
    weapon_stats = {w["pk"]: w["fields"] for w in load("Weapon")}
    armor_stats = {a["pk"]: a["fields"] for a in load("Armor")}
    weapons, armor, gear = [], [], []
    for it in load("Item"):
        f = it["fields"]
        base = {"key": slug(it["pk"]), "name": f["name"], "cost": num(f.get("cost")),
                "weight": num(f.get("weight")), "desc": clean(f.get("desc"))}
        if f.get("weapon"):
            w = weapon_stats[f["weapon"]]
            plist = props.get(f["weapon"], [])
            pnames = [p["name"] for p in plist]
            versatile = next((p["detail"] for p in plist if p["name"] == "versatile"), "")
            ranged = "ammunition" in pnames or (w["range"] and "thrown" not in pnames and f["name"] != "Net")
            base.update({
                "damage": w["damage_dice"], "damage_type": w["damage_type"],
                "simple": bool(w["is_simple"]), "ranged": bool(ranged),
                "properties": sorted(p for p in pnames if p != "range"),
                "versatile": versatile,
                "range": int(w["range"]) if w["range"] else 0,
                "long_range": int(w["long_range"]) if w["long_range"] else 0,
            })
            weapons.append(base)
        elif f.get("armor"):
            a = armor_stats[f["armor"]]
            if a["ac_add_dexmod"] and a["ac_cap_dexmod"] is None:
                cat = "light"
            elif a["ac_add_dexmod"]:
                cat = "medium"
            else:
                cat = "heavy"
            base.update({
                "category": cat, "ac": a["ac_base"], "dex": bool(a["ac_add_dexmod"]),
                "dex_cap": a["ac_cap_dexmod"],
                "stealth_disadvantage": bool(a["grants_stealth_disadvantage"]),
                "str_req": a["strength_score_required"] or 0,
            })
            armor.append(base)
        else:
            base["category"] = f.get("category") or "gear"
            gear.append(base)
    weapons.sort(key=lambda x: x["name"])
    armor.sort(key=lambda x: (["light", "medium", "heavy"].index(x["category"]), x["ac"]))
    gear.sort(key=lambda x: x["name"])
    write("weapons", weapons)
    write("armor", armor)
    write("gear", gear)

    magic = []
    for it in load("MagicItem"):
        f = it["fields"]
        magic.append({"key": slug(it["pk"]), "name": f["name"], "category": f.get("category") or "",
                      "rarity": f.get("rarity") or "", "attunement": bool(f.get("requires_attunement")),
                      "desc": clean(f.get("desc"))})
    magic.sort(key=lambda x: x["name"])
    write("magic_items", magic)

    # ---- classes ----------------------------------------------------------
    feats_by_parent = collections.defaultdict(list)
    items_by_feature = collections.defaultdict(list)
    for i in load("ClassFeatureItem"):
        items_by_feature[i["fields"]["parent"]].append(i["fields"])
    for ft in load("ClassFeature"):
        feats_by_parent[ft["fields"]["parent"]].append(ft)

    def class_block(pk):
        features, columns, texts = [], {}, {}
        for ft in feats_by_parent.get(pk, []):
            f = ft["fields"]
            rows = sorted(items_by_feature.get(ft["pk"], []), key=lambda r: r["level"])
            ftype = (f.get("feature_type") or "").upper()
            desc = clean(f["desc"])
            if desc == "[Column data]" or any(r.get("column_value") is not None for r in rows):
                col = {}
                for r in rows:
                    if r.get("column_value") is not None:
                        col.setdefault(str(r["level"]), r["column_value"])
                columns[f["name"]] = col
                continue
            if ftype in ("PROFICIENCIES", "STARTING_EQUIPMENT") or f["name"] in ("Proficiencies", "Equipment", "Hit Points"):
                texts[f["name"].lower().replace(" ", "_")] = desc
                continue
            levels = sorted({r["level"] for r in rows})
            entry = {"name": f["name"], "desc": desc, "levels": levels}
            details = {str(r["level"]): r["detail"] for r in rows if r.get("detail")}
            if details:
                entry["details"] = details
            features.append(entry)
        features.sort(key=lambda e: (e["levels"][0] if e["levels"] else 99, e["name"]))
        return features, columns, texts

    classes, subs = {}, collections.defaultdict(list)
    for c in load("CharacterClass"):
        f = c["fields"]
        features, columns, texts = class_block(c["pk"])
        entry = {"key": slug(c["pk"]), "name": f["name"], "features": features}
        if f.get("subclass_of"):
            subs[slug(f["subclass_of"])].append(entry)
        else:
            entry.update({
                "hit_die": int(f["hit_dice"].lstrip("Dd")),
                "saves": sorted(f["saving_throws"]),
                "columns": columns,
                "proficiencies_text": texts.get("proficiencies", ""),
                "equipment_text": texts.get("equipment", ""),
            })
            classes[entry["key"]] = entry
    for key, entry in classes.items():
        entry["subclasses"] = subs.get(key, [])
    write("classes", sorted(classes.values(), key=lambda x: x["name"]))

    # ---- races ------------------------------------------------------------
    trait_by_parent = collections.defaultdict(list)
    for t in load("SpeciesTrait"):
        trait_by_parent[t["fields"]["parent"]].append({"name": t["fields"]["name"], "desc": clean(t["fields"]["desc"])})
    races, subraces = {}, collections.defaultdict(list)
    for s in load("Species"):
        f = s["fields"]
        entry = {"key": slug(s["pk"]), "name": f["name"], "desc": clean(f["desc"]),
                 "traits": trait_by_parent.get(s["pk"], [])}
        if f.get("subspecies_of"):
            subraces[slug(f["subspecies_of"])].append(entry)
        else:
            races[entry["key"]] = entry
    for key, entry in races.items():
        entry["subraces"] = subraces.get(key, [])
    write("races", sorted(races.values(), key=lambda x: x["name"]))

    # ---- backgrounds, conditions, feats, rules ----------------------------
    ben = collections.defaultdict(list)
    for b in load("BackgroundBenefit"):
        f = b["fields"]
        ben[f["parent"]].append({"name": f["name"], "type": f.get("type") or "", "desc": clean(f["desc"])})
    write("backgrounds", [
        {"key": slug(b["pk"]), "name": b["fields"]["name"], "desc": clean(b["fields"]["desc"]),
         "benefits": ben.get(b["pk"], [])}
        for b in load("Background")
    ])
    write("conditions", sorted(
        ({"key": c["fields"]["describes"], "name": c["fields"]["describes"].title(), "desc": clean(c["fields"]["desc"])}
         for c in load("ConditionDescription")), key=lambda x: x["name"]))
    fben = collections.defaultdict(list)
    for b in load("FeatBenefit"):
        fben[b["fields"]["parent"]].append(clean(b["fields"]["desc"]))
    write("feats", [
        {"key": slug(x["pk"]), "name": x["fields"]["name"], "prerequisite": x["fields"].get("prerequisite") or "",
         "desc": clean(x["fields"]["desc"]), "benefits": fben.get(x["pk"], [])}
        for x in load("Feat")
    ])
    set_names = {r["pk"]: r["fields"]["name"] for r in load("RuleSet")}
    rules = [{"key": slug(r["pk"]), "name": r["fields"]["name"], "section": "", "desc": clean(r["fields"]["desc"])}
             for r in load("RuleSet")]
    for r in sorted(load("Rule"), key=lambda r: (r["fields"].get("ruleset") or "", r["fields"].get("index") or 0)):
        f = r["fields"]
        rules.append({"key": slug(r["pk"]), "name": f["name"], "section": set_names.get(f.get("ruleset"), ""),
                      "desc": clean(f["desc"])})
    write("rules", rules)

    docs = load("Document")
    if not docs:
        return
    doc = docs[0]["fields"]
    is_srd = doc_path.endswith("srd-2014")
    write("meta", {
        "document": doc["name"],
        "display_name": doc.get("display_name"),
        "source": "Open5e (https://open5e.com) fixtures, api_v2 / " + doc_path,
        "permalink": doc.get("permalink"),
        "licenses": doc.get("licenses"),
        "author": doc.get("author"),
        "publisher": doc.get("publisher"),
        "attribution": (
            f"Content from {doc['name']} ({doc.get('publisher')}), via Open5e. Check the licences listed "
            "for this document before redistributing it."
        ) if not is_srd else (
            "This work includes material taken from the System Reference Document 5.1 "
            "(\"SRD 5.1\") by Wizards of the Coast LLC and available at "
            "https://dnd.wizards.com/resources/systems-reference-document. The SRD 5.1 is "
            "licensed under the Creative Commons Attribution 4.0 International License "
            "available at https://creativecommons.org/licenses/by/4.0/legalcode."
        ),
    })


if __name__ == "__main__":
    main()
