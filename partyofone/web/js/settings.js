// Settings: which model runs the game, and table preferences.
import { api } from "./api.js";
import { narratorPanel } from "./narrator.js";
import { soundPanel } from "./soundpanel.js";
import { speakButton } from "./listen.js";
import { h, clear, toast, put } from "./util.js";

const PRESETS = [
  ["Ollama", "http://127.0.0.1:11434/v1"], ["llama.cpp", "http://127.0.0.1:8080/v1"],
  ["KoboldCpp", "http://127.0.0.1:5001/v1"], ["LM Studio", "http://127.0.0.1:1234/v1"],
];

export async function settings(root, go, refreshStatus) {
  const s = await api.get("/api/settings");
  const about = await api.get("/api/about");
  const page = h("div", { class: "page narrow" });
  clear(root).append(page);
  const sounds = soundPanel(s);
  const ears = await api.get("/api/listen").catch(() => ({ installed: false, size: "" }));
  const lastVoices = (await api.get("/api/voices/timing").catch(() => ({ text: "" }))).text;
  const heard = h("div", { class: "testline heard", role: "status" });
  const tryMic = speakButton({ cls: "btn",
    onNote: (m, kind) => { heard.textContent = m || ""; heard.className = "testline heard" + (kind === "error" ? " bad" : ""); },
    onText: (text) => { clear(heard); heard.className = "testline heard ok"; put(heard, "Heard: ", h("q", {}, text)); } });
  let models = [];
  let voices = [];
  const testline = h("div", { class: "testline", role: "status" });
  const artline = h("div", { class: "testline", role: "status" });
  const voiceline = h("div", { class: "testline", role: "status" });

  const draw = () => {
    clear(page);
    const demo = s.backend === "demo";
    const modelField = models.length
      ? h("select", { id: "model", onchange: (e) => { s.model = e.target.value; } },
          h("option", { value: "" }, "Choose a model…"), models.map((m) => h("option", { value: m, selected: m === s.model }, m)),
          s.model && !models.includes(s.model) ? h("option", { value: s.model, selected: true }, s.model + " (not on server)") : null)
      : h("input", { type: "text", id: "model", value: s.model, placeholder: "e.g. qwen3.8:27b", oninput: (e) => { s.model = e.target.value.trim(); } });
    const extra = h("textarea", { id: "extra", rows: 2, value: Object.keys(s.extra_params || {}).length ? JSON.stringify(s.extra_params) : "",
      placeholder: '{"reasoning_effort": "none"}' });
    put(page, 
      h("h1", { style: "font-size:var(--step-4);font-weight:800;margin-bottom:.3em" }, "Settings"),
      h("div", { class: "notice" }, h("p", {}, h("strong", {}, "Want it done for you? "),
        "The game can install and run the model, the painter and the voices itself. ", h("a", { href: "#/setup" }, "Open Setup"),
        ". The options below are for connecting servers you run yourself and for fine-tuning.")),
      h("fieldset", {}, h("legend", {}, "The model behind the Dungeon Master"),
        h("div", { class: "field" }, h("div", { class: "label" }, "Run the game with"),
          h("div", { class: "chips" },
            h("button", { class: "chip", "aria-pressed": String(!demo), onclick: () => { s.backend = "openai"; draw(); } }, "A model on this machine"),
            h("button", { class: "chip", "aria-pressed": String(demo), onclick: () => { s.backend = "demo"; draw(); } }, "Demo narrator (no AI)")),
          h("div", { class: "hint" }, demo ? "A keyword-driven script for trying the dice, sheets and combat. It can't tell a story."
            : "Any server that speaks the OpenAI chat API works. The model must support tool calling.")),
        demo ? null : [
          h("div", { class: "field" }, h("label", { for: "url" }, "Server address"),
            h("input", { type: "url", id: "url", value: s.base_url, oninput: (e) => { s.base_url = e.target.value.trim(); } }),
            h("div", { class: "presets" }, PRESETS.map(([n, u]) => h("button", { class: "btn small quiet", onclick: () => { s.base_url = u; models = []; draw(); } }, n)))),
          h("div", { class: "field" }, h("label", { for: "model" }, "Model"), modelField,
            h("div", {}, h("button", { class: "btn small", onclick: findModels }, "Find models on the server"))),
          h("div", { class: "settings-grid" },
            h("div", { class: "field" }, h("label", { for: "ctx" }, "Prompt budget (tokens)"),
              h("input", { type: "number", id: "ctx", min: 3000, max: 200000, step: 1000, value: s.context_tokens, oninput: (e) => { s.context_tokens = +e.target.value || 12000; } }),
              h("div", { class: "hint" }, "Keep this about 2,000 below the context window your server gives the model.")),
            h("div", { class: "field" }, h("label", { for: "temp" }, "Temperature"),
              h("input", { type: "number", id: "temp", min: 0, max: 2, step: 0.05, value: s.temperature, oninput: (e) => { s.temperature = +e.target.value; } }),
              h("div", { class: "hint" }, "Higher is wilder. 0.7–0.9 suits most models.")),
            h("div", { class: "field" }, h("label", { for: "reply" }, "Longest reply (tokens)"),
              h("input", { type: "number", id: "reply", min: 200, max: 4000, step: 50, value: s.max_reply_tokens, oninput: (e) => { s.max_reply_tokens = +e.target.value || 1600; } }),
              h("div", { class: "hint" }, "Room for what the Dungeon Master says. Room for a reasoning model's thinking is added on top.")),
            h("div", { class: "field" }, h("label", { for: "cmodel" }, "Lighter model for companions"),
              h("input", { type: "text", id: "cmodel", value: s.companion_model, placeholder: "Same as the Dungeon Master", oninput: (e) => { s.companion_model = e.target.value.trim(); } }),
              h("div", { class: "hint" }, "Optional. Only worth it if both models fit in memory together."))),
          h("div", { class: "field" }, h("label", { for: "key" }, "API key"),
            h("input", { type: "password", id: "key", value: s.api_key, placeholder: "Not needed for local servers", autocomplete: "off", oninput: (e) => { s.api_key = e.target.value; } })),
          h("label", { class: "checkline" }, h("input", { type: "checkbox", id: "thinking", checked: s.thinking, onchange: (e) => { s.thinking = e.target.checked; save(extra, true); } }),
            h("span", {}, "Let the model think before the Dungeon Master answers", h("div", { class: "field" }, h("span", { class: "hint" }, "For reasoning models such as Qwen and DeepSeek. Off: the answer starts at once. On: the model works each turn through first, which can steady its rulings and makes every turn slower. World notes, companions and recaps never wait for it.")))),
          h("div", { class: "field" }, h("label", { for: "extra" }, "Extra request options (JSON)"), extra,
            h("div", { class: "hint" }, "Sent with every request, and wins over the game's own choices.")),
        ],
        h("div", { style: "display:flex;gap:.5rem;flex-wrap:wrap" },
          h("button", { class: "btn primary", onclick: () => save(extra) }, "Save settings"),
          h("button", { class: "btn", onclick: () => test(extra) }, "Test the connection")),
        testline),
      h("fieldset", {}, h("legend", {}, "At the table"),
        h("label", { class: "checkline" }, h("input", { type: "checkbox", checked: s.show_enemy_hp, onchange: (e) => { s.show_enemy_hp = e.target.checked; save(extra, true); } }),
          h("span", {}, "Show enemies' exact hit points", h("div", { class: "field" }, h("span", { class: "hint" }, "Off: you see how hurt they look, the way players do."))))),
        h("label", { class: "checkline" }, h("input", { type: "checkbox", id: "track-time", checked: s.track_time, onchange: (e) => { s.track_time = e.target.checked; save(extra, true); } }),
          h("span", {}, "Keep track of time and weather", h("div", { class: "field" }, h("span", { class: "hint" }, "The game moves the clock by the rules (ten minutes for each thing you do, an hour or eight for a rest, as long as a journey takes) and turns the weather every few hours. Darkness, rain and wind then matter, and one long rest a day is the limit. Off: the Dungeon Master says what time it is.")))),
      h("fieldset", {}, h("legend", {}, "Art and maps"),
        h("label", { class: "checkline" }, h("input", { type: "checkbox", checked: s.art_enabled, onchange: (e) => { s.art_enabled = e.target.checked; draw(); } }),
          h("span", {}, "Paint scenes, portraits and battle maps")),
        s.art_enabled ? [
          h("div", { class: "field" }, h("label", { for: "comfy" }, "ComfyUI address"),
            h("input", { type: "url", id: "comfy", value: s.comfy_url, oninput: (e) => { s.comfy_url = e.target.value.trim(); } }),
            h("div", { class: "hint" }, "Leave this as it is to use the painter that Setup installs. Change it only to use a ComfyUI you run yourself.")),
          h("div", { class: "field" }, h("label", { for: "style" }, "House style"),
            h("input", { type: "text", id: "style", value: s.art_style, oninput: (e) => { s.art_style = e.target.value; } }),
            h("div", { class: "hint" }, "Added to every scene and portrait prompt. At the table, the Visual tab can give one adventure a look of its own, and words for the painter about a place or a face.")),
          h("div", { class: "field" }, h("label", { for: "wf" }, "Your own workflow file"),
            h("input", { type: "text", id: "wf", value: s.art_workflow, placeholder: "Optional: path to a ComfyUI workflow saved in API format", oninput: (e) => { s.art_workflow = e.target.value.trim(); } }),
            h("div", { class: "hint" }, "Use any image model: put %prompt%, %width%, %height% and %seed% where those values go.")),
          h("label", { class: "checkline" }, h("input", { type: "checkbox", checked: s.art_auto, onchange: (e) => { s.art_auto = e.target.checked; } }),
            h("span", {}, "Paint new places, faces and maps without being asked", h("div", { class: "field" }, h("span", { class: "hint" }, "Off: nothing is painted until you press a paint button at the table.")))),
          h("label", { class: "checkline" }, h("input", { type: "checkbox", checked: s.art_unload_llm, onchange: (e) => { s.art_unload_llm = e.target.checked; } }),
            h("span", {}, "Unload the Dungeon Master's model while painting", h("div", { class: "field" }, h("span", { class: "hint" }, "Needed when both don't fit in VRAM together (they don't on 24 GB). Works with Ollama; the model reloads on your next message.")))),
          h("div", { style: "display:flex;gap:.5rem;flex-wrap:wrap" }, h("button", { class: "btn", onclick: testArt }, "Test ComfyUI")),
          artline,
        ] : h("p", { class: "fine" }, "Off. The table uses drawn sigils and a plain grid instead.")),
      h("fieldset", {}, h("legend", {}, "Voices"),
        h("label", { class: "checkline" }, h("input", { type: "checkbox", checked: s.voice_enabled, onchange: (e) => { s.voice_enabled = e.target.checked; draw(); } }),
          h("span", {}, "Read the story aloud")),
        s.voice_enabled ? h("div", { class: "field" }, h("div", { class: "label" }, "Voice engine"),
          h("label", { class: "checkline" }, h("input", { type: "radio", name: "vengine", checked: s.voice_engine !== "premium", onchange: () => { s.voice_engine = "kokoro"; draw(); } }),
            h("span", {}, "Quick", h("small", {}, "Kokoro, on the processor. Reads as the text arrives; each character gets the closest of 54 ready-made voices."))),
          h("label", { class: "checkline" }, h("input", { type: "radio", name: "vengine", checked: s.voice_engine === "premium", onchange: () => { s.voice_engine = "premium"; draw(); } }),
            h("span", {}, "Premium", h("small", {}, "Qwen3-TTS, on the graphics card. Invents a voice for each character from their description, and the narrator can use a voice you describe or record. Lines are recorded after each turn, so narration starts later. Install it in Setup first.")))) : null,
        s.voice_enabled && s.voice_engine === "premium" ? [
          h("p", { class: "hint" }, "Changing the engine takes effect when you save. ", h("a", { href: "#/setup" }, "Open Setup"), " to install Premium voices."),
          narratorPanel(),
          h("label", { class: "checkline" }, h("input", { type: "checkbox", checked: s.voice_auto, onchange: (e) => { s.voice_auto = e.target.checked; } }),
            h("span", {}, "Record and read each turn without being asked")),
          h("div", { style: "display:flex;gap:.5rem;flex-wrap:wrap" }, h("button", { class: "btn", onclick: testVoice }, "Check the voice engine")),
          voiceline,
          h("label", { class: "checkline" }, h("input", { type: "checkbox", id: "voice-batch", checked: s.voice_batch, onchange: (e) => { s.voice_batch = e.target.checked; save(extra, true); } }),
            h("span", {}, "Record a turn's sentences side by side", h("div", { class: "field" }, h("span", { class: "hint" }, "Much faster: a turn takes about as long as its longest sentence. Switch it off only if voices come out garbled or cut short; they are then made one after another.")))),
          h("p", { class: "hint", id: "voice-timing" }, lastVoices || "After the next recording, this line says how long it took and where the time went."),
        ] : s.voice_enabled ? [
          h("div", { class: "settings-grid" },
            h("div", { class: "field" }, h("label", { for: "tts" }, "Speech server address"),
              h("input", { type: "url", id: "tts", value: s.tts_url, oninput: (e) => { s.tts_url = e.target.value.trim(); } }),
              h("div", { class: "hint" }, "Leave this as it is to use the voices that Setup installs. Any OpenAI-compatible speech server also works.")),
            h("div", { class: "field" }, h("label", { for: "ttsm" }, "Speech model"),
              h("input", { type: "text", id: "ttsm", value: s.tts_model, oninput: (e) => { s.tts_model = e.target.value.trim(); } }))),
          h("div", { class: "field" }, h("label", { for: "narr" }, "Narrator's voice"),
            voices.length ? h("select", { id: "narr", onchange: (e) => { s.narrator_voice = e.target.value; } },
              h("option", { value: "" }, "Choose for me"), voices.map((v) => h("option", { value: v, selected: v === s.narrator_voice }, v)))
              : h("input", { type: "text", id: "narr", value: s.narrator_voice, placeholder: "Chosen for you (press Test to list voices)", oninput: (e) => { s.narrator_voice = e.target.value.trim(); } }),
            h("div", { class: "hint" }, "Each character gets their own voice, matched to how the story describes them, and keeps it.")),
          h("label", { class: "checkline" }, h("input", { type: "checkbox", checked: s.voice_auto, onchange: (e) => { s.voice_auto = e.target.checked; } }),
            h("span", {}, "Start reading as soon as the Dungeon Master finishes a passage")),
          h("div", { style: "display:flex;gap:.5rem;flex-wrap:wrap" }, h("button", { class: "btn", onclick: testVoice }, "Test the speech server")),
          voiceline,
        ] : h("p", { class: "fine" }, "Off. Kokoro runs on the CPU, so voices never compete with the Dungeon Master for the GPU.")),
      h("fieldset", { id: "speaking" }, h("legend", {}, "Speaking your turn"),
        ears.installed ? [
          h("label", { class: "checkline" }, h("input", { type: "checkbox", id: "listen-on", checked: s.listen_enabled, onchange: (e) => { s.listen_enabled = e.target.checked; save(extra, true); draw(); } }),
            h("span", {}, "Show the Speak button beside Send", h("div", { class: "field" }, h("span", { class: "hint" }, "Press Speak, say what you do, then press Done. Whisper, running on this computer's processor, writes your words into the box. The recording isn't kept and nothing leaves this computer.")))),
          h("label", { class: "checkline" }, h("input", { type: "checkbox", id: "listen-send", checked: s.listen_send, disabled: !s.listen_enabled, onchange: (e) => { s.listen_send = e.target.checked; save(extra, true); } }),
            h("span", {}, "Send what I said without waiting for Send", h("div", { class: "field" }, h("span", { class: "hint" }, "Off: your words land in the box first, so you can fix a misheard name before they go.")))),
          h("div", { style: "display:flex;gap:.6rem;flex-wrap:wrap;align-items:center" }, tryMic.el, h("span", { class: "hint" }, "Try the microphone: say a line and see what is heard.")),
          heard,
        ] : h("p", { class: "fine" }, "Not installed. ", h("a", { href: "#/setup" }, "Open Setup"), ` and install "Speaking your turn" (${ears.size || "about 0.7 GB"}) to say what you do instead of typing it.`)),
      h("fieldset", {}, h("legend", {}, "Sound"), sounds.el),
      h("fieldset", {}, h("legend", {}, "About the rules"),
        h("p", { class: "fine" }, `${about.content.document}, via Open5e: ${about.counts.monsters} creatures, ${about.counts.spells} spells, ${about.counts.magic_items} magic items.`),
        h("p", { class: "fine" }, about.content.attribution),
        h("p", { class: "fine" }, `Party of One ${about.version}. Fonts: Alegreya and Alegreya Sans (SIL Open Font License).`)));
  };

  function readExtra(extra) {
    if (!extra || s.backend === "demo") return true;
    const raw = extra.value.trim();
    if (!raw) { s.extra_params = {}; return true; }
    try { const v = JSON.parse(raw); if (typeof v !== "object" || Array.isArray(v)) throw new Error(); s.extra_params = v; return true; }
    catch { toast("Extra request options must be a JSON object, like {\"reasoning_effort\": \"none\"}.", true); return false; }
  }
  async function save(extra, quiet) {
    if (!readExtra(extra)) return;
    try { await api.put("/api/settings", s); if (!quiet) toast("Settings saved."); refreshStatus(); }
    catch (e) { toast(e.message, true); }
  }
  async function testArt() {
    artline.className = "testline"; artline.textContent = "Checking…";
    const r = await api.post("/api/settings/test-art", { settings: s });
    artline.className = "testline " + (r.ok ? "ok" : "bad"); report(artline, r);
  }
  function report(line, r, text) {
    clear(line);
    put(line, text || r.detail, r.fix === "setup" ? [" ", h("a", { href: "#/setup" }, "Open Setup")] : null);
  }
  async function testVoice() {
    voiceline.className = "testline"; voiceline.textContent = "Checking…";
    const r = await api.post("/api/settings/test-voice", { settings: s });
    voices = r.voices || [];
    draw();
    voiceline.className = "testline " + (r.ok ? "ok" : "bad");
    report(voiceline, r, r.ok && r.narrator ? `${r.detail} The narrator will be ${r.narrator}.` : r.detail);
  }
  async function findModels() {
    testline.className = "testline"; testline.textContent = "Looking…";
    const r = await api.post("/api/settings/test", { settings: { ...s, model: "" } });
    models = r.models || [];
    draw();
    testline.className = "testline " + (r.ok ? "ok" : "bad");
    testline.textContent = r.ok ? (models.length ? `Found ${models.length} model${models.length > 1 ? "s" : ""}. Choose one, then test it.` : r.detail) : r.detail;
  }
  async function test(extra) {
    if (!readExtra(extra)) return;
    testline.className = "testline"; testline.textContent = "Testing… the first reply can be slow while the model loads.";
    try {
      const r = await api.post("/api/settings/test", { settings: s });
      testline.className = "testline " + (r.ok && r.tools ? "ok" : "bad");
      testline.textContent = r.detail;
    } catch (e) { testline.className = "testline bad"; testline.textContent = e.message; }
  }
  draw();
  return () => { sounds.stop(); tryMic.destroy(); };
}
