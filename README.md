# Party of One

A full tabletop RPG table for one player, running on your own machine: an AI
Dungeon Master, AI companions who play their own characters, and a rules engine
that rolls every die and tracks every hit point. Rules and content are the 5e
System Reference Document 5.1 (the 2014 rules), sourced from Open5e.

![The table: the story in the middle, the party on the left, the character sheet on the right, and a whisper to the Dungeon Master ready to send](docs/screenshots/whisper.png)

| | |
| --- | --- |
| ![The character builder with its live sheet](docs/screenshots/character-builder.png) **Character builder**, with a live sheet | ![A fight on the grid, with the initiative order](docs/screenshots/combat.png) **Combat** on a grid, run by the rules engine |
| ![The Audio tab beside the story](docs/screenshots/audio-tab.png) **Audio tab**: steer the ambience and music | ![The Logs page](docs/screenshots/logs.png) **Logs**: what is running under the hood |

These were taken with the built-in demo narrator and painting switched off, so
the portraits and maps are the plain ones you see before the painter is set up.

## What works today (v0.15.0)

- **AI Dungeon Master** over any OpenAI-compatible local server (Ollama,
  llama.cpp, KoboldCpp, LM Studio). The model narrates; it cannot decide a
  roll. Every check, save, attack, spell slot and hit point goes through the
  engine via tool calls, and the result is shown to you as a dice slip.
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
  character** now makes a whole person (looks, manner, past, voice, an ideal,
  a bond, a flaw), at once from the game's own tables and then, when a model is
  connected, rewritten by it. **Write this for me** writes the rest around
  whatever you have typed yourself.
- **AI companions** (0 to 3). Each has a full sheet and a persona. They take
  their own turns in combat and chip in outside it.
- **Combat**: initiative, turn order, attacks with advantage and disadvantage
  from conditions, criticals, resistances, concentration checks, death saves,
  reinforcements, experience.
- **Hands-on controls**, Roll20 style: click any skill or save on your sheet to
  roll it, tick spell slots, edit hit points and conditions, roll loose dice,
  end or skip turns, undo the last turn, or **Resend** your last message for a
  fresh answer (also on the message itself; Up-arrow recalls it for editing).
- **Journal** of quests, clues and people met; **rules lookup** across 325
  creatures, 319 spells, 499 magic items and the SRD rules text.
- **Locations**: every place you visit is kept, with its painting, its
  description and what happened there (who you met, fights and how they ended,
  quests, finds, rests, deaths, and the Dungeon Master's one-line recap when
  you move on). Going back to a place brings its picture and history back.
- **Battle map**: a grid with a token for everyone in the fight. Drag tokens to
  move them (a ruler shows the distance). Melee attackers close in on their own,
  and range affects the roll.
- **One-command setup.** `./start.sh` installs the few system programs the
  game needs, and the in-game **Setup** screen downloads and runs the rest for
  you: the Dungeon Master's model, the painter and the voices. No Docker, no
  manual servers.
- **Generated art**: a painting of each new place, a top-down battle map when a
  fight starts, and portraits for your party, the NPCs you meet and the
  creatures you fight. The **Party** tab shows every portrait full size and
  can paint the whole party together in the current scene, either as the
  moment stands or from a line you type ("sharing stew by the fire").
- **GPU watch**: the game checks where Ollama actually loaded the model, shows
  it in the top bar ("on GPU" / "on CPU"), moves the model back onto the
  graphics card if it has slipped onto the processor, and tells you why when
  it can't.
- **Paint this moment**: one button above the story paints what is happening
  now: the place, your party, the people with them and, in a fight, the
  creatures. With the scene painter installed (FLUX.2 klein, an optional 4 GB
  extra) it works from the portraits and the place's own painting, so everyone
  looks like themselves.
- **Voices**, two engines. *Quick* (Kokoro, on the processor) reads as the text
  arrives and gives each character the closest of 54 ready-made voices.
  *Premium* (Qwen3-TTS, on the graphics card, an optional extra) invents a
  voice for each character from their description, so a frail old woman sounds
  like one, and keeps it. If a voice isn't right, you can rewrite its
  description in the Party tab and have it made again. The narrator's voice can be described in words, or
  taken from a sample: your microphone, whatever is playing on the computer,
  or an audio file.
- **Sound**: ambience for the place you are in (tavern, forest, cave, sea and
  nine more, with rain, storm, wind or snow over them, and a night version),
  music for the mood, and effects for the dice. A fight brings war drums and
  the mood returns when it ends. It is all made by the game in the browser, so
  there is nothing to download, and files of your own play instead when you
  add some.
- **Theater mode**: the scene's painting fills the screen and drifts slowly,
  and the story runs as subtitles: in time with the voice when voices are on,
  at a reading pace when they are off. You can keep playing from inside it.
- **"Previously..."**: come back to an adventure after twenty minutes or more
  away and it opens with a short retelling, read aloud if voices are on. It is
  built only from what the game recorded (places and what happened there, the
  journal, who you met), and the Dungeon Master's model puts it into a
  storyteller's words. **The story so far** in the Journal tells it on demand.
- **Party talk**: your companions talk to each other, by name, in their own
  voices: after a rest, sometimes on arriving somewhere new, and whenever you
  press **Party talk** under the story. The table's chattiness setting decides
  how often they start on their own.
- **People who remember**: when you promise someone something, do them a
  favor, wrong them or owe them, the Dungeon Master records it against that
  person ("Old Marta will remember that."). It is handed back to the Dungeon
  Master every turn, so they act on it, and a promise is marked kept or broken
  when it comes due. The Journal has a **People** list: each person's
  attitude, and what stands between you.
- **The chronicle**: the adventure as an illustrated book. Chapters follow
  the places you went, each opening with its painting; the story is the
  narration with what you and your companions said; paintings of the party sit
  where they were made; the dice are left out. The company, the people met
  and the journal are at the back. **Open the chronicle** (Journal tab) shows
  it in a new tab, where the browser's Print makes a PDF; **Save it as one
  file** downloads it with the pictures inside.
- **Time and weather** (an option, on by default): the game keeps the clock
  and the sky. Ten minutes pass for each thing you do outside a fight, an hour
  for a short rest, eight for a long one, and as long as the Dungeon Master
  says a journey takes; the weather turns every few hours. Darkness, rain, fog
  and wind are told to the Dungeon Master with their rules, one long rest a
  day is the limit, and night and weather reach the sound and the paintings.
  The side panel shows the day and hour. Switch it off under **At the table**
  in Settings and the Dungeon Master says what time it is, as before.
- **Speaking your turn** (an optional extra): press **Speak**, say what you
  do, press **Done**, and your words are written into the box, ready to fix or
  send. It works in the theater too. Whisper does the listening on the
  processor, on this computer; the recording is never kept. Install it from
  Setup; switch it off and on in Settings.
- **Audio and Visual tabs** at the table: what the game chose for the sound
  and the pictures and why, with volumes, switches, and your own choice or
  words in place of any of it, for one place or the whole adventure. Everything
  starts on automatic, and one button hands it all back.
- **Whisper to the Dungeon Master**: a word in his ear, out of character
  ("have us roll initiative, they drew their weapons", "have Mira say this to
  my character"). He acts on it; nobody in the story hears it.
- **Logs**, beside Settings: what is running and on what, every request to a
  model with what was sent and what came back, each hand-off of the graphics
  card, each tool the Dungeon Master used, and the helpers' own log files.
- **Demo narrator**: a scripted stand-in so you can try all of the above before
  installing a model.
- Fully offline once a model is installed. No accounts, no telemetry, fonts and
  rules bundled.

## Quick start on CachyOS (or any Arch-based system)

```sh
git clone https://github.com/d3isui/party-of-one
cd party-of-one
./start.sh          # or: sh start.sh
```

That is the whole install. What happens:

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
want them. If you installed art with an earlier version, the Art row shows
**Add the scene painter**.

From then on, `./start.sh` opens the table and the game starts whatever it
installed, and stops it again when you close the game (Ctrl+C in the terminal).

Good to know:

- Setup carries on if you leave the page, as long as the game stays open. If a
  download is interrupted, press Install again and it resumes.
- You can install the parts one at a time, and play as soon as the Dungeon
  Master is ready.
- Everything Setup installs lives under `~/.local/share/partyofone/services`
  (Ollama keeps its models in `~/.ollama`). Delete that folder to remove the
  painter and the voices; `ollama rm partyofone-dm` and `ollama rm <model>`
  remove the language model.
- If you already run your own Ollama, ComfyUI or speech server, Setup notices
  and uses it instead of downloading a second copy. Addresses for your own
  servers are in **Settings**.
- From a terminal: `uv run partyofone setup` does the same installs without the
  browser (`--only voices,dm,art`, `--model gemma4:26b`), and
  `uv run partyofone doctor` says what is installed and running.
- To look around before installing anything: `./start.sh --demo`.
- Coming from v0.2: unpack the new folder anywhere and run `./start.sh`. Your
  campaigns and settings are kept, and Setup uses the Ollama model you already
  have. Open **Setup** from the top bar to add the painter and the voices.
- The game listens on this computer only (`127.0.0.1`). Setup's install and
  start buttons work only from a browser on the same machine.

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

### Why the game makes its own copy of the model

Ollama's default context window depends on how much VRAM it detects and can be
as small as 4,096 tokens, which is too little: the Dungeon Master's prompt
(rules, campaign notes, party sheets, recent story) needs about 12,000. Setup
therefore creates `partyofone-dm`, a copy of your model (no extra disk space)
with a 16,384-token window, and the game uses that. When the game starts Ollama
itself it also sets `OLLAMA_CONTEXT_LENGTH=16384`. If you raise **Prompt
budget** in Settings, keep about 2,000 tokens between it and the window.

## Models for a 24 GB Radeon RX 7900 XTX

Picks from what was current in late December 2026. Model names move fast; check
`ollama list` and the Ollama library before relying on a tag.

| Job | Pick | Notes |
| --- | --- | --- |
| Dungeon Master | `qwen3.8:27b` (Setup's default on 24 GB) | Apache 2.0, about 18 GB, dependable tool calling. |
| Prose-first alternative | `gemma4:26b` | Mixture-of-experts, 16 to 19 GB, quick. `gemma4:31b` writes a little better but leaves almost no room for context on 24 GB. |
| Companions | leave blank | A second language model would evict the first on every turn. |
| Art and maps | Z-Image Turbo in ComfyUI | Apache 2.0. About 19 GB with its text encoder, so it takes turns with the DM (see below). |
| Voices | Kokoro-82M via kokoro-onnx | Runs on the CPU. Never competes for the GPU. |

**Is Qwen weak at roleplay?** Partly fair. Late-2026 write-ups tend to give
Gemma 4 the edge on prose polish and Qwen the edge on following instructions
over a long context; hands-on writing tests go both ways, and reviewers
disagree about which is better at tool calling. A Dungeon Master needs both
halves: it has to obey the tool-calling rules every turn and write well. A Qwen
is the starting point here, and `gemma4:26b` is the first thing to try if the
narration feels flat. It also answers without a thinking step, which matters
when the model speaks every turn. Switching is one field on the Setup screen: type the other model's name,
press **Switch model**, play the same opening with each, and keep the one whose
table you enjoy. Community roleplay
fine-tunes are worth a try too, provided they kept tool calling. None of these
models has been run against this game yet (see Testing and honest status).

The model must support **tool calling**. Without it the Dungeon Master cannot
roll dice, and the connection test will tell you so.

### Reasoning ("thinking") models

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

Other servers work the same way: point **Server address** at
`http://127.0.0.1:8080/v1` (llama.cpp; older builds need `--jinja` for tool
calls), `:5001/v1` (KoboldCpp) or `:1234/v1` (LM Studio).

## Art, maps and voices

Setup installs and switches on both. You can turn either off in **Settings**,
and the game plays fine without them.

### Three models, one GPU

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

Painting is capped at four pictures per turn and only happens for things that
have no picture yet, so it mostly occurs at scene changes. To paint only on
request, untick "Paint new places, faces and maps without being asked".
Unloading works with Ollama. With other model servers either leave enough VRAM
free for both, or use a smaller DM model.

The quick voices (Kokoro) run on the CPU, so they need no juggling. Premium
voices do need the card, so they join the painter's side: after the Dungeon
Master's turn the model steps off the card, any painting is done, the voice
engine records the turn's lines and gives the card back, and your next message
loads the model again. That makes two sets taking turns (the model on one
side, painter and voices on the other), and it is why premium narration starts
some seconds after the text rather than with it.

### The painter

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

### The voices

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

#### How long it takes, and what the game does about it

Qwen3-TTS, as its authors ship it, makes speech at about the speed the speech
plays, or slower, even on fast cards. Since v0.13 the game works around that:

- **Sentences side by side.** A turn's lines are cut into sentences and made
  in one batch, which takes about as long as the longest sentence, not the sum
  of them all. Long turns go a batch (eight sentences) at a time, in reading
  order, so the first lines play while the rest are made. If a batch fails,
  its sentences are made one after another, as before. **Record a turn's
  sentences side by side** in Settings switches this off if voices ever come
  out garbled.
- **Both models at once.** While the Dungeon Master is off the card there is
  room for the model that invents voices and the one that speaks in them, so a
  turn with a new voice no longer loads one, drops it and loads the other.
  New voices in a turn are invented together, from a five-second sample
  sentence (it was nine).
- **A limit on every line.** Each batch may run to about twice the length its
  text needs. Before, a line that failed to end could run to 164 seconds of
  sound.
- **The Dungeon Master comes straight back.** The moment the voices let go of
  the card, the model is loaded again, while you listen, not when you next
  speak.
- **AMD cards.** The voice engine is started with `MIOPEN_FIND_MODE=FAST`. On
  Radeon cards the convolution library otherwise tunes itself for each new
  input size, and every line of speech is a new size. Set the variable
  yourself before starting the game to override it.
- **Processor or card.** If the engine's PyTorch can't see the graphics card
  it runs on the processor, minutes to a line, and used to say nothing. Now
  the game tells you, Setup shows it, and **Repair** on the Premium voices row
  reinstalls the right PyTorch build. (**Check the graphics card** on that row
  does the check without waiting for a recording.)
- **Where the time went.** After every recording the game notes how long each
  part took: clearing the card, waking the engine, loading models, new voices,
  speaking. The last one is shown under Voices in Settings and on the "Voices
  on" button's tooltip, and all of them are in `logs/voices-timing.log`.

None of this has been run on a real card (see Testing and honest status). The
timing line is there so that the next slow recording says where it was slow.

Kept voices are in `~/.local/share/partyofone/voice-profiles/` as a `.wav`
sample and a `.json` note each, with the voice before each one in `previous/`.

## Sound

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
  block on these cards and fails, however short the piece of music; see the
  second report under Testing and honest status. Recorded ambience is decoded
  the same way.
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

## How it fits together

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
- Saves are one JSON file per campaign in `~/.local/share/partyofone/campaigns/`.
  Settings live in `~/.config/partyofone/settings.json`.

## Rules content and licences

The bundled data is the **System Reference Document 5.1** under CC BY 4.0,
converted from Open5e's structured copy. See `NOTICE.md` for the attribution.
The program code is MIT (change `LICENSE` if you prefer something else).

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

Not supported yet, listed because you asked what else is out there:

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

## Roadmap

Smarter maps (walls, fog of war, areas of effect), more rules depth
(subclasses, feats, multiclassing, the 2024 rules as an option), and art
prompts written by the Dungeon Master's model.

## Testing and honest status

```sh
uv run --extra dev pytest
```

124 tests cover the dice, every class and ancestry from level 1 to 20, the
engine's combat and spell rules, map positions, the model client's streaming
and tool-call parsing (against a scripted OpenAI-compatible server in both
llama.cpp and Ollama wire styles), reasoning models (thinking sent in its own
field, in tags or with only a closing tag; a model that thinks its whole reply
away; one that ignores the request not to; notes that end up in the thinking), world generation, a full Dungeon Master
turn, the art pipeline and GPU hand-off, where the model is loaded and moving
it back to the graphics card, voice casting and caching, the record of
places, paintings of the party and of the moment (with and without portrait
references), premium voices (voices made from descriptions, a voice remade
from the player's own words and the step back to the one before, the narrator's
sample and the passage read for it, recording what's playing on the computer,
recording a turn, the hand-off), the soundscape (which place sound, weather,
time and mood a scene gets, and the folder for your own files), composed music
(which piece a scene calls for, the workflow sent, the library, what happens
when the composer can't work), the Audio and Visual tabs (what the game chose
and why, choices for a place and for an adventure, words for the composer, the
recorder and the painter, the picture before, one switch at a time), whispers (what the Dungeon Master is sent, that he
acts on it with his tools, and that companions, summaries and the chronicle never see one or its answer), the log of what the game
does (what is kept, the detail of a model request, that keys stay out of it, the files it will and won't show), speaking your turn (the listening server, what
is kept from the model's archive, installing it, the page's requests), Setup (installing, starting, stopping,
resuming downloads, failure messages), and the HTTP API. The UI, including
first-run Setup, Locations, the Party tab, Resend, the GPU notice, dragging
tokens and audio playback, was driven end to end in headless Chrome.

**What has been run for real:** the voice engine. In the build sandbox, Setup
created its environment, installed kokoro-onnx, downloaded the Kokoro model,
started the speech server and produced spoken narration at the table, on two
CPU cores. Setup's `git clone`, `uv venv` and `uv pip install` steps also ran
for real, against stand-in repositories and packages.

**Also run for real: speaking your turn.** In the build sandbox, the Install
button in Setup created the environment, installed sherpa-onnx from PyPI,
downloaded Whisper small.en from GitHub, unpacked it and started the engine
(90 seconds in all). Then, in real Chrome, with a recording of the game's own
Kokoro voice standing in for the microphone, "I cast fire bolt at the nearest
goblin, then I move behind the pillar" was written into the box word for word
in about a second, sent, and answered; the same worked with sending straight
away, in Settings' "Try the microphone", and in the theater. What that leaves
untested is a person at a real microphone in a real room.

**First report from real hardware (v0.12.1).** Qwen 3.6 27B on Ollama, on the
7900 XTX: the model loaded on the graphics card and the game ran, but the world
notes came back empty ("no JSON object found") because the model spent the
whole reply thinking. Nothing here had ever met a thinking model on a real
server. The handling described under Reasoning models is the fix; it was
written from Ollama's documentation and other projects' bug reports, and tested
against a stand-in that behaves the way those describe, not against Ollama
itself.

**Second report from real hardware (v0.14.1).** Composing music on the 7900
XTX failed at the last step: "VAEDecodeAudio: CUDA out of memory. Tried to
allocate 12.25 GiB", with the Dungeon Master's model already off the card. The
cause, read from ComfyUI's and the decoder's source: on newer Radeon cards
ComfyUI switches the card's convolution library off, PyTorch's own convolution
then lays out a working buffer as large as the layer's input times its kernel,
and for the decoder's last layer that is 12.25 GiB for every five seconds it
decodes (the arithmetic matches the message to the hundredth). ComfyUI's
answer to running out of memory, decoding in pieces, uses pieces larger than
the decoder's own five seconds, so nothing changes. The game now asks for
pieces of about two and a half seconds (6 GiB), then one and a quarter (3 GiB)
if that fails, keeping the same seed so only the decoding is repeated. Tested
against a stand-in ComfyUI that runs out of memory by the same arithmetic; not
yet on the card itself.

**Speed of premium voices (v0.13): reasoned, not measured.** A report from the
7900 XTX said a sentence or two took two to three minutes. Qwen3-TTS has still
never run here, so the cause was worked out from its source code and from
published timings, and the changes (batches, both models loaded, a length
limit, the AMD setting, the processor check) were tested against a stand-in
library that takes lists the way the real one does. Whether they bring the
time down, and by how much, is for the timing line to say.

**The knocking in the tavern (v0.13): measured, not heard.** The old crowd
murmur and the new one were rendered in Chrome, 40 seconds each, three times.
Sharp low starts fell from about three a second to none in a town, and the
share of time the sound was a pitched buzz from 13% to 0% (8% to 1% in a
tavern, where the fire covers more of it), at the same loudness.

**Whispers and Logs** were tried in Chrome against the demo narrator and
against a stand-in model server that speaks Ollama's protocol: the whisper
reached the model marked as out of character, the model's tool call started
the fight, a bracketed answer was set apart and kept from the voices, and the
Logs page showed the request, the reply and the card's state as they
happened. No real model has been whispered to here, so how faithfully yours
follows one, and whether it keeps quiet about it, is for you to find out. The
"Running now" rows for a real graphics card, ComfyUI and the voice engines
have only been seen against stand-ins.

**What has not:** the sandbox had no graphics card and could not reach
Ollama's library or Hugging Face. So the game has never been run against a
real language model or a real ComfyUI, and these Setup steps were exercised
only against stand-ins that speak the same protocols: the `ollama` program
(pull, create, chat), the real ComfyUI code, the real PyTorch ROCm wheels and
the real Z-Image Turbo downloads. The addresses and commands for those come
from each project's own instructions, and Setup reads the PyTorch index from
ComfyUI's README so it stays current, but the first real run on an AMD card is
yours. If a step fails, Setup shows the failing command's last lines under
"What it's doing"; that text is what to send when reporting it.

Sound was checked in a way worth spelling out, because nobody here can listen
to it. Every place, weather, mood and effect was rendered in real Chrome and
measured: none is silent, none clips, and their loudness was evened up from
those measurements. Spectrograms of sample scenes show what was intended
(a pulse under the battle music, events where the effects fall). In a browser
walkthrough the sound started on a click, followed the scene, turned to battle
music for a fight and back, played effects for the dice, stopped with the
Sound button and picked up files from the sounds folder. Whether it is
pleasant to listen to is a judgment only ears can make, and it has not been
made.

Theater mode was walked through in a browser (opening, pacing, typing a turn
from inside, slips, leaving, and subtitles following a voice), with a stand-in
painter's pictures and a stand-in voice, at desktop and phone widths.

Composed music has not been heard either, and here the model itself is the
unknown: ACE Music v1 Flash has never run in this workspace. What was checked:
the workflow's nodes and inputs against ComfyUI's current source and its own
template for the model; and, against a stand-in ComfyUI in a real browser,
that composing starts after a turn, the piece takes over from the built-in
band, a fight uses its own piece, a message from the player stops the composer
and the turn goes through, and the library shows in Settings. How long a piece
takes on a 7900 XTX, whether ROCm runs the model's nodes at all, and how good
the music is are for your machine to say.

Recording what's playing is the exception among the new pieces: it was run
for real, here, against PulseAudio 16.1 and PipeWire 1.0.5 with a virtual
speaker, through both recorders and through the page in a browser. What it has
not met is your machine: CachyOS ships a newer PipeWire, and a real sound card.

The two pieces before it are not in that position. The scene painter's workflow was checked node by
node against ComfyUI's current source and its own template, and the premium
voice server was written against the real `qwen-tts` package's functions, but
neither model has run: FLUX.2 klein has not painted a picture here and
Qwen3-TTS has not spoken a word, least of all on an AMD card. How long a
recording pass takes on a 7900 XTX, and how good a designed voice sounds, are
things only your machine can say.

The GPU watch is in the same position: it reads Ollama's `/api/ps` and
ComfyUI's `/system_stats`, and was tested against stand-ins that report a model
on the processor or a painter holding memory, not against a real card.

The prompts (story and image) are also untuned, and the bundled ComfyUI
workflow, although copied node for node from ComfyUI's template, has not
rendered a picture yet. Expect to adjust `game/prompts.py` once you see how
your model behaves: whether it calls `next_turn` reliably, how long its
narration runs, how often companions should speak. The table has guards for
the common failures (it advances a stuck turn itself, closes a fight when the
last enemy drops, and feeds tool errors back to the model), and Undo, Retry,
Skip this turn and End combat are there for the rest.

Without the scene painter, paintings of the party and of the moment are made
from each character's description, not from their portraits, so faces can
differ. With it, likeness depends on the model; expect it to drift with four
or five references in one picture. Place names
are matched exactly (ignoring case, punctuation and a leading "the"), so if the
Dungeon Master renames a place it shows up as a new one.

Known simplifications: the map has no walls and does not enforce movement
speed, so cover and difficult terrain are the DM's call; one SRD subclass per
class, chosen automatically; feats are not offered (the SRD has one); spell
effects beyond damage, healing and saves are adjudicated by the DM from the
spell text the engine hands it. Setup manages its helpers on Linux only.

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
  fixed in v0.14.1 for Radeon cards (see Composed music). If it still happens,
  the message now says whether even the smallest pieces failed, in which case
  something else is holding the card: close it, or stop Premium voices in
  Setup, and try again.
- **"The model's world notes couldn't be used"**: the message now says why.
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
  model that Setup makes, or see "Why the game makes its own copy" above.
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
- **A knocking or tapping in the background sound**: v0.13 rebuilt the crowd
  murmur of taverns and towns, which was the likeliest source. If it is still
  there, note the place and whether generated ambience is installed (a
  recorded loop with a fault can be deleted under Sound in Settings).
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

Not affiliated with or endorsed by Wizards of the Coast.
