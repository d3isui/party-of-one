import { ASIDE } from "./util.js";

// Reading the story aloud. Narration goes to the narrator's voice; each  Name: "line"
// goes to the voice cast for that speaker. Lines play one after another.

const SPEECH = /^\**([A-Z][\w'’. -]{0,38}?)\**\s*(?:\([^)]{0,40}\))?\s*:\**\s*(["“].+)$/;

// Long passages are cut at sentence ends into short pieces: the first one is
// kept brief so the voice starts quickly, and the next is fetched while it plays.
const ABBREV = /\b(Mr|Mrs|Ms|Dr|St|Sir|Lt|Sgt|Capt|Col|Gen)\.\s*$/;
export function pieces(text, max = 260, first = 140) {
  const sentences = [];
  for (const s of String(text).match(/[^.!?…]+[.!?…]+["”’)\]]*\s*|[^.!?…]+$/g) || [text]) {
    if (sentences.length && ABBREV.test(sentences[sentences.length - 1])) sentences[sentences.length - 1] += s;
    else sentences.push(s);
  }
  const out = [];
  let cur = "";
  for (const s of sentences) {
    if (cur && (cur + s).length > (out.length ? max : first)) { out.push(cur.trim()); cur = ""; }
    cur += s;
  }
  if (cur.trim()) out.push(cur.trim());
  return out;
}

export function segments(text) {
  const out = [];
  let buf = [];
  const flush = () => { if (buf.length) { for (const t of pieces(buf.join(" "))) out.push({ speaker: "", text: t }); buf = []; } };
  for (const raw of String(text || "").replace(/\r/g, "").split("\n")) {
    const line = raw.trim();
    if (!line || ASIDE.test(line)) continue;        // a word to the player out of character isn't read aloud
    const m = SPEECH.exec(line);
    if (m && !/^(DM|Narrator|Note|Scene)$/i.test(m[1])) {
      flush();
      for (const t of pieces(m[2].replace(/^["“]|["”]$/g, ""))) out.push({ speaker: m[1].trim(), text: t });
    } else buf.push(line.replace(/[*_#]+/g, ""));
  }
  flush();
  return out.filter((s) => s.text.trim());
}

// What will be read for one entry of the story: [{speaker, text}], narrator lines having no speaker.
export function entrySegments(entry) {
  if (entry.role === "dm") return segments(entry.text);
  if (entry.role === "companion") return pieces(entry.text.replace(/["“”]/g, "")).map((t) => ({ speaker: entry.name, text: t }));
  return [];
}

export function createVoice(cid, onError, onSpeaking, onLine) {
  const speaking = (on) => { if (onSpeaking) onSpeaking(on); };
  const saying = (seg) => { if (onLine) onLine(seg); };          // the line being spoken now, for subtitles
  const queue = [];
  let playing = null, generation = 0, warned = false;
  const audio = new Audio();
  let loud = 1;
  try { const v = parseFloat(localStorage.getItem("po1-voice-vol")); if (v >= 0 && v <= 1) loud = v; } catch { /* private window */ }
  audio.volume = loud;

  const fetchClip = (seg) => fetch(`/api/campaigns/${cid}/speak`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(seg),
  }).then(async (r) => {
    if (!r.ok) { let msg = `Speech failed (${r.status})`; try { msg = (await r.json()).error || msg; } catch { /* not JSON */ } throw new Error(msg); }
    return URL.createObjectURL(await r.blob());
  });

  async function pump() {
    if (playing || !queue.length) return;
    const mine = generation;
    const item = queue.shift();
    playing = item;
    if (queue.length && !queue[0].clip) queue[0].clip = fetchClip(queue[0].seg);   // warm up the next line
    try {
      const url = await (item.clip || fetchClip(item.seg));
      if (mine !== generation) return;
      audio.src = url;
      await audio.play();
      speaking(true);                              // so music and ambience can step back while someone talks
      saying(item.seg);
      await new Promise((resolve) => { audio.onended = resolve; audio.onerror = resolve; audio.onpause = () => { if (audio.currentTime < audio.duration) resolve(); }; });
      URL.revokeObjectURL(url);
    } catch (e) {
      if (mine === generation && !warned) { warned = true; onError && onError(e.message); }
      queue.length = 0;
    } finally {
      if (mine === generation) { playing = null; if (!queue.length) { speaking(false); saying(null); } pump(); }
    }
  }

  return {
    say(entry) {
      for (const seg of entrySegments(entry)) queue.push({ seg });
      pump();
    },
    enqueue(seg) { queue.push({ seg }); pump(); },       // a line that is already recorded
    stop() { generation++; queue.length = 0; playing = null; audio.pause(); audio.removeAttribute("src"); speaking(false); saying(null); },
    get busy() { return !!playing || queue.length > 0; },
    volume(v) {                                             // how loud the voices are, 0 to 1; remembered
      if (v !== undefined) { loud = Math.max(0, Math.min(1, +v)); audio.volume = loud; try { localStorage.setItem("po1-voice-vol", String(loud)); } catch { /* private window */ } }
      return loud;
    },
  };
}
