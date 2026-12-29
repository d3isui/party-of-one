"""Music composed for the table (ACE Music v1 Flash in ComfyUI), against a stand-in ComfyUI:
which track a scene calls for, the workflow sent, the library, and the hand-off of the graphics card."""
import asyncio
import json
import random

import pytest
from fastapi.testclient import TestClient

from partyofone.config import Settings, load_settings, save_settings
from partyofone.game.engine import Engine
from partyofone.game.state import Campaign, save_campaign
from partyofone.media import music
from partyofone.services import comfy, placement

from fake_server import FakeLLM, FakeMedia
from test_engine import party


def test_which_track_a_scene_calls_for(tmp_path, monkeypatch):
    monkeypatch.setenv("PARTYOFONE_HOME", str(tmp_path / "home"))
    assert music.key("tavern", "merry") == "tavern-merry" and music.key("crypt", "battle") == "battle" and music.key("", "odd") == "indoors-calm"
    assert music.describe("tavern-merry") == "merry music for a crowded medieval tavern" and music.describe("battle") == "music for a fight"
    text = music.caption("crypt-eerie")
    assert "for an ancient crypt" in text and "unsettling" in text and "No vocals" in text and text.startswith("Instrumental")
    assert "battle music" in music.caption("battle") and " for " not in music.caption("battle").split(":")[0]
    scene = {"ambience": "tavern", "weather": "", "night": False, "music": "merry"}
    assert music.wanted(scene) == ["tavern-merry", "battle"] and music.wanted({"ambience": "", "music": ""}) == []
    (music.library() / "tavern-merry-1.mp3").write_bytes(b"x")
    (music.library() / "notes.mp3").write_bytes(b"x")                       # not one of ours: left alone and not listed
    assert music.tracks() == {"tavern-merry": ["tavern-merry-1.mp3"]} and music.wanted(scene) == ["battle"]
    assert music.wanted(dict(scene, music="battle")) == ["battle"]
    assert not music.remove("../settings.json") and not music.remove("notes.mp3") and music.remove("tavern-merry-1.mp3") and music.tracks() == {}
    # the workflow is ComfyUI's own template for the model: its score written from the caption, no lyrics, fifteen steps
    g = music.graph("a caption", 100, 7)
    assert g["1"] == {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "ace_music_v1_flash_int8_convrot.safetensors"}}
    assert g["2"]["class_type"] == "TextEncodeAceMusicFlash" and g["2"]["inputs"] == {
        "clip": ["1", 1], "caption": "a caption", "lyrics": "", "duration": 100.0, "seed": 7, "use_abc": True}
    assert g["5"]["inputs"]["sampler_name"] == "ab3" and g["5"]["inputs"]["steps"] == 15 and g["5"]["inputs"]["cfg"] == 1.0
    assert g["5"]["inputs"]["negative"] == ["4", 0] and g["3"]["inputs"]["seconds"] == ["2", 1] and g["6"]["inputs"]["vae"] == ["1", 2]
    assert g["7"]["class_type"] == "SaveAudioMP3" and music.graph("c", 9, 1, "SaveAudioAdvanced")["7"]["inputs"]["format.quality"] == "V0"


@pytest.fixture
def stage(tmp_path, monkeypatch):
    monkeypatch.setenv("PARTYOFONE_HOME", str(tmp_path / "home"))
    llm, media = FakeLLM(), FakeMedia()
    placement._is_ollama.clear()
    save_settings(Settings(backend="openai", base_url=llm.url, model="fake-27b", art_enabled=True, comfy_url=media.url, music_enabled=True))
    camp = Campaign(party=party(random.Random(4)))
    Engine(camp).set_scene("The Gilded Eel", "A low tavern on stilts, loud with dockhands.")
    save_campaign(camp)
    from partyofone.server.app import app
    yield {"llm": llm, "media": media, "camp": camp, "client": TestClient(app)}
    llm.stop(); media.stop()


def events(r):
    return [json.loads(line) for line in r.text.splitlines() if line.strip()]


def test_composing_what_the_scene_lacks(stage):
    client, media, camp = stage["client"], stage["media"], stage["camp"]
    assert client.get(f"/api/campaigns/{camp.id}").json()["media"]["music"] is True
    evs = events(client.post(f"/api/campaigns/{camp.id}/music/compose"))
    made = [e for e in evs if e["type"] == "music"]
    assert [e["key"] for e in made] == ["tavern-merry", "battle"] and [e["url"] for e in made] == ["/music/tavern-merry-1.mp3", "/music/battle-1.mp3"]
    says = [e["text"] for e in evs if e["type"] == "status"]
    assert says[0].startswith("Clearing the GPU") and "merry music for a crowded medieval tavern" in says[1] and "music for a fight" in says[2]
    assert evs[-1]["type"] == "done" and not [e for e in evs if e["type"] in ("notice", "error")]
    # what was sent: the caption for each, and the card handed back afterwards
    sent = [g for g in media.prompts if "2" in g and g["2"]["class_type"] == "TextEncodeAceMusicFlash"]
    assert len(sent) == 2 and "crowded medieval tavern" in sent[0]["2"]["inputs"]["caption"] and sent[0]["2"]["inputs"]["lyrics"] == ""
    assert media.frees >= 1 and not stage["llm"].loaded
    # kept, listed and served; a second time there is nothing left to compose
    kept = json.loads((music.library() / "tavern-merry-1.json").read_text())
    assert kept["key"] == "tavern-merry" and kept["model"] == "ACE Music v1 Flash" and "tavern" in kept["caption"]
    idx = client.get("/api/sounds").json()
    assert idx["generated"] == {"battle": ["/music/battle-1.mp3"], "tavern-merry": ["/music/tavern-merry-1.mp3"]} and idx["composer"] and len(idx["library"]) == 2
    r = client.get("/music/tavern-merry-1.mp3")
    assert r.status_code == 200 and r.headers["content-type"] == "audio/mpeg" and r.content.startswith(b"ID3")
    assert client.get("/music/..%2Fsettings.json").status_code == 404 and client.get("/music/nothing-1.mp3").status_code == 404
    assert [e["type"] for e in events(client.post(f"/api/campaigns/{camp.id}/music/compose"))] == ["done"] and len(media.prompts) == 2
    # deleting a track means it is composed afresh next time
    assert client.delete("/api/music/battle-1.mp3").status_code == 200 and client.delete("/api/music/battle-1.mp3").status_code == 404
    assert [e["key"] for e in events(client.post(f"/api/campaigns/{camp.id}/music/compose")) if e["type"] == "music"] == ["battle"]


def test_when_the_composer_cannot_work(stage, monkeypatch):
    client, media, camp = stage["client"], stage["media"], stage["camp"]
    media.nodes.discard("TextEncodeAceMusicFlash")                           # a ComfyUI from before the model
    evs = events(client.post(f"/api/campaigns/{camp.id}/music/compose"))
    assert [e["type"] for e in evs] == ["status", "status", "notice", "done"] and "too old" in evs[2]["text"] and media.frees >= 1
    media.nodes.add("TextEncodeAceMusicFlash"); media.checkpoints.clear()     # ...or one without the model file
    evs = events(client.post(f"/api/campaigns/{camp.id}/music/compose"))
    assert "checkpoints folder" in [e for e in evs if e["type"] == "notice"][0]["text"] and music.tracks() == {}
    media.checkpoints.append(music.CHECKPOINT); media.nodes.discard("SaveAudioMP3")   # a ComfyUI that has dropped the old saving node
    evs = events(client.post(f"/api/campaigns/{camp.id}/music/compose"))
    assert len([e for e in evs if e["type"] == "music"]) == 2 and media.prompts[-1]["7"]["class_type"] == "SaveAudioAdvanced"
    # switched off, or (for the ComfyUI the game runs itself) not installed: the page is told plainly, and nothing is sent
    from partyofone.config import load_settings
    s = load_settings(); s.music_enabled = False; save_settings(s)
    r = client.post(f"/api/campaigns/{camp.id}/music/compose")
    assert r.status_code == 400 and "Setup" in r.json()["error"] and client.get(f"/api/campaigns/{camp.id}").json()["media"]["music"] is False
    s.music_enabled, s.comfy_url = True, comfy.URL
    assert not music.available(s) and not music.installed(s)                  # ours, and the model file isn't there


def test_ambience_recorded_for_the_scene(stage):
    """The other optional extra: a loop for each kind of place (by night where that differs) and weather."""
    from partyofone.config import load_settings
    from partyofone.media import ambient
    client, media, camp = stage["client"], stage["media"], stage["camp"]
    day = {"ambience": "forest", "weather": "rain", "night": False, "music": "wonder"}
    assert ambient.keys(day) == ["forest", "rain"] and ambient.keys(dict(day, night=True, weather="")) == ["forest-night"]
    assert ambient.keys({"ambience": "tavern", "weather": "", "night": True}) == ["tavern"]            # a tavern sounds the same at night
    assert ambient.describe("forest-night") == "the sound of a forest at night" and ambient.describe("tavern") == "the sound of a busy medieval tavern"
    g = ambient.graph("rain", 47, 5)
    assert g["2"]["inputs"] == {"clip_name": "t5-base.safetensors", "type": "stable_audio", "device": "default"}
    assert g["5"] == {"class_type": "EmptyLatentAudio", "inputs": {"seconds": 47.0, "batch_size": 1}} and g["6"]["inputs"]["steps"] == 50
    assert g["6"]["inputs"]["sampler_name"] == "dpmpp_3m_sde_gpu" and g["6"]["inputs"]["scheduler"] == "exponential" and g["7"]["inputs"]["vae"] == ["1", 2]
    # off until asked for: only the music is composed
    evs = events(client.post(f"/api/campaigns/{camp.id}/music/compose"))
    assert [e["key"] for e in evs if e["type"] == "music"] == ["tavern-merry", "battle"] and ambient.tracks() == {}
    # switched on: the place's loop is recorded (first), kept, listed and served
    s = load_settings(); s.ambience_enabled = True; save_settings(s)
    evs = events(client.post(f"/api/campaigns/{camp.id}/music/compose"))
    assert [(e["key"], e["url"]) for e in evs if e["type"] == "music"] == [("tavern", "/ambience/tavern-1.mp3")]
    assert "Recording the sound of a busy medieval tavern" in [e["text"] for e in evs if e["type"] == "status"][1]
    sent = media.prompts[-1]
    assert sent["1"]["inputs"]["ckpt_name"] == "stable-audio-open-1.0.safetensors" and "busy medieval tavern" in sent["3"]["inputs"]["text"] and "no music" in sent["3"]["inputs"]["text"]
    idx = client.get("/api/sounds").json()
    assert idx["generated_ambience"] == {"tavern": ["/ambience/tavern-1.mp3"]} and idx["ambient_installed"] and {t["kind"] for t in idx["library"] if "kind" in t} == {"ambience"}
    assert client.get("/ambience/tavern-1.mp3").content.startswith(b"ID3") and client.get("/ambience/nope-1.mp3").status_code == 404
    assert client.delete("/api/music/tavern-1.mp3?kind=ambience").status_code == 200 and ambient.tracks() == {}
    # with only the ambience extra on, the page is still told there is composing to do
    s.music_enabled = False; save_settings(s)
    assert client.get(f"/api/campaigns/{camp.id}").json()["media"]["music"] is True
    media.checkpoints.remove("stable-audio-open-1.0.safetensors")
    evs = events(client.post(f"/api/campaigns/{camp.id}/music/compose"))
    assert "Add generated ambience" in [e for e in evs if e["type"] == "notice"][0]["text"]


# --------------------------------------------------------------------------- a card that can't decode a whole chunk
REPORTED = ("CUDA out of memory. Tried to allocate 12.25 GiB. GPU 0 has a total capacity of 23.98 GiB of which 4.95 GiB is free.")


def test_the_report_from_the_table_music_out_of_memory(stage):
    """On a Radeon card ComfyUI switches the convolution library off, and PyTorch's own needs 12.25 GiB to decode
    each five seconds of ACE Music. The old workflow failed there; the new one decodes in smaller pieces."""
    from partyofone.media import images
    from partyofone.media.images import ArtError, ComfyClient
    media, s = stage["media"], load_settings()
    media.card_free_gib = 4.95 + 3                                       # what the report had free, and some it could have reclaimed
    images._fits.clear()
    client = ComfyClient(media.url, timeout=20)

    async def old_way():
        return await client.run(music.graph("a tavern", 100, 7, "SaveAudioMP3"), what="audio")

    with pytest.raises(ArtError) as e:
        asyncio.run(old_way())
    assert "VAEDecodeAudio: CUDA out of memory. Tried to allocate 12.25 GiB" in str(e.value)       # the message in the screenshot
    # ComfyUI's own fallback decodes in pieces of 256 frames, which the decoder still takes 128 at a time: no help
    with pytest.raises(ArtError):
        asyncio.run(client.run(music.graph("a tavern", 100, 7, "SaveAudioMP3", (256, 32)), what="audio"))

    media.prompts.clear()
    path = asyncio.run(music.compose(s, "tavern-merry", client))
    assert path.name == "tavern-merry-1.mp3" and path.read_bytes().startswith(b"ID3")
    assert len(media.prompts) == 1                                       # first time
    node = media.prompts[0]["6"]
    assert node == {"class_type": "VAEDecodeAudioTiled", "inputs": {"samples": ["5", 0], "vae": ["1", 2], "tile_size": 64, "overlap": 32}}
    assert media.prompts[0]["7"]["inputs"]["audio"] == ["6", 0]


def test_a_fuller_card_gets_smaller_pieces_and_is_remembered(stage):
    from partyofone.media import images
    from partyofone.media.images import ArtError, ComfyClient
    media, s = stage["media"], load_settings()
    client = ComfyClient(media.url, timeout=20)
    images._fits.clear()
    media.card_free_gib = 4.0                                            # 64 frames need 6.1 GiB, 32 need 3.1
    path = asyncio.run(music.compose(s, "cave-tense", client))
    assert path.is_file() and [p["6"]["inputs"]["tile_size"] for p in media.prompts] == [64, 32]
    assert [p["6"]["inputs"]["overlap"] for p in media.prompts] == [32, 16]
    assert media.prompts[0]["5"]["inputs"]["seed"] == media.prompts[1]["5"]["inputs"]["seed"]      # same seed: only the decoding is done again
    assert media.prompts[0]["2"] == media.prompts[1]["2"] and images._fits == {"music": 1}
    media.prompts.clear()
    asyncio.run(music.compose(s, "cave-eerie", client))                  # next time it starts where it worked
    assert [p["6"]["inputs"]["tile_size"] for p in media.prompts] == [32]
    # a card with no room at all: said plainly, after trying everything once
    images._fits.clear(); media.prompts.clear()
    media.card_free_gib = 1.0
    with pytest.raises(ArtError) as e:
        asyncio.run(music.compose(s, "sea-calm", client))
    assert "even in the smallest pieces" in str(e.value) and "Tried to allocate 3.06 GiB" in str(e.value) and len(media.prompts) == 2
    assert "sea-calm" not in music.tracks()
    # a ComfyUI from before decoding in pieces existed: the whole thing in one, and a pointer to the update
    media.nodes.discard("VAEDecodeAudioTiled"); media.prompts.clear()
    with pytest.raises(ArtError) as e:
        asyncio.run(music.compose(s, "sea-calm", client))
    assert "too old to do that step in pieces" in str(e.value) and media.prompts[0]["6"]["class_type"] == "VAEDecodeAudio" and len(media.prompts) == 1
    media.card_free_gib = None
    assert asyncio.run(music.compose(s, "sea-calm", client)).is_file()
    # anything that isn't a shortage of memory is reported at once, not tried again in other sizes
    media.nodes.add("VAEDecodeAudioTiled"); media.prompts.clear(); media.fail_next = True
    with pytest.raises(ArtError) as e:
        asyncio.run(music.compose(s, "river-calm", client))
    assert "out of memory" not in str(e.value).lower() and len(media.prompts) == 0


def test_ambience_is_decoded_in_pieces_too(stage):
    from partyofone.media import ambient
    from partyofone.media.images import ComfyClient
    media, s = stage["media"], load_settings()
    media.prompts.clear()
    path = asyncio.run(ambient.compose(s, "tavern", ComfyClient(media.url, timeout=20)))
    assert path.is_file()
    assert media.prompts[0]["7"] == {"class_type": "VAEDecodeAudioTiled", "inputs": {"samples": ["6", 0], "vae": ["1", 2], "tile_size": 256, "overlap": 32}}
    assert media.prompts[0]["8"]["inputs"]["audio"] == ["7", 0]
