# Party of One

**A tabletop RPG table for one player, run by AI on your own computer.** An AI
Dungeon Master tells the story, AI companions play beside you, and a real rules
engine rolls every die. No group to schedule, no accounts, and no internet once
it's installed.

![The table: the story in the middle, the party on the left, the character sheet on the right, and a whisper to the Dungeon Master ready to send](docs/screenshots/whisper.png)

## What you get

- **A Dungeon Master who can't fudge the dice.** The model tells the story. The
  rules engine decides every roll, hit point and spell slot, using the 5e SRD
  5.1 (2014) rules.
- **Any adventure you like.** Describe one, or pick "Surprise me completely" and
  get a setting, a villain, a cast with secrets, and an opening scene.
- **Your character and your party.** All 12 SRD classes and 9 ancestries, with up
  to three AI companions who have their own sheets, voices and opinions.
- **Painted as you play.** New places, battle maps, portraits, and the whole
  party in the moment.
- **Voices that fit.** Everyone sounds like who they are, and you can describe or
  record the narrator you want.
- **Sound and music** that follow the place, the weather and the mood, plus a
  full-screen theater mode with subtitles.
- **A world that remembers.** Promises, grudges and places are kept, and the
  adventure can be saved as an illustrated book.
- **You stay in charge.** Whisper to the Dungeon Master to steer him, choose the
  look and sound yourself, and see everything the models do in the logs.

Pictures, voices, music and speech-to-text are each optional.

| | |
| --- | --- |
| ![The character builder with its live sheet](docs/screenshots/character-builder.png) **Character builder** | ![A fight on the grid, with the initiative order](docs/screenshots/combat.png) **Combat** |
| ![The Audio tab beside the story](docs/screenshots/audio-tab.png) **Audio tab** | ![The Logs page](docs/screenshots/logs.png) **Logs** |

<sub>Taken with the built-in demo narrator and painting switched off, so
portraits and maps are the plain ones.</sub>

## Quick start

```sh
git clone https://github.com/d3isui/party-of-one
cd party-of-one
./start.sh
```

The game opens in your browser. Press **Install everything** on the Setup
screen, wait for the downloads, and start an adventure.

Just want a look? With [uv](https://docs.astral.sh/uv/) installed,
`uv run partyofone --demo` opens the table with a scripted narrator. No model
or graphics card needed.

## What you need

| | |
| --- | --- |
| **System** | Linux. On Arch and CachyOS the script installs what's missing; on other distributions it tells you what to install. |
| **Graphics card** | Built for 24 GB of video memory. Setup picks a smaller model for smaller cards, but nobody has tried one yet. |
| **Disk** | About 50 GB for the model, painter and quick voices on a 24 GB card. The optional extras add more. |

You can bring your own model: any OpenAI-compatible server that supports tool
calling works, including Ollama, llama.cpp, KoboldCpp and LM Studio.

## Where it stands

Version 0.15.0, and early. It has been played on one real machine (CachyOS with
a Radeon RX 7900 XTX); other setups, NVIDIA cards included, are untried. The
guide lists [what has been tested](GUIDE.md#what-has-been-tested) and the
[known limits](GUIDE.md#known-limits). Bug reports are welcome.

## Learn more

- **[The guide](GUIDE.md)** covers installing, playing, choosing a model,
  voices, music and everything else.
- **[Troubleshooting](GUIDE.md#troubleshooting)** if something isn't working.
- **[For developers](GUIDE.md#for-developers)**: how it fits together, and the
  tests.

## Licence

The code is [MIT](LICENSE). The rules are from the System Reference Document
5.1 (CC BY 4.0), by way of [Open5e](https://open5e.com). Credits for the rules,
fonts and models are in [NOTICE.md](NOTICE.md).

Not affiliated with or endorsed by Wizards of the Coast.
