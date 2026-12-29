// Logs: what is running for the game, what the game has been doing, and the helpers' own log files.
import { api } from "./api.js";
import { h, clear, toast, put } from "./util.js";

const KINDS = [
  ["model", "Models"], ["card", "Graphics card"], ["rules", "Rules"], ["picture", "Pictures"], ["voice", "Voices"], ["sound", "Sound"],
  ["listen", "Listening"], ["helper", "Helpers"], ["setup", "Setup"], ["whisper", "Whispers"], ["game", "Game"],
];
const NAME = Object.fromEntries(KINDS);
const clock = (t) => new Date(t * 1000).toLocaleTimeString([], { hour12: false });
const took = (s) => (s === null || s === undefined ? "" : s >= 60 ? `${Math.floor(s / 60)} min ${Math.round(s % 60)} s` : s >= 10 ? `${Math.round(s)} s` : `${s.toFixed(1)} s`);
const size = (n) => (n >= 1048576 ? (n / 1048576).toFixed(1) + " MB" : Math.max(1, Math.round(n / 1024)) + " KB");
const copy = async (text, what) => { try { await navigator.clipboard.writeText(text); toast(`${what} copied.`); } catch { toast("The browser wouldn't copy that. Select the text instead.", true); } };

export async function logs(root) {
  let gone = false, last = 0, follow = true, onlyTrouble = false, pollTimer = null, runTimer = null;
  const hidden = new Set();                 // kinds filtered out
  const entries = [];                       // everything received, oldest first
  const page = h("div", { class: "page logs" });
  clear(root).append(page);

  // ---------------------------------------------------------------- running now
  const nowLine = h("p", { class: "logs-now", role: "status" });
  const running = h("div", { class: "logs-running" });
  function drawNow(now) {
    clear(nowLine);
    if (!now || !now.length) { put(nowLine, "Nothing is working at the moment."); nowLine.classList.remove("busy"); return; }
    nowLine.classList.add("busy");
    put(nowLine, h("b", {}, "Working right now: "), now.map((d) => `${d.text} (${took(d.secs)})`).join("; "));
  }
  async function drawRunning() {
    let r;
    try { r = await api.get("/api/logs/running"); } catch { return; }
    if (gone) return;
    clear(running);
    for (const row of r.rows) {
      const state = /^(running|loaded|found|demo narrator|its own server)$/.test(row.state) ? "up" : "down";
      put(running, h("div", { class: "run-row", "data-state": state },
        h("div", { class: "run-what" }, row.what),
        h("div", { class: "run-state" }, row.state + (row.where ? `, ${row.where}` : "")),
        h("div", { class: "run-detail" }, row.detail || "",
          row.log ? h("button", { class: "linkish", onclick: () => openFile(row.log) }, "its log") : null)));
    }
    drawNow(r.now);
  }

  // ---------------------------------------------------------------- what the game has been doing
  const list = h("div", { class: "logs-list", tabindex: "0", role: "log", "aria-label": "What the game has been doing" });
  const empty = h("p", { class: "logs-empty" }, "Nothing has happened yet. Play a turn and it appears here.");
  const filters = h("div", { class: "chips logs-filters" });
  const shown = (e) => !hidden.has(e.kind) && (!onlyTrouble || e.level !== "info");

  function block(label, text) {
    return h("div", { class: "det-block" }, h("div", { class: "det-label" }, label,
      h("button", { class: "linkish", onclick: () => copy(text, label) }, "copy")), h("pre", {}, text));
  }
  function drawDetail(box, e, d) {
    clear(box);
    if (e.kind === "model" && Array.isArray(d.messages)) {
      const facts = [["Model", d.model], ["Server", d.server], ["Took", took(d.seconds)], ["First words after", took(d.first_words_after)],
        ["Requests", d.requests > 1 ? d.requests : ""], ["Room for the reply", d.max_tokens ? `${d.max_tokens} tokens` : ""],
        ["Thinking first", d.thinking || ""], ["It thought for", d.thought_characters ? `${d.thought_characters.toLocaleString()} characters` : ""],
        ["Stopped because", d.finish]].filter(([, v]) => v !== "" && v !== null && v !== undefined);
      put(box, h("dl", { class: "det-facts" }, facts.map(([k, v]) => [h("dt", {}, k), h("dd", {}, String(v))])));
      if (d.tools_offered && d.tools_offered.length) put(box, h("p", { class: "det-line" }, h("b", {}, "Tools it could use: "), d.tools_offered.join(", ")));
      const sent = h("details", { class: "det-sent" }, h("summary", {}, `What was sent (${d.messages.length} messages)`));
      for (const m of d.messages) {
        const calls = (m.tool_calls || []).map((c) => `→ ${c.function ? c.function.name : c.name}(${c.function ? c.function.arguments : JSON.stringify(c.arguments)})`).join("\n");
        const who = { system: "The game's instructions", user: "The table", assistant: "The model, earlier", tool: "A tool's result" }[m.role] || m.role;
        put(sent, block(who, [m.content || "", calls].filter(Boolean).join("\n") || "(nothing)"));
      }
      put(box, sent);
      if (d.thought) put(box, h("details", {}, h("summary", {}, "What it thought first"), block("Thinking", d.thought)));
      put(box, block("What came back", d.reply || "(no words)"));
      if (d.tool_calls && d.tool_calls.length) put(box, block("Tools it called", d.tool_calls.map((c) => `${c.name}(${JSON.stringify(c.arguments)})`).join("\n")));
      return;
    }
    const lines = Object.entries(d).map(([k, v]) => `${k}: ${typeof v === "string" ? v : JSON.stringify(v, null, 1)}`).join("\n");
    put(box, block("Detail", lines));
  }
  function rowOf(e) {
    const row = h("div", { class: "log-row", "data-kind": e.kind, "data-level": e.level },
      h("time", {}, clock(e.t)), h("span", { class: "log-kind" }, NAME[e.kind] || e.kind), h("span", { class: "log-text" }, e.text), h("span", { class: "log-secs" }, took(e.secs)));
    if (!e.detail) return row;
    const box = h("div", { class: "log-detail", hidden: true });
    const more = h("button", { class: "linkish log-more", "aria-expanded": "false", onclick: async () => {
      const open = box.hidden;
      box.hidden = !open; more.setAttribute("aria-expanded", String(open)); more.textContent = open ? "hide" : "show all of it";
      if (!open || box.dataset.got) return;
      try { drawDetail(box, e, await api.get(`/api/logs/detail/${e.id}`)); box.dataset.got = "1"; }
      catch (err) { clear(box).append(h("p", { class: "det-line" }, err.message)); }
    } }, "show all of it");
    row.querySelector(".log-text").append(" ", more);
    return h("div", { class: "log-item" }, row, box);
  }
  function redraw() {
    clear(list);
    const rows = entries.filter(shown);
    if (!rows.length) put(list, h("p", { class: "logs-empty" }, entries.length ? "Nothing matches what's ticked above." : empty.textContent));
    for (const e of rows) put(list, rowOf(e));
    if (follow) list.scrollTop = list.scrollHeight;
  }
  function drawFilters() {
    clear(filters);
    const seen = new Set(entries.map((e) => e.kind));
    for (const [k, label] of KINDS) {
      if (!seen.has(k)) continue;
      put(filters, h("button", { class: "chip", "aria-pressed": String(!hidden.has(k)), onclick: () => { if (hidden.has(k)) hidden.delete(k); else hidden.add(k); drawFilters(); redraw(); } }, label));
    }
    const trouble = entries.filter((e) => e.level !== "info").length;
    put(filters, h("button", { class: "chip trouble", "aria-pressed": String(onlyTrouble), disabled: !trouble && !onlyTrouble,
      onclick: () => { onlyTrouble = !onlyTrouble; drawFilters(); redraw(); } }, trouble ? `Only trouble (${trouble})` : "Only trouble"));
  }
  const followBtn = h("button", { class: "btn small quiet", "aria-pressed": "true", title: "Keep the newest line in view", onclick: () => { follow = !follow; followBtn.setAttribute("aria-pressed", String(follow)); if (follow) list.scrollTop = list.scrollHeight; } }, "Follow");
  list.addEventListener("scroll", () => {       // scrolling up to read stops the list jumping; back at the bottom, it follows again
    const atEnd = list.scrollHeight - list.scrollTop - list.clientHeight < 30;
    if (atEnd !== follow) { follow = atEnd; followBtn.setAttribute("aria-pressed", String(follow)); }
  });
  const copyBtn = h("button", { class: "btn small quiet", onclick: () => copy(entries.filter(shown).map((e) => `${clock(e.t)}  ${(NAME[e.kind] || e.kind).padEnd(13)}  ${e.text}${e.secs !== null && e.secs !== undefined ? `  [${took(e.secs)}]` : ""}`).join("\n"), "The list") }, "Copy the list");

  async function poll() {
    try {
      const r = await api.get(`/api/logs?after=${last}`);
      if (gone) return;
      drawNow(r.now);
      if (r.entries.length) {
        const kindsBefore = new Set(entries.map((e) => e.kind)).size, troubleBefore = entries.filter((e) => e.level !== "info").length;
        const first = !entries.length;
        entries.push(...r.entries);
        if (entries.length > 1500) entries.splice(0, entries.length - 1500);
        last = r.last;
        if (first || new Set(entries.map((e) => e.kind)).size !== kindsBefore || entries.filter((e) => e.level !== "info").length !== troubleBefore) drawFilters();
        if (first || list.querySelector(".logs-empty")) redraw();
        else { for (const e of r.entries.filter(shown)) put(list, rowOf(e)); if (follow) list.scrollTop = list.scrollHeight; }
      }
    } catch { /* the game is restarting, perhaps: try again next time */ }
  }

  // ---------------------------------------------------------------- the helpers' own files
  const fileSel = h("select", { "aria-label": "Log file", onchange: () => openFile(fileSel.value) });
  const fileBox = h("pre", { class: "logs-file", tabindex: "0" });
  const fileNote = h("p", { class: "fine" });
  let files = [], fileText = "";
  async function drawFiles(keep) {
    let r;
    try { r = await api.get("/api/logs/files"); } catch { return; }
    files = r.files;
    clear(fileSel);
    for (const f of files) put(fileSel, h("option", { value: f.name }, `${f.name} (${size(f.size)})`));
    fileNote.textContent = files.length ? `These files are in ${r.folder}. Each helper writes its own; game.log is the list above, kept across restarts.` : `No log files yet. They'll appear in ${r.folder}.`;
    if (keep && files.some((f) => f.name === keep)) fileSel.value = keep;
    return files;
  }
  async function openFile(name, quiet = false) {
    if (!files.some((f) => f.name === name)) await drawFiles();
    if (!files.some((f) => f.name === name)) { if (!quiet) toast("That helper hasn't written a log yet."); return; }
    fileSel.value = name;
    try {
      const r = await api.get(`/api/logs/file?name=${encodeURIComponent(name)}&lines=400`);
      fileText = r.text;
      fileBox.textContent = r.text || "(empty)";
      fileBox.scrollTop = fileBox.scrollHeight;
      if (!quiet) fileBox.scrollIntoView({ block: "nearest", behavior: "smooth" });
    } catch (e) { fileBox.textContent = e.message; }
  }

  // ---------------------------------------------------------------- the page
  put(page,
    h("h1", {}, "Logs"),
    h("p", { class: "lede" }, "Everything the game does under the hood: which models are loaded and where, every request to the Dungeon Master with what was sent and what came back, each hand-off of the graphics card, and anything that went wrong."),
    h("section", { class: "logs-sec" }, h("h2", {}, "Running now"), nowLine, running),
    h("section", { class: "logs-sec" },
      h("div", { class: "logs-head" }, h("h2", {}, "What the game has been doing"), h("span", { class: "spacer" }), followBtn, copyBtn),
      filters, list,
      h("p", { class: "fine" }, "The newest few dozen entries keep everything behind them (for a model, the whole request and reply) until the game is closed. Keys and passwords are never recorded.")),
    h("section", { class: "logs-sec" },
      h("div", { class: "logs-head" }, h("h2", {}, "The helpers' own logs"), h("span", { class: "spacer" }), fileSel,
        h("button", { class: "btn small quiet", onclick: async () => { await drawFiles(fileSel.value); if (fileSel.value) openFile(fileSel.value, true); } }, "Refresh"),
        h("button", { class: "btn small quiet", onclick: () => copy(fileText, "The file's last lines") }, "Copy")),
      fileNote, fileBox));

  await Promise.all([drawRunning(), poll(), drawFiles()]);
  if (files.length) openFile((files.find((f) => f.name !== "game.log") || files[0]).name, true);
  else fileBox.textContent = "Nothing here yet.";
  pollTimer = setInterval(poll, 1500);
  runTimer = setInterval(drawRunning, 5000);
  return () => { gone = true; clearInterval(pollTimer); clearInterval(runTimer); };
}
