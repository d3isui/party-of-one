"""The Audio and Visual tabs: the player's hand on what the game chose for sound and pictures."""
import asyncio
import json
import random

import pytest
from fastapi.testclient import TestClient

from partyofone.config import Settings, load_settings, save_settings
from partyofone.game import art, direction, soundscape
from partyofone.game.engine import Engine
from partyofone.game.state import Campaign, delete_campaign, load_campaign, save_campaign
from partyofone.media import ambient, music
from partyofone.paths import media_dir
from partyofone.server import app as server

from test_engine import party

CORE = ("ambience", "weather", "night", "music")


def heard(c):
    return {k: soundscape.of(c)[k] for k in CORE}


@pytest.fixture
def camp(tmp_path, monkeypatch):
    monkeypatch.setenv("PARTYOFONE_HOME", str(tmp_path / "home"))
    s = load_settings(); s.track_time = False; save_settings(s)
    c = Campaign(party=party(random.Random(5)), started=True)
    Engine(c).set_scene("The Gilded Eel", "A low tavern on stilts, loud with dockhands. Rain drums on the roof.", time="late evening")
    save_campaign(c)
    return c


def test_the_game_says_what_it_chose_and_why(camp):
    chosen, why = soundscape.auto(camp)
    assert chosen == {"ambience": "tavern", "weather": "rain", "night": True, "music": "merry"}
    assert why == {"ambience": "from how the place is described", "weather": "from the scene's words", "night": "from the scene's words", "music": "the usual for a tavern"}
    Engine(camp).set_scene("The Gilded Eel Tavern", "Loud with dockhands.")
    assert soundscape.auto(camp)[1]["ambience"] == "from the place's name"
    eng = Engine(camp)
    # better guesses, so there is less to steer: rain on the shutters is heard indoors, and a window is not wind
    eng.set_scene("The Gilded Eel", "A low tavern on stilts. Rain ticks on the shutters.")
    assert soundscape.auto(camp)[0]["weather"] == "rain"
    eng.set_scene("The Long Gallery", "Light slants through tall windows; outside, the gardens are still.")
    assert soundscape.auto(camp)[0]["weather"] == ""
    eng.set_scene("The Ridge Road", "A windswept track along the cliff.")
    assert soundscape.auto(camp)[0]["weather"] == "wind"
    eng.set_scene("Hollow Barrow", "Cold stone and old bones.", mood="thick with dread", sound="crypt")
    chosen, why = soundscape.auto(camp)
    assert why["ambience"] == "the Dungeon Master chose it" and why["music"] == "from the scene's mood (thick with dread)" and chosen["music"] == "eerie"
    eng.set_scene("Somewhere", "Nothing much.", mood="tense")
    assert soundscape.auto(camp)[1]["ambience"] == "nothing in the scene says, so a plain room" and soundscape.auto(camp)[1]["music"] == "the Dungeon Master set the mood"
    eng.start_combat([{"name": "Goblin", "ref": "goblin"}]) if hasattr(eng, "start_combat") else None
    # with nothing steered, what plays is what the game chose, and the names of its recorded versions are plain
    now = soundscape.of(camp)
    assert (now["loop"], now["music_words"], now["sound_words"]) == ("indoors", "", "") and "_" not in now["track"]


def test_the_player_steers_a_place_and_the_adventure(camp):
    assert heard(camp) == {"ambience": "tavern", "weather": "rain", "night": True, "music": "merry"}
    direction.change(camp, {"ambience": "crypt"})
    assert heard(camp)["music"] == "eerie"                                                     # no mood was set, so the music follows the new kind of place
    direction.change(camp, {"ambience": "ship", "weather": "fair", "time": "day", "place_music": "sombre"})
    assert heard(camp) == {"ambience": "ship", "weather": "", "night": False, "music": "sombre"}
    assert soundscape.explain(camp)["auto"]["ambience"] == "tavern"                            # the game's own choice is still on show
    direction.change(camp, {"ambience": "none", "place_music": "none"})
    assert heard(camp) == {"ambience": "", "weather": "", "night": False, "music": ""} and "loop" not in soundscape.of(camp)
    # it belongs to the place: somewhere else is untouched, and coming back finds it again
    eng = Engine(camp)
    eng.set_scene("The Old Road", "A rutted track through open fields.", time="noon")
    assert heard(camp) == {"ambience": "plains", "weather": "", "night": False, "music": "calm"}
    eng.set_scene("the gilded eel!", "The same low tavern.")
    assert heard(camp)["ambience"] == "" and direction.report(camp)["here"]["ambience"] == "none"
    direction.change(camp, {"reset": "place"})
    assert heard(camp)["ambience"] == "tavern"
    # for the whole adventure: music everywhere, and in a fight; a place's own choice comes first
    direction.change(camp, {"music": "eerie", "fight": "tense"})
    assert heard(camp)["music"] == "eerie"
    direction.change(camp, {"place_music": "calm"})
    assert heard(camp)["music"] == "calm"
    eng.set_scene("The Old Road", "A rutted track.")
    assert heard(camp)["music"] == "eerie"
    from partyofone.game.state import Combat
    camp.combat = Combat()
    assert heard(camp)["music"] == "tense" and soundscape.auto(camp)[0]["music"] == "battle"
    direction.change(camp, {"fight": "none"})
    assert heard(camp)["music"] == ""
    camp.combat = None
    # handing it all back
    direction.change(camp, {"reset": "sound"})
    assert heard(camp) == {k: soundscape.auto(camp)[0][k] for k in CORE} and direction.report(camp)["steered_places"] == []
    # what isn't a choice is refused, and nothing is half-applied
    for bad in ({"ambience": "disco"}, {"time": "teatime"}, {"music": "polka"}, {"reset": "everything"}, {"looks": {"dragon:1": "x"}}):
        with pytest.raises(ValueError):
            direction.change(camp, bad)
    assert direction.load(camp.id) == direction.Direction()
    # it is kept beside the save, survives a reload, and goes when the adventure is deleted
    direction.change(camp, {"music": "wonder"})
    assert direction.file(camp.id).is_file() and soundscape.of(load_campaign(camp.id))["music"] == "wonder"
    delete_campaign(camp.id)
    assert not direction.file(camp.id).exists() and direction.load(camp.id) == direction.Direction()


def test_words_for_the_generators_make_their_own_tracks(camp):
    plain = soundscape.of(camp)
    assert (plain["track"], plain["loop"]) == ("tavern-merry", "tavern")
    direction.change(camp, {"music_words": "  slow fiddle and hand drum,   no brass ", "sound_words": "rowdier, a fiddle in the corner"})
    now = soundscape.of(camp)
    mark = direction.tag("slow fiddle and hand drum, no brass")
    assert now["track"] == "tavern-merry" + mark and now["music_words"] == "slow fiddle and hand drum, no brass" and len(mark) == 7
    assert now["loop"] == "tavern" + direction.tag("rowdier, a fiddle in the corner") and now["loop"] != plain["loop"]
    # the composer is told in the player's words, and its usual limits on instruments step aside
    said = music.caption(now["track"], now["music_words"])
    assert "for a crowded medieval tavern" in said and said.endswith("Slow fiddle and hand drum, no brass. No sung words.") and "orchestral instruments only" not in said
    assert "orchestral instruments only" in music.caption("tavern-merry") and music.describe(now["track"]) == "merry music for a crowded medieval tavern, to your direction"
    assert music.split(now["track"]) == ("tavern", "merry") and music.split("battle" + mark) == ("", "battle")
    assert music.wanted(now) == [now["track"], "battle" + mark]
    # the recorder too: the place's loop (and its night version) carry the mark; the weather is everyone's
    assert ambient.keys(now) == [now["loop"], "rain"] and ambient.plain(now["loop"]) == "tavern"
    night_forest = {"ambience": "forest", "night": True, "loop": "forest_abc123", "weather": ""}
    assert ambient.keys(night_forest) == ["forest_abc123-night"] and ambient.plain("forest_abc123-night") == "forest-night"
    assert ambient.prompt(now["loop"], now["sound_words"]).startswith("Rowdier, a fiddle in the corner. Interior of a busy medieval tavern")
    assert ambient.prompt("tavern").startswith("Interior of a busy medieval tavern") and ambient.describe(now["loop"]).endswith(", to your direction")
    # files made to words are found under their own names, beside the plain ones
    for name in ("tavern-merry-1.mp3", f"tavern-merry{mark}-1.mp3", f"tavern-merry{mark}-2.mp3", "nonsense.mp3"):
        (music.library() / name).write_bytes(b"x")
    assert music.tracks() == {"tavern-merry": ["tavern-merry-1.mp3"], f"tavern-merry{mark}": [f"tavern-merry{mark}-1.mp3", f"tavern-merry{mark}-2.mp3"]}
    assert music.wanted(now) == ["battle" + mark]
    (ambient.library() / f"{now['loop']}-1.mp3").write_bytes(b"x"); (ambient.library() / "forest_abc123-night-1.mp3").write_bytes(b"x")
    assert ambient.tracks() == {"forest_abc123-night": ["forest_abc123-night-1.mp3"], now["loop"]: [f"{now['loop']}-1.mp3"]}
    # taking the words away brings the plain ones back
    direction.change(camp, {"music_words": "", "sound_words": ""})
    assert (soundscape.of(camp)["track"], soundscape.of(camp)["loop"]) == ("tavern-merry", "tavern")


def test_the_painter_is_steered_and_pictures_can_go_back(camp):
    s = Settings(backend="demo", art_enabled=True)
    hero = camp.player
    director = art.ArtDirector(camp, s, None)
    assert director.job_for("scene").prompt.startswith("The Gilded Eel. A low tavern") and s.art_style in director.job_for("scene").prompt
    direction.change(camp, {"style": "old woodcut print, black ink on cream paper", "look": "at dusk, lanterns lit, seen from the water.",
                            "looks": {f"char:{hero.id}": "older, grey at the temples", "map": "more cover, a stream across the middle"}})
    scene = director.job_for("scene").prompt
    assert scene.startswith("The Gilded Eel, at dusk, lanterns lit, seen from the water. A low tavern") and scene.endswith("old woodcut print, black ink on cream paper")
    assert s.art_style not in scene                                                            # this adventure has its own look now
    place = camp.here
    assert director.job_for(f"place:{place.id}").prompt.startswith("The Gilded Eel, at dusk, lanterns lit, seen from the water. ")
    face = director.job_for(f"char:{hero.id}").prompt
    assert f"Portrait of {hero.name}, a " in face and "adventurer, older, grey at the temples" in face and face.endswith("old woodcut print, black ink on cream paper")
    assert "Rain drums on the roof. more cover, a stream across the middle. Orthographic" in director.job_for("map").prompt
    assert "old woodcut print" in director.moment_job("moment").prompt
    assert direction.report(camp)["looks"] == {f"char:{hero.id}": "older, grey at the temples", "map": "more cover, a stream across the middle"}
    # painting again keeps the picture before, and "the one before" swaps the two
    first = director._store("scene", b"first")
    assert camp.scene.image == first and direction.load(camp.id).before == {}
    second = director._store("scene", b"second")
    assert camp.here.image == second and direction.load(camp.id).before == {f"place:{place.id}": first}
    assert art.go_back(camp, "scene") and camp.scene.image == first and camp.here.image == first
    assert direction.load(camp.id).before == {f"place:{place.id}": second}
    assert art.go_back(camp, f"place:{place.id}") and camp.scene.image == second                # pressed again: back to the newer
    a = director._store(f"char:{hero.id}", b"a"); b = director._store(f"char:{hero.id}", b"b")
    assert art.go_back(camp, f"char:{hero.id}") and hero.portrait == a and not art.go_back(camp, "map") and not art.go_back(camp, "char:nobody")
    assert f"char:{hero.id}" in direction.report(camp)["before"]
    # what is painted without being asked can be narrowed
    hero.portrait = ""
    assert f"char:{hero.id}" in director.pending()
    skipper = art.ArtDirector(camp, Settings(backend="demo", art_enabled=True, art_auto_skip=["char", "npc"]), None)
    assert not any(t.startswith(("char:", "npc:")) for t in skipper.pending())
    # handing the pictures back leaves the sound alone
    direction.change(camp, {"music": "eerie"})
    direction.change(camp, {"reset": "pictures"})
    d = direction.load(camp.id)
    assert (d.style, d.looks, d.here(camp).look, d.music) == ("", {}, "", "eerie") and director.job_for("scene").prompt.startswith("The Gilded Eel. ")


@pytest.fixture
def table(camp):
    with TestClient(server.app) as client:
        yield client, camp


def test_the_tabs_talk_to_the_table(table):
    client, camp = table
    view = client.get(f"/api/campaigns/{camp.id}").json()
    steer = view["state"]["steer"]
    assert steer["auto"]["ambience"] == "tavern" and steer["why"]["ambience"] == "from how the place is described" and steer["place"] == "The Gilded Eel"
    assert steer["here"] == {"ambience": "", "weather": "", "time": "", "music": "", "sound_words": "", "look": ""} and steer["before"] == []
    media = view["media"]
    assert media["switches"]["art_auto"] is True and media["switches"]["art_auto_skip"] == [] and set(media["has"]) == {"composer", "ambience", "ears"}
    assert media["art_style"].startswith("painterly fantasy illustration")
    # steering answers with the new sound, and works whether or not a turn is running (it never touches the save)
    from partyofone.game.state import _path
    camp_file = _path(camp.id)
    saved = json.loads(camp_file.read_text())
    r = client.post(f"/api/campaigns/{camp.id}/direction", json={"changes": {"ambience": "cave", "music_words": "low strings"}}).json()
    assert r["sound"]["ambience"] == "cave" and r["sound"]["track"].startswith("cave-tense_") and r["steer"]["here"]["ambience"] == "cave"
    # nothing in the story set a mood, so the music follows the kind of place the player chose, and says so
    assert r["steer"]["auto"]["music"] == "tense" and r["steer"]["why"]["music"] == "the usual for a cave, the sound you chose"
    assert r["steer"]["auto"]["ambience"] == "tavern" and json.loads(camp_file.read_text()) == saved
    assert client.post(f"/api/campaigns/{camp.id}/direction", json={"changes": {"ambience": "disco"}}).status_code == 400
    assert client.get(f"/api/campaigns/{camp.id}").json()["state"]["sound"]["ambience"] == "cave"
    # one switch at a time, without sending the whole settings form
    before = load_settings()
    r = client.post("/api/settings/switch", json={"name": "art_auto", "value": False}).json()
    assert r["media"]["switches"]["art_auto"] is False and load_settings().art_auto is False
    r = client.post("/api/settings/switch", json={"name": "art_auto_skip", "value": ["monster", "nonsense", "npc"]}).json()
    assert r["media"]["switches"]["art_auto_skip"] == ["npc", "monster"] and load_settings().model == before.model
    for bad in ({"name": "api_key", "value": "x"}, {"name": "model", "value": "y"}, {"name": "art_auto_skip", "value": "all"}):
        assert client.post("/api/settings/switch", json=bad).status_code == 400
    # the picture before
    c = load_campaign(camp.id)
    d = art.ArtDirector(c, Settings(backend="demo", art_enabled=True), None)
    one = d._store("scene", b"one"); two = d._store("scene", b"two")
    save_campaign(c)
    assert client.get(f"/api/campaigns/{camp.id}").json()["state"]["steer"]["before"] == [f"place:{c.here.id}"]
    v = client.post(f"/api/campaigns/{camp.id}/paint/back", json={"target": "scene"}).json()
    assert v["state"]["scene"]["image"].endswith(one) and load_campaign(camp.id).scene.image == one
    assert client.post(f"/api/campaigns/{camp.id}/paint/back", json={"target": "map"}).status_code == 400
