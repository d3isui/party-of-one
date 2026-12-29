// Setup: the game installs and runs its own helpers (the Dungeon Master's model,
// the painter, the voices). This screen starts that and shows how it is going.
import { api } from "./api.js";
import { h, clear, toast, put, confirmBox } from "./util.js";

const ORDER = ["dm", "art", "voices", "premium", "ears"];
const GB = 1024 ** 3;
const size = (n) => (n >= GB ? (n / GB).toFixed(1) + " GB" : Math.max(1, Math.round(n / 1024 ** 2)) + " MB");

function stateOf(p, id) {
  const pr = p.progress;
  if (pr.state === "working") return "working";
  if (p.queued) return "queued";
  if (id !== "dm" && !p.managed) return p.running ? "ready" : "own";     // a server of the player's own
  if (p.optional && p.installed) return "ready";                         // starts by itself when it is needed
  if (p.installed && p.running) return "ready";
  if (pr.state === "failed") return "failed";
  if (p.installed) return "stopped";
  if (p.blocked) return "blocked";
  return "todo";
}
const LABEL = { working: "Installing", queued: "Waiting its turn", ready: "Ready", failed: "Needs attention",
  stopped: "Installed, not running", blocked: "Can't install yet", todo: "Not installed", own: "Your own server isn't answering" };
const NAMES = { uv: "uv", git: "git", ollama: "Ollama" };

export async function setup(root, go, refreshStatus) {
  let st = await api.get("/api/setup");
  let timer = null, gone = false, wasBusy = st.busy;
  const rates = {};
  const page = h("div", { class: "page narrow setup" });
  clear(root).append(page);

  const sysline = h("p", { class: "fine" });
  const sysnote = h("div", {});
  const model = h("input", { type: "text", id: "dm-model", value: st.defaults.dm_model, spellcheck: "false", autocomplete: "off", oninput: () => draw() });
  const allBtn = h("button", { class: "btn primary big", onclick: () => install(null) }, "Install everything");
  const stopBtn = h("button", { class: "btn", onclick: () => act("/api/setup/cancel") }, "Stop");
  const summary = h("p", { class: "setup-summary", role: "status" });
  const rows = {};

  for (const id of ORDER) {
    const r = rows[id] = {
      state: h("span", { class: "part-state" }),
      detail: h("span", { class: "part-detail" }),
      act: h("span", { class: "part-acts" }),
      meter: h("i", {}),
      step: h("div", { class: "part-step" }),
      progress: h("div", { class: "part-progress", hidden: true }),
      gpu: h("p", { class: "part-msg gpu", hidden: true }),
      error: h("p", { class: "part-msg bad", hidden: true }),
      warning: h("p", { class: "part-msg warn", hidden: true }),
      log: h("pre", {}),
      details: h("details", { class: "part-log", hidden: true }),
    };
    put(r.progress, h("div", { class: "meter" }, r.meter), r.step);
    put(r.details, h("summary", {}, "What it's doing"), r.log);
    r.el = h("article", { class: "part" },
      h("div", { class: "part-head" }, h("h2", {}, st.parts[id].title), st.parts[id].optional ? h("span", { class: "part-extra" }, "optional") : null, r.state, h("span", { class: "spacer" }), r.act),
      h("p", { class: "part-blurb" }, st.parts[id].blurb, " ", r.detail),
      id === "dm" ? h("div", { class: "field part-model" }, r.modelLabel = h("label", { for: "dm-model" }, "Model to download"), model,
        h("div", { class: "chips" }, st.parts.dm.suggestions.map((sg) =>
          h("button", { class: "chip", title: sg.why, onclick: () => { model.value = sg.tag; draw(); } }, sg.tag, h("span", { class: "why" }, " ", sg.why)))),
        h("div", { class: "hint" }, "Any Ollama model that supports tool calling works. Models you already have aren't downloaded again.")) : null,
      r.gpu, r.progress, r.error, r.warning, r.details);
  }

  put(page,
    h("h1", {}, "Set the table"),
    h("p", { class: "lede" }, "Party of One installs and runs everything it needs: a language model for the Dungeon Master, a painter for scenes and maps, and voices. Press once, and it looks after them from then on."),
    sysline, sysnote,
    h("div", { class: "parts" }, ORDER.map((id) => rows[id].el)),
    h("div", { class: "setup-actions" }, allBtn, stopBtn, summary),
    h("p", { class: "fine" }, "A full first setup downloads about 46 GB, so it can take a while. It carries on if you leave this page, as long as the game stays open, and picks up where it stopped if it is interrupted. To play right away without any of this, switch on the demo narrator in ", h("a", { href: "#/settings" }, "Settings"), "."));

  function button(label, fn, cls = "btn small") { return h("button", { class: cls, onclick: fn }, label); }

  function draw() {
    const sys = st.system;
    const vram = sys.vram_used != null && sys.vram ? ` (${size(sys.vram_used)} of video memory in use)` : "";
    sysline.textContent = `${sys.gpu}${vram}. ${size(sys.disk_free)} free on the drive. Files go in ${sys.data_dir}.`;
    clear(sysnote);
    if (sys.missing.length) {
      put(sysnote, h("div", { class: "notice" },
        h("p", {}, h("strong", {}, `Your system is missing ${sys.missing.map((m) => NAMES[m] || m).join(", ")}. `),
          "The game can't install system programs itself. Close it and run ", h("code", {}, "./start.sh"), ", which does this for you, or run:"),
        h("pre", { class: "cmd" }, sys.install_hint), h("p", {}, "then open the game again.")));
    }
    let todo = 0, ready = 0;
    for (const id of ORDER) {
      const p = st.parts[id], r = rows[id], pr = p.progress, state = stateOf(p, id);
      r.el.dataset.state = state;
      r.state.textContent = LABEL[state];
      r.detail.textContent = state === "blocked" ? p.blocked : state === "todo" ? `${id === "dm" && p.detail ? p.detail + " " : ""}Download: ${p.size}.` : p.detail ? p.detail + "." : "";
      clear(r.act);
      const canInstall = !p.blocked && !st.busy;
      if (state === "todo" || state === "failed") { if (canInstall) put(r.act, button(state === "failed" ? "Try again" : "Install", () => install([id]))); }
      else if (state === "own") { if (canInstall) put(r.act, button("Use the built-in one instead", () => install([id]))); }
      else if (state === "stopped") { if (!st.busy) put(r.act, button("Start", () => act(`/api/setup/${id}/start`, `Starting ${p.title.toLowerCase()}…`))); }
      else if (state === "ready") {
        if (id === "art" && p.managed && p.installed && p.ambience === false && !st.busy)
          put(r.act, h("button", { class: "btn small", title: `Stable Audio Open 1.0, ${p.ambience_size}: records ambience for each kind of place and weather`, onclick: () => addAmbience(p.ambience_size) }, "Add generated ambience"));
        if (id === "art" && p.managed && p.installed && p.music === false && !st.busy)
          put(r.act, h("button", { class: "btn small", title: `ACE Music v1 Flash, ${p.music_size}: composes music for each kind of place and mood`, onclick: () => addMusic(p.music_size) }, "Add generated music"));
        if (id === "art" && p.managed && p.scene === false && !st.busy)
          put(r.act, h("button", { class: "btn small", title: "FLUX.2 klein, about 4 GB: lets Paint this moment use the party's portraits", onclick: () => install(["art"]) }, "Add the scene painter"));
        if (id === "premium" && p.installed && p.card !== true && !st.busy)
          put(r.act, h("button", { class: "btn small", title: "Checks that the voice engine's PyTorch can use the graphics card, and reinstalls it if it can't", onclick: () => install(["premium"]) },
            p.card === false ? "Repair" : "Check the graphics card"));
        if (p.ours && !st.busy) put(r.act, button("Stop", () => act(`/api/setup/${id}/stop`), "btn small quiet"));
        if (id === "dm" && !st.busy) {
          const other = model.value.trim() && model.value.trim() !== p.model;
          put(r.act, h("button", { class: "btn small", disabled: !other, title: other ? "" : "Type or pick a different model first", onclick: () => install(["dm"]) }, "Switch model"));
        }
      }
      if (id === "dm") r.modelLabel.textContent = state === "ready" ? "Try a different model" : "Model to download";
      if (p.optional) { /* an extra: not part of "everything" */ }
      else if (state === "ready") ready++; else if (canInstall && !["working", "queued", "own"].includes(state)) todo++;

      r.progress.hidden = state !== "working";
      if (state === "working") {
        const known = pr.total > 0;
        r.meter.parentElement.classList.toggle("unknown", !known);
        r.meter.style.width = known ? Math.min(100, (100 * pr.done) / pr.total).toFixed(1) + "%" : "";
        let text = pr.step;
        if (known) {
          const now = Date.now(), prev = rates[id];
          if (prev && prev.step === pr.step && now > prev.t && pr.done >= prev.done) prev.rate = 0.6 * (prev.rate || 0) + 0.4 * ((pr.done - prev.done) / ((now - prev.t) / 1000));
          rates[id] = { step: pr.step, t: now, done: pr.done, rate: prev && prev.step === pr.step ? prev.rate : 0 };
          const rate = rates[id].rate;
          text += `: ${size(pr.done)} of ${size(pr.total)}`;
          if (rate > 50000) { const left = (pr.total - pr.done) / rate; text += `, about ${left > 90 ? Math.round(left / 60) + " min" : Math.max(1, Math.round(left)) + " s"} left`; }
        }
        r.step.textContent = text;
      }
      if (id === "dm") {                                   // is the model actually on the graphics card?
        const g = p.gpu || {};
        const show = state === "ready" && g.known;
        r.gpu.hidden = !show;
        if (show) {
          clear(r.gpu);
          r.gpu.className = "part-msg gpu" + (g.loaded && !g.ok ? " bad" : "");
          put(r.gpu, g.loaded ? g.detail : "The model isn't loaded right now. ",
            " ", h("button", { class: "btn small" + (g.loaded && !g.ok ? "" : " quiet"), disabled: st.busy || fixing, onclick: restore },
              fixing ? "Working…" : g.loaded && !g.ok ? "Move it back to the graphics card" : "Load it and check"));
        }
      }
      r.error.hidden = state !== "failed"; r.error.textContent = pr.error;
      r.warning.hidden = !pr.warning; r.warning.textContent = pr.warning;
      r.details.hidden = !pr.log.length;
      const text = pr.log.join("\n");
      if (r.log.textContent !== text) { r.log.textContent = text; r.log.scrollTop = r.log.scrollHeight; }
    }
    const dm = st.parts.dm;
    allBtn.hidden = st.busy || todo === 0;
    allBtn.textContent = ready ? "Install the rest" : "Install everything";
    stopBtn.hidden = !st.busy;
    clear(summary);
    if (st.busy) put(summary, "Working. You can leave this page; it carries on.");
    else if (ready === ORDER.filter((id) => !st.parts[id].optional).length) put(summary, "Everything is ready. ", h("a", { class: "btn primary", href: "#/new" }, "Start a new adventure"));
    else if (stateOf(dm, "dm") === "ready") put(summary, "The Dungeon Master is ready, so you can play now. ", h("a", { href: "#/new" }, "Start a new adventure"));
  }

  let fixing = false;
  async function restore() {
    fixing = true; draw();
    try { const r = await api.post("/api/dm/restore"); toast(r.detail, !r.ok, 12000); }
    catch (e) { toast(e.message, true, 9000); }
    fixing = false;
    await tick(); refreshStatus();
  }
  async function act(url, note) {
    if (note) toast(note);
    try { st = await api.post(url); draw(); refreshStatus(); }
    catch (e) { toast(e.message, true, 9000); await tick(); }
  }
  async function addMusic(size) {
    const yes = await confirmBox("Add generated music?",
      `This downloads ACE Music v1 Flash (${size}), a model that composes a piece of music for each kind of place and mood the story reaches. `
      + "It runs on the graphics card between turns, so the first visit to a new kind of place takes a minute or two longer. "
      + "Its weights come under ACE's own Community License: free to run for yourself, but not a standard open-source licence.", "Download it");
    if (yes) install(["art"], { music: true });
  }
  async function addAmbience(size) {
    const yes = await confirmBox("Add generated ambience?",
      `This downloads Stable Audio Open 1.0 (${size}), a model that records a loop of ambience for each kind of place and weather the story reaches: a real-sounding tavern, forest or storm in place of the built-in one. `
      + "It runs on the graphics card between turns, like the composer. "
      + "Its weights come under the Stability AI Community License: free for personal use, but not a standard open-source licence.", "Download it");
    if (yes) install(["art"], { ambience: true });
  }
  async function install(parts, extra = {}) {
    const want = parts || ORDER.filter((id) => { const p = st.parts[id]; return !p.optional && !p.blocked && !["ready", "own"].includes(stateOf(p, id)); });
    if (!want.length) return;
    try { st = await api.post("/api/setup/install", { parts: want, dm_model: model.value.trim(), ...extra }); wasBusy = true; draw(); schedule(); }
    catch (e) { toast(e.message, true, 9000); }
  }
  async function tick() {
    try { st = await api.get("/api/setup"); } catch { return; }
    if (gone) return;
    if (wasBusy && !st.busy) refreshStatus();
    wasBusy = st.busy;
    draw();
  }
  function schedule() {
    clearTimeout(timer);
    if (gone) return;
    timer = setTimeout(async () => { await tick(); schedule(); }, st.busy ? 1000 : 4000);
  }
  draw();
  schedule();
  return () => { gone = true; clearTimeout(timer); };
}
