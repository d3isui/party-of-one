# Party of One: the guide

Everything about installing, playing and tuning the game. For a quick look at
what it is, start with the [README](README.md).

**Getting going**

- [Installing](#installing)
- [Choosing a model](#choosing-a-model)
- [Starting an adventure](#starting-an-adventure)

**Playing**

- [At the table](#at-the-table)
- [Whisper to the Dungeon Master](#whisper-to-the-dungeon-master)
- [Theater mode](#theater-mode)
- [Speaking your turn](#speaking-your-turn-optional)
- [Keeping track of the story](#keeping-track-of-the-story)

**Pictures and sound**

- [Pictures](#pictures)
- [Voices](#voices)
- [Sound and music](#sound-and-music)
- [The Audio and Visual tabs](#the-audio-and-visual-tabs)

**Under the hood**

- [How the models share the graphics card](#how-the-models-share-the-graphics-card)
- [Logs](#logs)
- [Rules content](#rules-content)
- [Troubleshooting](#troubleshooting)
- [For developers](#for-developers)

---

## Installing

```sh
git clone https://github.com/d3isui/party-of-one
cd party-of-one
./start.sh          # or: sh start.sh
```

To look around before installing anything, run `uv run partyofone --demo`. It
needs only [uv](https://docs.astral.sh/uv/), and uses a scripted narrator in
place of a model.

What `start.sh` and Setup do:

1. `start.sh` checks for `uv`, `git` and Ollama. If any is missing it installs
   them with pacman (`ollama-rocm` on an AMD card, `ollama-cuda` on NVIDIA) and
   asks for your password once. On other distributions it tells you what to
   install instead.
2. The game opens in your browser on its **Setup** screen. Press
   **Install everything**.
3. Setup downloads and starts three things, with progress bars:
   - **Voices** (about 0.5 GB): Kokoro, running on the processor.
   - **Dungeon Master** (about 18 GB on a 24 GB card): an Ollama model, plus a
     copy of it with a context window large enough for a campaign.
   - **Art and maps** (about 31 GB): ComfyUI, PyTorch for your graphics card,
     the three Z-Image Turbo files, and the scene painter's two files.
4. When all three say **Ready**, start an adventure.

**Premium voices** are a fourth, optional row on the Setup screen (about 10 GB
more). "Install everything" leaves them out; press Install on that row if you
want them.

From then on, `./start.sh` opens the table and the game starts whatever it
installed, and stops it again when you close the game (Ctrl+C in the terminal).

### Good to know

- Setup carries on if you leave the page, as long as the game stays open. If a
  download is interrupted, press Install again and it resumes.
- You can install the parts one at a time, and play as soon as the Dungeon
  Master is ready.
- If you already run your own Ollama, ComfyUI or speech server, Setup notices
  and uses it instead of downloading a second copy. Addresses for your own
  servers are in **Settings**.
- The game listens on this computer only (`127.0.0.1`). Setup's install and
  start buttons work only from a browser on the same machine.
- Setup manages its helper programs on Linux only.

### From a terminal

| Command | What it does |
| --- | --- |
| `./start.sh` | Opens the table |
| `uv run partyofone --demo` | Opens it with the scripted narrator |
| `uv run partyofone setup` | Installs without the browser. `--only voices,dm,art,premium,ears` picks parts; `--model gemma4:26b` picks the model |
| `uv run partyofone doctor` | Says what is installed and running |
| `uv run partyofone --port 7870` | Uses another port (the usual one is 7860) |

### Where things are kept

| What | Where |
| --- | --- |
| Saved adventures | `~/.local/share/partyofone/campaigns/` |
| Pictures and speech | `~/.local/share/partyofone/media/` |
| Kept voices, music, ambience | `voice-profiles/`, `music/` and `ambience/` in the same folder |
| Your own sounds | `~/.local/share/partyofone/sounds/` |
| The painter and voice engines | `~/.local/share/partyofone/services/` |
| Logs | `~/.local/share/partyofone/logs/` |
| Settings | `~/.config/partyofone/settings.json` |
| Ollama's models | Ollama's own folder, usually `~/.ollama` |

To uninstall the painter and the voices, delete the `services` folder.
`ollama rm partyofone-dm` and `ollama rm <model>` remove the language model.

### What Setup downloads, and from where

| Part | What | From |
| --- | --- | --- |
| System | uv, git, Ollama | your package manager (pacman) |
| Dungeon Master | the model you chose | Ollama's library, through Ollama |
| Art | ComfyUI | github.com/Comfy-Org/ComfyUI |
| Art | PyTorch (the build ComfyUI's README names for your card) | download.pytorch.org |
| Art | ComfyUI's Python requirements | PyPI |
| Art | Z-Image Turbo: model, text encoder, decoder | huggingface.co/Comfy-Org/z_image_turbo |
| Voices | kokoro-onnx and its requirements | PyPI |
| Art | Scene painter: FLUX.2 klein 4B (fp8) and its decoder | huggingface.co/black-forest-labs/FLUX.2-klein-4b-fp8, Comfy-Org/flux2-dev |
| Voices | Kokoro model and voice pack | github.com/thewh1teagle/kokoro-onnx releases |
| Premium voices | PyTorch (same build as the painter's), qwen-tts and its requirements | download.pytorch.org, PyPI |
| Premium voices | Qwen3-TTS 1.7B VoiceDesign and Base models | huggingface.co/Qwen |
| Speaking your turn | sherpa-onnx and numpy | PyPI |
| Speaking your turn | Whisper small.en, packed for sherpa-onnx | github.com/k2-fsa/sherpa-onnx releases |

Nothing else leaves your machine, and nothing is uploaded. After setup the game
runs offline.

---

## Choosing a model

The model must support **tool calling**. Without it the Dungeon Master cannot
roll dice, and the connection test will tell you so.

Setup picks by the size of your graphics card:

| Video memory | Setup's pick | Also worth trying |
| --- | --- | --- |
| 22 GB or more | `qwen3.8:27b` | `gemma4:26b` for livelier prose |
| 10 to 22 GB | `gemma4:12b` | `qwen3.5:9b` |
| Less | `qwen3.5:9b` | |

To switch, type another model's name on the Setup screen and press **Switch
model**. Play the same opening with each and keep the one whose table you
enjoy. These picks date from late December 2026 and model names move fast, so
check the Ollama library before relying on a tag.

### On a 24 GB card

| Job | Pick | Notes |
| --- | --- | --- |
| Dungeon Master | `qwen3.8:27b` (Setup's default on 24 GB) | Apache 2.0, about 18 GB, dependable tool calling. |
| Prose-first alternative | `gemma4:26b` | Mixture-of-experts, 16 to 19 GB, quick. `gemma4:31b` writes a little better but leaves almost no room for context on 24 GB. |
| Companions | leave blank | A second language model would evict the first on every turn. |
| Art and maps | Z-Image Turbo in ComfyUI | Apache 2.0. About 19 GB with its text encoder, so it takes turns with the DM ([how](#how-the-models-share-the-graphics-card)). |
| Voices | Kokoro-82M via kokoro-onnx | Runs on the CPU. Never competes for the GPU. |

**Is Qwen weak at roleplay?** Partly fair. Late-2026 write-ups tend to give
Gemma 4 the edge on prose polish and Qwen the edge on following instructions
over a long context, and reviewers disagree about which is better at tool
calling. A Dungeon Master needs both halves: it has to obey the tool-calling
rules every turn and write well. A Qwen is the starting point, and
`gemma4:26b` is the first thing to try if the narration feels flat. Community
roleplay fine-tunes are worth a try too, provided they kept tool calling.

### Other model servers

Any OpenAI-compatible server works. Point **Server address** at
`http://127.0.0.1:8080/v1` (llama.cpp; older builds need `--jinja` for tool
calls), `:5001/v1` (KoboldCpp) or `:1234/v1` (LM Studio).

### Reasoning (thinking) models

Qwen 3.x, DeepSeek and others work an answer through before they give it. That
thinking is slow, counts against the length of the reply, and reaches the game
apart from the answer (Ollama sends it in a field of its own), so a model can
use a whole reply thinking and say nothing. The game deals with it like this:

- **World notes, companions' lines, recaps and summaries never think.** Each
  request asks the server for none (`reasoning_effort: "none"`, which Ollama's
  OpenAI-compatible endpoint takes, and the `enable_thinking` template switch
  that llama.cpp and vLLM take).
- **The Dungeon Master's turns think only if you say so**: **Let the model
  think before the Dungeon Master answers**, in Settings, off by default. On,
  every turn gets 3,000 tokens of room for it on top of **Longest reply**, and
  the story shown to the model is shortened by the same amount so both fit.
- **A model that thinks anyway** (some servers ignore the request) is noticed
  the first time: the game asks again with more room, and leaves room on every
  request after that.
- Thinking is never shown in the story or read aloud, whichever way the server
  sends it. While it is going on, the status line says so.

Anything about thinking that you put under **Extra request options** is sent
as written, in place of the game's own choice.

### Why the game makes its own copy of the model

Ollama's default context window depends on how much VRAM it detects and can be
as small as 4,096 tokens, which is too little: the Dungeon Master's prompt
(rules, campaign notes, party sheets, recent story) needs about 12,000. Setup
therefore creates `partyofone-dm`, a copy of your model (no extra disk space)
with a 16,384-token window, and the game uses that. When the game starts Ollama
itself it also sets `OLLAMA_CONTEXT_LENGTH=16384`. If you raise **Prompt
budget** in Settings, keep about 2,000 tokens between it and the window.

---

## Starting an adventure

- **Campaign generator.** Describe the adventure you want, or pick "Surprise me
  completely". You get a setting, a villain, three acts, locations, NPCs with
  secrets and voices, encounters built from SRD creatures, and an opening scene.
- **Character builder** for all 12 SRD classes and 9 ancestries: standard
  array, point buy or rolled scores, skills, starting kits, spells, with a live
  sheet beside it. Levelling up to 20 is supported in play.
- **Who they are**: a gender slider from masculine through androgynous to
  feminine, a sex (Male ♂, Female ♀, Male ♀, Female ♂, Intersex, Transgender,
  or not stated) and pronouns that follow the slider unless you choose them.
  Nothing is said about any of it until you set it. The Dungeon Master, your
  companions, the portraits and the voices all go by it. **Roll me a random
  character** makes a whole person (looks, manner, past, voice, an ideal,
  a bond, a flaw), at once from the game's own tables and then, when a model is
  connected, rewritten by it. **Write this for me** writes the rest around
  whatever you have typed yourself.
- **AI companions** (0 to 3). Each has a full sheet and a persona. They take
  their own turns in combat and chip in outside it.

---

## At the table

- **Hands-on controls**: click any skill or save on your sheet to
  roll it, tick spell slots, edit hit points and conditions, roll loose dice,
  end or skip turns, undo the last turn, or **Resend** your last message for a
  fresh answer (also on the message itself; Up-arrow recalls it for editing).
- **Combat**: initiative, turn order, attacks with advantage and disadvantage
  from conditions, criticals, resistances, concentration checks, death saves,
  reinforcements, experience.
- **Battle map**: a grid with a token for everyone in the fight. Drag tokens to
  move them (a ruler shows the distance). Melee attackers close in on their own,
  and range affects the roll.
- **Party talk**: your companions talk to each other, by name, in their own
  voices: after a rest, sometimes on arriving somewhere new, and whenever you
  press **Party talk** under the story. The table's chattiness setting decides
  how often they start on their own.
- **Time and weather** (an option, on by default): the game keeps the clock
  and the sky. Ten minutes pass for each thing you do outside a fight, an hour
  for a short rest, eight for a long one, and as long as the Dungeon Master
  says a journey takes; the weather turns every few hours. Darkness, rain, fog
  and wind are told to the Dungeon Master with their rules, one long rest a
  day is the limit, and night and weather reach the sound and the paintings.
  The side panel shows the day and hour. Switch it off under **At the table**
  in Settings and the Dungeon Master says what time it is, as before.

---

## Whisper to the Dungeon Master

Sometimes the Dungeon Master needs a nudge: the bandits drew steel and he kept
talking, or you want a scene to go somewhere. A whisper is you, the player,
speaking to him out of character. It is direction for him, not something your
character says or does.

- **Sending one.** Press **Whisper** under the message box (the box turns
  dashed and Send reads Whisper), type, and send. It is for one message; Esc
  backs out. Or start any message with `/w` (or `/whisper`); that works on
  the theater's typing line too. To whisper by voice, press Whisper and then
  Speak.
- **What he does with it.** He acts on it at once, with his tools where it
  calls for them: "have us roll for initiative since they drew their weapons"
  starts the fight; "have Edda say the bridge is out" makes her say it. He is
  told never to mention a whisper or have anyone react to it.
- **What it can't do.** The dice and the rules still decide. You can ask for a
  roll, not for its result, and the engine refuses what the rules refuse.
- **Questions.** Whisper a question ("what's the DC on that lock?") and he
  answers in [square brackets], set apart in the story, then carries on. Those
  answers are for you: they aren't read aloud, your companions don't hear
  them, and they are left out of the summary and the chronicle.
- **Who else sees a whisper.** No one. Companions don't answer it, no time
  passes for it, it isn't one of your turns, and it stays out of the recap and
  the chronicle. In your story it shows as a dashed aside, with Resend. Undo
  takes back a whisper and everything it caused.

A whisper stays in front of the Dungeon Master for as long as the recent story
does, so "keep the fights shorter" lasts a good while, but it is not kept once
that stretch of story is folded into the summary. How well a whisper is
followed depends on the model: a model that is poor at calling tools will be
poor at "roll initiative" too. The demo narrator follows three kinds
(initiative, a skill check, having someone say a line) and says so otherwise.

---

## Theater mode

Press **Theater** on the bar over the story. The painting of where you are
(or the newest painting of the party there) fills the screen and drifts
slowly; a new painting fades in over the old one.

- **Subtitles.** With voices on, each line appears as it is spoken, with the
  speaker's name and portrait. With voices off, lines stay up for a reading
  pace; Space, the right arrow or a click moves on, and the left arrow goes
  back.
- **Playing from inside.** There is a line to type on, and Send becomes Stop
  while the Dungeon Master is answering. Dice slips appear above the
  subtitles for a few seconds, and what the table is doing ("Painting the
  goblin...") shows under them. A message that starts with `/w` is a whisper
  to the Dungeon Master: it isn't shown as a subtitle, and his answer to a
  whispered question appears as a slip.
- **Leaving.** Esc, or **Leave the theater**. Everything said and rolled is in
  the story as usual when you come back.

The drift stops if your system asks for reduced motion.

---

## Speaking your turn (optional)

**Install** on the "Speaking your turn" row in Setup adds a speech-to-text
engine: sherpa-onnx (Apache 2.0) running OpenAI's Whisper small.en (MIT). The
download is about 0.7 GB; about 460 MB stays on disk. Installing it switches
it on.

- A **Speak** button appears beside Send, at the table and in the theater.
  Press it, say what you do, and press **Done** (it stops by itself after a
  minute). The words are added to the box so you can fix a misheard name,
  then send as usual.
- **Send what I said without waiting for Send** (Settings) sends them as soon
  as they are written down.
- While you speak, the narrator's voice stops and the music steps back, so the
  microphone hears you and not the game.
- **Try the microphone** in Settings shows what is heard without playing a
  turn.
- **Show the Speak button** in Settings switches the whole thing off and on
  without uninstalling.

It runs on the processor, so it never competes with the Dungeon Master, the
painter or the voices for the graphics card. The engine starts the first time
you press Speak and then stays ready, using about 1 GB of memory. A sentence
took one to two seconds to write down on two slow cores. The model is
English-only, and names the story invented ("Therin", "the Gilded Eel") are
the words it most often gets wrong; that is why sending straight away is off
by default.

The browser only gives a page the microphone at `http://127.0.0.1` or
`localhost`, so this works on the computer the game runs on, not from another
device on the network.

---

## Keeping track of the story

- **Journal** of quests, clues and people met; **rules lookup** across 325
  creatures, 319 spells, 499 magic items and the SRD rules text.
- **Locations**: every place you visit is kept, with its painting, its
  description and what happened there (who you met, fights and how they ended,
  quests, finds, rests, deaths, and the Dungeon Master's one-line recap when
  you move on). Going back to a place brings its picture and history back.
- **People who remember**: when you promise someone something, do them a
  favor, wrong them or owe them, the Dungeon Master records it against that
  person ("Old Marta will remember that."). It is handed back to the Dungeon
  Master every turn, so they act on it, and a promise is marked kept or broken
  when it comes due. The Journal has a **People** list: each person's
  attitude, and what stands between you.
- **"Previously..."**: come back to an adventure after twenty minutes or more
  away and it opens with a short retelling, read aloud if voices are on. It is
  built only from what the game recorded (places and what happened there, the
  journal, who you met), and the Dungeon Master's model puts it into a
  storyteller's words. **The story so far** in the Journal tells it on demand.
- **The chronicle**: the adventure as an illustrated book. Chapters follow
  the places you went, each opening with its painting; the story is the
  narration with what you and your companions said; paintings of the party sit
  where they were made; the dice are left out. The company, the people met
  and the journal are at the back. **Open the chronicle** (Journal tab) shows
  it in a new tab, where the browser's Print makes a PDF; **Save it as one
  file** downloads it with the pictures inside.

---

## Pictures

With the painter installed, the game paints each new place, a top-down battle
map when a fight starts, and portraits for your party, the people you meet and
the creatures you fight. The **Party** tab shows every portrait full size. You
can turn painting off in **Settings**, and the game plays fine without it.

Painting is capped at four pictures per turn and only happens for things that
have no picture yet, so it mostly occurs at scene changes. To paint only on
request, untick "Paint new places, faces and maps without being asked".

### Paint this moment, and the scene painter

**Paint this moment** (above the story) and **Paint the party together** (Party
tab) make one picture of the people in the scene. Who is in it: your party,
any NPC named in the last few lines of the story, and in a fight the creatures
you are fighting. What they are doing comes from the Dungeon Master's latest
passage, or from a line you type in the Party tab.

With the scene painter installed, the game hands ComfyUI the place's painting
and up to four portraits as references and uses FLUX.2 klein 4B (Apache 2.0),
through the same node graph as ComfyUI's own "Image Edit (FLUX.2 Klein 4B
Distilled)" template, built for however many references there are
(`partyofone/media/scene.py`). It shares the place painter's text encoder, so
it adds only two files. Without it, the same picture is painted by Z-Image
Turbo from the descriptions alone, and faces can differ from the portraits.
Each painting is kept: in the story where it was made, in the Party tab, and
on the location's card.

If Hugging Face asks for a login for the klein file, Setup says so and tells
you where to put the file after downloading it in a browser; everything else
keeps working.

### The painter, and using your own

Setup installs ComfyUI into the game's data folder with its own Python
environment and the PyTorch build for your card, and starts it on
`127.0.0.1:8188` whenever the game is open. The bundled workflow
(`partyofone/media/comfy_zimage_turbo.json`) mirrors ComfyUI's own Z-Image
Turbo template.

To use another image model, or a ComfyUI you run yourself: build a workflow in
ComfyUI, export it with "Save (API format)", put `%prompt%`, `%width%`,
`%height%` and `%seed%` where those values go, and give its path under **Your
own workflow file** in Settings. A different **ComfyUI address** there tells
the game the server is yours to start and stop.

---

## Voices

There are two engines, and you can turn voices off altogether in **Settings**:

| | Quick | Premium (optional) |
| --- | --- | --- |
| Engine | Kokoro | Qwen3-TTS |
| Runs on | The processor | The graphics card |
| Each character gets | The closest of 54 ready-made voices | A voice invented from their description |
| You hear it | As the text arrives | Some seconds after the text |

### Quick voices

Setup installs Kokoro (through the `kokoro-onnx` package) into its own folder
and runs a small speech server from it on `127.0.0.1:8880`
(`partyofone/services/kokoro_server.py`). It offers 54 voices.

How casting works: the DM writes a voice description for every NPC ("gravelly
older woman, slow coastal drawl"). The game matches gender and accent hints in
that description against the available voices, slows or quickens the delivery
to suit, avoids reusing a voice within a campaign, and remembers the choice.
Narration is read a couple of sentences at a time so the voice starts quickly.
Any server with OpenAI-style `/audio/speech` and `/audio/voices` endpoints
works in its place (set **Speech server address** in Settings).

### Premium voices

Choose **Premium** under Voices in Settings (Setup does it for you when you
install them). The engine is Qwen3-TTS (Apache 2.0), run by a small server of
the game's own (`partyofone/services/qwen_tts_server.py`) on `127.0.0.1:8881`.

- **Characters.** The first time someone speaks, the game writes a voice
  description from what the story says about them (for an NPC, the Dungeon
  Master's own voice note, their role and their looks; for your party, the
  persona) and the VoiceDesign model invents a voice from it and keeps a short
  sample. Every later line is spoken by cloning that sample with the Base
  model, so the voice stays the same.
- **Changing a voice.** The Party tab has a **Voices** list: everyone who can
  speak, with the words their voice is made from. **Hear** plays their latest
  line. **Change the voice** opens those words for you to edit ("a gruff old
  man: low, gravelly, slow to speak"), and **Make the voice again** makes a new
  voice from them and plays a line in it. **Go back to the last voice** swaps
  in the one before, and pressing it again swaps back. A new voice is made
  from the whole description, not nudged from the old one, so write all of
  what you want ("gruffer" alone has nothing to be gruffer than), and expect
  each try to come out somewhat different. Press it again with the same words
  for another take.
- **One person, one voice.** If the story writes "Marta" for Old Marta, both
  names lead to the same voice.
- **The narrator.** In Settings, describe the voice in words ("an old sea
  captain: gravelly, slow, amused"), or give a sample of about ten seconds:
  record it with the microphone, record what's playing on the computer, or
  upload an audio file. Whichever way it arrives, the browser turns it into a
  small WAV before it is stored on your machine. **Hear the narrator** plays a
  test line.
- **Record what's playing.** Press it, play the voice (a video, an audiobook,
  another program), and press Stop. The game's server does the listening, with
  the sound system's own recorder (`parec`, or `pw-record` if that is missing)
  pointed at the default output, so it works whatever browser you use. A bar
  shows the level as it listens. The quiet before and after the sound is cut,
  the recording ends by itself after 30 seconds of sound, and nothing is kept
  unless you press **Use this sample**. It hears everything the computer is
  playing, so pause anything else first. It only answers the game's own page,
  on the computer the game runs on.
- **What you read.** The panel shows a short passage to read into the
  microphone. **Read something else** swaps it for words of your own (up to
  400 characters, with a running estimate of how long they take to say), and
  the passage is filled in as the sample's transcript, which helps the copy.
  Your passage is remembered; **Use the usual passage** brings the first one
  back.
- **Whose voice.** A sample should be your own voice, or one you have the
  right to use; the form asks you to confirm that, whichever way the sample
  arrives.
- **When you hear it.** Lines are recorded after each turn, in one pass, and
  each starts playing as soon as it is ready. Recordings are kept, so hearing
  a passage again costs nothing. A Listen button on an old passage records it
  on demand, which borrows the card for a moment.

### How long premium voices take

Qwen3-TTS, as its authors ship it, makes speech at about the speed the speech
plays, or slower, even on fast cards. The game works around that:

- **Sentences side by side.** A turn's lines are cut into sentences and made
  in one batch, which takes about as long as the longest sentence, not the sum
  of them all. Long turns go a batch (eight sentences) at a time, in reading
  order, so the first lines play while the rest are made. If a batch fails,
  its sentences are made one after another, as before. **Record a turn's
  sentences side by side** in Settings switches this off if voices ever come
  out garbled.
- **Both models at once.** While the Dungeon Master is off the card there is
  room for the model that invents voices and the one that speaks in them, so a
  turn with a new voice doesn't have to load one, drop it and load the other.
  New voices in a turn are invented together, from a five-second sample
  sentence.
- **A limit on every line.** Each batch may run to about twice the length its
  text needs. Without that, a line that fails to end
  could run on for minutes.
- **The Dungeon Master comes straight back.** The moment the voices let go of
  the card, the model is loaded again, while you listen, not when you next
  speak.
- **AMD cards.** The voice engine is started with `MIOPEN_FIND_MODE=FAST`. On
  Radeon cards the convolution library otherwise tunes itself for each new
  input size, and every line of speech is a new size. Set the variable
  yourself before starting the game to override it.
- **Processor or card.** If the engine's PyTorch can't see the graphics card
  it runs on the processor, at minutes to a line. The game tells you, Setup shows it, and **Repair** on the Premium voices row
  reinstalls the right PyTorch build. (**Check the graphics card** on that row
  does the check without waiting for a recording.)
- **Where the time went.** After every recording the game notes how long each
  part took: clearing the card, waking the engine, loading models, new voices,
  speaking. The last one is shown under Voices in Settings and on the "Voices
  on" button's tooltip, and all of them are in `logs/voices-timing.log`.

How fast this is on a real card has not been measured (see
[What has been tested](#what-has-been-tested)); the timing line will tell you.

Kept voices are in `~/.local/share/partyofone/voice-profiles/` as a `.wav`
sample and a `.json` note each, with the voice before each one in `previous/`.

---

## Sound and music

Sound is on from the first run. The **Sound** button under the story switches
it off and on; the three volumes (ambience, music, effects) are in Settings,
with a **Hear it** panel where any place, weather, time, mood or effect can be
played. Your browser keeps those choices.

- **What decides it.** When the Dungeon Master sets a scene it can name the
  place's sound and the mood. When it doesn't, the game reads them from the
  scene's own words: "a low tavern on stilts" is a tavern, "rain drums on the
  roof" adds rain (duller, if you are indoors), "late evening" swaps birds for
  crickets. A place keeps its sound for the next visit. In a fight the music
  is always the battle music.
- **Effects.** The rules engine knows what the dice decided, so a hit, a miss,
  a critical, a spell, a heal, coins, initiative, your turn, a rest and the end
  of a fight each have a sound. A rush of slips (three attacks in a row) is
  spaced out.
- **Voices.** Music and ambience step back while a voice is speaking.
- **How it is made.** Nothing is recorded. Ambience is filtered noise and
  small synthesized events (drips, birds, a crowd's murmur), so it never loops
  audibly. Music is a small band that makes up its part bar by bar within a
  mood's key, pace and habits. The code is `partyofone/web/js/sound.js`.
- **Your own sounds.** `~/.local/share/partyofone/sounds/` has a folder for
  every place, weather, mood and effect (`ambience/tavern/`, `music/battle/`,
  `effects/dice/`...). A sound file put in one plays in place of the built-in
  sound; with several, one is picked each time. `.ogg .mp3 .wav .flac .m4a
  .opus` all work.

The built-in sound is synthesized: think of an old game console with a good
reverb, not a film score. Composed music is the step up from it.

### Composed music (optional)

With the extra installed, the game composes a real piece of music for each
kind of place and mood the story reaches ("merry music for a crowded medieval
tavern"), and one for fights, using ACE Music v1 Flash in the same ComfyUI
that paints.

- **Adding it.** In Setup, on the Art and maps row, press **Add generated
  music** (about 7 GB). It also updates ComfyUI if yours predates the model.
  The weights come under ACE's own Community License: free to run for
  yourself, but not a standard open-source licence, which is why it is
  something you opt into.
- **When it composes.** After a turn, if the scene has no piece yet. The
  Dungeon Master's model steps off the card, the piece is written (about 100
  seconds of music), and the card is handed back. You are never held up:
  sending your next message stops the composer at once, and it tries again
  after the following turn. The built-in band plays until the piece is ready,
  then the piece fades in.
- **The library.** Pieces are kept in `~/.local/share/partyofone/music/` and
  shared by every adventure, so each kind of scene is only ever composed once.
  Settings lists them, with a player and a Delete button; a deleted piece is
  composed afresh next time. A file of your own in the sounds folder still
  wins over a composed piece.
- **Radeon cards.** The last step, turning the model's result into sound, is
  done in small overlapping pieces (a few seconds each), and in smaller ones
  still if the card runs short. Done whole, that step asks for 12 GB in one
  block on these cards and fails, however short the piece of music. Recorded
  ambience is decoded the same way.
- **Looping.** Pieces, and your own files, are looped with a four-second
  crossfade from the end back to the start, so there is no seam.

### Recorded ambience (optional)

The same idea for the sound of places: **Add generated ambience** on the Art
and maps row in Setup downloads Stable Audio Open 1.0 (about 6 GB, under the
Stability AI Community License: free for personal use, not a standard
open-source licence). After a turn it records a 47-second loop for the kind
of place you are in (with a night version where night sounds different) and
for the weather, once each, and those play in place of the built-in ambience.
They are kept in `~/.local/share/partyofone/ambience/`, listed in Settings
beside the music, and can be switched off there without uninstalling.

---

## The Audio and Visual tabs

The game chooses the sound and the pictures by itself. Two tabs beside the
story (after Sheet, Party, Journal, Locations and Rules) show what it chose
and let you choose otherwise. Nothing in them has to be touched: every list
starts on **Automatic**, with the game's pick and its reason beside it ("from
the place's name", "the Dungeon Master set the mood", "the game's clock says
night"). What you change is marked with a brass line, and each tab ends with a
button that hands everything back to the game.

**Audio**

- **Volume**: ambience, music, effects and voices, and one switch for all the
  sound.
- **The sound of this place**: the place sound, the weather, day or night, and
  the music here. A choice is kept for that place and is waiting when you come
  back to it. Pick a different kind of place and, when the story hasn't set a
  mood, the automatic music follows your pick.
- **Music in this adventure**: a mood for everywhere (a place's own choice
  comes first) and for fights, or none.
- **Composed music and recorded sound**, when those extras are installed: their
  switches, and a box each to tell the composer or the recorder what you want in
  your own words ("slow fiddle and hand drum, no brass"). Nothing is composed
  the moment you type: what a scene lacks is made after the next turn, as always,
  or when you press **Compose it now**. **Another take** makes a second version
  and plays it. A piece made to your words is kept apart from the plain one, so
  clearing the box brings the plain one back.
- **Voices**: reading aloud, and the Speak button.

**Visual**

- **Painting**: on or off, whether new things are painted without being asked,
  and which kinds (places, battle maps, your party, people you meet, monsters).
- **The look of this adventure**: a style of its own in place of the one in
  Settings, written by you or picked from six (oil painting, ink and wash,
  woodcut, storybook, grim, heroic). It is used for everything painted from
  then on.
- **This place, its map, and each face**: a line of words for the painter
  ("at dusk, lanterns lit, seen from the water"; "older, grey at the temples"),
  added to what the story says, with **Paint it again**. **The one before**
  swaps a picture with the one it replaced, and back.

What you set is kept beside the saved game, not in it
(`campaigns/<id>.direction.json`), so it can be changed in the middle of a
turn and Undo never takes it back.

---

## How the models share the graphics card

The Dungeon Master's model and the art model do not fit in 24 GB together, so
they take turns:

1. You play. The DM's model stays loaded and turns are fast.
2. When the DM finishes a turn and something new needs a picture (a new place,
   a fight, a face), the game asks Ollama to unload the DM and waits until it
   has, ComfyUI paints, and the game asks ComfyUI to free its memory and waits
   until that has happened too. If the painter won't let go, the game stops it
   (it starts again for the next painting).
3. Your next message loads the DM again. Expect a few seconds' pause after a
   painting; nothing is lost.

The waiting matters. If the model loads while the painter still holds video
memory, Ollama puts some or all of it on the processor, and it stays there for
as long as it stays loaded, which makes every reply slow. So the game also
checks, before and after each turn, where the model really is (Ollama's own
report, the same numbers as `ollama ps`). If less than 90% of it is on the
card, the game clears the card and reloads the model once. If that doesn't
work, a notice above the message box says why and offers **Move it back to
the graphics card**; the Setup screen has the same check and button. The
top-bar pill reads "on GPU" or "on CPU" whenever the model is loaded.

Unloading works with Ollama. With other model servers either leave enough VRAM
free for both, or use a smaller DM model.

The quick voices (Kokoro) run on the CPU, so they need no juggling. Premium
voices do need the card, so they join the painter's side: after the Dungeon
Master's turn the model steps off the card, any painting is done, the voice
engine records the turn's lines and gives the card back, and your next message
loads the model again. That makes two sets taking turns (the model on one
side, painter and voices on the other), and it is why premium narration starts
some seconds after the text rather than with it.

---

## Logs

**Logs**, beside Settings on the top bar, shows what the game is doing under
the hood. Nothing on the page changes anything; it is for looking.

- **Running now.** One row each for the game, the graphics card, the Dungeon
  Master's model (loaded or not, how much of it is on the card, whether it is
  asked to think first), the painter, the quick and premium voices, and
  speech-to-text: running or not, on the card or the processor, how much video
  memory it holds, and its process number if the game started it. Above the
  rows, a line says what is being worked on at this moment and for how long.
- **What the game has been doing.** A live list, newest at the bottom:
  every request to a model (which model, how long it took, how long until the
  first words, how much was sent, which tools it called), each tool the Dungeon
  Master used with what the engine answered, the graphics card changing hands,
  paintings, voice recordings with their timings, compositions, speech heard,
  helpers starting and stopping, Setup steps, whispers, and errors. Tick the
  kinds you want; **Only trouble** keeps warnings and errors.
- **Show all of it.** On a model request this opens exactly what was sent
  (the game's instructions, the story so far, the table's state), what the
  model thought first if it is a reasoning model, what came back, and the
  tools it called. On a painting or a composition it shows the words the
  painter or composer was given. This is the place to look when the Dungeon
  Master does something odd, and to see what a whisper turned into.
- **The helpers' own logs.** The last lines of each file in
  `~/.local/share/partyofone/logs/` (ComfyUI, the voice servers, Ollama if the
  game started it), with Refresh and Copy.

The list holds the last 800 entries and the full detail of the newest 60, in
memory, until the game is closed. Every entry also goes to `logs/game.log`,
one line of JSON each without the bulky detail; it is moved aside to
`game.log.1` at 4 MB. API keys and passwords are never written to either.
Requests and replies are your story and stay on this computer like everything
else.

---

## Rules content

The bundled data is the **System Reference Document 5.1** under CC BY 4.0,
converted from Open5e's structured copy. See `NOTICE.md` for the attribution.
The program code is MIT.

### Adding more content from Open5e

Open5e carries far more than the core SRD. `tools/build_srd.py` converts any
of its documents into a content pack the game merges in at start-up:

```sh
git clone --depth 1 https://github.com/open5e/open5e-api
python3 -I tools/build_srd.py open5e-api ~/.local/share/partyofone/packs/tob kobold-press/tob
```

Folders available under `open5e-api/data/v2/` include:

- `wizards-of-the-coast/srd-2024`: SRD 5.2, the 2024 rules (CC BY 4.0)
- `kobold-press/`: Tome of Beasts 1 to 3, Creature Codex, Deep Magic, Vault of
  Magic, Tome of Heroes, and `bfrd`, the Black Flag Reference Document
- `en-publishing/`: Level Up Advanced 5e (adventurer's guide, monsters and more)
- `green-ronin/tdcs`: Tal'Dorei Campaign Setting

Packs currently add creatures, spells and magic items; classes and ancestries
from packs are not wired into the builder yet. Each document has its own
licence (OGL 1.0a, CC BY or ORC), recorded in the pack's `meta.json`. They are
fine to use at your own table. Read the licence before redistributing one
inside a fork.

### Open rule systems beyond Open5e

Not supported yet. These are the open systems that would suit the game:

- **Pathfinder 2e Remaster** (ORC licence): the largest fully open alternative.
  Different engine (three actions, degrees of success), so it needs its own
  rules module.
- **Tales of the Valiant / Black Flag** (ORC) and **Level Up Advanced 5e**
  (CC BY, OGL): 5e-compatible, both already in Open5e, so the cheapest to add.
- **Ironsworn** and **Starforged**: designed for solo play, with oracle tables
  that suit an AI game master well. The SRD and reference-guide text is CC BY;
  the full books are CC BY-NC-SA.
- **Old-school games** with open licences, such as Basic Fantasy RPG, Cairn and
  the Old-School Essentials SRD: small rule sets, quick to implement.
- **Fate**, **Dungeon World** and **Blades in the Dark** have Creative Commons
  SRDs, for a narrative-first mode later.

---

## Troubleshooting

Start with `uv run partyofone doctor`, and the **Setup** screen: each part
shows its state, and "What it's doing" shows the last output of a failed step.
The **Logs** page shows what is running, what the game has been doing, and the
last lines of each helper's log; the files themselves are in
`~/.local/share/partyofone/logs/`.

- **The Dungeon Master ignored a whisper, or mentioned it in the story**: open
  Logs, find the request under Models, and press "show all of it" to see what
  he was sent and what he answered. Resend on the whisper asks again. Small
  models follow out-of-character direction less reliably; wording it as an
  instruction ("Start combat now: the bandits attack") helps.
- **Setup says the system is missing uv, git or Ollama**: close the game and
  run `./start.sh`, or run the pacman command Setup shows.
- **A download stops or fails**: press Install (or Try again). Finished files
  are kept and partial ones resume.
- **Music or ambience fails with "CUDA out of memory" at VAEDecodeAudio**:
  the game decodes sound in small pieces to avoid this (see
  [Composed music](#composed-music-optional)). If the message says even the
  smallest pieces failed, something else is holding the card: close it, or
  stop Premium voices in Setup, and try again.
- **"The model's world notes couldn't be used"**: the message says why.
  "Spent its whole reply thinking" means a reasoning model ignored the request
  not to think and never reached the notes: try the adventure again (the game
  leaves more room once it has seen this), or pick a model or server that can
  switch thinking off. "Wasn't in the form asked for" shows how the reply
  began; a model that chats instead of writing JSON is usually too small.
- **The Dungeon Master is slow to start every turn**: check that **Let the
  model think before the Dungeon Master answers** is off in Settings.
- **Speak says the browser wasn't allowed to use the microphone**: allow the
  microphone for the game's page (the padlock or site-settings icon in the
  address bar), then press Speak again. "Only silence came from the
  microphone" means the system's input device is the wrong one or muted;
  check it in your desktop's sound settings (or `pavucontrol`). The engine's
  own log is `logs/ears.log`.
- **"PyTorch can't see the graphics card"**: painting would run on the CPU.
  Check that your user can read `/dev/kfd` and `/dev/dri/renderD*` (on some
  systems you must be in the `render` and `video` groups). To force a
  different PyTorch build, set `PARTYOFONE_TORCH_INDEX` to its index address,
  delete `~/.local/share/partyofone/services/ComfyUI/.partyofone-ready`, and
  press Install again.
- **ComfyUI installed but didn't start**: read `logs/comfyui.log`. Starting it
  by hand shows the same error:
  `cd ~/.local/share/partyofone/services/ComfyUI && .venv/bin/python main.py`.
- **Ollama couldn't fetch the model**: the name must match one on
  ollama.com/library exactly, including the tag after the colon.
- **"The model … doesn't support tool calling"**: pick a model whose Ollama
  page lists `tools`. With llama.cpp, try starting the server with `--jinja`.
- **The DM forgets earlier events or cuts off mid-sentence**: the model's
  context window is smaller than the prompt budget. Use the `partyofone-dm`
  model that Setup makes, or see
  [Why the game makes its own copy](#why-the-game-makes-its-own-copy-of-the-model).
- **The pill says "on CPU", or replies are very slow**: press **Move it back
  to the graphics card** (above the message box, or in Setup). The game frees
  the painter's memory, unloads the model and loads it again. If it still
  lands on the processor, the notice says how much video memory was already in
  use. Then: close other programs using the card; if nothing is, restart
  Ollama (`sudo systemctl restart ollama`, or just restart the game if the
  game started Ollama); and check `ollama-rocm` (AMD) or `ollama-cuda`
  (NVIDIA) is installed. `ollama ps` shows the same placement.
- **The DM invents a dice result in prose**: press Resend. If it keeps
  happening, lower the temperature to 0.6 or try the other model.
- **"ComfyUI rejected the workflow"**: the message names the node. Usually a
  model file is missing or named differently from the three Setup downloads.
- **Paintings never appear**: check `logs/comfyui.log`, and that "Unload the
  Dungeon Master's model while painting" is ticked.
- **Premium voices take minutes**: look at the line under Voices in Settings
  after a recording. "On the processor" means PyTorch can't see the card:
  press **Repair** on the Premium voices row in Setup. If it says "on the
  graphics card", the parts listed show where the time went; send that line
  when reporting it. The quick voices (Kokoro) are instant in the meantime.
- **A knocking or tapping in the background sound**: if
  generated ambience is installed, a recorded loop may have a fault. Delete it
  under Sound in Settings and it is recorded afresh. If it isn't installed,
  please report it with the kind of place you were in.
- **Premium voices never start, or a recording pass fails**: read
  `logs/voices-premium.log`. If PyTorch can't see the card, see the entry above
  about `/dev/kfd`. If the model slows down after a recording pass, the voice
  engine didn't give the card back: press **Move it back to the graphics
  card**, or stop Premium voices in Setup.
- **Record what's playing hears nothing, or says "Only silence"**: it listens
  to the default output in your sound settings, so make sure the voice is
  playing there and not muted. If it says the recorder is missing, install it
  (`sudo pacman -S libpulse`). If it says the sound system didn't let the
  recorder in, the game was probably started outside your desktop session
  (over SSH, say); start it from a terminal on the desktop.
- **A character's voice is wrong**: open the Party tab, find them under
  Voices, press **Change the voice**, say how they should sound and press
  **Make the voice again**.
- **Paint this moment ignores the portraits**: the scene painter isn't
  installed. Press **Add the scene painter** on the Art row in Setup.
- **No sound**: press Test the speech server in Settings; the browser may also
  need one click on the page before it will play audio.
- **Port already in use**: something else is on 7860 (the game), 8188
  (ComfyUI), 8880 (voices) or 11434 (Ollama). `uv run partyofone --port 7870`
  moves the game; for the others, stop the other program.
- **Debug view**: run `localStorage.setItem("po1-debug", "1")` in the browser
  console to see failed tool calls in the story log.

---

## For developers

### How it fits together

```
browser UI  <-- newline-delimited JSON events -->  FastAPI server
                                                     |
                             Table (game/dm.py): whose move is it?
                              /            |               \
                 Dungeon Master      companions         rules engine
                 (LLM + tools)     (LLM, persona)     (game/engine.py)
                        \________ tool calls ________/        |
                                                        SRD 5.1 data
```

- `partyofone/rules/`: dice, characters, levelling. No AI involved.
- `partyofone/game/engine.py`: the referee. Checks, saves, attacks, damage,
  conditions, spells, initiative, rests.
- `partyofone/game/tools.py`: the 19 tools the DM model may call.
- `partyofone/game/art.py`: decides what needs painting and hands the GPU back
  and forth. `partyofone/media/`: the ComfyUI and speech clients, voice casting.
- `partyofone/game/places.py`: the record of places (what happened where),
  filled in by the engine as you play and rebuilt from the story log for
  adventures saved by older versions.
- `partyofone/media/scene.py`: the scene painter's workflow, built for any
  number of reference pictures.
- `partyofone/media/capture.py`: recording what's playing on the computer,
  for a voice sample.
- `partyofone/game/voicing.py`: premium voices. Who sounds like what, kept
  voice samples, and recording a turn's lines.
- `partyofone/services/placement.py`: checks where Ollama loaded the model,
  makes the model and the painter take turns cleanly, and moves the model back
  onto the graphics card.
- `partyofone/services/`: Setup. Detects the graphics card, installs ComfyUI
  and the voice engine into the data folder, pulls the model through Ollama,
  and starts and stops those programs with the game. `kokoro_server.py` is the
  small speech server it runs.
- `partyofone/game/prompts.py`: everything the models are told.
- `partyofone/game/dm.py`: runs a turn; keeps a fight moving until it is your
  go; folds old events into a running summary when the context fills.
- `partyofone/game/create.py`: new campaign, companions, world generation.
- `partyofone/llm/client.py`: streaming client; hides `<think>` blocks and
  repairs sloppy tool-call JSON. `llm/mock.py` is the demo narrator.
- `partyofone/server/app.py`: the HTTP API. `partyofone/web/`: the UI, plain
  JavaScript modules with no build step and no CDN.
- `partyofone/game/direction.py`: what the player chose in the Audio and Visual
  tabs. `partyofone/oplog.py`: the record behind the Logs page.
- Saves are one JSON file per campaign in `~/.local/share/partyofone/campaigns/`.
  Settings live in `~/.config/partyofone/settings.json`.

### Running the tests

```sh
uv run --extra dev pytest
```

124 tests cover the rules engine (every class and ancestry from level 1 to 20,
combat, spells, map positions), the model client (streaming, tool calls,
reasoning models), world generation and full Dungeon Master turns, painting
and the hand-off of the graphics card, voices, sound and music, whispers, the
logs, Setup, and the HTTP API. They need no model and no graphics card: model
servers, ComfyUI and the voice engines are played by stand-ins that speak the
same protocols.

### What has been tested

The game was built in a sandbox with no graphics card, so much of it has only
met stand-ins. This is where each part stands.

**Used on one real machine** (CachyOS, Radeon RX 7900 XTX, Qwen 3.6 27B on
Ollama):

- Playing with a real model, world generation and painted portraits work.
- Reasoning models: world notes first came back empty because the model spent
  its whole reply thinking. Fixed in v0.12.1.
- Premium voices worked but took two to three minutes for a sentence or two.
  v0.13 reworked them for speed; the new timings have not been reported yet.
- Composed music ran out of video memory at its last step. v0.14.1 decodes in
  small pieces instead; that fix has not been confirmed on the card yet.

**Run for real, without a graphics card:** the quick voices, speech-to-text
(with a recorded voice standing in for a person at a microphone), recording
what's playing on the computer (PulseAudio and PipeWire), and the whole
interface in Chrome at desktop and phone sizes.

**Only tried against stand-ins:** NVIDIA cards, recorded ambience, how well a
real model follows a whisper, and most of the "Running now" rows in Logs.

**Measured but not judged by ear:** the built-in sound. Every place, weather,
mood and effect was rendered and checked for silence, clipping and loudness.

If something fails on your machine, please open an issue with your graphics
card, the model, and the lines from the Logs page.

### Known limits

- The map has no walls and does not enforce movement speed, so cover and
  difficult terrain are the Dungeon Master's call.
- One SRD subclass per class, chosen automatically. Feats and multiclassing
  are not offered.
- Spell effects beyond damage, healing and saves are adjudicated by the
  Dungeon Master from the spell's text.
- Place names are matched exactly (ignoring case, punctuation and a leading
  "the"), so a place the Dungeon Master renames shows up as a new one.
- Without the scene painter, paintings of the party are made from descriptions,
  so faces can differ from the portraits. With it, expect likeness to drift
  with four or five people in one picture.
- How well a model runs the table varies. The game advances a stuck turn,
  closes a fight when the last enemy drops, and hands tool errors back to the
  model; Undo, Resend, Skip this turn and End combat cover the rest. The
  prompts are in `partyofone/game/prompts.py`.

### Roadmap

Smarter maps (walls, fog of war, areas of effect), more rules depth
(subclasses, feats, multiclassing, the 2024 rules as an option), and art
prompts written by the Dungeon Master's model.
