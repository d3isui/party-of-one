// Theater mode: the scene's painting fills the screen and drifts slowly, and the story is told in
// subtitles. With voices on, each line shows while it is spoken; without, the lines pace themselves
// and a click or the space bar moves on. Dice appear as small slips, and there is a line to type on.
import { h, clear, put } from "./util.js";

const READ = (text) => Math.max(2400, Math.min(14000, text.length * 62));    // how long a line stays up when nobody is reading it aloud

export function createTheater({ onSend, onStop, portraitOf, speak = null, sendSpoken = () => false }) {
  let open = false, voiced = false, busy = false, pic = "", timer = null, held = [], shown = [], at = -1, fadeTimer = null;
  let pending = false;                              // a line is up and its time hasn't run out
  const wait = (ms, then) => { clearTimeout(timer); pending = true; timer = setTimeout(() => { pending = false; then(); }, ms); };
  const rest = () => { clearTimeout(timer); pending = false; };
  const layers = [h("div", { class: "th-pic" }), h("div", { class: "th-pic" })];
  let top = 0;
  const place = h("div", { class: "th-place" });
  const who = h("div", { class: "th-who" });
  const words = h("p", { class: "th-words" });
  const sub = h("div", { class: "th-sub", "aria-live": "polite" }, who, words);
  const slips = h("div", { class: "th-slips", "aria-live": "polite" });
  const note = h("div", { class: "th-note", role: "status" });
  const input = h("input", { type: "text", class: "th-input", placeholder: "What do you do?", "aria-label": "What do you do?", autocomplete: "off",
    title: "Start with /w to whisper to the Dungeon Master instead of acting" });
  const sendBtn = h("button", { class: "btn primary", type: "submit" }, "Send");
  const form = h("form", { class: "th-entry", onsubmit: (e) => {
    e.preventDefault();
    if (busy) { onStop(); return; }
    const text = input.value.trim();
    if (!text) return;
    input.value = ""; held = []; rest(); onSend(text);
  } }, input, sendBtn);
  const mic = speak ? speak({ cls: "btn", onNote: (m) => { note.textContent = m || ""; }, onText: (text) => {
    input.value = (input.value.trim() ? input.value.trim() + " " : "") + text;
    if (sendSpoken() && !busy) form.requestSubmit(); else input.focus();
  } }) : null;
  if (mic) sendBtn.before(mic.el);
  const leave = h("button", { class: "btn small quiet th-leave", type: "button", onclick: () => api.close() }, "Leave the theater");
  const el = h("div", { class: "theater", role: "dialog", "aria-modal": "true", "aria-label": "Theater", hidden: true },
    layers, h("div", { class: "th-shade" }), h("header", { class: "th-top" }, place, leave),
    h("div", { class: "th-foot" }, slips, sub, note, form));
  document.body.append(el);

  function show(seg, old = false) {
    clear(who);
    if (seg && seg.speaker) {
      const face = portraitOf(seg.speaker);
      put(who, face ? h("img", { src: face, alt: "" }) : null, h("span", {}, seg.speaker));
    }
    words.textContent = seg ? seg.text : "";
    sub.classList.toggle("past", old);
    sub.classList.toggle("spoken", !!(seg && seg.speaker));
  }
  // lines that pace themselves
  function next() {
    rest();
    if (at < shown.length - 1) { at++; show(shown[at]); }
    else if (held.length) { shown.push(held.shift()); if (shown.length > 60) shown.shift(); at = shown.length - 1; show(shown[at]); }
    else { sub.classList.add("past"); return; }
    if (!voiced) wait(READ(shown[at].text), next);
  }
  function back() { if (at > 0) { rest(); at--; show(shown[at]); } }

  function keys(e) {
    if (!open) return;
    if (e.key === "Escape") { e.preventDefault(); api.close(); return; }
    if (e.key === "Tab") {                               // keep the focus inside
      const stops = [leave, input, mic && !mic.el.disabled ? mic.el : null, sendBtn].filter(Boolean), i = stops.indexOf(document.activeElement);
      e.preventDefault(); stops[(i + (e.shiftKey ? stops.length - 1 : 1)) % stops.length].focus();
      return;
    }
    if (document.activeElement === input && input.value) return;        // typing: the keys are for the words
    if (e.key === " " && document.activeElement && document.activeElement.tagName === "BUTTON") return;    // Space presses the button it is on
    if (e.key === " " || e.key === "ArrowRight") { if (!voiced) { e.preventDefault(); next(); } }
    else if (e.key === "ArrowLeft") { if (!voiced) { e.preventDefault(); back(); } }
  }
  el.addEventListener("click", (e) => { if (!voiced && (e.target === el || e.target.closest(".th-sub, .th-shade, .th-pic"))) next(); });

  const api = {
    get isOpen() { return open; },
    open(state, opts = {}) {
      if (open) return;
      open = true; voiced = !!opts.voiced; el.hidden = false; document.body.classList.add("in-theater");
      document.addEventListener("keydown", keys, true);
      api.scene(state); show(null); held = []; shown = []; at = -1;
      if (opts.last && opts.last.length) { held = opts.last.slice(-3); next(); }     // pick the story up where it is
      if (el.requestFullscreen) el.requestFullscreen().catch(() => {});
      input.focus();
    },
    close() {
      if (!open) return;
      if (mic) mic.drop();
      open = false; el.hidden = true; document.body.classList.remove("in-theater");
      document.removeEventListener("keydown", keys, true); rest();
      if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
    },
    // The painting to show: the newest picture of the party here, or the place itself.
    scene(state) {
      const sc = (state && state.scene) || {};
      place.textContent = sc.location || "";
      const here = (state.moments || []).filter((m) => m.place === sc.location).pop();
      const url = (here && here.image) || sc.image || "";
      if (url === pic) return;
      pic = url; top = 1 - top;
      layers[top].style.backgroundImage = url ? `url("${url}")` : "";
      layers[top].classList.toggle("empty", !url);
      layers[top].classList.add("on"); layers[1 - top].classList.remove("on");
    },
    voiced(on) { voiced = !!on; if (voiced) { rest(); held = []; } },
    // A line being spoken now (or null when the voice falls silent).
    line(seg) { if (!open || !voiced) return; clearTimeout(fadeTimer); if (seg) show(seg); else fadeTimer = setTimeout(() => sub.classList.add("past"), 2500); },
    // Lines to read without a voice.
    read(segs) { if (!open || voiced || !segs.length) return; held.push(...segs); if (!pending) next(); },
    // The player's own words, shown for a moment.
    said(name, text) {
      if (!open) return;
      held = []; at = shown.length - 1; show({ speaker: name, text });
      if (voiced) rest(); else wait(2600, () => { if (held.length) next(); else sub.classList.add("past"); });
    },
    // A slip from the table: what was rolled, and how it came out.
    slip(card) {
      if (!open || !card || !["attack", "check", "save", "roll", "heal", "spell", "initiative", "turn", "reward", "info"].includes(card.kind)) return;
      const tone = { hit: "good", crit: "good", success: "good", miss: "bad", failure: "bad" }[card.outcome] || "";
      const s = h("div", { class: `th-slip ${tone}` }, card.big !== null && card.big !== undefined && card.kind !== "turn" ? h("b", {}, card.big) : null,
        h("span", {}, card.kind === "turn" ? `Round ${card.big}: ${card.title}` : card.title), card.outcome ? h("i", {}, card.outcome === "crit" ? "critical" : card.outcome) : null);
      slips.append(s);
      while (slips.children.length > 3) slips.firstChild.remove();
      setTimeout(() => s.classList.add("gone"), 4200); setTimeout(() => s.remove(), 5000);
    },
    status(text) { note.textContent = text || ""; },
    // A word from the Dungeon Master to the player, out of character (an answer to a whisper): shown, never spoken.
    aside(text) {
      if (!open || !text) return;
      const s = h("div", { class: "th-slip aside" }, h("span", {}, text));
      slips.append(s);
      while (slips.children.length > 3) slips.firstChild.remove();
      const stay = Math.min(20000, 5000 + text.length * 60);
      setTimeout(() => s.classList.add("gone"), stay); setTimeout(() => s.remove(), stay + 800);
    },
    busy(on) { busy = !!on; sendBtn.textContent = busy ? "Stop" : "Send"; sendBtn.classList.toggle("primary", !busy); },
    destroy() { if (mic) mic.destroy(); api.close(); el.remove(); },
  };
  return api;
}
