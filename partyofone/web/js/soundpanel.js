// The Sound part of Settings: on or off, how loud each layer is, a way to hear any place,
// mood or effect, and where to put sound files of your own.
import { api } from "./api.js";
import { h, clear, put, cap } from "./util.js";
import { createSound, SOUNDS } from "./sound.js";

export function soundPanel(settings) {
  const sound = createSound(), box = h("div", { class: "sound-panel" });
  const trying = { ambience: "tavern", weather: "", night: false, music: "merry" };
  let playing = false, mine = null;
  api.get("/api/sounds").then((j) => { mine = j; draw(); }).catch(() => {});

  const slider = (kind, label) => h("label", { class: "vol" }, h("span", {}, label),
    h("input", { type: "range", min: 0, max: 100, value: Math.round(sound.volume(kind) * 100), "aria-label": `${label} volume`,
      oninput: (e) => sound.volume(kind, e.target.value / 100) }));
  const choose = (key, label, options) => h("label", { class: "pickone" }, h("span", {}, label),
    h("select", { onchange: (e) => { trying[key] = key === "night" ? e.target.value === "night" : e.target.value; if (playing) sound.scene({ ...trying }); } },
      options.map(([v, text]) => h("option", { value: v, selected: String(trying[key] === true ? "night" : trying[key] || "") === v }, text))));

  function draw() {
    clear(box);
    const own = mine ? ["ambience", "music", "effects"].flatMap((k) => Object.keys(mine[k] || {}).map((n) => `${k}/${n}`)) : [];
    put(box,
      h("label", { class: "checkline" }, h("input", { type: "checkbox", id: "sound-on", checked: sound.on, onchange: (e) => { sound.toggle(e.target.checked); if (!e.target.checked) playing = false; draw(); } }),
        h("span", {}, "Play ambience, music and sound effects")),
      h("p", { class: "hint" }, "The place you are in sets the ambience, the mood sets the music, and the dice set off the effects. The Sound button under the story switches it all off and on. At the table, the Audio tab shows what the game chose and lets you choose otherwise, for one place or a whole adventure."),
      h("div", { class: "vols" }, slider("ambience", "Ambience"), slider("music", "Music"), slider("effects", "Effects")),
      h("h3", {}, "Hear it"),
      h("div", { class: "picks" },
        choose("ambience", "Place", SOUNDS.places.map((p) => [p, cap(p)])),
        choose("weather", "Weather", [["", "Fair"], ...SOUNDS.weather.map((w) => [w, cap(w)])]),
        choose("night", "Time", [["", "Day"], ["night", "Night"]]),
        choose("music", "Music", SOUNDS.moods.map((m) => [m, cap(m)]))),
      h("div", { class: "narrator-acts" },
        h("button", { class: "btn small", id: "sound-try", disabled: !sound.on, onclick: () => { playing = !playing; sound.wake(); sound.scene(playing ? { ...trying } : null); draw(); } }, playing ? "Stop" : "Play this scene")),
      h("div", { class: "fx" }, SOUNDS.effects.map((n) => h("button", { class: "btn small quiet", disabled: !sound.on, onclick: () => { sound.wake(); sound.effect(n); } }, cap(n)))),
      h("h3", {}, "Composed music"),
      !mine ? null : !mine.composer_installed && !mine.ambient_installed
        ? h("p", { class: "hint" }, "The game can compose a piece of music for each kind of place and mood, with the ACE Music v1 Flash model. ", h("a", { href: "#/setup" }, "Add generated music in Setup"), " (it is an extra on the Art and maps row).")
        : [!mine.composer_installed ? null : h("label", { class: "checkline" }, h("input", { type: "checkbox", id: "music-on", checked: settings.music_enabled, onchange: (e) => { settings.music_enabled = e.target.checked; } }),
            h("span", {}, "Compose music for new kinds of place, between turns")),
          h("p", { class: "hint" }, "Each piece is written once and kept for every adventure. Until one is ready, the built-in music plays. Takes effect when you save."),
          mine.ambient_installed ? h("label", { class: "checkline" }, h("input", { type: "checkbox", id: "ambience-on", checked: settings.ambience_enabled, onchange: (e) => { settings.ambience_enabled = e.target.checked; } }),
            h("span", {}, "Record ambience for new kinds of place and weather, between turns")) : null,
          mine.library.length ? h("ul", { class: "tracks" }, mine.library.map((t) => h("li", {},
            h("span", {}, cap(t.what)), h("audio", { controls: true, preload: "none", src: t.url }),
            h("button", { class: "btn small quiet", title: "Delete this piece. A new one is composed the next time it is needed.",
              onclick: async () => { try { mine.library = (await api.del(`/api/music/${t.file}${t.kind === "ambience" ? "?kind=ambience" : ""}`)).library; } catch { /* already gone */ } draw(); } }, "Delete"))))
            : h("p", { class: "hint" }, "Nothing composed yet.")],
      h("h3", {}, "Your own sounds"),
      mine ? h("p", { class: "hint" }, "Files you put in ", h("code", {}, mine.folder), " play instead of the built-in sounds: there is a folder inside for each place, mood and effect. ",
        own.length ? `In use now: ${own.join(", ")}.` : "None of them has a file in it yet.") : null);
  }
  draw();
  return { el: box, stop: () => sound.stop(), sound };
}
