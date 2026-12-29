// Small DOM helpers. Text from the model or the player is always added as text
// nodes, never as HTML.

export function h(tag, attrs, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") el.className = v;
    else if (k === "style") el.style.cssText = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2).toLowerCase(), v);
    else if (k === "value") el.value = v;
    else if (k === "checked" || k === "disabled" || k === "selected" || k === "open") el[k] = !!v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  add(el, children);
  return el;
}

export function add(el, children) {
  for (const c of children.flat(Infinity)) {
    if (c === null || c === undefined || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return el;
}

export function put(el, ...children) { return add(el, children); }
export function clear(el) { while (el.firstChild) el.removeChild(el.firstChild); return el; }
export const mod = (n) => (n >= 0 ? "+" + n : String(n));
export const cap = (s) => (s ? s[0].toUpperCase() + s.slice(1) : s);
export const titled = (s) => String(s || "").replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());

export function debounce(fn, ms) {
  let t;
  return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); };
}

export function toast(text, bad = false, ms = 5200) {
  const el = h("div", { class: "toast" + (bad ? " bad" : ""), role: "status" }, text);
  document.getElementById("toasts").append(el);
  setTimeout(() => el.remove(), ms);
}

export function ago(ts) {
  const s = Date.now() / 1000 - ts;
  if (s < 90) return "just now";
  if (s < 3600) return Math.round(s / 60) + " min ago";
  if (s < 86400) return Math.round(s / 3600) + " h ago";
  if (s < 86400 * 14) return Math.round(s / 86400) + " days ago";
  return new Date(ts * 1000).toLocaleDateString();
}

// ---- inline formatting: *italic*, **bold** ---------------------------------
function inline(text) {
  const out = [];
  const re = /(\*\*([^*]+)\*\*|\*([^*\n]+)\*|_([^_\n]+)_)/g;
  let last = 0, m;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index));
    out.push(m[2] ? h("strong", {}, m[2]) : h("em", {}, m[3] || m[4]));
    last = re.lastIndex;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

const SPEECH = /^\**([A-Z][\w'’. -]{0,38}?)\**\s*(?:\([^)]{0,40}\))?\s*:\**\s*(["“].+)$/;

// A whole line in [square brackets]: the Dungeon Master speaking to the player, not telling the story.
export const ASIDE = /^\[[^\[\]]{2,}\]$/;
export const asides = (text) => String(text || "").split("\n").map((l) => l.trim()).filter((l) => ASIDE.test(l)).map((l) => l.slice(1, -1).trim());

// Narration: paragraphs, with  Name: "speech"  lines set apart and attributed.
export function narration(text) {
  const frag = document.createDocumentFragment();
  const blocks = String(text || "").replace(/\r/g, "").split(/\n{2,}/);
  for (const block of blocks) {
    const lines = block.split("\n").map((l) => l.trim()).filter(Boolean);
    let para = [];
    const flush = () => { if (para.length) { frag.append(h("p", {}, inline(para.join(" ")))); para = []; } };
    for (const line of lines) {
      const m = SPEECH.exec(line);
      if (m && !/^(DM|Narrator|Note|Scene)$/i.test(m[1])) {
        flush();
        frag.append(h("div", { class: "said", "data-speaker": m[1] },
          h("span", { class: "speaker" }, m[1]), h("span", {}, inline(m[2]))));
      } else if (ASIDE.test(line)) {      // the Dungeon Master answering the player out of character
        flush();
        frag.append(h("p", { class: "aside" }, inline(line.slice(1, -1).trim())));
      } else if (/^#{1,4}\s/.test(line)) {
        flush();
        frag.append(h("p", {}, h("strong", {}, line.replace(/^#+\s*/, ""))));
      } else para.push(line.replace(/^[-*]\s+/, "• "));
    }
    flush();
  }
  return frag;
}

// ---- sigils: stand-ins for portraits until the art provider is plugged in ----
function hash(str) {
  let x = 2166136261;
  for (let i = 0; i < str.length; i++) { x ^= str.charCodeAt(i); x = Math.imul(x, 16777619); }
  return x >>> 0;
}
const SVG = "http://www.w3.org/2000/svg";
export function svg(tag, attrs, ...kids) {
  const el = document.createElementNS(SVG, tag);
  for (const [k, v] of Object.entries(attrs || {})) el.setAttribute(k, v);
  for (const k of kids) el.append(k);
  return el;
}

export function sigil(name, kind = "pc", small = false) {
  const hsh = hash(name || "?");
  const hue = kind === "enemy" ? 2 + (hsh % 22) : kind === "npc" ? 30 + (hsh % 40) : 150 + (hsh % 110);
  const bg = `hsl(${hue} 32% ${kind === "enemy" ? 30 : 34}%)`;
  const fg = `hsl(${hue} 45% 86%)`;
  const initials = (name || "?").split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join("");
  const shape = hsh % 3;
  const s = svg("svg", { viewBox: "0 0 40 40", class: "sigil" + (small ? " small" : ""), role: "img", "aria-label": name });
  if (kind === "enemy") s.append(svg("path", { d: "M20 2 38 20 20 38 2 20z", fill: bg }));
  else if (shape === 0) s.append(svg("path", { d: "M4 4h32v20c0 8-8 13-16 15C12 37 4 32 4 24z", fill: bg }));
  else if (shape === 1) s.append(svg("circle", { cx: 20, cy: 20, r: 18, fill: bg }));
  else s.append(svg("path", { d: "M20 2 36 11v18L20 38 4 29V11z", fill: bg }));
  const t = svg("text", { x: 20, y: 25.5, "text-anchor": "middle", "font-size": initials.length > 1 ? 14 : 17,
    "font-family": "Alegreya, Georgia, serif", "font-weight": 800, fill: fg });
  t.textContent = initials;
  s.append(t);
  return s;
}

// a generated portrait when there is one, the sigil otherwise
export function face(name, kind = "pc", url = "", small = false) {
  if (!url) return sigil(name, kind, small);
  return h("img", { class: "sigil portrait" + (small ? " small" : ""), src: url, alt: name, loading: "lazy" });
}

// die outlines for the dice slips
const DIE_SHAPES = {
  20: "M20 2 36 11v18L20 38 4 29V11z M20 2v9 M4 11l16 0 16 0 M20 11 8 30h24z M4 29l4 1 M36 29l-4 1 M20 38v-8",
  12: "M20 3 35 11l3 16-11 11H13L2 27l3-16z",
  10: "M20 2 37 20 20 38 3 20z M3 20h34",
  8: "M20 2 37 20 20 38 3 20z M20 2v36",
  6: "M6 6h28v28H6z",
  4: "M20 4 37 34H3z",
  0: "M20 3a17 17 0 1 0 .01 0z",
};
export function dieIcon(sides = 20) {
  const d = DIE_SHAPES[sides] || DIE_SHAPES[0];
  return svg("svg", { viewBox: "0 0 40 40", "aria-hidden": "true" },
    svg("path", { d, fill: "none", stroke: "currentColor", "stroke-width": 1.5, "stroke-linejoin": "round", opacity: 0.3 }));
}

export function dialog({ title, body, actions, onClose, wide }) {
  const dlg = h("dialog", { style: wide ? "max-width:min(56rem,94vw)" : null });
  const foot = h("div", { class: "dfoot" });
  const close = (v) => { dlg.close(); dlg.remove(); if (onClose) onClose(v); };
  dlg.append(
    h("div", { class: "dhead" }, h("h2", {}, title), h("button", { class: "btn quiet small", onclick: () => close(null) }, "Close")),
    h("div", { class: "dbody" }, body), foot);
  for (const a of actions || []) {
    if (a instanceof Node) { foot.append(a); continue; }
    foot.append(h("button", { class: "btn" + (a.primary ? " primary" : ""), onclick: async (e) => {
      e.target.disabled = true;
      try { const r = await a.run(); if (r !== false) close(r); }
      catch (err) { toast(err.message, true); }
      finally { e.target.disabled = false; }
    } }, a.label));
  }
  dlg.addEventListener("cancel", (e) => { e.preventDefault(); close(null); });
  document.body.append(dlg);
  dlg.showModal();
  return { dlg, close, foot };
}

export function confirmBox(title, text, yes = "Yes") {
  return new Promise((resolve) => {
    let answered = false;
    dialog({ title, body: h("p", {}, text),
      actions: [{ label: "Cancel", run: () => { answered = true; resolve(false); } },
                { label: yes, primary: true, run: () => { answered = true; resolve(true); } }],
      onClose: () => { if (!answered) resolve(false); } });
  });
}
