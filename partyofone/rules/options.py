"""Everything the character builder in the browser needs to offer choices."""
from __future__ import annotations

from functools import lru_cache

from ..srd import get_srd, tables as T
from . import character as C


def _short(text: str, n: int = 320) -> str:
    text = " ".join(text.split())
    return text if len(text) <= n else text[:n].rsplit(" ", 1)[0] + "…"


@lru_cache(maxsize=1)
def builder_options() -> dict:
    srd = get_srd()
    races = []
    for key, mech in T.RACES.items():
        row = srd.races.get(key)
        traits = [t for t in row["traits"] if t["name"] not in C.SKIP_TRAITS]
        if mech.get("subrace"):
            sub = next((s for s in row["subraces"] if s["key"] == mech["subrace"]), None)
            if sub:
                traits += [t for t in sub["traits"] if t["name"] not in C.SKIP_TRAITS]
        races.append({
            "key": key, "label": mech["label"], "desc": row["desc"], "bonuses": mech["bonuses"],
            "speed": mech["speed"], "size": mech["size"], "darkvision": mech.get("darkvision", 0),
            "languages": mech.get("languages", []), "skills": mech.get("skills", []),
            "choices": mech.get("choices", {}),
            "traits": [{"name": t["name"], "desc": t["desc"]} for t in traits],
        })
    classes = []
    spells: dict[str, dict] = {}
    for key, mech in T.CLASSES.items():
        row = srd.classes.get(key)
        caster = mech.get("caster")
        lim = C.spell_limits(key, 1, {a: 10 for a in T.ABILITIES})
        level1 = [{"name": f["name"], "desc": f["desc"]} for f in row["features"] if 1 in f["levels"]]
        if mech["subclass_level"] <= 1 and row["subclasses"]:
            sub = row["subclasses"][0]
            level1 += [{"name": f"{f['name']} ({sub['name']})", "desc": f["desc"]} for f in sub["features"] if 1 in f["levels"]]
        classes.append({
            "key": key, "name": row["name"], "hit_die": row["hit_die"], "saves": row["saves"],
            "skills": {"count": mech["skills"][0], "from": mech["skills"][1]},
            "armor": mech["armor"], "weapons": mech["weapons"], "tools": mech["tools"],
            "priority": mech["priority"],
            "caster": caster, "cantrips": lim["cantrips"],
            "spells": lim["spells"], "prepares": bool(caster and caster["mode"] != "known" and lim["max_level"]),
            "always_prepared": mech.get("always_prepared", {}).get(1, []),
            "fighting_style": mech.get("fighting_style") == 1,
            "expertise": mech.get("expertise", {}).get(1, 0),
            "kit": mech["kit"], "features": level1,
            "subclass": row["subclasses"][0]["name"] if row["subclasses"] else "",
            "subclass_level": mech["subclass_level"],
        })
        if caster and (lim["cantrips"] or lim["max_level"]):
            def view(s):
                return {"key": s["key"], "name": s["name"], "school": s["school"], "desc": _short(s["desc"], 420),
                        "casting_time": s["casting_time"], "range": s["range"], "duration": s["duration"],
                        "concentration": s["concentration"], "ritual": s["ritual"]}
            spells[key] = {"cantrips": [view(s) for s in srd.class_spells(key, 0)],
                           "level1": [view(s) for s in srd.class_spells(key, 1)]}
    spells["_wizard_cantrips"] = spells["wizard"]["cantrips"]
    acolyte = srd.backgrounds.get("acolyte")
    weapons = {tok: [w["name"] for w in srd.weapons_in(tok)]
               for tok in ("@simple", "@simple_melee", "@martial", "@martial_melee")}
    weapons["@instrument"] = T.INSTRUMENTS
    return {
        "abilities": [{"key": a, "name": T.ABILITY_NAMES[a]} for a in T.ABILITIES],
        "skills": [{"key": k, "name": C.skill_label(k), "ability": T.SKILLS[k]} for k in T.ALL_SKILLS],
        "languages": T.LANGUAGES, "sexes": [{"key": k, "label": v} for k, v in C.SEXES.items()], "alignments": T.ALIGNMENTS,
        "standard_array": T.STANDARD_ARRAY,
        "point_buy": {"budget": T.POINT_BUY_BUDGET, "costs": T.POINT_BUY_COST},
        "races": races, "classes": classes, "spells": spells,
        "backgrounds": [
            {"key": "acolyte", "name": "Acolyte", "desc": _short(acolyte["desc"], 500),
             "skills": ["insight", "religion"], "languages": 2},
            {"key": "custom", "name": "Custom background",
             "desc": "Name your own past — sailor, poacher, runaway noble — and choose the two skills it taught you.",
             "skills": [], "languages": 2},
        ],
        "fighting_styles": T.FIGHTING_STYLES, "pick_lists": weapons,
        "weapon_info": {w["name"]: f"{w['damage']} {w['damage_type']}" + (f", {', '.join(w['properties'])}" if w["properties"] else "")
                        for w in srd.weapons},
        "armor_info": {a["name"]: f"AC {a['ac']}" + (" + Dex" + (f" (max {a['dex_cap']})" if a["dex_cap"] else "") if a["dex"] else "")
                       for a in srd.armor},
        "packs": T.PACKS,
        "attribution": srd.meta["attribution"],
    }
