// The narrator's voice, for the premium voice engine: describe it in words, or give a
// sample of a voice (a recording made here with the microphone, a recording of whatever
// is playing on this computer, or an audio file).
import { api } from "./api.js";
import { h, clear, put, toast } from "./util.js";
import { toWav as wavOf } from "./wav.js";

const RATE = 24000, MAX_SECONDS = 30;
const toWav = (blob) => wavOf(blob, RATE, MAX_SECONDS);

// Roughly how long a passage takes to read aloud at a storyteller's pace, in seconds.
const CJK = /[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]/g;
export function readingSeconds(text) {
  const signs = (text.match(CJK) || []).length;
  const words = text.replace(CJK, " ").trim().split(/\s+/).filter(Boolean).length;
  return words / 2.5 + signs / 4.5;
}

function base64(bytes) {
  let s = "";
  for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
  return btoa(s);
}

export function narratorPanel() {
  const box = h("div", { class: "narrator" });
  let st = null, sample = null, recorder = null, timer = null, busy = "", cutOff = false;
  let said = "";            // what the sample in hand says
  let agreed = false;       // the box under it; asked afresh for every new sample
  let wording = null;       // the description as typed, until it is used (null: as saved)
  let editing = false, draft = "", passageError = "";      // the passage to read aloud, while it is being changed
  let listening = false, poll = null;                      // recording what is playing on this computer
  const meter = h("i", {});
  const level = h("div", { class: "level", "aria-hidden": "true" }, meter);
  const line = h("div", { class: "testline", role: "status" });
  const say = (text, kind = "") => { line.className = "testline " + kind; line.textContent = text; };

  async function load() {
    try { st = await api.get("/api/voices/narrator"); } catch (e) { st = null; say(e.message, "bad"); }
    draw();
  }
  function take(made, transcript, note, kind = "") { sample = made; said = transcript; agreed = false; say(note, kind); }

  // ---- the passage to read aloud: the usual one, or the player's own
  async function setPassage(text, done) {
    let ok = true;
    busy = "script"; passageError = "";
    try {
      st = await api.post("/api/voices/narrator", { mode: "script", script: text });
      editing = false; draft = ""; say(done, "ok");
    } catch (e) { passageError = e.message; ok = false; }
    busy = ""; draw();
    return ok;
  }

  // ---- recording what is playing on this computer. The game's server does the listening
  // (the sound system's own recorder, pointed at the default output) and hands back a WAV.
  async function startListening() {
    if (recorder || listening || busy) return;
    editing = false; draft = ""; passageError = "";
    try { await api.post("/api/voices/capture/start", {}); }
    catch (e) { say(e.message, "bad"); draw(); return; }
    listening = true; meter.style.width = "0";
    say("Listening. Play the voice now, and press Stop when you have about ten seconds of it.");
    poll = setInterval(hearing, 400);
    draw();
  }
  async function hearing() {
    if (!box.isConnected) {                      // the page was left mid-recording: drop it
      clearInterval(poll); listening = false;
      api.del("/api/voices/capture").catch(() => {});
      return;
    }
    let now;
    try { now = await api.get("/api/voices/capture"); } catch { return; }
    if (!listening) return;
    meter.style.width = `${Math.round(now.level * 100)}%`;
    if (now.finished) { stopListening(now.why); return; }
    const n = Math.round(now.seconds);
    say(now.heard ? `Recording what's playing: ${n} ${n === 1 ? "second" : "seconds"} so far. Press Stop when you have about ten.`
      : "Listening. Nothing is playing yet.");
  }
  async function stopListening(why = "") {
    if (!listening) return;
    listening = false; clearInterval(poll);
    try {
      const r = await fetch("/api/voices/capture/stop", { method: "POST" });
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || `The recording couldn't be collected (${r.status}).`);
      const made = await toWav(await r.blob());
      take(made, "", `${why ? why + " " : ""}Recorded ${made.seconds.toFixed(0)} seconds of what was playing, with the quiet at each end cut. If you know the words, type them below: it helps the copy.`);
    } catch (e) { say(e.message, "bad"); }
    draw();
  }

  // ---- recording with the microphone
  async function startRec() {
    if (recorder || listening || busy) return;
    if (editing) {                               // about to read what was just typed, so keep it as the passage first
      const typed = draft.trim();
      if (typed && typed !== st.read_aloud) { if (!(await setPassage(typed, "That's the passage to read."))) return; }
      else { editing = false; draft = ""; passageError = ""; }
    }
    let stream;
    try { stream = await navigator.mediaDevices.getUserMedia({ audio: true }); }
    catch { say("The browser wouldn't give access to a microphone.", "bad"); draw(); return; }
    const chunks = [], reading = st.read_aloud;  // what is on the page as recording begins
    const rec = new MediaRecorder(stream);
    rec.ondataavailable = (e) => chunks.push(e.data);
    rec.onstop = async () => {
      stream.getTracks().forEach((t) => t.stop());
      clearTimeout(timer); recorder = null;
      try {
        const made = await toWav(new Blob(chunks, { type: chunks[0] ? chunks[0].type : "audio/webm" }));
        if (cutOff) take(made, reading, `Recording stopped at the ${MAX_SECONDS}-second limit. Trim "What the sample says" to the words you got through.`, "bad");
        else take(made, reading, `Recorded ${made.seconds.toFixed(0)} seconds.`);
      } catch (err) { say(err.message, "bad"); }
      draw();
    };
    cutOff = false; recorder = rec;
    rec.start();
    timer = setTimeout(() => { cutOff = true; stopRec(); }, MAX_SECONDS * 1000);
    say("Recording. Read the passage above in the voice you want, then press Stop.");
    draw();
  }
  function stopRec() { if (recorder && recorder.state !== "inactive") recorder.stop(); }

  async function save() {
    if (!sample) return;
    if (!agreed) { say("Tick the box first: the sample must be your own voice, or one you have permission to use.", "bad"); return; }
    busy = "save"; draw();
    try {
      st = await api.post("/api/voices/narrator", { mode: "sample", audio_b64: base64(sample.wav), transcript: said.trim(), consent: true });
      sample = null; said = ""; agreed = false; say("The narrator will use this voice from the next line on.", "ok");
    } catch (e) { say(e.message, "bad"); }
    busy = ""; draw();
  }
  async function describe(text) {
    busy = "describe";
    try {
      st = await api.post("/api/voices/narrator", { mode: "describe", description: text.trim() });
      wording = null; say("The narrator's voice will be made from that description the next time it speaks.", "ok");
    } catch (e) { say(e.message, "bad"); }
    busy = ""; draw();
  }
  async function preview() {
    if (busy) return;
    busy = "preview"; say("Making a test line. The voice engine borrows the graphics card for this, so it can take a minute…");
    try {
      const r = await fetch("/api/voices/narrator/preview", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || `Preview failed (${r.status})`);
      new Audio(URL.createObjectURL(await r.blob())).play();
      say("Playing the narrator.", "ok");
    } catch (e) { say(e.message, "bad"); }
    busy = "";
  }

  function passage() {
    if (!editing) {
      return [
        h("blockquote", { class: "read-aloud" }, st.read_aloud),
        recorder || listening ? null : h("div", { class: "passage-acts" },
          h("button", { class: "linkish", onclick: () => {
            editing = true; draft = st.read_aloud; passageError = ""; draw();
            const area = box.querySelector("#narr-script");
            if (area) { area.focus(); area.select(); }
          } }, st.own_read_aloud ? "Change the passage" : "Read something else"),
          st.own_read_aloud ? h("button", { class: "linkish", onclick: () => setPassage("", "Back to the usual passage.") }, "Use the usual passage") : null),
      ];
    }
    const max = st.read_aloud_max || 400;
    const gauge = h("div", { id: "narr-gauge", role: "status" });
    const keep = h("button", { class: "btn small primary", onclick: () => setPassage(draft, "That's the passage to read. Record when you're ready.") }, "Read this instead");
    const measure = () => {
      const text = draft.trim(), secs = Math.round(readingSeconds(text));
      keep.disabled = !text || !!busy;
      gauge.className = "hint" + (passageError ? " bad" : text && (secs < 4 || secs > 24) ? " warn" : "");
      gauge.textContent = passageError ? passageError
        : !text ? "Type the words you want to read."
        : secs < 4 ? `About ${Math.max(secs, 1)} ${secs > 1 ? "seconds" : "second"} read aloud. A sample needs at least 3 seconds and works best at about 10, so add a sentence.`
        : secs > 24 ? `About ${secs} seconds read aloud. Recording stops at ${MAX_SECONDS}, so trim it or the end may be cut off.`
        : `About ${secs} seconds read aloud. ${max - draft.length} characters left.`;
    };
    const area = h("textarea", { id: "narr-script", class: "passage", rows: 4, maxlength: max, value: draft, "aria-label": "What to read aloud",
      oninput: (e) => { draft = e.target.value; passageError = ""; measure(); } });
    measure();
    return [
      h("div", { class: "field" }, area, gauge),
      h("div", { class: "narrator-acts" }, keep,
        h("button", { class: "btn small quiet", onclick: () => { editing = false; draft = ""; passageError = ""; draw(); } }, "Cancel")),
    ];
  }

  function draw() {
    clear(box);
    if (!st) { box.append(line); return; }
    const sampled = st.kind === "clone", live = listening || !!recorder;
    const saved = sampled || st.description === st.default_description ? "" : st.description;
    const style = h("textarea", { id: "narr-style", rows: 2, value: wording ?? saved, placeholder: st.default_description,
      oninput: (e) => { wording = e.target.value; } });
    const transcript = h("input", { type: "text", id: "narr-said", value: said, oninput: (e) => { said = e.target.value; },
      placeholder: "What the recording says, word for word (optional, but it copies the voice better)" });
    const consent = h("input", { type: "checkbox", id: "narr-ok", checked: agreed, onchange: (e) => { agreed = e.target.checked; } });
    const file = h("input", { type: "file", accept: "audio/*", hidden: true, onchange: async (e) => {
      const f = e.target.files[0];
      if (!f) return;
      try { const made = await toWav(f); take(made, "", `${f.name}: ${made.seconds.toFixed(0)} seconds ready to use.`); }
      catch (err) { say(err.message, "bad"); }
      draw();
    } });

    put(box,
      h("div", { class: "field" }, h("label", { for: "narr-style" }, "The narrator's voice, in words"), style,
        h("div", { class: "hint" }, sampled ? "A voice sample is in use, so this description is ignored. Remove the sample to use it."
          : "Age, pitch, pace, accent, mood. Leave it empty for a warm, unhurried storyteller.")),
      h("div", { class: "narrator-acts" },
        h("button", { class: "btn small", disabled: sampled, onclick: () => describe(style.value) }, "Use this description"),
        h("button", { class: "btn small quiet", onclick: preview }, "Hear the narrator")),
      h("h3", {}, "Or a voice from a sample"),
      sampled
        ? h("p", { class: "sample-on" }, `The narrator is using a ${Math.round(st.seconds || 0)}-second sample. `,
            h("button", { class: "linkish", onclick: async () => { st = await api.del("/api/voices/narrator"); say("Sample removed."); draw(); } }, "Remove it"))
        : null,
      h("p", { class: "hint" }, editing ? "Write what you would like to read: two or three sentences in the mood you want the narrator to have."
        : "About ten seconds of one person speaking clearly, with no music behind. It can come from the microphone, from what's playing on this computer, or from a file. For the microphone, read this aloud:"),
      passage(),
      h("div", { class: "narrator-acts" },
        h("button", { class: "btn small", disabled: listening, onclick: () => (recorder ? stopRec() : startRec()) }, recorder ? "Stop recording" : "Record with the microphone"),
        h("button", { class: "btn small", disabled: !!recorder, onclick: () => (listening ? stopListening() : startListening()) }, listening ? "Stop recording" : "Record what's playing"),
        h("button", { class: "btn small", disabled: !!recorder || listening, onclick: () => file.click() }, "Upload an audio file"), file),
      listening ? level : null,
      live ? line : null,                        // while recording, what is happening is said next to the button
      h("div", { class: "field" }, h("label", { for: "narr-said" }, "What the sample says"), transcript),
      h("label", { class: "checkline" }, consent, h("span", {}, "This is my own voice, or one I have the right to use.")),
      h("div", { class: "narrator-acts" }, h("button", { class: "btn small primary", disabled: !sample || !!busy, onclick: save }, "Use this sample")),
      live ? null : line);
  }

  load();
  return box;
}
