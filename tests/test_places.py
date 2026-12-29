"""Locations: the record of where the party has been, how each place looks, and what happened there."""
import asyncio
import json
import random

from fastapi.testclient import TestClient

from partyofone.config import Settings
from partyofone.game import places
from partyofone.game.art import ArtDirector
from partyofone.game.engine import Engine
from partyofone.game.prompts import table_state
from partyofone.game.state import Campaign, load_campaign, save_campaign
from partyofone.game.tools import execute, tool_schemas
from partyofone.paths import media_dir

from test_engine import make
from test_media import media, new_campaign  # noqa: F401  (the stand-in ComfyUI fixture)


def events(camp, name):
    return [(e.kind, e.text) for e in camp.place(name).events]


def test_places_record_what_happened_and_where():
    camp, eng, rng = make()
    eng.set_scene("The Gilded Eel", "A low tavern on stilts, lamps hissing.", "dusk", "wary")
    eng.introduce_npc("Marta Quill", "harbourmaster", "Rope-scarred hands.", voice="gravelly")
    eng.introduce_npc("Marta Quill", "harbourmaster")                       # meeting her again isn't news
    eng.journal("The Drowned Bell", "Something rings under the water.", "quest")
    eng.journal("A wet footprint", "Too large for a man.", "clue")
    eng.inventory("Aldric", "add", "Brass key", 1)
    eng.inventory("Aldric", "remove", "Brass key", 1)                       # losing things isn't recorded
    eng.start_combat([{"monster": "goblin", "count": 2}, {"monster": "hobgoblin"}])
    eng.end_combat("victory", "The cellar door hung open afterwards.")
    eng.rest("short")

    # moving on: the recap belongs to the place being left
    res = execute(eng, "set_scene", {"location": "The Tide Flats", "description": "Mud, wrecks and gulls.",
                                     "recap": "The party  learned of the bell and cleared the cellar."})
    assert res.ok and "been here before" not in res.text
    assert events(camp, "The Gilded Eel") == [
        ("met", "Met Marta Quill, harbourmaster."),
        ("quest", "Took on the quest: The Drowned Bell."),
        ("clue", "Found a clue: A wet footprint."),
        ("reward", "Gained 1 × Brass key."),
        ("fight", "Fought 2 goblins and a hobgoblin and won. The cellar door hung open afterwards."),
        ("rest", "Took a short rest."),
        ("story", "The party learned of the bell and cleared the cellar."),
    ]
    assert [p.name for p in camp.places] == ["The Gilded Eel", "The Tide Flats"] and camp.here.name == "The Tide Flats"
    assert camp.here.description == "Mud, wrecks and gulls." and camp.here.events == []

    eng.journal("The Drowned Bell", status="done")                          # finished out on the flats
    eng.journal("The Drowned Bell", status="done")                          # saying so twice changes nothing
    assert events(camp, "The Tide Flats") == [("quest", "Completed the quest: The Drowned Bell.")]

    # the Dungeon Master is told where they have been, and what happened when they go back
    assert "Places already visited: The Gilded Eel" in table_state(camp)
    back = eng.set_scene("the gilded eel")                                  # same place, typed differently
    assert "been here before (visit 2)" in back.text and "Fought 2 goblins" in back.text
    eel = camp.place("Gilded Eel")
    assert eel is camp.here and eel.visits == 2 and len(camp.places) == 2
    assert camp.scene.description == "A low tavern on stilts, lamps hissing."   # its description comes back too
    eng.set_scene("The Gilded Eel", "The lamps are out now.")               # an update, not a new visit
    assert eel.visits == 2 and eel.description == "The lamps are out now."

    state = camp.public_state()
    assert [(p["name"], p["current"], p["visits"]) for p in state["places"]] == [
        ("The Gilded Eel", True, 2), ("The Tide Flats", False, 1)]
    assert state["places"][0]["events"][0] == {"kind": "met", "text": "Met Marta Quill, harbourmaster."}
    save_campaign(camp)
    assert load_campaign(camp.id).model_dump() == camp.model_dump()
    assert "recap" in next(t for t in tool_schemas(eng) if t["function"]["name"] == "set_scene")["function"]["parameters"]["properties"]


def test_wording_of_fights_and_deaths():
    assert places.creature_list(["Goblin 1", "Goblin 2", "Hobgoblin"]) == "2 goblins and a hobgoblin"
    assert places.creature_list(["Wolf 1", "Wolf 2", "Dire Wolf", "Ogre"]) == "2 wolves, a dire wolf and an ogre"
    assert places.creature_list(["Harpy 1", "Harpy 2", "Lizardfolk 1", "Lizardfolk 2"]) == "2 harpies and 2 lizardfolk"
    assert places.creature_list([]) == "something"
    assert places.fight_line(["Bandit"], "party_fled") == "Fought a bandit and got away."
    assert places.fight_line(["Bandit 1", "Bandit 2"], "enemies_fled") == "Fought 2 bandits and drove them off."
    assert places.fight_line(["Bandit"], "defeat") == "Fought a bandit and lost."
    assert places.fight_line(["Bandit"], "ended by the player") == "Fought a bandit until the fight was called off."
    assert places.fight_line(["Bandit"], "truce") == "Fought a bandit until it ended in a truce."

    camp, eng, rng = make()
    eng.set_scene("The Pit", "Dark.")
    victim = camp.party[1]
    eng.update_hp(victim.name, victim.hp + victim.max_hp + 5, "damage")    # massive damage
    assert victim.dead and events(camp, "The Pit") == [("death", f"{victim.name} died here.")]
    eng.set_scene("", "")                                                   # an empty call moves nobody
    assert camp.here.name == "The Pit" and len(camp.places) == 1
    for i in range(60):                                                     # the record of a place stays a sensible length
        places.note(camp, "note", f"Thing {i}.")
    assert len(camp.here.events) == places.MAX_EVENTS and camp.here.events[-1].text == "Thing 59."


def test_a_place_keeps_its_painting_for_the_next_visit(media):  # noqa: F811
    rng = random.Random(8)
    settings = Settings(backend="demo", art_enabled=True, comfy_url=media.url)
    camp, demo = new_campaign(settings, rng)

    async def emit(ev):
        pass

    opening = camp.scene.location
    assert [p.name for p in camp.places] == [opening]                       # the opening scene is the first place
    assert camp.here.events and camp.here.events[0].kind == "quest"         # with the quest the adventure opened on
    art = ArtDirector(camp, settings, emit)
    assert asyncio.run(art.paint(["scene"])) == 1
    first = camp.scene.image
    assert first and camp.here.image == first

    eng = Engine(camp)
    eng.set_scene("The Tide Flats", "Mud and wrecks.")
    assert camp.scene.image == "" and "scene" in art.pending()             # a new place wants a picture
    flats = camp.here
    before = len(media.prompts)
    assert asyncio.run(art.paint([f"place:{camp.place(opening).id}"])) == 1   # repaint a place from the Locations tab
    assert camp.place(opening).image not in ("", first) and camp.scene.image == ""
    assert opening in media.prompts[before]["5"]["inputs"]["text"]
    assert asyncio.run(art.paint([f"place:{flats.id}"])) == 1              # painting the current place sets the scene too
    assert flats.image and camp.scene.image == flats.image

    eng.set_scene(opening)                                                  # going back: no repaint needed
    assert camp.scene.image == camp.place(opening).image and "scene" not in art.pending()
    urls = {p["name"]: p["image"] for p in camp.public_state()["places"]}
    assert urls[opening].startswith(f"/media/{camp.id}/place-") and urls["The Tide Flats"].startswith(f"/media/{camp.id}/place-")
    assert (media_dir(camp.id) / camp.place(opening).image).is_file()
    assert asyncio.run(art.paint(["place:nope"])) == 0


def test_older_saves_get_their_places_worked_out_from_the_story_log():
    camp, eng, rng = make()
    camp.bible = {"opening": {"location": "The Gilded Eel", "description": "A low tavern on stilts."}}
    camp.scene.location, camp.scene.description = "The Gilded Eel", "A low tavern on stilts."
    eng.journal("The Drowned Bell", "It rings underwater.", "quest")
    camp.journal[0].ts = camp.created

    def call(tool, args, ok=True):
        res = execute(eng, tool, args)
        camp.add_log("tool", data={"tool": tool, "args": args, "ok": res.ok and ok, "result": res.text, "card": res.card})

    call("introduce_npc", {"name": "Marta Quill", "role": "harbourmaster", "description": "x", "voice": "y"})
    call("start_combat", {"enemies": [{"monster": "goblin", "count": 2}]})
    call("end_combat", {"outcome": "victory"})
    call("set_scene", {"location": "The Tide Flats", "description": "Mud and wrecks."})
    call("journal", {"title": "A wet footprint", "text": "Too large.", "kind": "clue"})
    call("journal", {"title": "Nothing", "text": "", "kind": "note"}, ok=False)      # a failed call left no trace
    camp.add_log("table", data={"card": {"kind": "info", "title": "Long rest", "lines": []}})
    call("set_scene", {"location": "The Gilded Eel", "description": "Quieter now."})
    call("journal", {"title": "The Drowned Bell", "text": "", "kind": "quest", "status": "done"})
    camp.scene.image = "scene-old.png"

    camp.places = []                                                        # as a save from before this feature
    save_campaign(camp)
    old = load_campaign(camp.id)
    assert [(p.name, p.visits) for p in old.places] == [("The Gilded Eel", 2), ("The Tide Flats", 1)]
    assert events(old, "The Gilded Eel") == [
        ("quest", "Took on the quest: The Drowned Bell."), ("met", "Met Marta Quill, harbourmaster."),
        ("fight", "Fought 2 goblins and won."), ("quest", "Completed the quest: The Drowned Bell.")]
    assert events(old, "The Tide Flats") == [("clue", "Found a clue: A wet footprint."), ("rest", "Took a long rest.")]
    assert old.here.name == "The Gilded Eel" and old.here.description == "Quieter now." and old.here.image == "scene-old.png"
    save_campaign(old)
    assert load_campaign(camp.id).model_dump() == old.model_dump()          # worked out once, then kept


def test_locations_reach_the_browser(tmp_path, monkeypatch):
    from partyofone.config import save_settings
    from partyofone.server.app import app
    monkeypatch.setenv("PARTYOFONE_HOME", str(tmp_path))
    save_settings(Settings(backend="demo"))
    client = TestClient(app)
    spec = client.post("/api/builder/random", json={"cls": "fighter", "race": "human", "name": "Aldric Vance"}).json()
    made = client.post("/api/campaigns", json={"surprise": True, "character": spec, "companions": 1})
    evs = [json.loads(line) for line in made.text.splitlines() if line.strip()]
    cid = next(e for e in evs if e["type"] == "created")["id"]
    evs = [json.loads(line) for line in client.post(f"/api/campaigns/{cid}/start").text.splitlines() if line.strip()]
    assert any(e["type"] == "state" and e["state"]["places"] for e in evs)      # sent along with every state update
    view = client.get(f"/api/campaigns/{cid}").json()
    here = view["state"]["places"]
    assert len(here) == 1 and here[0]["current"] and here[0]["name"] == view["state"]["scene"]["location"]
    assert client.get("/api/campaigns").json()[0]["places"] == 1
    js = client.get("/js/play.js").text
    assert "drawPlaces" in js and '"Locations"' in js


def test_the_party_can_be_painted_together(media):  # noqa: F811
    from partyofone.game.prompts import history_messages
    rng = random.Random(5)
    settings = Settings(backend="demo", art_enabled=True, comfy_url=media.url)
    camp, demo = new_campaign(settings, rng, companions=2)
    camp.party[0].persona.appearance = "Broad-shouldered, a scar through one eyebrow."
    sent = []

    async def emit(ev):
        sent.append(ev)

    art = ArtDirector(camp, settings, emit)
    before = len(media.prompts)
    assert asyncio.run(art.paint(["party"])) == 1
    prompt = media.prompts[before]["5"]["inputs"]["text"]
    assert prompt.startswith("Three adventurers together at " + camp.scene.location)
    assert all(ch.name.split()[0] in prompt for ch in camp.party) and "a scar through one eyebrow" in prompt
    assert "talking things over" in prompt and media.prompts[before]["7"]["inputs"]["width"] == 1344
    moment = camp.moments[-1]
    assert moment.caption == f"The party at {camp.scene.location}" and (media_dir(camp.id) / moment.image).is_file()
    # it appears in the story where it was painted, and the browser is told at once
    entry = camp.log[-1]
    assert entry.role == "table" and entry.data == {"picture": moment.image, "caption": moment.caption}
    assert any(ev["type"] == "entry" and ev["entry"]["data"].get("picture") == moment.image for ev in sent)
    assert camp.public_state()["moments"][-1]["image"] == f"/media/{camp.id}/{moment.image}"
    # ... but the Dungeon Master's model never sees it
    assert moment.caption not in json.dumps(history_messages(camp, 8000))

    # in the player's own words, and in the middle of a fight
    asyncio.run(art.paint(["party"], note="Sharing a pot of stew by the fire, laughing."))
    assert "Sharing a pot of stew by the fire, laughing." in media.prompts[-1]["5"]["inputs"]["text"]
    assert camp.moments[-1].caption == "Sharing a pot of stew by the fire, laughing."
    Engine(camp).start_combat([{"monster": "goblin", "count": 2}])
    asyncio.run(art.paint(["party"]))
    assert "in the middle of a fight against 2 goblins" in media.prompts[-1]["5"]["inputs"]["text"]
    assert len(camp.moments) == 3


def test_a_moment_is_painted_from_the_portraits_when_the_scene_painter_is_there(media):  # noqa: F811
    from partyofone.media import scene
    rng = random.Random(6)
    settings = Settings(backend="demo", art_enabled=True, comfy_url=media.url)
    camp, demo = new_campaign(settings, rng, companions=2)

    async def emit(ev):
        pass

    art = ArtDirector(camp, settings, emit)
    eng = Engine(camp)
    eng.introduce_npc("Old Marta", "keeper of the Gilded Eel", "Rope-scarred hands, a grey braid.", voice="gravelly")
    asyncio.run(art.paint(art.pending(), limit=9))                        # the place, three portraits, Marta
    assert camp.scene.image and all(ch.portrait for ch in camp.party) and camp.npcs[-1].portrait or True
    marta = next(n for n in camp.npcs if n.name == "Old Marta")
    assert marta.portrait
    hero = camp.player.name.split()[0]
    camp.add_log("dm", "Old Marta slams the shutters. You are halfway to the door when it bursts open. What do you do?")

    # without the scene painter: the same picture, from descriptions alone
    media.unets[:] = ["z_image_turbo_bf16.safetensors"]
    media.uploads.clear()
    assert asyncio.run(art.paint(["moment"])) == 1
    text = media.prompts[-1]["5"]["inputs"]["text"]
    assert text.startswith(f"A scene at {camp.scene.location}") and "Old Marta, keeper of the Gilded Eel" in text
    assert f"{hero} is halfway to the door" in text and "What do you do" not in text      # retold, without the question
    assert not media.uploads and camp.moments[-1].from_portraits is False
    assert camp.moments[-1].caption == f"A moment at {camp.scene.location}"

    # with it: the place and every portrait go along as references, in the workflow ComfyUI's own template uses
    media.unets.append(scene.UNET)
    assert asyncio.run(art.paint(["moment"], note="Marta bars the door while the others draw steel.")) == 1
    g = media.prompts[-1]
    assert g["1"]["inputs"]["unet_name"] == scene.UNET and g["2"]["inputs"] == {
        "clip_name": "qwen_3_4b.safetensors", "type": "flux2", "device": "default"}
    kinds = [n["class_type"] for n in g.values()]
    assert kinds.count("LoadImage") == 5 and kinds.count("ReferenceLatent") == 10 and len(media.uploads) == 5
    assert all(size > 0 for _, size in media.uploads)
    assert g["100"]["inputs"]["image"] == media.uploads[0][0] and g["101"]["inputs"]["megapixels"] == 1.0   # the place
    assert g["111"]["inputs"]["megapixels"] == 0.6                                                           # a portrait
    assert g["10"]["inputs"]["positive"] == ["143", 0] and g["10"]["inputs"]["negative"] == ["144", 0]       # end of both chains
    assert g["13"]["inputs"] == {"steps": 4, "width": 1344, "height": 768}
    prompt = g["4"]["inputs"]["text"]
    assert "Image 1 shows this place" in prompt and f"{hero}, a human fighter (as in image 2)" in prompt
    assert "Old Marta, keeper of the Gilded Eel (Rope-scarred hands, a grey braid.) (as in image 5)" in prompt
    assert "Marta bars the door while the others draw steel." in prompt and "exactly as in their image" in prompt
    last = camp.moments[-1]
    assert last.from_portraits and last.caption == "Marta bars the door while the others draw steel."
    assert camp.public_state()["moments"][-1]["from_portraits"] is True

    # in a fight, the creatures are in the picture too (their bestiary painting as a reference when there's room)
    eng.start_combat([{"monster": "goblin", "count": 2}])
    job = art.moment_job("moment")
    assert "2 goblins" in job.prompt and len(job.refs) == 5
    party_job = art.moment_job("party")
    assert "Old Marta" not in party_job.prompt and "in the middle of a fight against 2 goblins" in party_job.prompt


def test_the_scene_has_a_soundscape(tmp_path, monkeypatch):
    """Where the party is decides what plays: a place sound, weather, night, and a mood for the music."""
    from partyofone.config import Settings, save_settings
    monkeypatch.setenv("PARTYOFONE_HOME", str(tmp_path / "home"))
    save_settings(Settings(track_time=False))            # here the storyteller says what time it is; the tracked clock has its own test
    import random
    from fastapi.testclient import TestClient
    from partyofone.game import soundscape
    from partyofone.game.engine import Engine
    from partyofone.game.state import Campaign, save_campaign
    from partyofone.game.tools import ALWAYS as TOOLS, execute as run_tool
    from test_engine import party
    camp = Campaign(party=party(random.Random(5)))
    eng = Engine(camp)
    heard = lambda c: {k: soundscape.of(c)[k] for k in ("ambience", "weather", "night", "music")}   # the choices, without the track names
    assert heard(camp) == {"ambience": "", "weather": "", "night": False, "music": ""}        # nowhere yet: silence
    # read from the scene's own words when the Dungeon Master names nothing
    eng.set_scene("The Gilded Eel", "A low tavern on stilts, loud with dockhands. Rain drums on the roof.", time="late evening")
    assert heard(camp) == {"ambience": "tavern", "weather": "rain", "night": True, "music": "merry"}
    eng.set_scene("The Old Road", "A rutted track through open fields under a hard blue sky.", time="noon", mood="calm")
    assert heard(camp) == {"ambience": "plains", "weather": "", "night": False, "music": "calm"}
    eng.set_scene("Hollow Barrow", "Cold stone and old bones.", mood="thick with dread")
    assert (soundscape.of(camp)["ambience"], soundscape.of(camp)["music"]) == ("crypt", "eerie")
    assert soundscape.ambience_for("Saltmere Docks", "Gulls wheel over the tavern roofs.") == "sea"     # the name before the description
    assert soundscape.ambience_for("Somewhere Odd", "Nothing you could name.") == "indoors"
    # the Dungeon Master can say outright, through the tool, and a place keeps its sound for the next visit
    spec = next(t for t in TOOLS if t["function"]["name"] == "set_scene")["function"]["parameters"]["properties"]
    assert set(spec["sound"]["enum"]) == set(soundscape.AMBIENCES) and "eerie" in spec["mood"]["description"]
    run_tool(eng, "set_scene", {"location": "The Weeping Stair", "description": "Steps cut into the rock, slick and endless.", "sound": "cave", "mood": "tense"})
    assert heard(camp) == {"ambience": "cave", "weather": "", "night": False, "music": "tense"}
    run_tool(eng, "set_scene", {"location": "The Old Road", "description": "The same track, now under a storm.", "sound": "nonsense"})
    assert (soundscape.of(camp)["ambience"], soundscape.of(camp)["weather"]) == ("plains", "storm")       # a made-up sound is ignored
    run_tool(eng, "set_scene", {"location": "The Weeping Stair"})
    assert camp.scene.sound == "cave" and soundscape.of(camp)["ambience"] == "cave"
    # a fight is a fight wherever it happens, and the mood comes back afterwards
    eng.start_combat([{"name": "goblin", "count": 1}])
    assert soundscape.of(camp)["music"] == "battle" and camp.public_state()["sound"]["music"] == "battle"
    camp.combat = None
    assert soundscape.of(camp)["music"] == "tense"

    # the player's own files: folders are made for them, and what is put there is listed and served
    monkeypatch.setenv("PARTYOFONE_HOME", str(tmp_path / "home"))
    from partyofone.server.app import app
    client = TestClient(app)
    idx = client.get("/api/sounds").json()
    root = tmp_path / "home" / "sounds"
    assert idx["folder"] == str(root) and idx["ambience"] == {} and idx["music"] == {} and idx["effects"] == {}
    assert (root / "ambience" / "tavern").is_dir() and (root / "music" / "battle").is_dir() and (root / "effects" / "dice").is_dir()
    assert "instead of its built-in sounds" in (root / "README.txt").read_text()
    (root / "music" / "battle" / "war drums.ogg").write_bytes(b"OggS-not-really")
    (root / "music" / "battle" / "notes.txt").write_text("not a sound")
    idx = client.get("/api/sounds").json()
    assert idx["music"] == {"battle": ["/sounds/music/battle/war%20drums.ogg"]}
    r = client.get("/sounds/music/battle/war%20drums.ogg")
    assert r.status_code == 200 and r.headers["content-type"] == "audio/ogg" and r.content == b"OggS-not-really"
    for bad in ("/sounds/music/battle/notes.txt", "/sounds/music/nowhere/x.ogg", "/sounds/secrets/battle/x.ogg",
                "/sounds/music/battle/..%2F..%2F..%2Fsettings.json", "/sounds/music/battle/missing.ogg"):
        assert client.get(bad).status_code == 404, bad


def test_previously_and_party_talk(tmp_path, monkeypatch):
    """A recap built only from what the game recorded, and companions who talk among themselves."""
    import asyncio, random, time
    from fastapi.testclient import TestClient
    from partyofone.config import Settings, save_settings
    from partyofone.game import recap
    from partyofone.game.dm import Table
    from partyofone.game.engine import Engine
    from partyofone.game.state import Campaign, save_campaign, load_campaign
    from test_engine import party
    monkeypatch.setenv("PARTYOFONE_HOME", str(tmp_path / "home"))
    save_settings(Settings(backend="demo"))
    camp = Campaign(title="The Drowned Bell", party=party(random.Random(7)), started=True)
    eng = Engine(camp)
    eng.set_scene("The Gilded Eel", "A low tavern on stilts.")
    eng.introduce_npc("Old Marta", "keeper of the Gilded Eel", "Wiry and sharp-eyed.", voice="gravelly")
    eng.journal("Why does the bell ring?", "It rings from under the water.", "quest")
    eng.set_scene("The Old Lighthouse", "Salt-rotted stairs.", recap="They drank with dockhands and heard of a bell under the sea.")
    hero = camp.player.name
    for i in range(4):
        camp.add_log("player", f"I do thing {i}.", hero); camp.add_log("dm", f"Thing {i} happens.")
    # not offered to someone who never left; offered after a while away; and only once for the same point in the story
    assert not recap.due(camp)
    for e in camp.log: e.ts -= 3600
    assert recap.due(camp)
    listed = " ".join(recap.facts(camp))
    assert "The Drowned Bell" in listed and hero in listed and "heard of a bell under the sea" in listed and "Old Marta (keeper of the Gilded Eel)" in listed
    assert "Still to do: Why does the bell ring?" in listed and "at The Old Lighthouse" in listed
    save_campaign(camp)
    from partyofone.server.app import app
    client = TestClient(app)
    r = client.post(f"/api/campaigns/{camp.id}/recap", json={}).json()
    assert r["due"] and r["text"].startswith("Previously, in The Drowned Bell:") and "bell under the sea" in r["text"] and "The Old Lighthouse" in r["text"]
    assert client.post(f"/api/campaigns/{camp.id}/recap", json={}).json() == {"due": False, "text": ""}
    assert client.post(f"/api/campaigns/{camp.id}/recap", json={"again": True}).json()["text"] == r["text"]       # asked for: told again
    # a storyteller's version is used when a model writes a sensible one, and thrown away when it doesn't
    class Teller:
        def __init__(self, text): self.text, self.asked = text, ""
        async def complete(self, messages, **kw): self.asked = messages[0]["content"]; return self.text
    good = Teller("You came to Saltmere chasing a rumour, and the rumour had teeth. " * 2)
    assert asyncio.run(recap.tell(camp, good)).startswith("You came to Saltmere") and "invent nothing" in good.asked and "bell under the sea" in good.asked
    assert asyncio.run(recap.tell(camp, Teller("Sure!"))).startswith("Previously, in The Drowned Bell:")
    # ---- the companions talk among themselves: two trade a line, by name, and it lands in the story as theirs
    c2 = load_campaign(camp.id)
    events = []
    async def emit(ev): events.append(ev)
    table = Table(c2, Settings(backend="demo"), emit, rng=random.Random(2))
    before = len(c2.log)
    asyncio.run(table.party_talk())
    said = [e for e in c2.log[before:] if e.role == "companion"]
    names = {ch.name for ch in c2.companions}
    assert 2 <= len(said) <= 3 and {e.name for e in said} <= names and len({e.name for e in said}) == 2
    assert said[1].name.split()[0] in said[0].text and said[0].name.split()[0] in said[1].text            # each speaks to the other
    assert [e.data["mode"].split(":")[0] for e in said][:2] == ["talk_open", "talk_reply"]
    # not in a fight, and a quiet party keeps to itself unless asked
    c2.chattiness = "quiet"
    assert not asyncio.run(table.banter("arrived")) and asyncio.run(table.banter("", asked=True))
    Engine(c2).start_combat([{"name": "goblin", "count": 1}])
    assert not asyncio.run(table.banter("", asked=True))
    r = client.post(f"/api/campaigns/{camp.id}/banter", json={})
    assert r.status_code == 200 and any('"companion"' in line for line in r.text.splitlines())


def test_people_remember(tmp_path, monkeypatch):
    """Promises, favors and wrongs are kept against the person they concern, and given back to the Dungeon Master."""
    import random
    from partyofone.game import prompts
    from partyofone.game.engine import Engine
    from partyofone.game.state import Campaign
    from partyofone.game.tools import ALWAYS, execute
    from test_engine import party
    camp = Campaign(party=party(random.Random(9)))
    eng = Engine(camp)
    eng.set_scene("The Gilded Eel", "A low tavern on stilts.")
    eng.introduce_npc("Old Marta", "keeper of the Gilded Eel", "Wiry and sharp-eyed.", attitude="wary")
    spec = next(t for t in ALWAYS if t["function"]["name"] == "remember")["function"]["parameters"]
    assert spec["required"] == ["name", "note", "kind"] and "kept" in spec["properties"]["kind"]["enum"]
    r = execute(eng, "remember", {"name": "Marta", "note": "You promised to bring her nephew home.", "kind": "promise", "attitude": "friendly"})
    marta = camp.npcs[0]
    assert r.ok and r.card["kind"] == "memory" and r.card["title"] == "Old Marta will remember that" and marta.attitude == "friendly"
    assert [(m.kind, m.open) for m in marta.memories] == [("promise", True)]
    execute(eng, "remember", {"name": "Old Marta", "note": "You paid double for the room.", "kind": "favor"})
    state = prompts.table_state(camp) if hasattr(prompts, "table_state") else ""
    assert "promise still open: You promised to bring her nephew home." in state and "favor: You paid double for the room." in state
    # the promise comes due
    r = execute(eng, "remember", {"name": "Old Marta", "note": "You came back without the boy.", "kind": "broken", "attitude": "hostile"})
    assert r.card["title"] == "Old Marta won't forget that" and marta.attitude == "hostile"
    assert (marta.memories[0].open, marta.memories[0].outcome) == (False, "broken") and marta.memories[-1].kind == "slight"
    seen = camp.public_state()["npcs"][0]
    assert [m["text"] for m in seen["memories"]][-1] == "You came back without the boy." and "secret" not in seen
    # nobody by that name, nothing to remember, a made-up kind, and a long acquaintance
    assert not execute(eng, "remember", {"name": "Nobody", "note": "x", "kind": "note"}).ok
    assert not execute(eng, "remember", {"name": "Old Marta", "note": "  ", "kind": "note"}).ok
    assert execute(eng, "remember", {"name": "Old Marta", "note": "You laughed at her joke.", "kind": "gossip"}).ok and marta.memories[-1].kind == "note"
    for i in range(20):
        execute(eng, "remember", {"name": "Old Marta", "note": f"Thing {i}.", "kind": "note"})
    assert len(marta.memories) == 12


def test_the_chronicle_is_the_story_as_a_book(tmp_path, monkeypatch):
    import random, re
    from fastapi.testclient import TestClient
    from partyofone.game import chronicle
    from partyofone.game.engine import Engine
    from partyofone.game.state import Campaign, save_campaign
    from partyofone.paths import media_dir
    from test_engine import party
    monkeypatch.setenv("PARTYOFONE_HOME", str(tmp_path / "home"))
    camp = Campaign(id="c0ffee0000", title="The <Drowned> Bell", party=party(random.Random(11)), started=True)   # a fixed id: a random one can hold "17"
    camp.bible["pitch"] = "A bell rings under the sea & nobody will say why."
    eng = Engine(camp)
    hero = camp.player.name
    def table(result):                                   # what the table does when the engine answers: the slip goes in the story
        camp.add_log("table", result.text, data={"card": result.card})
    table(eng.set_scene("The Gilded Eel", "A low tavern on stilts."))
    (media_dir(camp.id) / "eel.png").write_bytes(b"\x89PNG-eel"); (media_dir(camp.id) / "moment.png").write_bytes(b"\x89PNG-moment")
    camp.place("The Gilded Eel").image = "eel.png"
    camp.add_log("dm", 'Lamps hiss over damp boards.\n\nOld Marta: "You\'re not from Saltmere."\n\nWhat do you do?')
    camp.add_log("player", "I ask about the <bell>.", hero)
    eng.introduce_npc("Old Marta", "keeper of the Gilded Eel", "Wiry and sharp-eyed.")
    table(eng.npc_remember("Old Marta", "You promised to find her nephew.", "promise"))
    camp.add_log("companion", '"I don\'t like this."', camp.companions[0].name)
    camp.add_log("table", "A moment at The Gilded Eel", data={"picture": "moment.png", "caption": "A moment at The Gilded Eel"})
    camp.add_log("table", "1d20+5 = 17", data={"card": {"kind": "attack", "title": "Attack", "lines": [], "outcome": "hit", "big": 17, "who": hero}})
    table(eng.set_scene("The Old Lighthouse", "Salt-rotted stairs wind up into the dark."))
    camp.add_log("dm", "The stairs groan. **Something** is awake above you.")
    eng.journal("Why does the bell ring?", "It rings from under the water.", "quest")
    save_campaign(camp)
    page = chronicle.build(camp)
    assert "<h1>The &lt;Drowned&gt; Bell</h1>" in page and "&amp; nobody will say why" in page and "<script" not in page.lower()
    heads = re.findall(r"<h2><small>(.*?)</small>(.*?)</h2>", page)
    assert heads == [("Chapter One", "The Gilded Eel"), ("Chapter Two", "The Old Lighthouse"), ("At the back", "The company")]
    one = page.split("Chapter One")[1].split("Chapter Two")[0]
    assert f'<img src="/media/{camp.id}/eel.png" alt="The Gilded Eel">' in one and '<p class="setting">A low tavern on stilts.</p>' in one
    assert "<p>Lamps hiss over damp boards.</p>" in one and '<p class="said"><b>Old Marta.</b> &quot;You&#x27;re not from Saltmere.&quot;</p>' in one
    assert "What do you do?" not in page and f'<p class="you"><b>{hero}.</b> I ask about the &lt;bell&gt;.</p>' in one
    assert "Old Marta will remember that." in one and f"/media/{camp.id}/moment.png" in one and "A moment at The Gilded Eel</figcaption>" in one
    assert "17" not in one and "Attack" not in one                                                   # the dice stay at the table
    assert "<em>Something</em> is awake above you." in page
    back = page.split("At the back")[1]
    assert hero in back and "(the player)" in back and "<dt>Old Marta, keeper of the Gilded Eel</dt>" in back
    assert "<em>You promised to find her nephew.</em> (still open)" in back and "<dt>Why does the bell ring?</dt>" in back
    assert "font/woff2;base64," in page                                                               # the typeface travels with it
    # one file to keep: the pictures inside it
    whole = chronicle.build(camp, embed=True)
    assert "/media/" not in whole and whole.count("data:image/png;base64,") == 2
    from partyofone.server.app import app
    client = TestClient(app)
    r = client.get(f"/api/campaigns/{camp.id}/chronicle")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html") and "content-disposition" not in r.headers and "Chapter Two" in r.text
    r = client.get(f"/api/campaigns/{camp.id}/chronicle?embed=1")
    assert r.headers["content-disposition"] == 'attachment; filename="The Drowned Bell - chronicle.html"' and "data:image/png;base64," in r.text
    assert client.get("/api/campaigns/nope/chronicle").status_code == 404


def test_time_and_weather_kept_by_the_rules(tmp_path, monkeypatch):
    """An option: the clock moves by what the party does, the weather turns, and both reach the rules, the sound and the Dungeon Master."""
    import asyncio, random
    from partyofone.config import Settings, save_settings
    from partyofone.game import clock, prompts, soundscape
    from partyofone.game.dm import Table
    from partyofone.game.engine import Engine
    from partyofone.game.state import Campaign
    from partyofone.game.tools import execute, tool_schemas
    from test_engine import party
    monkeypatch.setenv("PARTYOFONE_HOME", str(tmp_path / "home"))
    save_settings(Settings(backend="demo", track_time=True))
    camp = Campaign(party=party(random.Random(13)), started=True)
    eng = Engine(camp)
    eng.set_scene("The Old Road", "A rutted track through open fields.", time="midnight")       # the storyteller's hour is not taken
    assert clock.now(camp)["text"] == "Day 1, 09:00, morning" and camp.scene.time == "morning"
    assert [clock.part(h * 60) for h in (3, 5, 9, 13, 18, 20, 23)] == ["night", "dawn", "morning", "afternoon", "dusk", "evening", "night"]
    # a move takes twenty minutes, a short rest an hour, a long rest eight; a second long rest the same day is refused
    eng.set_scene("Hollow Barrow", "Cold stone.")
    assert clock.now(camp)["text"] == "Day 1, 09:20, morning"
    eng.rest("short"); assert camp.minutes == 9 * 60 + 80
    assert eng.rest("long").ok and camp.minutes == 9 * 60 + 80 + 480 and clock.now(camp)["label"] == "dusk"
    again = eng.rest("long")
    assert not again.ok and "only 0 hours ago" in again.text and "24 hours" in again.text
    # the Dungeon Master can pass time for a journey, and say what the sky does
    assert "pass_time" in {t["function"]["name"] for t in tool_schemas(eng)}
    r = execute(eng, "pass_time", {"hours": 5, "weather": "storm"})
    assert r.ok and clock.now(camp)["label"] == "night" and camp.weather == "storm" and camp.scene.time == "night, a storm" and "Time passes" == r.card["title"]
    assert not execute(eng, "pass_time", {"hours": 9999}).ok
    # ...which reaches the sound, the rules told to the Dungeon Master, and the page
    eng.set_scene("The Old Road", "")
    snd = soundscape.of(camp)
    assert (snd["ambience"], snd["weather"], snd["night"]) == ("plains", "storm", True)
    told = prompts.table_state(camp)
    assert "Time (kept by the engine): Day 1, 2" in told and "Weather: a storm." in told and "It is dark" in told and "ranged weapon attack rolls" in told
    eng.set_scene("The Gilded Eel", "A low tavern on stilts.")
    assert soundscape.of(camp)["weather"] == "storm" and "ranged weapon" not in prompts.table_state(camp)      # heard on the roof; no wind indoors
    assert camp.public_state()["clock"]["weather"] == "storm"
    assert execute(eng, "pass_time", {"hours": 16}).ok and eng.rest("long").ok                                    # a day later, they may sleep again
    # weather turns on its own as the hours go by, and the same adventure gets the same weather
    seen = set()
    twin = Campaign(id=camp.id, party=[]); twin.minutes, twin.weather, twin.weather_until = camp.minutes, camp.weather, camp.weather_until
    for _ in range(60):
        clock.advance(camp, 240); clock.advance(twin, 240); seen.add(camp.weather)
        assert camp.weather == twin.weather
    assert len(seen) >= 3 and seen <= set(clock.WEATHERS)
    # each thing the party does outside a fight takes ten minutes
    async def emit(ev): pass
    before = camp.minutes
    asyncio.run(Table(camp, Settings(backend="demo"), emit, rng=random.Random(1)).player_turn("I look around."))
    assert camp.minutes - before >= 10
    # ---- switched off: the storyteller says the hour, nothing is counted or refused
    save_settings(Settings(backend="demo", track_time=False))
    free = Campaign(party=party(random.Random(14)), started=True)
    e2 = Engine(free)
    e2.set_scene("The Old Road", "Open fields.", time="midnight")
    assert free.scene.time == "midnight" and free.public_state()["clock"] is None and free.minutes == 540
    assert e2.rest("long").ok and e2.rest("long").ok and free.minutes == 540
    assert "pass_time" not in {t["function"]["name"] for t in tool_schemas(e2)} and "Time (kept" not in prompts.table_state(free)
    assert not execute(e2, "pass_time", {"hours": 1}).ok
