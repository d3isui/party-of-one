// New adventure: what kind of story, who you are, who comes with you.
import { api } from "./api.js";
import { h, clear, debounce, toast, titled, mod, svg, put } from "./util.js";
import { renderSheet } from "./sheet.js";

const plain = (t) => { const s = t.replace(/#+\s*/g, "").replace(/\*\*/g, "").replace(/\s+/g, " "); return s.length > 300 ? s.slice(0, 300).replace(/\s\S*$/, "") + "…" : s; };
const TONES = ["heroic", "grim", "mysterious", "swashbuckling", "whimsical", "horror", "political intrigue", "dungeon crawl"];
const IDEAS = [
  "A heist on a floating bank during a thunderstorm festival.",
  "A haunted lighthouse whose keeper keeps writing letters after his death.",
  "Escort a caravan through a desert where the dunes move on purpose.",
  "A mountain village pays tribute to a dragon nobody has seen in sixty years.",
  "Find out who is forging a dead queen's seal.",
];

const CHARACTER_STEP = 1;
// the same bands the server uses to put the gender slider into words
const genderWord = (g) => (g === null || g === undefined ? "Not set" : g <= 12 ? "Very masculine" : g <= 37 ? "Masculine" : g <= 62 ? "Androgynous" : g <= 87 ? "Feminine" : "Very feminine");
const pronounsFor = (g) => (g === null || g === undefined ? "not set" : g <= 37 ? "he, him" : g >= 63 ? "she, her" : "they, them");

export async function newAdventure(root, go) {
  const opt = await api.get("/api/builder");
  const draft = {
    step: 0, prompt: "", surprise: false, tone: "", companions: 2, chattiness: "normal",
    spec: await api.post("/api/builder/random", { cls: "fighter", race: "human", name: "" }),
    sheet: null, problems: [], limits: null,
  };
  draft.spec.name = "";
  const who = { busy: false, ticket: 0, note: "", fields: {}, status: null, button: null, redraw: null };   // writing "who they are"
  const wrap = h("div", { class: "wizard" });
  clear(root).append(wrap);

  const refresh = async () => {
    const r = await api.post("/api/builder/preview", { spec: draft.spec });
    const mine = draft.spec.persona;
    draft.spec = r.filled;
    draft.spec.persona = mine;
    draft.sheet = r.sheet;
    draft.problems = r.problems;
    draft.limits = r.spell_limits;
  };
  await refresh();

  const render = () => {
    // rebuilding the page must not throw the reader back to the top
    const y = window.scrollY;
    wrap.style.minHeight = wrap.offsetHeight + "px";
    queueMicrotask(() => { wrap.style.minHeight = ""; window.scrollTo(0, y); });
    clear(wrap);
    const names = ["The adventure", "Your character", "Your party"];
    put(wrap, h("ol", { class: "steps" }, names.map((n, i) =>
      h("li", {}, h("button", { "aria-current": i === draft.step ? "step" : null, onclick: () => { draft.step = i; render(); setTimeout(() => window.scrollTo(0, 0)); } }, n)))));
    const body = h("div", {});
    put(wrap, body);
    if (draft.step === 0) adventureStep(body);
    else if (draft.step === 1) characterStep(body);
    else partyStep(body);
    const foot = h("div", { class: "wizard-foot" });
    put(foot, draft.step > 0 ? h("button", { class: "btn", onclick: () => { draft.step--; render(); setTimeout(() => window.scrollTo(0, 0)); } }, "Back")
      : h("a", { class: "btn quiet", href: "#/" }, "Cancel"));
    if (draft.step < 2) {
      put(foot, h("button", { class: "btn primary", onclick: () => { draft.step++; render(); setTimeout(() => window.scrollTo(0, 0)); } },
        draft.step === 0 ? "Next: your character" : "Next: your party"));
    } else {
      put(foot, h("button", { class: "btn primary big", onclick: begin }, "Begin the adventure"));
    }
    put(wrap, foot);
  };

  // ------------------------------------------------------------------ step 1
  function adventureStep(body) {
    const ta = h("textarea", { id: "adv", rows: 5, value: draft.prompt, disabled: draft.surprise,
      placeholder: "A smugglers' town, a missing bell, something old waking under the harbour…",
      oninput: (e) => { draft.prompt = e.target.value; } });
    put(body, 
      h("h1", {}, "What kind of adventure?"),
      h("p", { class: "lede" }, "Describe the story you want in a sentence or a page. The Dungeon Master writes a world, a villain and a first scene around it."),
      h("div", { class: "field", style: "max-width:46rem" },
        h("label", { for: "adv" }, "Your idea"), ta,
        h("div", { class: "chips" },
          h("button", { class: "chip", onclick: () => { draft.prompt = IDEAS[Math.floor(Math.random() * IDEAS.length)]; draft.surprise = false; render(); } }, "Give me an idea"),
          h("button", { class: "chip", "aria-pressed": String(draft.surprise), onclick: () => { draft.surprise = !draft.surprise; render(); } }, "Surprise me completely"))),
      h("div", { class: "field" }, h("div", { class: "label" }, "Tone"),
        h("div", { class: "chips" }, TONES.map((t) => h("button", { class: "chip", "aria-pressed": String(draft.tone === t),
          onclick: () => { draft.tone = draft.tone === t ? "" : t; render(); } }, t))),
        h("div", { class: "hint" }, "Optional. Leave it open and the story finds its own.")));
  }

  // ------------------------------------------------------------------ step 2
  function characterStep(body) {
    const cls = opt.classes.find((c) => c.key === draft.spec.cls);
    const race = opt.races.find((r) => r.key === draft.spec.race);
    const left = h("div", {});
    const preview = h("div", { class: "preview" });
    put(body, h("h1", {}, "Who are you?"),
      h("p", { class: "lede" }, "Every choice starts with a sensible default, so you can change as much or as little as you like."),
      h("div", { style: "margin:0 0 1rem" },
        h("button", { class: "btn", onclick: async () => {
          const name = draft.spec.name;
          draft.spec = await api.post("/api/builder/random", { name: "", persona: true });
          if (name) draft.spec.name = name;
          who.note = "";
          await refresh(); render();
          writeWho(true);                 // the tables' version is on the page already; the model's replaces it when it comes
        } }, "Roll me a random character"),
        h("span", { class: "hint", style: "margin-left:.7rem" }, "Class, ancestry, scores, gear, and who they are: looks, past, manner, voice.")),
      h("div", { class: "builder" }, left, preview));

    const drawPreview = () => {
      clear(preview);
      const todo = draft.problems.filter((p) => !/standard-array|Assign your ability/.test(p));
      if (todo.length) put(preview, h("ul", { class: "todo" }, todo.map((p) => h("li", {}, p))));
      if (draft.sheet) put(preview, renderSheet(draft.sheet, { readonly: true }));
    };
    const update = debounce(async () => { await refresh(); drawPreview(); }, 220);
    who.redraw = drawPreview;
    const change = async (full = false) => { if (full) { await refresh(); render(); } else update(); };
    drawPreview();

    const section = (title, sub, ...kids) => { const s = h("section", { class: "section" }, h("h2", {}, title), sub ? h("p", { class: "sub" }, sub) : null, kids); put(left, s); return s; };

    // name
    const nameInput = h("input", { type: "text", id: "cname", value: draft.spec.name, placeholder: "Name your character", maxlength: 50,
      oninput: (e) => { draft.spec.name = e.target.value; update(); } });
    section("Name", null,
      h("div", { class: "field", style: "max-width:26rem" }, h("label", { for: "cname", class: "sr" }, "Character name"), nameInput));

    // ancestry
    section("Ancestry", null,
      h("div", { class: "pick-grid" }, opt.races.map((r) => h("button", { class: "pick", "aria-pressed": String(r.key === draft.spec.race),
        onclick: () => { draft.spec.race = r.key; change(true); } },
        h("b", {}, r.label), h("span", {}, Object.entries(r.bonuses).length === 6 ? "+1 to every ability" :
          Object.entries(r.bonuses).map(([k, v]) => `${k.toUpperCase()} +${v}`).join(", "))))),
      h("div", { class: "detail" }, h("h3", {}, race.label), h("p", { class: "more" }, `${race.size}, speed ${race.speed} ft` + (race.darkvision ? `, darkvision ${race.darkvision} ft` : "") + `. Speaks ${race.languages.join(" and ")}.`),
        h("dl", {}, race.traits.map((t) => h("div", {}, h("dt", {}, t.name + ". "), h("dd", {}, t.desc))))),
      raceChoices(race));

    // class
    section("Class", null,
      h("div", { class: "pick-grid" }, opt.classes.map((c) => h("button", { class: "pick", "aria-pressed": String(c.key === draft.spec.cls),
        onclick: () => { draft.spec.cls = c.key; draft.spec.base_abilities = {}; draft.spec.ability_method = "standard"; change(true); } },
        h("b", {}, c.name), h("span", {}, `d${c.hit_die} hit die` + (c.caster ? ", spells" : ""))))),
      h("div", { class: "detail" }, h("h3", {}, cls.name),
        h("p", { class: "more" }, `Saving throws: ${cls.saves.map((s) => s.toUpperCase()).join(", ")}. Armor: ${cls.armor.length ? cls.armor.join(", ") : "none"}. Weapons: ${cls.weapons.join(", ")}.`
          + (cls.subclass && cls.subclass_level > 1 ? ` At level ${cls.subclass_level}: ${cls.subclass}.` : "")),
        h("dl", {}, cls.features.map((f) => h("div", {}, h("dt", {}, f.name + ". "), h("dd", {}, plain(f.desc)))))),
      cls.fighting_style ? h("div", { class: "group", style: "margin-top:1rem" }, h("div", { class: "glabel" }, "Fighting style"),
        h("div", { class: "chips" }, Object.entries(opt.fighting_styles).map(([k, d]) => h("button", { class: "chip", title: d, "aria-pressed": String(draft.spec.fighting_style === k),
          onclick: () => { draft.spec.fighting_style = k; change(true); } }, k))),
        h("div", { class: "field" }, h("div", { class: "hint", style: "margin-top:.4rem" }, opt.fighting_styles[draft.spec.fighting_style] || ""))) : null);

    // abilities
    put(left, abilitySection(cls, race, change));

    // background and skills
    const bg = draft.spec.background;
    const skillName = (k) => opt.skills.find((s) => s.key === k).name;
    const taken = new Set([...(race.skills || []), ...draft.spec.background_skills, ...draft.spec.race_skills]);
    const multi = (list, key, count, pool, lockedSet) => h("div", { class: "chips" }, pool.map((k) => {
      const on = list.includes(k), locked = lockedSet && lockedSet.has(k) && !on;
      return h("button", { class: "chip" + (locked ? " locked" : ""), "aria-pressed": String(on), disabled: locked, title: locked ? "Already granted" : "",
        onclick: () => {
          if (on) return;
          const next = [...draft.spec[key], k];
          while (next.length > count) next.shift();
          draft.spec[key] = next; change(true);
        } }, typeof k === "string" && opt.skills.some((s) => s.key === k) ? skillName(k) : k);
    }));
    const bgSec = section("Background and skills", null,
      h("div", { class: "pick-grid", style: "grid-template-columns:repeat(auto-fill,minmax(14rem,1fr))" }, opt.backgrounds.map((b) =>
        h("button", { class: "pick", "aria-pressed": String(b.key === bg), onclick: () => { draft.spec.background = b.key; change(true); } },
          h("b", {}, b.name), h("span", {}, b.key === "acolyte" ? "Insight, Religion, shelter at temples" : "Any two skills")))),
      bg === "custom" ? h("div", { class: "field", style: "max-width:26rem;margin-top:1rem" }, h("label", { for: "bgname" }, "What were you before?"),
        h("input", { type: "text", id: "bgname", value: draft.spec.background_name, maxlength: 40, placeholder: "Sailor, poacher, runaway noble…",
          oninput: (e) => { draft.spec.background_name = e.target.value; update(); } })) : null);
    if (bg === "custom") {
      put(bgSec, h("div", { class: "group" }, h("div", { class: "glabel" }, "Background skills", h("small", {}, "choose 2")),
        multi(draft.spec.background_skills, "background_skills", 2, opt.skills.map((s) => s.key), new Set(race.skills || []))));
    }
    if (race.choices.skills) {
      put(bgSec, h("div", { class: "group" }, h("div", { class: "glabel" }, `${race.label} skills`, h("small", {}, `choose ${race.choices.skills}`)),
        multi(draft.spec.race_skills, "race_skills", race.choices.skills, opt.skills.map((s) => s.key), new Set([...(race.skills || []), ...draft.spec.background_skills]))));
    }
    put(bgSec, h("div", { class: "group" }, h("div", { class: "glabel" }, `${cls.name} skills`, h("small", {}, `choose ${cls.skills.count}`)),
      multi(draft.spec.class_skills, "class_skills", cls.skills.count, cls.skills.from, taken)));
    if (cls.expertise) {
      const all = [...new Set([...(race.skills || []), ...draft.spec.background_skills, ...draft.spec.race_skills, ...draft.spec.class_skills])];
      put(bgSec, h("div", { class: "group" }, h("div", { class: "glabel" }, "Expertise", h("small", {}, `double proficiency in ${cls.expertise}`)),
        multi(draft.spec.expertise, "expertise", cls.expertise, all)));
    }
    const nLang = draft.spec.languages.length;
    if (nLang) {
      put(bgSec, h("div", { class: "group" }, h("div", { class: "glabel" }, "Extra languages", h("small", {}, `choose ${nLang}`)),
        multi(draft.spec.languages, "languages", nLang, opt.languages.filter((l) => !race.languages.includes(l)))));
    }

    // equipment
    const eq = section("Equipment", null);
    const pickSelect = (slot, token) => h("select", { "aria-label": "Choose", onchange: (e) => { draft.spec.equipment_picks[slot] = e.target.value; change(); },
      onclick: (e) => e.stopPropagation() },
      opt.pick_lists[token].map((w) => h("option", { value: w, selected: draft.spec.equipment_picks[slot] === w }, w + (opt.weapon_info[w] ? ` (${opt.weapon_info[w]})` : ""))));
    const describe = (item, slot, active) => item.startsWith("@")
      ? (active ? pickSelect(slot, item) : h("span", {}, { "@martial": "any martial weapon", "@martial_melee": "any martial melee weapon", "@simple": "any simple weapon", "@simple_melee": "any simple melee weapon", "@instrument": "any instrument" }[item]))
      : h("span", {}, item.replace(/ x(\d+)$/, " ×$1"), opt.armor_info[item] ? h("small", {}, ` ${opt.armor_info[item]}`) : opt.weapon_info[item.replace(/ x\d+$/, "")] ? h("small", {}, ` ${opt.weapon_info[item.replace(/ x\d+$/, "")]}`) : null);
    cls.kit.choices.forEach((group, i) => {
      const box = h("div", { class: "kit-choice", role: "radiogroup", "aria-label": `Equipment choice ${i + 1}` });
      group.forEach((option, j) => {
        const active = draft.spec.equipment[i] === j;
        const parts = [];
        option.forEach((item, k) => { if (k) parts.push(" and "); parts.push(describe(item, `c${i}.${k}`, active)); });
        put(box, h("label", { class: "kit-opt" }, h("input", { type: "radio", name: `kit${i}`, checked: active,
          onchange: () => { draft.spec.equipment[i] = j; change(true); } }), parts));
      });
      put(eq, box);
    });
    if (cls.kit.fixed.length) {
      const fixed = [];
      cls.kit.fixed.forEach((item, j) => { if (j) fixed.push(", "); fixed.push(describe(item, `f${j}`, true)); });
      put(eq, h("div", { class: "kit-opt", style: "cursor:default;border-style:dashed" }, h("span", {}, "Also: "), fixed));
    }

    // spells
    if (draft.limits && (draft.limits.cantrips || draft.limits.spells || draft.limits.prepared)) {
      const lim = draft.limits;
      const sp = section("Spells", `${cls.name}s cast with ${titled(opt.abilities.find((a) => a.key === lim.ability).name)}.`);
      const list = (key, count, options, locked = []) => h("div", { class: "spell-list" }, options.map((s) => {
        const on = draft.spec[key].includes(s.key), fixed = locked.includes(s.key);
        return h("button", { class: "spell-opt" + (fixed ? " locked" : ""), "aria-pressed": String(on || fixed), title: s.desc, disabled: fixed,
          onclick: () => { if (on) return; const next = [...draft.spec[key], s.key]; while (next.length > count) next.shift(); draft.spec[key] = next; change(true); } },
          h("b", {}, s.name), fixed ? " (always prepared)" : "", h("small", {}, s.desc));
      }));
      if (lim.cantrips) put(sp, h("div", { class: "group" }, h("div", { class: "glabel" }, "Cantrips", h("small", {}, `choose ${lim.cantrips}; cast at will`)),
        list("cantrips", lim.cantrips, opt.spells[cls.key].cantrips)));
      const n = lim.spells || lim.prepared;
      if (n) {
        const what = lim.mode === "known" ? `you know ${n}` : lim.mode === "spellbook" ? `${n} in your spellbook, ${lim.prepared} prepared each day` : `prepare ${n}; you can change them after a long rest`;
        put(sp, h("div", { class: "group" }, h("div", { class: "glabel" }, "Level 1 spells", h("small", {}, what)),
          list("spells", n, opt.spells[cls.key].level1, cls.always_prepared)));
      }
    }

    // identity: gender, sex, and the person behind the sheet
    const per = () => draft.spec.persona;
    const unset = () => per().gender === null || per().gender === undefined;
    who.fields = {};
    const text = (id, label, key, ph, rows = 2, hint = "") => h("div", { class: "field" }, h("label", { for: id }, label),
      who.fields[key] = h("textarea", { id, rows, value: per()[key] || "", placeholder: ph, oninput: (e) => { per()[key] = e.target.value; update(); } }),
      hint ? h("div", { class: "hint" }, hint) : null);
    const line = (id, label, key, ph) => h("div", { class: "field" }, h("label", { for: id }, label),
      who.fields[key] = h("input", { type: "text", id, value: per()[key] || "", placeholder: ph, maxlength: 200, oninput: (e) => { per()[key] = e.target.value; update(); } }));
    const lookWord = h("output", { class: "gender-word", for: "gender" }, genderWord(per().gender));
    const follow = h("option", { value: "", selected: !per().pronouns }, `Follow the slider (${pronounsFor(per().gender)})`);
    const showGender = () => {
      lookWord.textContent = genderWord(per().gender); slider.setAttribute("aria-valuetext", genderWord(per().gender));
      slider.classList.toggle("unset", unset()); clearGender.hidden = unset();
      follow.textContent = `Follow the slider (${pronounsFor(per().gender)})`;
    };
    // nothing is said about gender until the slider is moved; "Clear" takes it back to that
    const slider = h("input", { type: "range", id: "gender", min: 0, max: 100, step: 1, value: unset() ? 50 : per().gender,
      oninput: (e) => { per().gender = +e.target.value; showGender(); update(); },
      onkeydown: (e) => { if (unset() && ["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "Home", "End"].includes(e.key)) { per().gender = +e.target.value; showGender(); update(); } },
      onpointerdown: (e) => { if (unset()) { per().gender = +e.target.value; showGender(); update(); } } });
    const clearGender = h("button", { class: "btn small quiet", type: "button", title: "Say nothing about gender", onclick: () => { per().gender = null; slider.value = 50; showGender(); update(); } }, "Clear");
    showGender();
    who.status = h("span", { class: "hint who-status", role: "status" }, who.note);
    who.button = h("button", { class: "btn small", disabled: who.busy, onclick: () => writeWho(false) }, "Write this for me");
    section("Who they are", "Optional, but the Dungeon Master, your companions, the portraits and the voices all use it.",
      h("div", { class: "field gender" },
        h("div", { class: "gender-head" }, h("label", { for: "gender" }, "Gender"), lookWord, clearGender),
        slider,
        h("div", { class: "gender-ends", "aria-hidden": "true" }, h("span", {}, "Masculine"), h("span", {}, "Androgynous"), h("span", {}, "Feminine"))),
      h("div", { class: "who-row" },
        h("div", { class: "field" }, h("label", { for: "sex" }, "Sex"),
          h("select", { id: "sex", onchange: (e) => { per().sex = e.target.value; update(); } },
            h("option", { value: "", selected: !per().sex }, "Not stated"),
            opt.sexes.map((x) => h("option", { value: x.key, selected: x.key === per().sex }, x.label)))),
        h("div", { class: "field" }, h("label", { for: "pronouns" }, "Pronouns"),
          h("select", { id: "pronouns", onchange: (e) => { per().pronouns = e.target.value; update(); } }, follow,
            [["he", "He, him"], ["she", "She, her"], ["they", "They, them"], ["name", "None: use the name"]].map(([k, label]) => h("option", { value: k, selected: k === per().pronouns }, label)))),
        h("div", { class: "field" }, h("label", { for: "align" }, "Alignment"),
          h("select", { id: "align", onchange: (e) => { draft.spec.alignment = e.target.value; update(); } },
            opt.alignments.map((a) => h("option", { value: a, selected: a === draft.spec.alignment }, a))))),
      h("div", { class: "who-write" }, who.button, who.status),
      text("p2", "Appearance", "appearance", "Scar through one eyebrow, a coat two sizes too big…"),
      text("p1", "Personality", "personality", "Blunt, superstitious, laughs at the wrong moments…"),
      text("p3", "Backstory", "backstory", "Where they come from and what they are running from or toward.", 3),
      text("p4", "Voice", "voice", "Low and dry, unhurried, a farm-country drawl…", 1, "How they sound. With premium voices, your character's voice is made from this."),
      text("p5", "How they talk", "speech", "Short sentences. Says 'right, then' before anything dangerous.", 1),
      h("div", { class: "who-row" },
        line("p6", "Ideal", "ideal", "A promise is a debt."),
        line("p7", "Bond", "bond", "Someone or something they would cross the kingdom for."),
        line("p8", "Flaw", "flaw", "Can't walk past a wager.")));
  }

  // Have who they are written: by the Dungeon Master's model when one is connected, by the tables otherwise.
  // ``upgrade``: the tables' version is already on the page, so only the model's is worth waiting for.
  // Only fields the player hasn't touched since asking are replaced.
  async function writeWho(upgrade) {
    if (who.busy) return;
    const WORDS = ["appearance", "personality", "backstory", "voice", "speech", "ideal", "bond", "flaw"];
    const before = Object.fromEntries(WORDS.map((k) => [k, (draft.spec.persona[k] || "").trim()])), ticket = ++who.ticket;
    // asked for by button: what the player has written stays, and the rest is written around it
    // (unless every box is full, when it all gets a fresh draft). After a roll, everything rolled may be rewritten.
    const written = WORDS.filter((k) => before[k]);
    const keep = upgrade || written.length === WORDS.length ? [] : written;
    const say = (m) => { who.note = m; if (who.status) who.status.textContent = m; };
    who.busy = true; if (who.button) who.button.disabled = true;
    say(upgrade ? "The Dungeon Master's model is writing a fuller version…" : "Writing who they are…");
    let r = null;
    try { r = await api.post("/api/builder/persona", { spec: draft.spec, model: true, keep }); } catch (e) { say("That didn't work: " + e.message); }
    who.busy = false; if (who.button) who.button.disabled = false;
    if (!r || ticket !== who.ticket) return;
    if (upgrade && r.by !== "model") return say("Rolled from the tables. Change anything you like.");
    const p = draft.spec.persona;
    for (const k of WORDS) {
      if ((p[k] || "").trim() !== before[k] || keep.includes(k) || !r.persona[k]) continue;
      p[k] = r.persona[k];
      if (who.fields[k] && who.fields[k].isConnected) who.fields[k].value = p[k];
    }
    say(r.by === "model" ? "Written by the Dungeon Master's model. Change anything you like." : "Rolled from the tables (no model is connected). Change anything you like.");
    if (draft.step === CHARACTER_STEP) { await refresh(); if (who.redraw) who.redraw(); }
  }

  function raceChoices(race) {
    const c = race.choices || {};
    const out = h("div", { style: "margin-top:1rem" });
    if (c.ability_bonuses) {
      put(out, h("div", { class: "group" }, h("div", { class: "glabel" }, "Ability bonuses", h("small", {}, `+1 to ${c.ability_bonuses} of your choice`)),
        h("div", { class: "chips" }, opt.abilities.filter((a) => !(a.key in race.bonuses)).map((a) => {
          const on = draft.spec.race_ability_bonuses.includes(a.key);
          return h("button", { class: "chip", "aria-pressed": String(on), onclick: async () => {
            if (on) return;
            const next = [...draft.spec.race_ability_bonuses, a.key];
            while (next.length > c.ability_bonuses) next.shift();
            draft.spec.race_ability_bonuses = next; await refresh(); render();
          } }, a.name);
        }))));
    }
    if (c.ancestry) {
      put(out, h("div", { class: "group" }, h("div", { class: "glabel" }, "Draconic ancestry", h("small", {}, "sets your breath weapon and resistance")),
        h("div", { class: "chips" }, c.ancestry.map((a) => h("button", { class: "chip", "aria-pressed": String(draft.spec.race_ancestry === a),
          onclick: async () => { draft.spec.race_ancestry = a; await refresh(); render(); } }, titled(a))))));
    }
    if (c.tool) {
      put(out, h("div", { class: "group" }, h("div", { class: "glabel" }, "Tool proficiency"),
        h("div", { class: "chips" }, c.tool.map((a) => h("button", { class: "chip", "aria-pressed": String(draft.spec.race_tool === a),
          onclick: async () => { draft.spec.race_tool = a; await refresh(); render(); } }, a)))));
    }
    if (c.cantrip) {
      put(out, h("div", { class: "group" }, h("div", { class: "glabel" }, "Bonus cantrip", h("small", {}, "one wizard cantrip, cast with Intelligence")),
        h("select", { style: "max-width:18rem", "aria-label": "Bonus cantrip", onchange: async (e) => { draft.spec.race_cantrip = e.target.value; await refresh(); render(); } },
          opt.spells._wizard_cantrips.map((s) => h("option", { value: s.key, selected: s.key === draft.spec.race_cantrip }, s.name)))));
    }
    return out;
  }

  function abilitySection(cls, race, change) {
    const spec = draft.spec;
    const sec = h("section", { class: "section" }, h("h2", {}, "Ability scores"));
    const methods = [["standard", "Standard array"], ["pointbuy", "Point buy"], ["rolled", "Roll 4d6"]];
    put(sec, h("div", { class: "chips", style: "margin-bottom:1rem" }, methods.map(([k, label]) =>
      h("button", { class: "chip", "aria-pressed": String(spec.ability_method === k), onclick: async () => {
        if (spec.ability_method === k && k !== "rolled") return;
        if (k === "pointbuy") {   // 15, 14, 13, 12, 10, 8 spends the 27 points exactly
          spec.ability_method = k;
          spec.base_abilities = Object.fromEntries(cls.priority.map((a, i) => [a, opt.standard_array[i]]));
        }
        else if (k === "rolled") { const r = await api.get("/api/builder/roll-abilities"); spec.ability_method = k; spec.base_abilities = Object.fromEntries(cls.priority.map((a, i) => [a, r.scores[i]])); toast("Rolled: " + r.detail.map((d) => d.split("= ")[1]).join(", ")); }
        else { spec.ability_method = k; spec.base_abilities = {}; }
        await refresh(); render();
      } }, label))));
    const bonus = (a) => (race.bonuses[a] || 0) + (spec.race_ability_bonuses.includes(a) ? 1 : 0);
    const grid = h("div", { class: "abilities-edit" });
    const spent = () => opt.abilities.reduce((n, a) => n + (opt.point_buy.costs[spec.base_abilities[a.key]] ?? 0), 0);
    for (const a of opt.abilities) {
      const base = spec.base_abilities[a.key];
      const total = base + bonus(a.key);
      let control;
      if (spec.ability_method === "pointbuy") {
        const cost = (v) => opt.point_buy.costs[v];
        const canUp = base < 15 && spent() - cost(base) + cost(base + 1) <= opt.point_buy.budget;
        control = h("div", { class: "stepper" },
          h("button", { "aria-label": `Lower ${a.name}`, disabled: base <= 8, onclick: async () => { spec.base_abilities[a.key]--; await refresh(); render(); } }, "−"),
          h("span", {}, base),
          h("button", { "aria-label": `Raise ${a.name}`, disabled: !canUp, onclick: async () => { spec.base_abilities[a.key]++; await refresh(); render(); } }, "+"));
      } else {
        const pool = Object.values(spec.base_abilities).slice().sort((x, y) => y - x);
        control = h("select", { "aria-label": `${a.name} base score`, onchange: async (e) => {
          const v = +e.target.value;   // swap with whichever ability holds that value
          const other = Object.keys(spec.base_abilities).find((k) => k !== a.key && spec.base_abilities[k] === v);
          if (other) spec.base_abilities[other] = base;
          spec.base_abilities[a.key] = v; await refresh(); render();
        } }, [...new Set(pool)].map((v) => h("option", { value: v, selected: v === base }, v)));
      }
      put(grid, h("div", { class: "abil-edit" }, h("div", { class: "nm" }, a.name.slice(0, 3)),
        h("div", { class: "tot" }, total), h("div", { class: "bon" }, bonus(a.key) ? `${base} + ${bonus(a.key)}` : mod(Math.floor((total - 10) / 2))), control));
    }
    put(sec, grid);
    if (spec.ability_method === "pointbuy") put(sec, h("p", { class: "sub", style: "margin-top:.7rem" }, `${opt.point_buy.budget - spent()} of ${opt.point_buy.budget} points left.`));
    else put(sec, h("p", { class: "sub", style: "margin-top:.7rem" }, `Pick a score for one ability and the two swap places. ${cls.name}s lean on ${cls.priority.slice(0, 2).map((k) => opt.abilities.find((a) => a.key === k).name).join(" and ")}.`));
    return sec;
  }

  // ------------------------------------------------------------------ step 3
  function partyStep(body) {
    put(body, 
      h("h1", {}, "Who travels with you?"),
      h("p", { class: "lede" }, "Companions are full characters with their own sheets, voices and opinions. They take their own turns in a fight; you can always ask them to act."),
      h("div", { class: "field" }, h("div", { class: "label" }, "Companions"),
        h("div", { class: "chips" }, [0, 1, 2, 3].map((n) => h("button", { class: "chip", "aria-pressed": String(draft.companions === n),
          onclick: () => { draft.companions = n; render(); } }, n === 0 ? "None — just me" : String(n)))),
        h("div", { class: "hint" }, draft.companions ? "Their classes are chosen to cover what yours doesn't. Each one adds a little thinking time to every round." : "A true solo game. Fights are harder alone.")),
      draft.companions ? h("div", { class: "field" }, h("div", { class: "label" }, "How talkative are they?"),
        h("div", { class: "chips" }, [["quiet", "Quiet: speak when spoken to"], ["normal", "Normal"], ["lively", "Lively: plenty of banter"]].map(([k, label]) =>
          h("button", { class: "chip", "aria-pressed": String(draft.chattiness === k), onclick: () => { draft.chattiness = k; render(); } }, label)))) : null,
      h("div", { class: "detail", style: "max-width:46rem" }, h("h3", {}, "Ready?"),
        h("p", { class: "more", style: "font-size:1rem" },
          `${draft.spec.name || "Your unnamed hero"}, ${opt.races.find((r) => r.key === draft.spec.race).label} ${opt.classes.find((c) => c.key === draft.spec.cls).name}` +
          (draft.companions ? `, with ${draft.companions} companion${draft.companions > 1 ? "s" : ""}` : ", alone") + ". " +
          (draft.surprise || !draft.prompt.trim() ? "The adventure will be a surprise." : `The adventure: “${draft.prompt.trim().slice(0, 160)}${draft.prompt.trim().length > 160 ? "…" : ""}”`)),
        draft.problems.length ? h("ul", { class: "todo" }, draft.problems.map((p) => h("li", {}, p))) : null));
  }

  async function begin() {
    if (!draft.spec.name.trim()) { toast("Give your character a name first.", true); draft.step = 1; render(); document.getElementById("cname")?.focus(); return; }
    const d20 = svg("svg", { viewBox: "0 0 40 40", class: "d20" },
      svg("path", { d: "M20 2 36 11v18L20 38 4 29V11z M20 2v9 M4 11h32 M20 11 8 30h24z M4 29l4 1 M36 29l-4 1 M20 38v-8", fill: "none", stroke: "#d2a24c", "stroke-width": 1.4, "stroke-linejoin": "round" }));
    const stage = h("h2", {}, "Rolling up the party…");
    const sub = h("p", {}, "A local model can take a minute to write a world.");
    const veil = h("div", { class: "veil", role: "status" }, h("div", {}, d20, stage, sub));
    put(document.body, veil);
    let created = null, error = null;
    try {
      await api.stream("/api/campaigns", {
        prompt: draft.prompt, surprise: draft.surprise || !draft.prompt.trim(), tone: draft.tone,
        character: draft.spec, companions: draft.companions, chattiness: draft.chattiness,
      }, (ev) => {
        if (ev.type === "progress") {
          stage.textContent = ev.stage;
          if (ev.chars) sub.textContent = `${ev.chars.toLocaleString()} characters of notes so far…`;
          else if (ev.thinking) sub.textContent = `The model is thinking first (${ev.thinking.toLocaleString()} characters so far)…`;
        }
        else if (ev.type === "created") created = ev;
        else if (ev.type === "error") error = ev.message;
      });
    } catch (e) { error = e.message; }
    veil.remove();
    if (error || !created) { toast(error || "The adventure could not be created.", true, 9000); return; }
    if (created.warning) toast("The model's world notes couldn't be used: " + created.warning + ". The Dungeon Master will improvise.", true, 12000);
    go(`#/play/${created.id}`);
  }

  render();
}
