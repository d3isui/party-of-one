// Speaking your turn: the microphone records what you say, the game's own speech-to-text
// engine writes it down, and the words come back as text. Nothing is kept and nothing leaves
// this computer. An optional extra: the button only appears when it is installed and switched on.
import { h } from "./util.js";
import { toWav } from "./wav.js";

const RATE = 16000, LONGEST = 60;

export const canListen = () => !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia && window.MediaRecorder);

async function writeDown(wav) {
  const res = await fetch("/api/listen", { method: "POST", headers: { "Content-Type": "audio/wav" }, body: wav });
  let data = null;
  try { data = await res.json(); } catch { /* empty body */ }
  if (!res.ok) throw new Error((data && data.error) || `The listening engine didn't answer (${res.status}).`);
  return data.text || "";
}

// A Speak button. onText(words) is called with what was heard; onStart() just before the
// microphone opens (so the game can hush its own voices); onNote(message, kind) for the status line.
export function speakButton({ onText, onStart, onEnd, onNote, cls = "btn" }) {
  let state = "idle", recorder = null, stream = null, chunks = [], timer = null, began = 0, dropped = false;
  const label = h("span", {}, "Speak");
  const clock = h("span", { class: "mic-time" });
  const dot = h("span", { class: "mic-dot", "aria-hidden": "true" });
  const el = h("button", { class: cls + " speak", type: "button", "aria-pressed": "false",
    title: "Say what you do instead of typing it", onclick: () => (state === "idle" ? start() : state === "listening" ? stop() : null) }, dot, label, clock);
  const note = (m, kind = "") => onNote && onNote(m, kind);

  function show() {
    el.dataset.state = state;
    el.setAttribute("aria-pressed", String(state === "listening"));
    el.disabled = state === "working" || el.dataset.off === "1";
    label.textContent = state === "listening" ? "Done" : state === "working" ? "Writing…" : "Speak";
    const t = Math.floor((Date.now() - began) / 1000);
    clock.textContent = state === "listening" ? `${Math.floor(t / 60)}:${String(t % 60).padStart(2, "0")}` : "";
    el.title = state === "listening" ? "Press when you've finished speaking" : "Say what you do instead of typing it";
  }
  function quiet() {
    clearInterval(timer); timer = null;
    if (stream) { for (const t of stream.getTracks()) t.stop(); onEnd && onEnd(); }
    stream = null; recorder = null;
  }

  async function start() {
    if (state !== "idle") return;
    if (!canListen()) return note("This browser can't use a microphone here. Open the game at http://127.0.0.1 on the computer it runs on.", "error");
    fetch("/api/listen/warm", { method: "POST" }).catch(() => {});      // wake the engine while you talk
    onStart && onStart();
    try { stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 } }); }
    catch (e) {
      return note(e && e.name === "NotAllowedError" ? "The browser wasn't allowed to use the microphone. Allow it for this page, then press Speak again."
        : "No microphone was found. Plug one in, then press Speak again.", "error");
    }
    chunks = []; dropped = false;
    recorder = new MediaRecorder(stream);
    recorder.ondataavailable = (e) => { if (e.data.size) chunks.push(e.data); };
    recorder.onstop = finish;
    recorder.start();
    began = Date.now(); state = "listening"; show();
    note("Listening. Press Done when you've finished.");
    timer = setInterval(() => { if ((Date.now() - began) / 1000 >= LONGEST) stop(); else show(); }, 500);
  }

  function stop() { if (recorder && recorder.state !== "inactive") recorder.stop(); }

  async function finish() {
    const type = recorder ? recorder.mimeType : "", heard = chunks, was = dropped;
    quiet();
    if (was) { state = "idle"; show(); return; }
    state = "working"; show();
    note("Writing down what you said…");
    try {
      const { wav, seconds, peak } = await toWav(new Blob(heard, { type }), RATE, LONGEST);
      if (seconds < 0.4) throw new Error("That was too short to hear. Press Speak, say it, then press Done.");
      if (peak < 0.01) throw new Error("Only silence came from the microphone. Check that it's the right one and isn't muted.");
      const text = await writeDown(wav);
      if (!text) throw new Error("No words were heard in that. Try again, a little closer to the microphone.");
      note("");
      onText(text);
    } catch (e) { note(e.message, "error"); }
    state = "idle"; show();
  }

  show();
  return {
    el,
    get state() { return state; },
    off(yes) { el.dataset.off = yes ? "1" : "0"; show(); },                 // while the game is busy with a turn
    drop() { if (state === "listening") { dropped = true; stop(); } },      // stop without sending anything
    destroy() { dropped = true; stop(); quiet(); },
  };
}
