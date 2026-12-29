// The Audio tab at the table: how loud, what is playing and why, and the player's hand on it.
// Everything starts on automatic. Each choice shows what the game picked and the reason; picking
// something else holds for this place (or the whole adventure) until it is handed back.
import { api } from "./api.js";
import { h, clear, put, toast, cap } from "./util.js";
import { SOUNDS } from "./sound.js";

const MOODS = ["calm", "merry", "wonder", "tense", "eerie", "sombre", "battle"];
const WEATHERS = ["rain", "storm", "wind", "snow"];
const say = { fair: "Fair, no weather", none: "Silence", day: "Day", night: "Night" };
const word = (v) => say[v] || cap(v);

// ctx: { cid, sound, voice, state(), media(), busy(), steered(r), setMedia(m), voiceOn(), toggleVoice(), compose(again), composing(), redrawComposer() }
export function createAudioTab(ctx) {
  const el = h("div", { class: "steer", "aria-label": "Audio" });
  let saving = Promise.resolve();

  // a control in use must not be rebuilt under the player's hand
  const held = () => { const a = document.activeElement; return !!a && el.contains(a) && (a.tagName === "SELECT" || (a.tagName === "INPUT" && a.type !== "checkbox")); };
  const redraw = (focus) => { render(); const again = focus && el.querySelector("#" + focus); if (again) again.focus({ preventScroll: true }); };
  const send = (changes, focus) => (saving = saving.then(() => api.post(`/api/campaigns/${ctx.cid}/direction`, { changes }))
    .then((r) => { ctx.steered(r); redraw(focus); }).catch((e) => toast(e.message, true)));
  const flip = (name, value, focus) => api.post("/api/settings/switch", { name, value })
    .then((r) => { ctx.setMedia(r.media); redraw(focus); }).catch((e) => toast(e.message, true));

  const slider = (id, label, value, set) => h("label", { class: "vol" }, h("span", {}, label),
    h("input", { type: "range", id, min: 0, max: 100, value: Math.round(value * 100), "aria-label": `${label} volume`, oninput: (e) => set(e.target.value / 100) }));

  // One choice the game makes: a list that starts on "Automatic", with the reason under it.
  function choice(id, label, key, options, auto, why, mine) {
    return h("div", { class: "steer-row" + (mine ? " held" : "") },
      h("label", { for: id }, label),
      h("select", { id, onchange: (e) => send({ [key]: e.target.value }, id) },
        h("option", { value: "" }, `Automatic: ${word(auto).toLowerCase()}`),
        options.map((v) => h("option", { value: v, selected: v === mine }, word(v)))),
      h("div", { class: "why" }, mine ? `Your choice. The game would pick ${word(auto).toLowerCase()}${why ? ` (${why})` : ""}.` : why ? `${cap(why)}.` : ""));
  }
  const check = (id, label, on, change, hint = "", disabled = false) => h("label", { class: "checkline" },
    h("input", { type: "checkbox", id, checked: !!on, disabled, onchange: (e) => change(e.target.checked) }),
    h("span", {}, label, hint ? h("small", {}, hint) : null));
  const words = (id, label, value, placeholder, key, hint) => h("div", { class: "steer-words" },
    h("label", { for: id }, label),
    h("input", { type: "text", id, value: value || "", maxlength: 200, placeholder, onchange: (e) => send({ [key]: e.target.value }, id),
      onkeydown: (e) => { if (e.key === "Enter") e.target.blur(); } }),
    hint ? h("div", { class: "why" }, hint) : null);

  function render() {
    const st = ctx.state(), m = ctx.media(), sw = m.switches || {}, has = m.has || {};
    const g = st.steer || {}, auto = g.auto || {}, why = g.why || {}, here = g.here || {}, now = st.sound || {};
    const sound = ctx.sound, fighting = !!st.combat, where = g.place || "";
    const playing = sound.playing ? sound.playing() : { files: [], track: "" };
    const steered = !!(here.ambience || here.weather || here.time || here.music || here.sound_words || g.music || g.fight || g.music_words
      || (g.steered_places || []).length);
    const busy = ctx.busy() || !!ctx.composing();
    const calmAuto = fighting ? "" : auto.music;             // in a fight the automatic choice is the fight's
    clear(el);
    put(el,
      h("h3", {}, "Volume"),
      check("au-on", "Ambience, music and sound effects", sound.on, (v) => { sound.toggle(v); ctx.redrawComposer(); redraw("au-on"); }),
      h("div", { class: "vols" },
        slider("au-amb", "Ambience", sound.volume("ambience"), (v) => sound.volume("ambience", v)),
        slider("au-mus", "Music", sound.volume("music"), (v) => sound.volume("music", v)),
        slider("au-fx", "Effects", sound.volume("effects"), (v) => sound.volume("effects", v)),
        slider("au-voice", "Voices", ctx.voice.volume(), (v) => ctx.voice.volume(v))),

      h("h3", {}, where ? `The sound of ${where}` : "The sound of this place"),
      !where ? h("p", { class: "hint" }, "The adventure hasn't reached a place yet.") : [
        choice("au-place", "Place", "ambience", [...SOUNDS.places, "none"], auto.ambience || "indoors", why.ambience, here.ambience),
        choice("au-weather", "Weather", "weather", [...WEATHERS, "fair"], auto.weather || "fair", why.weather, here.weather),
        choice("au-time", "Time", "time", ["day", "night"], auto.night ? "night" : "day", why.night, here.time),
        choice("au-music-here", "Music here", "place_music", [...MOODS, "none"], fighting ? "battle" : auto.music || "calm", why.music, here.music),
        h("p", { class: "hint" }, "These are kept for this place, and are waiting when you come back to it."),
      ],

      h("h3", {}, "Music in this adventure"),
      choice("au-music", "Everywhere", "music", [...MOODS, "none"], calmAuto || "the scene's own", "each place sets its own", g.music),
      choice("au-fight", "In a fight", "fight", [...MOODS, "none"], "battle", "", g.fight),
      h("p", { class: "hint" }, "A choice made for one place comes before the choice for everywhere."),

      h("h3", {}, "Composed music and recorded sound"),
      !has.composer && !has.ambience
        ? h("p", { class: "hint" }, "With the composer or the ambience recorder installed, you can also steer them in your own words here. Both are extras on the Art and maps row in ", h("a", { href: "#/setup" }, "Setup"), ".")
        : [
          has.composer ? [
            check("au-compose", "Compose music for new kinds of scene, between turns", sw.music_enabled, (v) => flip("music_enabled", v, "au-compose")),
            words("au-music-words", "Tell the composer", g.music_words, "slow fiddle and hand drum, no brass", "music_words",
              now.track ? (playing.track ? "Playing a piece composed for this scene." : sw.music_enabled ? "Nothing composed for this yet: the built-in music plays until it is." : "") : ""),
            h("div", { class: "acts" },
              h("button", { class: "btn small", id: "au-compose-now", "data-idle": "1", "data-off": sw.music_enabled && now.music ? "" : "1", disabled: busy || !sw.music_enabled || !now.music,
                onclick: () => saving.then(() => ctx.compose(playing.track ? "music" : "")) },
                playing.track ? "Compose another take" : "Compose it now")),
          ] : null,
          has.ambience ? [
            check("au-record", "Record the sound of new kinds of place and weather, between turns", sw.ambience_enabled, (v) => flip("ambience_enabled", v, "au-record")),
            where ? words("au-sound-words", "How this place sounds", here.sound_words, "rowdier, a fiddle in the corner, rain on the roof", "sound_words",
              playing.files.some((f) => f.includes("/ambience/")) ? "Playing a loop recorded for this kind of place." : "") : null,
            h("div", { class: "acts" },
              h("button", { class: "btn small", id: "au-record-now", "data-idle": "1", "data-off": sw.ambience_enabled && now.ambience ? "" : "1", disabled: busy || !sw.ambience_enabled || !now.ambience,
                onclick: () => saving.then(() => ctx.compose(playing.files.some((f) => f.includes("/ambience/")) ? "ambience" : "")) },
                playing.files.some((f) => f.includes("/ambience/")) ? "Record another take" : "Record it now")),
          ] : null,
          h("p", { class: "hint" }, "Your words go to the model as written. A piece made to them is kept apart from the plain one, so taking the words away brings the plain one back."),
        ],

      h("h3", {}, "Voices"),
      m.voice ? check("au-read", "Read the story aloud", ctx.voiceOn(), () => { ctx.toggleVoice(); redraw("au-read"); })
        : h("p", { class: "hint" }, "Voices are switched off. ", h("a", { href: "#/settings" }, "Settings"), " turns them on, and ", h("a", { href: "#/setup" }, "Setup"), " installs them."),
      has.ears ? [
        check("au-speak", "Show the Speak button beside Send", sw.listen_enabled, (v) => flip("listen_enabled", v, "au-speak"), "Takes effect when the table is next opened."),
        check("au-speak-send", "Send what I said without waiting for Send", sw.listen_send, (v) => flip("listen_send", v, "au-speak-send"), "", !sw.listen_enabled),
      ] : null,
      h("p", { class: "hint" }, "Each character's voice is under Party, in the Voices list. The narrator's voice and the voice engine are in ", h("a", { href: "#/settings" }, "Settings"), "."),

      steered ? h("div", { class: "acts hand-back" },
        h("button", { class: "btn small quiet", id: "au-reset", onclick: () => send({ reset: "sound" }) }, "Hand all the sound back to the game")) : null);
  }

  // While a box or a list is in use the tab isn't rebuilt under it; only the buttons that must wait are kept true.
  const soft = () => { const busy = ctx.busy() || !!ctx.composing(); for (const b of el.querySelectorAll("[data-idle]")) b.disabled = busy || b.dataset.off === "1"; };
  return { el, update() { if (held()) soft(); else render(); }, render };      // drawn when the tab is first opened
}
