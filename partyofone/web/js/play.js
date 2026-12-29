// The table: story in the middle, party and initiative on the left, paper on the right.
import { api } from "./api.js";
import { h, clear, toast, narration, asides, sigil, face, dieIcon, dialog, confirmBox, mod, titled, put } from "./util.js";
import { renderSheet } from "./sheet.js";
import { renderBoard } from "./board.js";
import { createVoice, entrySegments } from "./voice.js";
import { createSound } from "./sound.js";
import { createTheater } from "./theater.js";
import { speakButton } from "./listen.js";
import { createAudioTab } from "./audiotab.js";
import { createVisualTab } from "./visualtab.js";

const DICE = [4, 6, 8, 10, 12, 20, 100];
const STAMPS = { hit: "Hit", miss: "Miss", crit: "Critical", success: "Success", failure: "Failed" };

export async function play(root, cid, ctx) {
  const view = await api.get(`/api/campaigns/${cid}`);
  const prefs = await api.get("/api/settings");
  const S = {
    state: view.state, hasUndo: view.has_undo, busy: false, abort: null, lastId: 0,
    selected: null, tab: "sheet", lastText: "", lastKind: "turn", whisper: false, streams: new Map(), debug: localStorage.getItem("po1-debug") === "1",
  };
  S.selected = (S.state.party.find((p) => p.kind === "pc") || S.state.party[0] || {}).id;
  S.media = view.media || {};
  S.voiceOn = S.media.voice && (localStorage.getItem("po1-voice") ?? (S.media.voice_auto ? "1" : "0")) === "1";
  S.stageOpen = localStorage.getItem("po1-stage") !== "0";
  const sound = createSound();                    // ambience for the place, music for the mood, effects for the dice
  sound.scene(S.state.sound);
  // Theater mode: the painting full-screen, the story as subtitles (see theater.js).
  // Speaking your turn (an optional extra): a Speak button beside Send, here and in the theater.
  const hush = { onStart: () => { voice.stop(); sound.duck(true); }, onEnd: () => sound.duck(false) };
  const micFor = (handlers) => (S.media.listen ? speakButton({ ...hush, ...handlers }) : null);
  const theater = createTheater({ onSend: (text) => { input.value = text; send(); }, onStop: () => { if (S.abort) S.abort.abort(); }, portraitOf: (name) => portraitOf(name),
    speak: micFor, sendSpoken: () => !!S.media.listen_send });
  const voice = createVoice(cid, (msg) => toast(msg, true), (on) => sound.duck(on), (seg) => theater.line(seg));
  const openTheater = () => theater.open(S.state, { voiced: !!(S.media.voice && S.voiceOn), last: S.lastDm ? entrySegments(S.lastDm) : [] });
  // The Audio and Visual tabs: the player's hand on what the game chose (see audiotab.js, visualtab.js).
  const toggleVoice = () => { S.voiceOn = !S.voiceOn; localStorage.setItem("po1-voice", S.voiceOn ? "1" : "0"); if (!S.voiceOn) voice.stop(); theater.voiced(S.voiceOn); drawComposer(); };
  const steerCtx = {
    cid, sound, voice, open: { people: false },
    state: () => S.state, media: () => S.media, busy: () => S.busy, composing: () => composing,
    // a new choice plays at once from what there is; anything it lacks is composed after the next turn, or on asking
    steered(r) { S.state.sound = r.sound; S.state.steer = r.steer; sound.scene(r.sound); },
    setMedia(m) { S.media = m; drawComposer(); drawStage(); },
    voiceOn: () => S.voiceOn, toggleVoice,
    compose: (again) => maybeCompose(again),
    paint: (target) => run("paint", { target }),
    applyView: (v) => applyView(v),
    redrawComposer: () => drawComposer(),
  };
  const audioTab = createAudioTab(steerCtx), visualTab = createVisualTab(steerCtx);
  const premium = S.media.voice_engine === "premium";   // lines are recorded in a batch after each turn
  S.toRecord = [];
  // Hear an entry: at once with the quick engine, after a recording pass with the premium one.
  const hear = (entry) => { if (premium) S.toRecord.push(...entrySegments(entry)); else voice.say(entry); };
  ctx.setTitle(S.state.title);

  // ---------------------------------------------------------------- frame
  const rail = h("aside", { class: "rail", "aria-label": "Party and initiative" });
  const logInner = h("div", { class: "log-inner" });
  const log = h("div", { class: "log", role: "log", "aria-label": "Story" }, logInner);
  const statusLine = h("div", { class: "status", role: "status" });
  const input = h("textarea", { rows: 2, placeholder: "What do you do?", "aria-label": "What do you do?" });
  const sendBtn = h("button", { class: "btn primary" }, "Send");
  const tray = h("div", { class: "tray" });
  const gpuBar = h("div", { class: "gpubar", role: "status", hidden: true });
  const micLine = h("div", { class: "micline", role: "status", hidden: true });
  let micTimer = null;
  const micSay = (m, kind = "") => {
    clearTimeout(micTimer);
    micLine.textContent = m || ""; micLine.hidden = !m; micLine.classList.toggle("error", kind === "error");
    if (m && kind === "error") micTimer = setTimeout(() => micSay(""), 12000);
  };
  const mic = micFor({ onNote: micSay, onText: (text) => {
    input.value = (input.value.trim() ? input.value.trim() + " " : "") + text;
    autosize();
    if (S.media.listen_send && !S.busy) send(); else { input.focus(); input.setSelectionRange(input.value.length, input.value.length); }
  } });
  const composer = h("div", { class: "composer" }, h("div", { class: "composer-inner" }, gpuBar, statusLine, micLine,
    h("div", { class: "entry" + (mic ? " with-mic" : "") }, input, mic ? mic.el : null, sendBtn), tray));
  const stage = h("div", { class: "stage empty" });
  const story = h("section", { class: "story" }, stage, log, composer);
  const pane = h("div", { class: "pane" });
  const tabs = h("div", { class: "tabs", role: "tablist" });
  const side = h("aside", { class: "side", "aria-label": "Sheets, journal, locations and rules" }, tabs, pane);
  const frame = h("div", { class: "play" }, rail, story, side);
  const mobile = h("nav", { class: "mobile-tabs", "aria-label": "Panels" });
  clear(root).append(frame, mobile);

  const sideToggle = h("button", { class: "btn small show-side", onclick: () => frame.classList.toggle("side-open") }, "Sheet");
  put(ctx.slot, sideToggle);
  const setPanel = (which) => {
    frame.classList.toggle("rail-open", which === "party");
    frame.classList.toggle("side-open", which === "sheet");
    clear(mobile);
    for (const [k, label] of [["party", "Party"], ["story", "Story"], ["sheet", "Sheet"]]) {
      put(mobile, h("button", { "aria-pressed": String(k === which), onclick: () => setPanel(k) }, label));
    }
  };
  setPanel("story");

  const partyNames = () => new Set(S.state.party.map((p) => p.name));
  const portraitOf = (name) => {
    const who = S.state.party.find((p) => p.name === name) || S.state.npcs.find((n) => n.name === name);
    return who ? who.portrait : "";
  };
  const player = () => S.state.party.find((p) => p.kind === "pc");
  const myTurn = () => { const c = S.state.combat; const p = player(); return !!(c && p && c.current === p.id); };

  // ---------------------------------------------------------------- log
  const nearBottom = () => log.scrollHeight - log.scrollTop - log.clientHeight < 160;
  const toBottom = (force) => { if (force || nearBottom()) log.scrollTop = log.scrollHeight; };

  function slip(card, cls = "") {
    const numeric = ["attack", "check", "save", "roll", "damage", "heal"].includes(card.kind) && card.big !== null && card.big !== undefined;
    const sides = ["attack", "check", "save"].includes(card.kind) ? 20 : card.kind === "roll" ? 0 : 6;
    const el = h("div", { class: `slip ${numeric ? "" : "plain"} ${cls}` });
    if (card.kind === "damage") el.classList.add("hurt");
    if (card.kind === "heal") el.classList.add("mend");
    if (card.kind === "spell") el.classList.add("magic");
    if (card.kind === "reward") el.classList.add("reward");
    if (numeric) put(el, h("div", { class: "die" }, dieIcon(sides), h("b", {}, card.big)));
    put(el, h("div", {}, h("h4", {}, card.title), card.lines && card.lines.length ? h("ul", {}, card.lines.map((l) => h("li", {}, l))) : null));
    if (card.outcome && STAMPS[card.outcome]) {
      let good = ["hit", "crit", "success"].includes(card.outcome);
      if (card.kind === "attack" && card.who && !partyNames().has(card.who)) good = !good;
      const tone = card.outcome === "crit" && good ? "crit" : good ? "good" : "bad";
      put(el, h("span", { class: `stamp ${tone}` }, STAMPS[card.outcome]));
    }
    return el;
  }

  function renderCard(card) {
    if (!card) return null;
    switch (card.kind) {
      case "turn": return h("div", { class: "turnmark" }, h("span", {}, `Round ${card.big}, `, h("b", {}, card.title)));
      case "scene": return h("div", { class: "plate" }, h("h3", {}, card.title), card.lines[0] ? h("p", {}, card.lines[0]) : null);
      case "npc": return h("div", { class: "npc-card" }, face(card.title, "npc", portraitOf(card.title)), h("div", {}, h("b", {}, card.title), card.lines.map((l) => h("span", {}, l))));
      case "lookup": return h("div", { class: "note" }, "The Dungeon Master checks the rulebook.");
      case "memory": return h("div", { class: "remembered" }, h("b", {}, card.title + "."), card.lines[0] ? h("span", {}, " " + card.lines[0]) : null);
      default: return slip(card);
    }
  }

  function renderEntry(e) {
    if (e.role === "dm") {
      const el = h("div", { class: "narration" }, narration(e.text));
      if (S.media.voice) put(el, h("button", { class: "listen", title: "Read this aloud", onclick: () => { voice.stop(); if (premium) recordVoices(entrySegments(e)); else voice.say(e); } }, "Listen"));
      return el;
    }
    if (e.role === "player" || e.role === "companion") {
      return h("div", { class: "line " + e.role }, face(e.name, "pc", portraitOf(e.name), true),
        h("div", { class: "body" }, h("div", { class: "nm" }, e.name), h("div", { class: "tx" }, e.text),
          e.role === "player" ? h("button", { class: "resend", title: "Send this again and get a fresh answer", onclick: resend }, "Resend") : null));
    }
    if (e.role === "whisper") {       // a word in the Dungeon Master's ear: part of the table, not of the story
      return h("div", { class: "whispered" }, h("div", { class: "nm" }, "You whispered to the Dungeon Master"), h("div", { class: "tx" }, e.text),
        h("button", { class: "resend", title: "Whisper this again and get a fresh answer", onclick: resend }, "Resend"));
    }
    if (e.role === "table" && e.data.picture) {
      const src = `/media/${cid}/${e.data.picture}`;
      return h("figure", { class: "moment" }, h("button", { title: "See it larger", onclick: () => lightbox(e.data.caption || "The party", src, e.data.caption) },
        h("img", { src, alt: e.data.caption || "A painting of the party", loading: "lazy" })), h("figcaption", {}, e.data.caption || "The party"));
    }
    if (e.role === "tool") {
      if (!e.data.ok) return S.debug ? h("div", { class: "note" }, `(${e.data.tool} → ${e.data.result})`) : null;
      return renderCard(e.data.card);
    }
    if (e.role === "table") return e.data.card ? renderCard(e.data.card) : h("div", { class: "note" }, e.text);
    if (e.role === "system") return h("div", { class: "note" }, e.text);
    return null;
  }

  function appendEntry(e) {
    if (e.role === "dm" && e.text) S.lastDm = e;
    if (e.id && e.id <= S.lastId) return;
    if (e.id) S.lastId = e.id;
    if (e.role === "player" || e.role === "whisper") { S.lastText = e.text; S.lastKind = e.role === "whisper" ? "whisper" : "turn"; }
    const el = renderEntry(e);
    if (el) {
      const stick = nearBottom();
      if (e.role === "player" || e.role === "whisper") { for (const old of logInner.querySelectorAll(".last")) old.classList.remove("last"); el.classList.add("last"); }
      put(logInner, el);
      if (stick) toBottom(true);
    }
  }

  function resetLog(entries) {
    clear(logInner);
    S.lastId = 0;
    if (view.generation_error) put(logInner, h("div", { class: "note err" }, `The model's world notes couldn't be used: ${view.generation_error}. The Dungeon Master is improvising from your request; start a new adventure to have the world written again.`));
    for (const e of entries) appendEntry(e);
    toBottom(true);
  }

  function applyView(v, reset = false) {
    S.state = v.state;
    if (v.media) S.media = v.media;
    sound.scene(S.state.sound);
    S.hasUndo = v.has_undo;
    if (reset) resetLog(v.log); else for (const e of v.log) appendEntry(e);
    drawSides();
  }

  // ---------------------------------------------------------------- streaming turns
  function onEvent(ev) {
    if (ev.type === "status") statusLine.textContent = ev.text;
    else if (ev.type === "delta") {
      let st = S.streams.get(ev.stream);
      const stick = nearBottom();
      if (!st) {
        const el = ev.role === "dm" ? h("div", { class: "narration live" })
          : h("div", { class: "line companion" }, face(ev.name, "pc", portraitOf(ev.name), true), h("div", { class: "body" }, h("div", { class: "nm" }, ev.name), h("div", { class: "tx" })));
        st = { el, text: "", role: ev.role };
        S.streams.set(ev.stream, st);
        put(logInner, el);
        statusLine.textContent = "";
      }
      st.text += ev.text;
      if (st.role === "dm") clear(st.el).append(narration(st.text));
      else st.el.querySelector(".tx").textContent = st.text;
      if (stick) toBottom(true);
    } else if (ev.type === "stream_end") {
      const st = S.streams.get(ev.stream);
      if (st) { st.el.remove(); S.streams.delete(ev.stream); }
      if (ev.entry) {
        appendEntry(ev.entry);
        if (ev.entry.role === "dm") for (const a of asides(ev.entry.text)) theater.aside(a);
        if (S.voiceOn) hear(ev.entry); else theater.read(entrySegments(ev.entry));
      }
    } else if (ev.type === "notice") toast(ev.text, true, 9000);
    else if (ev.type === "entry") {
      appendEntry(ev.entry);
      if (ev.entry.data && ev.entry.data.card) { sound.card(ev.entry.data.card, (name) => partyNames().has(name)); theater.slip(ev.entry.data.card); }
      if (ev.entry.role === "player") theater.said(ev.entry.name, ev.entry.text);
      else if (ev.entry.role === "whisper") theater.aside("You whispered to the Dungeon Master.");
    }
    else if (ev.type === "state") { S.state = ev.state; if (ev.has_undo !== undefined) S.hasUndo = ev.has_undo; sound.scene(S.state.sound); if (theater.isOpen) theater.scene(S.state); drawSides(); }
    else if (ev.type === "gpu") { S.gpu = ev; drawGpu(); if (ctx.refreshStatus) ctx.refreshStatus(); }
    else if (ev.type === "error") showError(ev.message);
  }

  // ---------------------------------------------------------------- is the model on the graphics card?
  function drawGpu() {
    const g = S.gpu;
    const bad = !!(g && g.known && g.loaded && !g.ok);
    gpuBar.hidden = !bad;
    if (!bad) return;
    clear(gpuBar);
    put(gpuBar, h("span", {}, g.detail || `Only ${g.percent}% of the Dungeon Master's model is on the graphics card, so replies will be slow.`),
      h("button", { class: "btn small", disabled: S.busy || S.fixing, onclick: restoreGpu }, S.fixing ? "Moving it…" : "Move it back to the graphics card"));
  }
  async function restoreGpu() {
    if (S.busy || S.fixing) return;
    S.fixing = true; drawGpu();
    try { S.gpu = await api.post("/api/dm/restore"); toast(S.gpu.detail, !S.gpu.ok, 10000); }
    catch (e) { toast(e.message, true); }
    S.fixing = false; drawGpu();
    if (ctx.refreshStatus) ctx.refreshStatus();
  }
  api.get("/api/status").then((st) => { if (st && st.gpu) { S.gpu = st.gpu; drawGpu(); } }).catch(() => {});

  function showError(message) {
    const box = h("div", { class: "note err" }, h("div", {}, message),
      h("div", { style: "margin-top:.5rem;display:flex;gap:.4rem;flex-wrap:wrap" },
        h("button", { class: "btn small", onclick: () => { box.remove(); resend(); } }, S.lastText ? "Resend" : "Try again"),
        h("a", { class: "btn small", href: "#/settings" }, "Open settings")));
    put(logInner, box);
    toBottom(true);
  }

  // Composed music (an optional extra): once a turn is over, the composer writes what this kind of
  // scene lacks. It never holds the player up: their next message, or anything else that needs the
  // graphics card, stops it, and it tries once more after the following turn.
  let composing = null;
  const composeTries = new Map();
  // bring the Audio or Visual tab up to date, if it is the one showing
  function showSteer() { if (pane.dataset.tab === "audio") audioTab.update(); else if (pane.dataset.tab === "visual") visualTab.update(); }
  // ``again``: "music" or "ambience", when the player asks for another take of what is playing.
  async function maybeCompose(again = "") {
    const snd = S.state.sound || {};
    if (!S.media.music || composing || S.busy || !(snd.ambience || snd.music)) return;
    const k = `${snd.loop || snd.ambience}|${snd.weather}|${snd.night}|${snd.track || snd.music}`, n = composeTries.get(k) || 0;
    if (n >= 2 && !again) return;
    composeTries.set(k, n + 1);
    const ctl = new AbortController();
    let began = false;
    const done = api.stream(`/api/campaigns/${cid}/music/compose`, { again }, (ev) => {
      if (ev.type === "status") { began = true; if (!S.busy) statusLine.textContent = `${ev.text} Your next message will interrupt it.`; }
      else if (ev.type === "music") { if (again && ev.kind) sound.prefer(ev.kind, ev.key, ev.url); else sound.refresh(); }
      else if (ev.type === "notice") { toast(ev.text, true, 10000); composeTries.set(k, 9); }
    }, ctl.signal).then(() => { if (!began) composeTries.set(k, 9); }, (e) => { if (e.name !== "AbortError") composeTries.set(k, 9); })
      .finally(() => { composing = null; if (!S.busy) statusLine.textContent = ""; setTimeout(showSteer, 600); });
    composing = { ctl, done };
    showSteer();
  }
  async function stopComposing() {
    if (!composing) return;
    const c = composing;
    c.ctl.abort();
    await c.done;
  }

  async function run(path, body) {
    if (S.busy) return;
    await stopComposing();
    S.busy = true;
    S.abort = new AbortController();
    drawComposer();
    drawStage();
    try {
      await api.stream(`/api/campaigns/${cid}/${path}`, body, onEvent, S.abort.signal);
    } catch (e) {
      if (e.name === "AbortError") {
        put(logInner, h("div", { class: "note" }, "Stopped."));
      } else showError(e.message);
    } finally {
      const stick = nearBottom();
      for (const st of S.streams.values()) st.el.classList.remove("live");
      S.streams.clear();
      S.busy = false;
      S.abort = null;
      statusLine.textContent = "";
      try { await new Promise((r) => setTimeout(r, 150)); applyView(await api.get(`/api/campaigns/${cid}`)); } catch { /* keep what we have */ }
      drawComposer();
      if (stick) requestAnimationFrame(() => toBottom(true));   // the composer may have grown
      if (window.matchMedia("(min-width: 761px)").matches) input.focus({ preventScroll: true });
      if (premium && S.voiceOn && S.toRecord.length) recordVoices(S.toRecord.splice(0));
      else { S.toRecord.length = 0; setTimeout(maybeCompose, 800); }
    }
  }

  // Premium voices: the language model steps off the graphics card, the voice engine records
  // the lines, and each one starts playing as soon as it is ready.
  async function recordVoices(segs) {
    if (S.busy || !segs.length) return;
    await stopComposing();
    S.busy = true;
    S.abort = new AbortController();
    drawComposer();
    try {
      await api.stream(`/api/campaigns/${cid}/voices/prepare`, { segments: segs }, (ev) => {
        if (ev.type === "status") statusLine.textContent = ev.text;
        else if (ev.type === "spoken") { statusLine.textContent = ""; if (segs[ev.index]) voice.enqueue(segs[ev.index]); }
        else if (ev.type === "voice_timing") { S.voiceTiming = ev.text; drawComposer(); }
        else if (ev.type === "notice") toast(ev.text, true, 10000);
        else if (ev.type === "error") toast(ev.message, true, 10000);
      }, S.abort.signal);
    } catch (e) {
      if (e.name !== "AbortError") toast(e.message, true, 10000);
    } finally {
      S.busy = false;
      S.abort = null;
      statusLine.textContent = "";
      drawComposer();
      setTimeout(maybeCompose, 800);
    }
  }

  // A message is either what the character does, or a whisper: a word to the Dungeon Master, out of
  // character ("have us roll initiative, they drew their weapons"). Whisper is pressed in the tray for
  // one message, or the message starts with /w (which also works in the theater and when spoken).
  const WHISPER = /^\/w(?:hisper)?\b[\s:,]*([\s\S]*)$/i;
  const send = () => {
    let text = input.value.trim();
    if (!text || S.busy) return;
    let whisper = S.whisper;
    const m = WHISPER.exec(text);
    if (m) { whisper = true; text = m[1].trim(); }
    if (whisper && !text) { S.whisper = true; input.value = ""; drawComposer(); input.focus(); return; }   // just "/w": whisper the next message
    if (whisper && !S.state.started) { toast("The adventure hasn't started yet. Begin it, then whisper.", true); return; }
    input.value = "";
    S.whisper = false;
    autosize();
    toBottom(true);
    voice.stop();
    run(whisper ? "whisper" : "turn", { text });
  };
  async function undo(refill = true) {
    try {
      const text = S.lastText, kind = S.lastKind;
      applyView(await api.post(`/api/campaigns/${cid}/undo`), true);
      if (refill && text) { input.value = text; S.whisper = kind === "whisper"; autosize(); }
      drawComposer();
      return text;
    } catch (e) { toast(e.message, true); return null; }
  }
  // Send the last message again: take back what followed it (when that can be undone) and ask afresh.
  async function resend() {
    if (S.busy) return;
    if (!S.state.started) return run("start");
    if (!S.lastText) return run("continue");
    let text = S.lastText;
    const kind = S.lastKind;
    if (S.hasUndo) text = (await undo(false)) || text;
    voice.stop();
    run(kind === "whisper" ? "whisper" : "turn", { text });
  }
  const byHand = async (fn) => { try { applyView(await fn()); return true; } catch (e) { toast(e.message, true); return false; } };
  // A rest, and then a quiet word between the companions (the table decides whether they have one).
  const rested = async (body) => { if (await byHand(() => api.post(`/api/campaigns/${cid}/rest`, body)) && S.state.party.length > 1) run("banter", { why: "rest" }); };

  // "Previously...": a short retelling when the adventure is picked up after a while away, or when asked for.
  async function previously(again = false) {
    let r;
    try { r = await api.post(`/api/campaigns/${cid}/recap`, { again }); } catch (e) { if (again) toast(e.message, true); return; }
    if (!r.due || !r.text) { if (again) toast("There isn't enough story yet to retell."); return; }
    const entry = { role: "dm", text: r.text, name: "", data: {} };
    const card = h("div", { class: "recap" }, h("h3", {}, "Previously"), h("p", {}, r.text),
      S.media.voice ? h("button", { class: "btn small quiet", onclick: () => { voice.stop(); if (premium) recordVoices(entrySegments(entry)); else voice.say(entry); } }, "Read it aloud") : null);
    logInner.append(card);
    toBottom(true);
    if (S.voiceOn && !S.busy) { if (premium) recordVoices(entrySegments(entry)); else voice.say(entry); }
    else if (theater.isOpen) theater.read(entrySegments(entry));
  }

  // ---------------------------------------------------------------- composer
  const autosize = () => { input.style.height = "auto"; input.style.height = Math.min(input.scrollHeight + 2, 220) + "px"; };
  input.addEventListener("input", autosize);
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); }
    else if (e.key === "ArrowUp" && !input.value && S.lastText) { e.preventDefault(); input.value = S.lastText; S.whisper = S.lastKind === "whisper"; autosize(); drawComposer(); }   // recall the last message
    else if (e.key === "Escape" && S.whisper) { e.preventDefault(); S.whisper = false; drawComposer(); }
  });
  sendBtn.addEventListener("click", () => { if (S.busy) { S.abort && S.abort.abort(); } else send(); });

  function drawComposer() {
    theater.busy(S.busy);
    sendBtn.textContent = S.busy ? "Stop" : S.whisper ? "Whisper" : "Send";
    sendBtn.classList.toggle("primary", !S.busy);
    input.disabled = false;
    const c = S.state.combat;
    input.classList.toggle("whispering", S.whisper);
    input.placeholder = S.whisper ? "A word in the Dungeon Master's ear…"
      : c ? (myTurn() ? "It's your turn. What do you do?" : "Say something, or wait for your turn…") : "What do you do?";
    if (!S.busy) {
      clear(statusLine);
      if (S.whisper) put(statusLine, h("span", { class: "yourturn" }, "Whispering."), " Only the Dungeon Master hears this. Your character doesn't say or do it.");
      else if (c && myTurn()) put(statusLine, h("span", { class: "yourturn" }, "Your turn."), " One action, a bonus action if you have one, and your movement.");
    }
    clear(tray);
    for (const d of DICE) {
      put(tray, h("button", { class: "diebtn", title: `Roll a d${d}`, disabled: S.busy,
        onclick: () => byHand(() => api.post(`/api/campaigns/${cid}/roll`, { expression: `1d${d}`, label: `a d${d}` })) }, `d${d}`));
    }
    put(tray, h("button", { class: "diebtn", title: "Roll any dice, like 2d6+3", disabled: S.busy, onclick: () => {
      const expr = prompt("Dice to roll (for example 2d6+3 or 4d6kh3)");
      if (expr && expr.trim()) byHand(() => api.post(`/api/campaigns/${cid}/roll`, { expression: expr.trim(), label: expr.trim() }));
    } }, "other…"));
    put(tray, h("span", { class: "gap" }));
    put(tray, h("button", { class: "btn small quiet whisper-btn", "aria-pressed": String(S.whisper), disabled: !S.state.started,
      title: "Say something to the Dungeon Master out of character, to steer him: \"have us roll initiative, they drew their weapons\", \"have Mira say this to my character\". You can also start a message with /w.",
      onclick: () => { S.whisper = !S.whisper; drawComposer(); input.focus(); } }, "Whisper"));
    if (c && myTurn()) put(tray, h("button", { class: "btn small", disabled: S.busy, onclick: () => run("end-turn") }, "End my turn"));
    else if (c) put(tray, h("button", { class: "btn small quiet", disabled: S.busy, title: "Skip a turn that's stuck", onclick: () => run("end-turn") }, "Skip this turn"));
    else put(tray, h("button", { class: "btn small quiet", disabled: S.busy || !S.state.started, title: "Let the story move on without you acting", onclick: () => run("continue") }, "Wait and watch"));
    if (S.media.voice) put(tray, h("button", { class: "btn small quiet", "aria-pressed": String(S.voiceOn), title: "Read the story aloud as it arrives" + (S.voiceTiming ? ". Last time: " + S.voiceTiming : ""),
      onclick: toggleVoice },
      S.voiceOn ? "Voices on" : "Voices off"));
    if (!c && S.state.party.length > 1) put(tray, h("button", { class: "btn small quiet", disabled: S.busy || !S.state.started, title: "Let your companions talk among themselves for a moment", onclick: () => run("banter", {}) }, "Party talk"));
    put(tray, h("button", { class: "btn small quiet", "aria-pressed": String(sound.on), title: "Ambience, music and sound effects. Volumes are in Settings.",
      onclick: () => { sound.toggle(); drawComposer(); } }, sound.on ? "Sound on" : "Sound off"));
    put(tray, h("button", { class: "btn small quiet", disabled: S.busy || !S.hasUndo, title: "Take back your last message and everything that followed", onclick: () => undo(true) }, "Undo"),
      h("button", { class: "btn small quiet", disabled: S.busy || !S.lastText, title: "Send your last message again and get a fresh answer", onclick: resend }, "Resend"));
    for (const b of logInner.querySelectorAll(".resend")) b.disabled = S.busy;
    drawGpu();
    showSteer();
  }

  // ---------------------------------------------------------------- left rail
  function healthWord(r) {
    if (r.status !== "ok") return "down";
    const f = r.hp / Math.max(1, r.max_hp);
    return f >= 1 ? "unhurt" : f > 0.5 ? "hurt" : f > 0.25 ? "bloodied" : "near death";
  }

  function drawRail() {
    clear(rail);
    put(rail, h("h2", { class: "with-link" }, "Party", h("button", { class: "linkish", title: "Everyone's portrait, and paintings of the party together",
      onclick: () => { S.tab = "party"; drawSides(); if (window.matchMedia("(max-width: 1180px)").matches) setPanel("sheet"); } }, "Portraits")));
    for (const p of S.state.party) {
      const f = p.max_hp ? p.hp / p.max_hp : 0;
      const row = h("button", { class: "member" + (p.status !== "ok" ? " down" : ""), "aria-pressed": String(p.id === S.selected),
        onclick: () => { S.selected = p.id; S.tab = "sheet"; drawSides(); if (window.matchMedia("(max-width: 1180px)").matches) setPanel("sheet"); } },
        face(p.name, "pc", p.portrait),
        h("div", {}, h("div", { class: "nm" }, p.name), h("div", { class: "cl" }, `${p.race_label.split(" (")[0]} ${p.class_name} ${p.level}` + (p.kind === "pc" ? ", you" : "")),
          h("div", { class: "hp" }, h("div", { class: "bar" + (f <= 0.25 ? " low" : f <= 0.6 ? " mid" : "") }, h("i", { style: `width:${Math.round(f * 100)}%` })), `${p.hp}/${p.max_hp}`),
          p.status !== "ok" ? h("div", { class: "conds" }, p.status) : p.conditions.length ? h("div", { class: "conds" }, p.conditions.join(", ")) : null));
      put(rail, row);
      if (p.kind === "companion" && p.status === "ok" && !S.state.combat) {
        put(rail, h("div", { style: "margin:-.2rem 0 .4rem 3.6rem" }, h("button", { class: "btn small quiet", disabled: S.busy,
          title: `Let ${p.name.split(" ")[0]} take the lead for a moment`, onclick: () => run(`companions/${p.id}/act`) }, `Let ${p.name.split(" ")[0]} act`)));
      }
    }
    if (!S.state.combat) {
      put(rail, h("div", { class: "actions" },
        h("button", { class: "btn small", disabled: S.busy, onclick: () => rested({ kind: "short" }) }, "Short rest"),
        h("button", { class: "btn small", disabled: S.busy, onclick: async () => { if (await confirmBox("Take a long rest?", "Eight hours pass. Everyone recovers hit points, spell slots and features.", "Rest")) rested({ kind: "long" }); } }, "Long rest")));
    }
    const c = S.state.combat;
    if (c) {
      put(rail, h("h2", {}, "Initiative ", h("span", { class: "round" }, `round ${c.round}`)));
      const ol = h("ol", { class: "init" });
      for (const r of c.order) {
        const out = r.status !== "ok" && r.kind === "monster";
        const hp = r.kind === "pc" || prefs.show_enemy_hp || r.side !== "enemy" ? `${Math.max(0, r.hp)}/${r.max_hp}` : healthWord(r);
        put(ol, h("li", { class: `${r.side} ${r.id === c.current ? "now" : ""} ${out ? "out" : ""}`, "aria-current": r.id === c.current ? "true" : null },
          h("span", { class: "n" }, r.initiative), h("span", { class: "who" }, r.name), h("small", {}, out ? "defeated" : hp),
          r.conditions.length && !out ? h("div", { class: "condline" }, r.conditions.join(", ")) : null));
      }
      put(rail, ol, h("div", { class: "actions" }, h("button", { class: "btn small quiet", disabled: S.busy, title: "Close the fight by hand if it gets stuck",
        onclick: async () => { if (await confirmBox("End the fight?", "Combat closes now and experience is awarded for defeated enemies.", "End combat")) byHand(() => api.post(`/api/campaigns/${cid}/combat/end`)); } }, "End combat")));
    }
    if (S.state.scene.location) {
      put(rail, h("h2", {}, "Where you are"), h("div", { style: "font-family:var(--serif);font-weight:700" }, S.state.scene.location),
        h("div", { style: "color:var(--chalk-dim);font-size:var(--step--1)" }, S.state.clock
          ? [S.state.clock.text, S.state.clock.weather !== "clear" ? S.state.clock.weather : "", S.state.scene.mood].filter(Boolean).join(" · ")
          : [S.state.scene.time, S.state.scene.mood].filter(Boolean).join(", ")));
    }
    const been = orderedPlaces();
    if (been.length) {
      put(rail, h("h2", {}, "Locations"));
      for (const p of been) {
        put(rail, h("button", { class: "loc" + (p.current ? " here" : ""), title: "What it looks like and what happened there", onclick: () => openPlace(p.id) },
          p.image ? h("img", { src: p.image, alt: "", loading: "lazy" }) : h("span", { class: "loc-blank", "aria-hidden": "true" }),
          h("span", { class: "loc-name" }, p.name), h("small", {}, visitText(p))));
      }
    }
  }

  // ---------------------------------------------------------------- locations: where the party has been
  function orderedPlaces() {
    return [...(S.state.places || [])].sort((a, b) => (b.current - a.current) || (b.last_seen - a.last_seen));
  }
  function visitText(p) {
    const times = p.visits === 2 ? "twice" : `${p.visits} times`;
    if (p.current) return p.visits > 1 ? `You are here, back for visit ${p.visits}` : "You are here";
    return p.visits > 1 ? `Visited ${times}` : "Visited once";
  }
  function openPlace(id) {
    S.tab = "places";
    drawSides();
    if (window.matchMedia("(max-width: 1180px)").matches) setPanel("sheet");
    requestAnimationFrame(() => { const el = pane.querySelector(`[data-place="${id}"]`); if (el) { el.scrollIntoView({ block: "start" }); el.classList.add("flash"); } });
  }
  function lightbox(title, src, caption) {
    dialog({ title, wide: true, body: h("figure", { class: "lightbox" }, h("img", { src, alt: caption || title }), caption ? h("figcaption", {}, caption) : null) });
  }
  function drawPlaces() {
    const list = orderedPlaces();
    if (!list.length) {
      put(pane, h("p", { style: "color:var(--chalk-dim)" }, "Every place you visit is written down here: what it looks like, and what happened there."));
      return;
    }
    for (const p of list) {
      const pic = p.image
        ? h("button", { class: "place-pic", title: "See it larger", onclick: () => lightbox(p.name, p.image, p.description) }, h("img", { src: p.image, alt: p.description || p.name, loading: "lazy" }))
        : S.media.art ? h("div", { class: "place-pic empty" }, h("button", { class: "btn small quiet", disabled: S.busy, onclick: () => run("paint", { target: `place:${p.id}` }) }, "Paint this place")) : null;
      put(pane, h("article", { class: "place" + (p.current ? " here" : ""), "data-place": p.id },
        pic,
        h("h3", {}, p.name),
        h("div", { class: "place-meta" }, visitText(p)),
        p.description ? h("p", { class: "place-desc" }, p.description) : null,
        h("h4", {}, "What happened here"),
        p.events.length ? h("ul", { class: "place-events" }, p.events.map((e) => h("li", { class: e.kind }, e.text)))
          : h("p", { class: "place-none" }, p.current ? "Nothing of note yet." : "Nothing of note."),
        (() => {                                           // paintings made here
          const made = (S.state.moments || []).filter((m) => m.place === p.name);
          return made.length ? h("div", { class: "moment-strip in-place" }, made.map((m) =>
            h("button", { title: m.caption, onclick: () => lightbox(m.caption, m.image, p.name) }, h("img", { src: m.image, alt: m.caption, loading: "lazy" })))) : null;
        })(),
        p.map ? h("div", { class: "place-foot" }, h("button", { class: "btn small quiet", onclick: () => lightbox(`${p.name}: battle map`, p.map) }, "See the battle map")) : null));
    }
  }

  // ---------------------------------------------------------------- stage: scene art, or the battle map
  function drawStage() {
    const c = S.state.combat, sc = S.state.scene;
    if (nearBottom()) requestAnimationFrame(() => toBottom(true));   // the stage changes height; keep the story in view
    clear(stage);
    stage.className = "stage" + (S.stageOpen ? "" : " shut");
    const toggle = h("button", { class: "btn small quiet", onclick: () => { S.stageOpen = !S.stageOpen; localStorage.setItem("po1-stage", S.stageOpen ? "1" : "0"); drawStage(); } },
      S.stageOpen ? "Hide" : c ? "Show the map" : "Show the scene");
    const paintBtn = (target, label, title = "Paint this again with the art model") => S.media.art ? h("button", { class: "btn small quiet", disabled: S.busy, title, onclick: () => run("paint", { target }) }, label) : null;
    const theaterBtn = () => h("button", { class: "btn small quiet", title: "The painting full-screen, with the story as subtitles", onclick: openTheater }, "Theater");
    const momentBtn = () => paintBtn("moment", "Paint this moment", "Paint what is happening right now: the place, your party and whoever is with them" + (S.media.scene_painter ? ", from their portraits" : ""));
    if (c) {
      put(stage, h("div", { class: "stage-bar" }, h("span", {}, h("b", {}, sc.location || "Battle"), h("i", {}, ` round ${c.round}`)), h("span", { class: "gap" }),
        theaterBtn(), momentBtn(), paintBtn("map", sc.map ? "Redraw the map" : "Draw a map"), toggle));
      if (S.stageOpen) put(stage, renderBoard(c, sc, { showEnemyHp: prefs.show_enemy_hp, locked: S.busy,
        onMove: (id, x, y) => byHand(() => api.post(`/api/campaigns/${cid}/combat/move`, { id, x, y })) }));
    } else if (sc.image) {
      if (S.stageOpen) {
        put(stage, h("figure", { class: "banner" }, h("img", { src: sc.image, alt: sc.description || sc.location }),
          h("figcaption", {}, h("b", {}, sc.location), h("span", { class: "gap" }), theaterBtn(), momentBtn(), paintBtn("scene", "Repaint"), toggle)));
      } else put(stage, h("div", { class: "stage-bar" }, h("span", {}, h("b", {}, sc.location)), h("span", { class: "gap" }), theaterBtn(), momentBtn(), toggle));
    } else if (S.media.art && sc.location) {
      put(stage, h("div", { class: "stage-bar" }, h("span", {}, h("b", {}, sc.location)), h("span", { class: "gap" }), theaterBtn(), momentBtn(), paintBtn("scene", "Paint this place")));
    } else stage.className = "stage empty";
  }

  // ---------------------------------------------------------------- right side
  function drawSides() {
    drawStage();
    drawRail();
    clear(tabs);
    for (const [k, label] of [["sheet", "Sheet"], ["party", "Party"], ["journal", "Journal"], ["places", "Locations"], ["rules", "Rules"], ["audio", "Audio"], ["visual", "Visual"]]) {
      put(tabs, h("button", { role: "tab", "aria-selected": String(S.tab === k), onclick: () => { S.tab = k; drawSides(); } }, label));
    }
    if (S.tab === "rules" && pane.dataset.tab === "rules") return;   // keep the search in place
    if (S.tab === "audio" || S.tab === "visual") {                   // these keep their controls: only what they show is brought up to date
      const tab = S.tab === "audio" ? audioTab : visualTab;
      if (pane.dataset.tab !== S.tab) { clear(pane); pane.dataset.tab = S.tab; pane.dataset.sel = ""; put(pane, tab.el); tab.render(); pane.scrollTop = 0; }
      else tab.update();
      return;
    }
    const scroll = pane.dataset.tab === S.tab && pane.dataset.sel === S.selected ? pane.scrollTop : 0;
    const openSpells = new Set([...pane.querySelectorAll("details[open] > summary")].map((s) => s.textContent));
    clear(pane);
    pane.dataset.tab = S.tab;
    pane.dataset.sel = S.selected;
    if (S.tab === "sheet") drawSheet(openSpells);
    else if (S.tab === "journal") drawJournal();
    else if (S.tab === "places") drawPlaces();
    else if (S.tab === "party") drawParty();
    else drawRules();
    pane.scrollTop = scroll;
  }

  function drawSheet(openSet) {
    const sh = S.state.party.find((p) => p.id === S.selected) || S.state.party[0];
    if (!sh) return;
    const first = sh.name.split(" ")[0];
    const mine = sh.kind === "pc";
    const foe = S.state.combat ? (S.state.combat.order.find((r) => r.side === "enemy" && r.status === "ok") || {}).name : "";
    const say = (text) => { input.value = text; autosize(); input.focus(); setPanel("story"); };
    const el = renderSheet(sh, {
      onCheck: (kind, key) => byHand(() => api.post(`/api/campaigns/${cid}/check`, { character: sh.id, check: key, kind })),
      onAttack: (a) => say(mine ? `I attack ${foe || "…"} with my ${a.name}.` : `${first}, attack ${foe || "…"} with your ${a.name}.`),
      onCast: (s) => say(mine ? `I cast ${s.name}` + (foe && (s.attack !== undefined || s.save) ? ` at ${foe}.` : ".") : `${first}, cast ${s.name}.`),
      onPatch: (p) => byHand(() => api.patch(`/api/campaigns/${cid}/characters/${sh.id}`, p)),
      onLevelUp: levelUp, onSpells: chooseSpells,
    });
    for (const d of el.querySelectorAll("details")) if (openSet.has(d.querySelector("summary").textContent)) d.open = true;
    if (sh.portrait) put(pane, h("button", { class: "sheet-portrait", title: "See the portrait larger", onclick: () => portraitBox(sh) }, h("img", { src: sh.portrait, alt: `Portrait of ${sh.name}` })));
    put(pane, el);
  }

  // ---------------------------------------------------------------- the party: portraits, and paintings of everyone together
  function portraitBox(p) {
    lightbox(p.name, p.portrait, [`${(p.race_label || "").split(" (")[0]} ${p.class_name || p.role || ""}`.trim(), (p.persona || {}).appearance || p.description].filter(Boolean).join(". "));
  }
  function drawParty() {
    const st = S.state, moments = [...(st.moments || [])].reverse();
    const note = h("input", { type: "text", maxlength: 300, placeholder: "What are they doing? Leave empty for this moment", "aria-label": "What the painting should show" });
    put(pane, h("h2", {}, "Together"));
    if (moments.length) {
      const m = moments[0];
      put(pane, h("figure", { class: "moment in-pane" }, h("button", { title: "See it larger", onclick: () => lightbox(m.caption, m.image, m.place) }, h("img", { src: m.image, alt: m.caption })),
        h("figcaption", {}, m.caption)));
    }
    if (S.media.art) {
      put(pane, h("div", { class: "together" }, note,
        h("button", { class: "btn small", disabled: S.busy, onclick: () => run("paint", { target: "party", note: note.value.trim() }) }, moments.length ? "Paint them together again" : "Paint the party together")),
        h("p", { class: "fine" }, S.media.scene_painter
          ? "A new painting of everyone where they are now, using their portraits and the place's painting as references. For the whole scene with whoever else is there, use Paint this moment above the story."
          : ["A new painting of everyone where they are now. It is painted from their descriptions, so faces can differ from the portraits. ", h("a", { href: "#/setup" }, "Add the scene painter in Setup"), " to paint from the portraits."]));
    } else if (!moments.length) {
      put(pane, h("p", { style: "color:var(--chalk-dim)" }, "With art switched on, the painter can show the whole party together in the scene. ", h("a", { href: "#/setup" }, "Open Setup")));
    }
    if (moments.length > 1) {
      put(pane, h("div", { class: "moment-strip" }, moments.slice(1).map((m) =>
        h("button", { title: m.caption, onclick: () => lightbox(m.caption, m.image, m.place) }, h("img", { src: m.image, alt: m.caption, loading: "lazy" })))));
    }
    put(pane, h("h2", {}, "Portraits"));
    for (const p of st.party) {
      const paint = S.media.art ? h("button", { class: "btn small quiet", disabled: S.busy, onclick: () => run("paint", { target: `char:${p.id}` }) }, p.portrait ? "Repaint" : "Paint a portrait") : null;
      put(pane, h("article", { class: "portrait-card" },
        p.portrait ? h("button", { class: "pic", title: "See it larger", onclick: () => portraitBox(p) }, h("img", { src: p.portrait, alt: `Portrait of ${p.name}`, loading: "lazy" }))
          : h("div", { class: "pic empty" }, sigil(p.name, "pc")),
        h("div", { class: "who" }, h("b", {}, p.name), h("span", {}, `${p.race_label.split(" (")[0]} ${p.class_name} ${p.level}` + (p.kind === "pc" ? ", you" : "")),
          (p.persona || {}).appearance ? h("p", {}, p.persona.appearance) : null,
          h("div", { class: "acts" }, h("button", { class: "btn small quiet", onclick: () => { S.selected = p.id; S.tab = "sheet"; drawSides(); } }, "Open the sheet"), paint))));
    }
    const faces = st.npcs.filter((n) => n.portrait);
    if (faces.length) {
      put(pane, h("h2", {}, "People you've met"), h("div", { class: "face-grid" }, faces.map((n) =>
        h("button", { title: n.name, onclick: () => portraitBox(n) }, h("img", { src: n.portrait, alt: `Portrait of ${n.name}`, loading: "lazy" }), h("span", {}, n.name)))));
    }
    if (premium) drawVoices();
    else if (S.media.voice) {
      put(pane, h("h2", {}, "Voices"), h("p", { class: "fine" }, "With the quick voices, each character gets the closest of a set of ready-made voices. To say in words how someone should sound, choose Premium voices in ",
        h("a", { href: "#/settings" }, "Settings"), "."));
    }
  }

  // ---------------------------------------------------------------- voices: how each character sounds, in the player's words
  // (premium voices only). A voice is made from a description; the player can rewrite it and have the voice made again.
  function drawVoices() {
    const st = S.state, key = `${st.party.length}:${st.npcs.length}`;
    put(pane, h("h2", {}, "Voices"));
    if (!S.cast || S.castKey !== key) {                      // first look, or someone new has joined the story
      if (!S.castLoading) {
        S.castLoading = true;
        api.get(`/api/campaigns/${cid}/voices`).then((c) => { S.cast = c; S.castKey = key; })
          .catch((e) => { S.cast = { voices: [], note_max: 300, error: e.message }; S.castKey = key; })
          .finally(() => { S.castLoading = false; if (S.tab === "party") drawSides(); });
      }
      if (!S.cast) { put(pane, h("p", { class: "fine" }, "Looking up the voices…")); return; }
    }
    if (S.cast.error) { put(pane, h("p", { class: "fine" }, S.cast.error)); return; }
    put(pane, h("p", { class: "fine" }, "Each voice is made from a description. If one isn't right, change the words and it is made again. The narrator's voice is in ",
      h("a", { href: "#/settings" }, "Settings"), "."));
    for (const v of S.cast.voices) put(pane, voiceRow(v));
  }
  function voiceRow(v) {
    const editing = S.voiceEdit === v.speaker, words = v.note || v.story;
    const said = S.voiceSay && S.voiceSay.who === v.speaker ? S.voiceSay : null;
    const cancel = () => { S.voiceEdit = null; S.voiceDraft = ""; drawSides(); };
    return h("article", { class: "voice-row" },
      h("div", { class: "who" }, h("b", {}, v.speaker), h("span", {}, [v.role, v.you ? "you" : ""].filter(Boolean).join(", "))),
      editing ? null : h("p", { class: "sounds" }, words ? `“${words}”` : "No description yet: the voice is made from who they are.",
        v.note ? h("small", {}, " Your words.") : null, v.made ? null : h("small", {}, " Not made yet.")),
      editing ? [
        h("textarea", { class: "voice-note", rows: 3, maxlength: S.cast.note_max, value: S.voiceDraft, "aria-label": `How ${v.speaker} should sound`,
          placeholder: "A gruff old man: low, gravelly, slow to speak", oninput: (e) => { S.voiceDraft = e.target.value; } }),
        h("p", { class: "fine" }, "A sentence or two: age, pitch, pace, accent, mood. The voice is made new from the whole description, so write all of what you want and not only the change. Each try comes out a little different; you can go back one."),
        h("div", { class: "acts" },
          h("button", { class: "btn small primary", disabled: S.busy, onclick: () => voiceAct(v, "remake", S.voiceDraft) }, "Make the voice again"),
          v.note ? h("button", { class: "btn small quiet", disabled: S.busy, onclick: () => voiceAct(v, "remake", "") }, "Use the story's description") : null,
          h("button", { class: "btn small quiet", onclick: cancel }, "Cancel")),
      ] : h("div", { class: "acts" },
        h("button", { class: "btn small quiet", disabled: S.busy, onclick: () => voiceAct(v, "hear") }, "Hear"),
        h("button", { class: "btn small quiet", onclick: () => { S.voiceEdit = v.speaker; S.voiceDraft = words; S.voiceSay = null; drawSides(); const a = pane.querySelector(".voice-note"); if (a) a.focus(); } }, "Change the voice"),
        v.can_undo ? h("button", { class: "btn small quiet", disabled: S.busy, onclick: () => voiceAct(v, "undo") }, "Go back to the last voice") : null),
      said ? h("div", { class: `testline ${said.kind}`, role: "status" }, said.text) : null);
  }
  async function voiceAct(v, what, note) {
    if (S.busy) return;
    await stopComposing();
    const tell = (text, kind = "") => { S.voiceSay = { who: v.speaker, text, kind }; };
    const url = `/api/campaigns/${cid}/voices/${what}`;
    S.busy = true;
    S.abort = new AbortController();               // Stop gives the table back; a voice already being made still finishes
    drawComposer();
    tell(what === "undo" ? "" : what === "hear" && v.made ? `Fetching a line from ${v.speaker}…`
      : `Making a voice for ${v.speaker}. The voice engine borrows the graphics card for this, so it can take a minute…`);
    drawSides();
    try {
      if (what === "undo") {
        S.cast.voices = (await api.post(url, { speaker: v.speaker })).voices;
        tell("That's the voice from before. Go back again to return to the other one.", "ok");
      } else {
        const body = { speaker: v.speaker };
        if (what === "remake" && note !== undefined) body.note = note;
        const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), signal: S.abort.signal });
        if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || `The voice engine didn't answer (${r.status}).`);
        voice.stop();
        new Audio(URL.createObjectURL(await r.blob())).play().catch(() => {});
        if (what === "remake" || !v.made) S.cast = await api.get(`/api/campaigns/${cid}/voices`);
        if (what === "remake") { S.voiceEdit = null; S.voiceDraft = ""; }
        tell(what === "remake" ? "That's the new voice. Everything they say from here on uses it." : "Playing.", "ok");
      }
    } catch (e) {
      if (e.name === "AbortError") { tell("Stopped waiting. If the voice was already being made, it will be in place when it's done."); S.cast = null; }
      else tell(e.message, "bad");
    } finally {
      S.busy = false;
      S.abort = null;
      drawComposer();
      drawSides();
    }
  }

  function drawJournal() {
    const st = S.state;
    if (st.pitch) put(pane, h("p", { style: "font-family:var(--serif);font-style:italic;color:var(--chalk-dim)" }, st.pitch));
    if (st.started) put(pane, h("div", { class: "acts", style: "margin-bottom:.8rem;display:flex;flex-wrap:wrap;gap:.4rem" },
      h("button", { class: "btn small", disabled: S.busy, onclick: () => previously(true) }, "The story so far"),
      h("a", { class: "btn small", href: `/api/campaigns/${cid}/chronicle`, target: "_blank", rel: "noopener", title: "The whole adventure as an illustrated book, in a new tab. Print it to make a PDF." }, "Open the chronicle"),
      h("a", { class: "btn small quiet", href: `/api/campaigns/${cid}/chronicle?embed=1`, title: "One file with the pictures inside it, to keep or send" }, "Save it as one file")));
    if (st.scene.location) put(pane, h("h2", {}, "Where you are"), h("div", { class: "jentry" }, h("b", {}, st.scene.location), st.scene.description ? h("p", {}, st.scene.description) : null));
    const groups = [["quest", "Quests"], ["clue", "Clues"], ["note", "Notes"]];
    for (const [kind, label] of groups) {
      const rows = st.journal.filter((j) => j.kind === kind);
      if (!rows.length) continue;
      put(pane, h("h2", {}, label));
      for (const j of rows) put(pane, h("div", { class: `jentry ${kind} ${j.status !== "active" ? "done" : ""}` },
        h("b", {}, j.title), j.status !== "active" ? h("small", {}, ` ${j.status}`) : null, j.text ? h("p", {}, j.text) : null));
    }
    if (st.npcs.length) {
      put(pane, h("h2", {}, "People you've met"));
      for (const n of st.npcs) put(pane, h("div", { class: "npc-card", style: "max-width:none" },
        n.portrait ? h("button", { class: "facebtn", title: "See the portrait larger", onclick: () => portraitBox(n) }, face(n.name, "npc", n.portrait)) : face(n.name, "npc", n.portrait),
        h("div", {}, h("b", {}, n.name), h("span", {}, [n.role, n.attitude].filter(Boolean).join(", ")), n.description ? h("span", {}, n.description) : null)));
    }
    if (!st.journal.length && !st.npcs.length) put(pane, h("p", { style: "color:var(--chalk-dim)" }, "Quests, clues and the people you meet are written down here as the story finds them."));
    if (st.party.some((p) => p.kind === "companion")) {
      put(pane, h("h2", {}, "Companion chatter"), h("div", { class: "chips" }, [["quiet", "Quiet"], ["normal", "Normal"], ["lively", "Lively"]].map(([k, label]) =>
        h("button", { class: "chip", "aria-pressed": String(st.chattiness === k), onclick: () => byHand(() => api.patch(`/api/campaigns/${cid}`, { chattiness: k })) }, label))));
    }
    put(pane, h("h2", {}, "Keep a copy"), h("a", { class: "btn small", href: `/api/campaigns/${cid}/export` }, "Download this adventure as a file"));
    // people, and what they remember about the party
    const WORD = { promise: ["You promised", "Promise kept", "Promise broken"], debt: ["You owe", "Debt paid", "Debt unpaid"], favor: ["A favor"], slight: ["A wrong"], note: [""] };
    const people = st.npcs || [];
    if (people.length) {
      put(pane, h("h2", {}, "People"));
      for (const n of people) put(pane, h("div", { class: "person" },
        h("div", { class: "who" }, h("b", {}, n.name), n.role ? h("span", {}, n.role) : null, n.attitude ? h("i", { class: `att ${n.attitude}` }, n.attitude) : null),
        (n.memories || []).length ? h("ul", {}, n.memories.map((m) => {
          const w = WORD[m.kind] || [""], label = m.outcome === "kept" ? w[1] : m.outcome === "broken" ? w[2] : w[0];
          return h("li", { class: `${m.kind} ${m.open ? "open" : ""} ${m.outcome}` }, label ? h("b", {}, label + (m.outcome ? "" : ": ")) : null, m.outcome ? h("s", {}, " " + m.text) : m.text);
        })) : h("p", {}, "Nothing between you yet.")));
    }
  }

  function drawRules() {
    const results = h("ul", { class: "results" });
    const text = h("div", {});
    const q = h("input", { type: "text", placeholder: "Search spells, creatures, conditions, items, rules…", "aria-label": "Search the rules" });
    let timer;
    q.addEventListener("input", () => {
      clearTimeout(timer);
      timer = setTimeout(async () => {
        clear(results); clear(text);
        if (q.value.trim().length < 2) return;
        const rows = await api.get(`/api/srd/search?q=${encodeURIComponent(q.value.trim())}`);
        if (!rows.length) put(results, h("li", { style: "color:var(--chalk-dim);padding:.4rem .2rem" }, "Nothing in the SRD by that name."));
        for (const r of rows) put(results, h("li", {}, h("button", { onclick: async () => {
          const e = await api.get(`/api/srd/${r.kind}/${r.key}`);
          const [headline, ...rest] = e.text.split("\n");
          clear(text).append(h("div", { class: "ruletext" }, h("h3", {}, headline), rest.join("\n")));
          text.scrollIntoView({ block: "nearest" });
        } }, h("span", {}, r.name), h("small", {}, r.sub || titled(r.kind)))));
      }, 180);
    });
    put(pane, q, results, text);
  }

  // ---------------------------------------------------------------- dialogs
  function levelUp(sh) {
    let hpMode = "average";
    const asi = {};
    const body = h("div", {});
    const draw = () => {
      clear(body);
      const avg = Math.floor(sh.hit_die / 2) + 1;
      put(body, h("p", {}, `${sh.name} has the experience for level ${sh.level + 1}.`),
        h("h3", {}, "Hit points"),
        h("div", { class: "chips" },
          h("button", { class: "chip", "aria-pressed": String(hpMode === "average"), onclick: () => { hpMode = "average"; draw(); } }, `Take the average (${avg} + Constitution)`),
          h("button", { class: "chip", "aria-pressed": String(hpMode === "roll"), onclick: () => { hpMode = "roll"; draw(); } }, `Roll a d${sh.hit_die}`)));
      if (sh.next_level_asi) {
        const total = Object.values(asi).reduce((a, b) => a + b, 0);
        put(body, h("h3", {}, "Ability score improvement"), h("p", { style: "color:var(--ink-soft)" }, `Add 2 points: both to one ability, or one each to two. ${2 - total} left.`),
          h("div", { class: "chips" }, Object.entries(sh.abilities).map(([k, a]) => {
            const n = asi[k] || 0;
            return h("button", { class: "chip", "aria-pressed": String(n > 0), disabled: a.score + n >= 20 && !n,
              onclick: () => { if (n && (total >= 2 || n >= 2)) delete asi[k]; else if (total < 2 && a.score + n < 20) asi[k] = n + 1; else delete asi[k]; draw(); } },
              `${a.name} ${a.score}${n ? " +" + n : ""}`);
          })));
      }
    };
    draw();
    dialog({ title: `Level up ${sh.name}`, body, actions: [{ label: `Reach level ${sh.level + 1}`, primary: true, run: async () => {
      const total = Object.values(asi).reduce((a, b) => a + b, 0);
      if (sh.next_level_asi && total !== 2) { toast("Spend both ability points first.", true); return false; }
      const v = await api.post(`/api/campaigns/${cid}/characters/${sh.id}/level-up`, { hp: hpMode, asi: sh.next_level_asi ? asi : null });
      applyView(v);
      const fresh = v.state.party.find((p) => p.id === sh.id);
      const pend = fresh.spellcasting && fresh.spellcasting.pending;
      if (pend && (pend.cantrips || pend.spells || pend.prepared)) chooseSpells(fresh);
    } }] });
  }

  async function chooseSpells(sh) {
    let o;
    try { o = await api.get(`/api/campaigns/${cid}/characters/${sh.id}/spell-options`); } catch (e) { toast(e.message, true); return; }
    const pick = { cantrips: new Set(o.cantrips), spells: new Set(o.spells), prepared: new Set(o.prepared) };
    const lim = o.limits;
    const body = h("div", {});
    const count = h("span", { class: "count" });
    const draw = () => {
      const scroller = body.parentElement;
      const top = scroller ? scroller.scrollTop : 0;
      if (scroller) queueMicrotask(() => { scroller.scrollTop = top; });
      clear(body);
      const parts = [];
      if (lim.cantrips) parts.push(`cantrips ${pick.cantrips.size}/${lim.cantrips}`);
      if (lim.spells) parts.push(`${o.mode === "spellbook" ? "spellbook" : "known"} ${pick.spells.size}/${lim.spells}`);
      if (lim.prepared) parts.push(`prepared ${pick.prepared.size}/${lim.prepared}`);
      count.textContent = parts.join(", ");
      const levels = [...new Set(o.options.map((s) => s.level))].sort((a, b) => a - b);
      for (const lv of levels) {
        put(body, h("h3", {}, lv === 0 ? "Cantrips" : `Level ${lv}`));
        for (const s of o.options.filter((x) => x.level === lv)) {
          const always = o.always.includes(s.key);
          const row = h("div", { class: "optrow" });
          const box = (set, cap, label, disabled) => h("label", { style: "display:flex;gap:.3em;align-items:center;white-space:nowrap" },
            h("input", { type: "checkbox", checked: set.has(s.key) || (always && label === "prepared"), disabled: disabled || always,
              onchange: (e) => {
                if (e.target.checked) { if (set.size >= cap) { e.target.checked = false; toast(`You can only choose ${cap}.`, true); return; } set.add(s.key); }
                else { set.delete(s.key); if (set === pick.spells) pick.prepared.delete(s.key); }
                draw();
              } }), label);
          const boxes = h("div", { style: "display:grid;gap:.1em" });
          if (lv === 0) put(boxes, box(pick.cantrips, lim.cantrips, "known"));
          else {
            if (o.mode !== "prepared") put(boxes, box(pick.spells, lim.spells, o.mode === "spellbook" ? "in book" : "known"));
            if (o.mode !== "known") put(boxes, box(pick.prepared, lim.prepared, "prepared", o.mode === "spellbook" && !pick.spells.has(s.key)));
          }
          put(row, boxes, h("div", {}, h("b", {}, s.name), always ? " (always prepared)" : "", s.concentration ? " ◇" : "", h("small", {}, s.desc.length > 260 ? s.desc.slice(0, 260) + "…" : s.desc)));
          put(body, row);
        }
      }
    };
    draw();
    dialog({ title: `${sh.name}'s spells`, wide: true, body, actions: [count, { label: "Save spells", primary: true, run: async () => {
      const req = { cantrips: [...pick.cantrips] };
      if (o.mode !== "prepared") req.spells = [...pick.spells];
      if (o.mode !== "known") req.prepared = [...pick.prepared];
      applyView(await api.post(`/api/campaigns/${cid}/characters/${sh.id}/spells`, req));
    } }] });
  }

  // ---------------------------------------------------------------- go
  resetLog(view.log);
  drawSides();
  drawComposer();
  if (!S.state.started) run("start");
  else {
    previously();
    if (window.matchMedia("(min-width: 761px)").matches) input.focus();
  }

  window.__sound = sound;                         // for looking at what is playing from the console
  new MutationObserver(() => theater.status(statusLine.textContent)).observe(statusLine, { childList: true, characterData: true, subtree: true });
  window.__theater = theater;
  return () => { voice.stop(); sound.stop(); theater.destroy(); if (mic) mic.destroy(); clearTimeout(micTimer); if (composing) composing.ctl.abort(); if (S.abort) S.abort.abort(); };
}
