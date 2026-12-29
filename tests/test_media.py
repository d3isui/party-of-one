"""Art, maps and voices against stand-in ComfyUI and speech servers."""
import asyncio
import json
import random

import pytest
from fastapi.testclient import TestClient

from fake_server import PNG, FakeLLM, FakeMedia
from partyofone.config import Settings, save_settings
from partyofone.game.art import ArtDirector
from partyofone.game.create import NewCampaign, create_campaign
from partyofone.game.dm import Table
from partyofone.game.engine import Engine
from partyofone.game.state import Campaign, load_campaign
from partyofone.llm.mock import DemoNarrator
from partyofone.media.images import ArtError, ComfyClient, fill_workflow, load_workflow
from partyofone.media.speech import cast_voice, classify, pick_narrator, split_speech
from partyofone.paths import media_dir
from partyofone.rules import character as C
from partyofone.server.app import app


@pytest.fixture(scope="module")
def media():
    server = FakeMedia()
    yield server
    server.stop()


def new_campaign(settings, rng, companions=1):
    demo = DemoNarrator(delay=0, seed=1)
    spec = C.random_spec(rng, "fighter", "human", "Aldric Vance")
    camp = asyncio.run(create_campaign(NewCampaign(surprise=True, character=spec, companions=companions),
                                       settings, None, rng, client=demo))
    return camp, demo


def test_workflow_template_fills_typed_values():
    graph = fill_workflow(load_workflow(), "a foggy pier", 1344, 768, 7)
    assert graph["5"]["inputs"]["text"] == "a foggy pier"
    assert graph["7"]["inputs"] == {"width": 1344, "height": 768, "batch_size": 1}
    assert graph["8"]["inputs"]["seed"] == 7 and graph["8"]["inputs"]["sampler_name"] == "res_multistep"
    assert "%" not in json.dumps(graph)
    with pytest.raises(ArtError):
        load_workflow("/no/such/workflow.json")


def test_comfy_client_round_trip_and_errors(media):
    client = ComfyClient(media.url)
    assert asyncio.run(client.generate("a goblin", 768, 768, seed=3)) == PNG
    assert media.prompts[-1]["5"]["inputs"]["text"] == "a goblin"
    media.fail_next = True
    with pytest.raises(ArtError, match="UNETLoader"):
        asyncio.run(client.generate("x"))
    with pytest.raises(ArtError, match="isn't answering"):
        asyncio.run(ComfyClient("http://127.0.0.1:9").ping())


def test_scenes_portraits_and_maps_are_painted_between_turns(media):
    rng = random.Random(8)
    settings = Settings(backend="demo", art_enabled=True, comfy_url=media.url)
    camp, demo = new_campaign(settings, rng)
    events = []

    async def emit(ev):
        events.append(ev)

    table = Table(camp, settings, emit, rng, dm_client=demo, companion_client=demo)
    media.prompts.clear()
    frees = media.frees
    asyncio.run(table.start())
    assert camp.scene.image and all(ch.portrait for ch in camp.party)       # scene + two faces
    assert (media_dir(camp.id) / camp.scene.image).read_bytes() == PNG
    assert "Gilded Eel" in media.prompts[0]["5"]["inputs"]["text"]
    assert media.prompts[0]["7"]["inputs"]["width"] == 1344
    assert media.frees == frees + 1                                           # GPU handed back afterwards
    state = camp.public_state()
    assert state["scene"]["image"].startswith(f"/media/{camp.id}/scene-")
    assert state["party"][0]["portrait"].startswith(f"/media/{camp.id}/char-")
    assert any(ev["type"] == "status" and "Painting" in ev["text"] for ev in events)

    asyncio.run(table.player_turn("I draw my sword and attack!"))
    assert camp.combat and camp.scene.map and "monster:goblin" in camp.art
    map_prompt = next(p for p in media.prompts if "battle map" in p["5"]["inputs"]["text"])
    assert map_prompt["7"]["inputs"] == {"width": 1600, "height": 960, "batch_size": 1}
    row = next(r for r in camp.public_state()["combat"]["order"] if r["kind"] == "monster")
    assert row["portrait"].startswith(f"/media/{camp.id}/monster-goblin-") and row["pos"]
    assert load_campaign(camp.id).scene.map == camp.scene.map                # saved

    # moving on wipes the old picture so the new place gets its own
    Engine(camp).set_scene("The Tide Flats", "Mud and wrecks.")
    assert camp.scene.image == "" and camp.scene.map == ""


def test_painting_frees_the_llm_first_and_survives_a_dead_comfy(media):
    llm = FakeLLM()
    try:
        rng = random.Random(9)
        camp, _ = new_campaign(Settings(backend="demo"), rng, companions=0)
        notices = []

        async def emit(ev):
            notices.append(ev)

        settings = Settings(backend="openai", base_url=llm.url, model="fake-27b", art_enabled=True, comfy_url=media.url)
        made = asyncio.run(ArtDirector(camp, settings, emit).paint(["scene"]))
        assert made == 1 and llm.unloads == [{"model": "fake-27b", "keep_alive": 0}]

        dead = Settings(backend="demo", art_enabled=True, comfy_url="http://127.0.0.1:9")
        camp.scene.image = ""
        made = asyncio.run(ArtDirector(camp, dead, emit).paint(["scene"]))
        assert made == 0 and any(ev["type"] == "notice" and "ComfyUI" in ev["text"] for ev in notices)
    finally:
        llm.stop()


def test_voice_casting_is_fitting_distinct_and_stable():
    voices = ["af_heart", "af_bella", "am_adam", "am_onyx", "bf_emma", "bm_george", "bm_lewis", "jf_alpha"]
    assert classify("bf_emma") == ("british", "female") and classify("alloy") == ("", "")
    assert pick_narrator(voices) == "bm_george" and pick_narrator(voices, "af_bella") == "af_bella"
    marta, speed = cast_voice("Old Marta", "gravelly older woman, slow coastal drawl", voices, {"bm_george"})
    assert classify(marta) == ("american", "female") and speed < 1
    marrow, _ = cast_voice("Captain Ysolde Marrow", "low, measured woman, clipped city accent", voices, {marta})
    assert marrow == "bf_emma"
    pell, fast = cast_voice("Pell", "young man, quick and breathless", voices, {marta, marrow, "bm_george"})
    assert classify(pell)[1] == "male" and fast > 1
    assert cast_voice("Pell", "young man, quick and breathless", voices, {marta, marrow, "bm_george"})[0] == pell
    assert cast_voice("Anyone", "", ["alloy", "nova"], set())[0] in ("alloy", "nova")
    assert cast_voice("Anyone", "", [], set()) == ("", 1.0)
    parts = split_speech('The door creaks.\n\nOld Marta: "You are late."\nShe **glares**.\n\nWhat do you do?')
    assert parts == [{"speaker": "", "text": "The door creaks."}, {"speaker": "Old Marta", "text": "You are late."},
                     {"speaker": "", "text": "She glares. What do you do?"}]


def test_speak_endpoint_casts_and_caches(media):
    save_settings(Settings(backend="demo", voice_enabled=True, tts_url=media.url + "/v1"))
    client = TestClient(app)
    spec = client.post("/api/builder/random", json={"cls": "rogue", "race": "elf", "name": "Lia Vey"}).json()
    lines = client.post("/api/campaigns", json={"surprise": True, "character": spec, "companions": 0}).text.strip().split("\n")
    cid = next(json.loads(l) for l in lines if '"created"' in l)["id"]
    media.spoken.clear()
    r = client.post(f"/api/campaigns/{cid}/speak", json={"text": "Rain ticks on the shutters."})
    assert r.status_code == 200 and r.headers["x-voice"] == "bm_george" and r.content.startswith(b"ID3")
    r = client.post(f"/api/campaigns/{cid}/speak", json={"text": "You're not from Saltmere.", "speaker": "Old Marta"})
    assert classify(r.headers["x-voice"]) == ("american", "female")           # "gravelly older woman…"
    assert media.spoken[-1]["voice"] == r.headers["x-voice"] and media.spoken[-1]["speed"] == 0.9
    again = client.post(f"/api/campaigns/{cid}/speak", json={"text": "You're not from Saltmere.", "speaker": "Old Marta"})
    assert again.headers["x-voice"] == r.headers["x-voice"] and len(media.spoken) == 2   # served from the cache
    cast = json.loads((media_dir(cid) / "voices.json").read_text())
    assert cast["old marta"]["voice"] == r.headers["x-voice"]
    assert client.post("/api/settings/test-voice", json={}).json()["narrator"] == "bm_george"
    save_settings(Settings(backend="demo", art_enabled=True, comfy_url=media.url))
    assert client.post("/api/settings/test-art", json={}).json()["ok"] is True
    assert client.post(f"/api/campaigns/{cid}/speak", json={"text": "x"}).status_code == 400   # voices now off
    assert client.get(f"/media/{cid}/voices.json").status_code == 200
    assert client.get(f"/media/{cid}/..%2Fsettings.json").status_code == 404
    save_settings(Settings(backend="demo"))


def test_tokens_take_the_field_and_melee_closes_the_gap():
    rng = random.Random(2)
    party = [C.build_character(C.random_spec(rng, "fighter", "human", "Aldric Vance"), "pc", rng),
             C.build_character(C.random_spec(rng, "wizard", "elf", "Sariel Moon"), "companion", rng)]
    camp = Campaign(party=party)
    eng = Engine(camp, rng)
    eng.start_combat([{"monster": "goblin", "count": 3}])
    cb = camp.combat
    assert set(cb.positions) == set(cb.combatants) and len({tuple(p) for p in cb.positions.values()}) == 5
    pc, goblin = party[0].id, "goblin-1"
    assert cb.positions[pc][0] < cb.cols // 2 < cb.positions[goblin][0]
    assert eng.distance_ft(pc, goblin) >= 60
    r = eng.attack("Aldric", "Goblin 1", "Longsword") if any(i.name == "Longsword" for i in party[0].inventory) \
        else eng.attack("Aldric", "Goblin 1", "Unarmed Strike")
    assert "closes" in r.text and eng.distance_ft(pc, goblin) == 5
    moved = eng.move_token("Goblin 1", "Aldric", 30, away=True)
    assert moved.ok and 5 < eng.distance_ft(pc, goblin) <= 35  # up to 30 ft, less if the map edge is in the way
    assert "Distances from" in eng.positions_text()
    eng.set_position(pc, 999, -4)
    assert cb.positions[pc] == [cb.cols - 1, 0]
    eng.start_combat([{"monster": "wolf"}])                                   # reinforcements get a square too
    assert "wolf" in cb.positions and len({tuple(p) for p in cb.positions.values()}) == 6
    assert not eng.move_token("Nobody", "Aldric").ok
