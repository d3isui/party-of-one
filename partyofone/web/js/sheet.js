// The character sheet: a paper form. Read-only in the builder; in play, most of it
// can be clicked (roll a check, tick off a spell slot, mend or mark hit points).
import { h, mod, titled, put, narration } from "./util.js";

const CONDITIONS = ["blinded", "charmed", "deafened", "frightened", "grappled", "incapacitated", "invisible",
  "paralyzed", "petrified", "poisoned", "prone", "restrained", "stunned", "unconscious", "exhaustion"];
const TIME = { action: "1 action", "bonus-action": "bonus action", reaction: "reaction", "1minute": "1 minute",
  "10minutes": "10 minutes", "1hour": "1 hour", "8hours": "8 hours", "12hours": "12 hours", "24hours": "24 hours" };

const cap1 = (t) => (t ? t[0].toUpperCase() + t.slice(1) : t);

function barClass(hp, max) {
  const f = max ? hp / max : 0;
  return "bar" + (f <= 0.25 ? " low" : f <= 0.6 ? " mid" : "");
}

function pips(max, used, onSet, label) {
  const wrap = h("span", { class: "pips", role: "group", "aria-label": label });
  if (max > 12) return h("span", {}, `${max - used} / ${max}`);
  for (let i = 0; i < max; i++) {
    const spent = i < used;
    put(wrap, h("button", {
      class: "pip" + (spent ? " used" : ""), title: spent ? "Spent — click to restore" : "Available — click to spend",
      "aria-label": `${label} ${i + 1}: ${spent ? "spent" : "available"}`, disabled: !onSet,
      onclick: () => onSet && onSet(spent ? i : i + 1),
    }));
  }
  return wrap;
}

export function renderSheet(sh, opts = {}) {
  const live = !opts.readonly;
  const el = h("article", { class: "sheet" });
  const roll = (kind, key) => live && opts.onCheck && opts.onCheck(kind, key);

  put(el, 
    h("h3", {}, sh.name || "Unnamed"),
    h("div", { class: "who" },
      `Level ${sh.level} ${sh.race_label} ${sh.class_name}` + (sh.subclass ? ` (${sh.subclass})` : ""),
      h("br"), `${sh.background}, ${sh.alignment}`,
      sh.xp_next ? [h("br"), `${sh.xp} of ${sh.xp_next} XP to level ${sh.level + 1}`] : null));
  if (live && sh.can_level_up) {
    put(el, h("button", { class: "levelup", onclick: () => opts.onLevelUp && opts.onLevelUp(sh) },
      `Level up to ${sh.level + 1}`));
  }

  // abilities
  const ab = h("div", { class: "abilities" });
  for (const [k, a] of Object.entries(sh.abilities)) {
    put(ab, h("button", { class: "abil", title: live ? `Roll a ${a.name} check` : a.name, disabled: !live,
      onclick: () => roll("check", k) },
      h("span", { class: "k" }, k.toUpperCase()), h("span", { class: "m" }, mod(a.mod)), h("span", { class: "s" }, a.score)));
  }
  put(el, ab);
  put(el, h("div", { class: "vitals" },
    h("div", { class: "vital", title: sh.ac_detail }, h("b", {}, sh.ac), h("span", {}, "Armor class")),
    h("div", { class: "vital" }, h("b", {}, mod(sh.initiative)), h("span", {}, "Initiative")),
    h("div", { class: "vital" }, h("b", {}, sh.speed), h("span", {}, "Speed (ft)")),
    h("div", { class: "vital" }, h("b", {}, mod(sh.prof_bonus)), h("span", {}, "Proficiency"))));

  // hit points
  const hp = h("div", { class: "hpbox" });
  const setHp = (v) => opts.onPatch && opts.onPatch({ hp: Math.max(0, Math.min(sh.max_hp, v)) });
  put(hp, 
    h("div", {}, h("span", { class: "num" }, sh.hp, h("small", {}, ` / ${sh.max_hp}`)),
      sh.temp_hp ? h("div", { class: "temp" }, `+${sh.temp_hp} temporary`) : null),
    h("div", {}, h("div", { class: barClass(sh.hp, sh.max_hp) }, h("i", { style: `width:${Math.round(100 * sh.hp / Math.max(1, sh.max_hp))}%` })),
      h("div", { class: "muted", style: "font-size:.76rem;margin-top:.2rem" },
        `Hit dice: ${sh.hit_dice_left}/${sh.level} d${sh.hit_die}`)),
    live ? h("div", {},
      h("button", { class: "mini", title: "Lose 1 hit point", "aria-label": "Lose 1 hit point", onclick: () => setHp(sh.hp - 1) }, "−"), " ",
      h("button", { class: "mini", title: "Regain 1 hit point", "aria-label": "Regain 1 hit point", onclick: () => setHp(sh.hp + 1) }, "+"), " ",
      h("button", { class: "mini", title: "Set hit points", "aria-label": "Set hit points", onclick: () => {
        const v = prompt(`Hit points for ${sh.name} (0–${sh.max_hp})`, sh.hp);
        if (v !== null && v.trim() !== "" && !isNaN(+v)) setHp(Math.round(+v));
      } }, "="))
      : null);
  put(el, hp);
  if (sh.status === "dying" || sh.status === "stable") {
    put(el, h("div", { class: "death" }, sh.status === "stable" ? "Unconscious, stable" :
      `Dying — death saves: ${sh.death_saves.successes} ✓  ${sh.death_saves.failures} ✗`));
  } else if (sh.status === "dead") put(el, h("div", { class: "death" }, "Dead"));

  // conditions
  if (live || sh.conditions.length || sh.concentrating) {
    const tags = h("div", { class: "tags", style: "margin-top:.5rem" });
    for (const c of sh.conditions) {
      put(tags, h("button", { class: "tag cond", title: "Remove", disabled: !live,
        onclick: () => opts.onPatch && opts.onPatch({ conditions: sh.conditions.filter((x) => x !== c) }) }, c + (live ? " ×" : "")));
    }
    if (sh.concentrating) put(tags, h("span", { class: "tag" }, `concentrating: ${sh.concentrating}`));
    if (live) {
      const sel = h("select", { style: "width:auto;font-size:.82rem;padding:.05em 1.5em .05em .5em;border-radius:99px", "aria-label": "Add a condition",
        onchange: (e) => { if (e.target.value) opts.onPatch({ conditions: [...sh.conditions, e.target.value] }); } },
        h("option", { value: "" }, "+ condition"),
        CONDITIONS.filter((c) => !sh.conditions.includes(c)).map((c) => h("option", { value: c }, c)));
      put(tags, sel);
    }
    put(el, tags);
  }

  // saves and skills
  const saves = h("div", {}, h("h4", {}, "Saving throws"));
  for (const s of sh.saves) {
    put(saves, h("button", { class: "row rollable", disabled: !live, onclick: () => roll("save", s.key) },
      h("span", { class: "dot" + (s.proficient ? " on" : "") }), h("span", { class: "v" }, mod(s.bonus)), h("span", {}, s.name)));
  }
  put(saves, h("h4", {}, "Senses"),
    h("div", {}, `Passive Perception ${sh.passive_perception}`),
    sh.darkvision ? h("div", {}, `Darkvision ${sh.darkvision} ft`) : null,
    sh.resist.length ? h("div", {}, `Resists ${sh.resist.join(", ")}`) : null);
  const skills = h("div", {}, h("h4", {}, "Skills"));
  for (const s of sh.skills) {
    put(skills, h("button", { class: "row rollable", disabled: !live, title: `${s.name} (${s.ability.toUpperCase()})` + (s.expertise ? ", expertise" : s.proficient ? ", proficient" : ""),
      onclick: () => roll("check", s.key) },
      h("span", { class: "dot" + (s.expertise ? " ex" : s.proficient ? " on" : "") }), h("span", { class: "v" }, mod(s.bonus)),
      h("span", {}, s.name)));
  }
  put(el, h("div", { class: "two" }, saves, skills));

  // attacks
  put(el, h("h4", {}, "Attacks"));
  for (const a of sh.attacks) {
    put(el, h("button", { class: "atk rollable", disabled: !live, title: live ? "Put this attack in the message box" : "",
      onclick: () => live && opts.onAttack && opts.onAttack(a) },
      h("b", {}, a.name), h("span", { class: "hit" }, mod(a.to_hit)),
      h("span", { class: "dmg" }, `${a.damage} ${a.damage_type}`)));
  }
  if (sh.sneak_attack) put(el, h("div", { class: "muted" }, `Sneak Attack ${sh.sneak_attack}`));
  if (sh.rage_damage) put(el, h("div", { class: "muted" }, `Rage damage +${sh.rage_damage}`));

  // limited features
  const res = Object.entries(sh.resources || {});
  if (res.length) {
    put(el, h("h4", {}, "Limited features"));
    for (const [name, r] of res) {
      put(el, h("div", { class: "res" }, h("span", {}, name, " ", h("small", {}, `${r.recharge} rest`)),
        pips(r.max, r.used || 0, live ? (n) => opts.onPatch({ resources_used: { [name]: n } }) : null, name)));
    }
  }

  // spells
  const sc = sh.spellcasting;
  if (sh.spells.length || (sc && sc.slots.length)) {
    const head = h("h4", {}, "Spells");
    if (sc) put(head, h("span", {}, `${sc.ability_name}, save DC ${sc.dc}, attack ${mod(sc.attack)}`));
    put(el, head);
    if (live && sc && (sc.pending.cantrips || sc.pending.spells || sc.pending.prepared || sc.mode !== "known")) {
      const open = sc.pending.cantrips + sc.pending.spells + sc.pending.prepared;
      put(el, h("div", { style: "margin-bottom:.3rem" },
        h("button", { class: "link", onclick: () => opts.onSpells && opts.onSpells(sh) },
          open ? `Choose spells (${open} open)` : sc.mode === "known" ? "Change spells" : "Change prepared spells")));
    }
    const levels = [...new Set([...sh.spells.map((s) => s.level), ...(sc ? sc.slots.map((s) => s.level) : [])])].sort((a, b) => a - b);
    for (const lv of levels) {
      const slot = sc && sc.slots.find((s) => s.level === lv);
      put(el, h("div", { class: "lvl" }, lv === 0 ? "Cantrips" : `Level ${lv}`,
        slot ? pips(slot.max, slot.used, live ? (n) => opts.onPatch({ slots_used: { [lv]: n } }) : null, `Level ${lv} slot`) : null));
      for (const s of sh.spells.filter((x) => x.level === lv)) {
        const bits = [];
        if (s.attack !== undefined) bits.push(`${mod(s.attack)} to hit`);
        if (s.save) bits.push(`${s.save.ability.toUpperCase()} save ${s.save.dc}`);
        if (s.damage) bits.push(`${s.damage} ${s.damage_type || ""}`.trim());
        put(el, h("details", { class: "spell" },
          h("summary", {}, h("span", {}, s.name, s.concentration ? " ◇" : ""), h("small", {}, bits.join(", "))),
          h("div", { class: "body" },
            h("div", { class: "meta" }, [cap1(TIME[s.casting_time] || s.casting_time), "range " + s.range.toLowerCase(), s.duration + (s.concentration ? " (concentration)" : ""), s.components, s.tag].filter(Boolean).join(", ")),
            narration(s.desc + (s.higher_level ? "\n\nAt higher levels: " + s.higher_level : "")),
            live ? h("div", { style: "margin-top:.4rem" }, h("button", { class: "btn small", onclick: () => opts.onCast && opts.onCast(s) }, `Cast ${s.name}`)) : null)));
      }
    }
    if (sc && sc.unprepared.length) {
      put(el, h("div", { class: "muted", style: "margin-top:.3rem" }, "In the spellbook, not prepared: " + sc.unprepared.map((s) => s.name).join(", ")));
    }
  }

  // features
  if (sh.features.length) {
    put(el, h("h4", {}, "Features and traits"));
    for (const f of sh.features) {
      put(el, h("details", { class: "feat" }, h("summary", {}, f.name, " ", h("small", {}, f.source)), h("div", { class: "fdesc" }, narration(f.desc))));
    }
  }

  // equipment
  put(el, h("h4", {}, "Equipment", h("span", {}, `${sh.gold} gp`)));
  for (const it of sh.inventory) {
    const worn = it.name === sh.armor ? " (worn)" : it.name.toLowerCase() === "shield" && sh.shield ? " (carried)" : "";
    put(el, h("div", { class: "inv", title: it.note || "" },
      h("span", {}, it.name, it.qty > 1 ? ` ×${it.qty}` : "", h("small", {}, worn)),
      live ? h("button", { class: "link", "aria-label": `Remove ${it.name}`, onclick: () => opts.onPatch({ remove_item: it.name, quantity: 1 }) }, "remove") : null));
  }
  if (live) {
    const input = h("input", { type: "text", placeholder: "Add an item…", "aria-label": "Add an item" });
    put(el, h("form", { class: "inline-form", onsubmit: (e) => { e.preventDefault(); if (input.value.trim()) opts.onPatch({ add_item: input.value.trim() }); } },
      input, h("button", { class: "btn small" }, "Add")));
  }

  // proficiencies
  put(el, h("h4", {}, "Proficiencies and languages"));
  const p = sh.proficiencies;
  const line = (label, arr) => arr && arr.length ? h("div", {}, h("b", {}, label + ": "), arr.map(titled).join(", ")) : null;
  put(el, line("Armor", p.armor), line("Weapons", p.weapons), line("Tools", p.tools), line("Languages", sh.languages));

  // persona
  const per = sh.persona || {};
  const pl = [["Gender and sex", sh.identity ? sh.identity[0].toUpperCase() + sh.identity.slice(1) : ""], ["Appearance", per.appearance], ["Personality", per.personality], ["Voice", per.voice], ["Speech", per.speech], ["Backstory", per.backstory], ["Ideal", per.ideal], ["Bond", per.bond], ["Flaw", per.flaw]]
    .filter(([, v]) => v);
  if (pl.length) {
    put(el, h("h4", {}, "Character"));
    for (const [k, v] of pl) put(el, h("div", {}, h("b", {}, k + ": "), v));
  }
  if (live) {
    const ta = h("textarea", { rows: 3, placeholder: "Notes…", "aria-label": "Notes", value: sh.notes || "",
      onchange: (e) => opts.onPatch({ notes: e.target.value }) });
    put(el, h("h4", {}, "Notes"), ta);
  }
  return el;
}
