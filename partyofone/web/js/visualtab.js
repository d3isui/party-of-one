// The Visual tab at the table: what gets painted without being asked, the look of this adventure,
// and words for the painter about this place, its map and each face. Everything starts on automatic:
// with nothing written here, the game paints from the story alone.
import { api } from "./api.js";
import { h, clear, put, toast } from "./util.js";

const KINDS = [["scene", "Places"], ["map", "Battle maps"], ["char", "Your party"], ["npc", "People you meet"], ["monster", "Monsters"]];
const LOOKS = [
  ["Oil painting", "oil painting, deep shadows, candlelight, visible brushwork"],
  ["Ink and wash", "ink and watercolour wash, loose lines, pale paper showing through"],
  ["Woodcut", "old woodcut print, black ink on cream paper, bold carved lines"],
  ["Storybook", "storybook illustration, soft colours, gentle light, rounded shapes"],
  ["Grim", "dark and grim, desaturated, heavy fog, hard contrast"],
  ["Heroic", "bright heroic fantasy art, saturated colours, clear light, dramatic skies"],
];

// ctx: { cid, state(), media(), busy(), steered(r), setMedia(m), paint(target), applyView(v) }
export function createVisualTab(ctx) {
  const el = h("div", { class: "steer", "aria-label": "Visual" });
  let saving = Promise.resolve();

  const held = () => { const a = document.activeElement; return !!a && el.contains(a) && (a.tagName === "TEXTAREA" || (a.tagName === "INPUT" && a.type !== "checkbox")); };
  const redraw = (focus) => { render(); const again = focus && el.querySelector("#" + focus); if (again) again.focus({ preventScroll: true }); };
  const send = (changes, focus) => (saving = saving.then(() => api.post(`/api/campaigns/${ctx.cid}/direction`, { changes }))
    .then((r) => { ctx.steered(r); if (!held()) redraw(focus); }).catch((e) => toast(e.message, true)));
  const flip = (name, value, focus) => api.post("/api/settings/switch", { name, value })
    .then((r) => { ctx.setMedia(r.media); redraw(focus); }).catch((e) => toast(e.message, true));
  const back = (target) => api.post(`/api/campaigns/${ctx.cid}/paint/back`, { target }).then((v) => { ctx.applyView(v); render(); }).catch((e) => toast(e.message, true));

  const check = (id, label, on, change, hint = "", disabled = false) => h("label", { class: "checkline" },
    h("input", { type: "checkbox", id, checked: !!on, disabled, onchange: (e) => change(e.target.checked) }),
    h("span", {}, label, hint ? h("small", {}, hint) : null));

  // One picture: what it is, words for the painter, paint again, and the way back to the picture before.
  function picture({ id, name, sub, img, value, placeholder, save, target, slot, paintLabel, canPaint, before, busy }) {
    return h("div", { class: "steer-pic" },
      img ? h("img", { src: img, alt: "", loading: "lazy" }) : h("div", { class: "noimg", "aria-hidden": "true" }),
      h("div", { class: "body" },
        h("div", { class: "nm" }, h("b", {}, name), sub ? h("span", {}, sub) : null),
        h("input", { type: "text", id, value: value || "", maxlength: 240, placeholder, "aria-label": `Words for the painter: ${name}`, onchange: (e) => save(e.target.value),
          onkeydown: (e) => { if (e.key === "Enter") e.target.blur(); } }),
        h("div", { class: "acts" },
          canPaint ? h("button", { class: "btn small", "data-idle": "1", disabled: busy, onclick: () => saving.then(() => ctx.paint(target)) }, paintLabel) : null,
          before.includes(slot) ? h("button", { class: "btn small quiet", "data-idle": "1", disabled: busy, title: "Swap with the picture this had before. Press again to swap back.", onclick: () => back(target) }, "The one before") : null)));
  }

  function render() {
    const st = ctx.state(), m = ctx.media(), sw = m.switches || {}, g = st.steer || {}, here = g.here || {}, looks = g.looks || {}, before = g.before || [];
    const skip = new Set(sw.art_auto_skip || []), busy = ctx.busy(), on = !!m.art;
    const place = (st.places || []).find((p) => p.current), sc = st.scene || {};
    const steered = !!(g.style || here.look || Object.values(looks).some(Boolean));
    const style = h("textarea", { id: "vi-style", rows: 2, maxlength: 300, value: g.style || "", placeholder: m.art_style || "",
      "aria-label": "The look of this adventure", onchange: (e) => send({ style: e.target.value }) });
    clear(el);
    put(el,
      h("h3", {}, "Painting"),
      check("vi-on", "Paint pictures for this game", sw.art_enabled, (v) => flip("art_enabled", v, "vi-on"),
        on ? "" : "Needs the painter: Art and maps in Setup installs it."),
      check("vi-auto", "Paint new things without being asked", sw.art_auto, (v) => flip("art_auto", v, "vi-auto"), "", !on),
      on && sw.art_auto ? h("div", { class: "kinds", role: "group", "aria-label": "What is painted without being asked" },
        KINDS.map(([k, label]) => h("button", { class: "chip", type: "button", "aria-pressed": String(!skip.has(k)),
          onclick: () => flip("art_auto_skip", skip.has(k) ? [...skip].filter((x) => x !== k) : [...skip, k]) }, label))) : null,
      on && sw.art_auto ? h("p", { class: "hint" }, "Lit ones are painted as they turn up. Anything can still be painted by asking.") : null,

      h("h3", {}, "The look of this adventure"),
      style,
      h("div", { class: "kinds" }, LOOKS.map(([label, text]) => h("button", { class: "chip", type: "button", "aria-pressed": String(g.style === text),
        onclick: () => send({ style: g.style === text ? "" : text }) }, label))),
      h("p", { class: "hint" }, g.style ? "Used for everything painted from now on in this adventure. Clear the box to go back to the style in Settings."
        : "Empty: the style in Settings, shown in grey. Write your own, or pick one, and it is used for everything painted from now on in this adventure."),

      sc.location ? [
        h("h3", {}, "This place"),
        picture({ id: "vi-place", name: sc.location, img: sc.image, value: here.look, placeholder: "at dusk, lanterns lit, seen from the water",
          save: (v) => send({ look: v }), target: "scene", slot: place ? `place:${place.id}` : "", paintLabel: sc.image ? "Paint it again" : "Paint it", canPaint: on, before, busy }),
        sc.map || st.combat ? picture({ id: "vi-map", name: "Its battle map", img: sc.map, value: looks.map, placeholder: "more cover, a stream across the middle",
          save: (v) => send({ looks: { map: v } }), target: "map", slot: place ? `map:${place.id}` : "", paintLabel: sc.map ? "Draw it again" : "Draw it", canPaint: on, before, busy }) : null,
      ] : null,

      h("h3", {}, "Faces"),
      (st.party || []).map((p) => picture({ id: `vi-char-${p.id}`, name: p.name, sub: p.kind === "pc" ? "you" : "", img: p.portrait, value: looks[`char:${p.id}`],
        placeholder: "older, grey at the temples, no helmet", save: (v) => send({ looks: { [`char:${p.id}`]: v } }), target: `char:${p.id}`, slot: `char:${p.id}`,
        paintLabel: p.portrait ? "Paint again" : "Paint", canPaint: on, before, busy })),
      (st.npcs || []).length ? h("details", { class: "steer-more", open: ctx.open.people, ontoggle: (e) => { ctx.open.people = e.target.open; } },
        h("summary", {}, `People you have met (${st.npcs.length})`),
        st.npcs.map((n) => picture({ id: `vi-npc-${n.id}`, name: n.name, sub: n.role || "", img: n.portrait, value: looks[`npc:${n.id}`],
          placeholder: "thinner, a red scarf, never smiling", save: (v) => send({ looks: { [`npc:${n.id}`]: v } }), target: `npc:${n.id}`, slot: `npc:${n.id}`,
          paintLabel: n.portrait ? "Paint again" : "Paint", canPaint: on, before, busy }))) : null,
      h("p", { class: "hint" }, "Your words are added to what the story says about each thing. A picture of everyone together, or of what is happening now, is under Party and above the story."),

      steered ? h("div", { class: "acts hand-back" },
        h("button", { class: "btn small quiet", id: "vi-reset", onclick: () => send({ reset: "pictures" }) }, "Hand the pictures back to the game")) : null);
  }

  const soft = () => { for (const b of el.querySelectorAll("[data-idle]")) b.disabled = ctx.busy(); };
  return { el, update() { if (held()) soft(); else render(); }, render };      // drawn when the tab is first opened
}
