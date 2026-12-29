"""Keeping the Dungeon Master's model on the graphics card, against stand-in Ollama and ComfyUI servers."""
import asyncio
import json
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient

from partyofone.config import Settings, save_settings
from partyofone.services import placement, system
from partyofone.services.core import Managed
from partyofone.services.manager import manager

from fake_server import FakeLLM, FakeMedia

GB = 1024 ** 3


@pytest.fixture
def world():
    llm, media = FakeLLM(), FakeMedia()
    placement._is_ollama.clear()
    placement._gave_up.clear()
    s = Settings(backend="openai", base_url=llm.url, model="fake-27b", art_enabled=True, comfy_url=media.url)
    yield llm, media, s
    llm.stop()
    media.stop()


def test_reading_where_the_model_is(world):
    llm, media, s = world
    assert asyncio.run(placement.reading(Settings(backend="demo"))) == {"known": False}
    assert asyncio.run(placement.reading(s)) == {"known": True, "loaded": False}
    llm.loaded["fake-27b"] = [20 * GB, 20 * GB]
    r = asyncio.run(placement.reading(s))
    assert r["percent"] == 100 and placement.on_card(r) and "on the graphics card (100%)" in placement.describe(r)
    llm.loaded["fake-27b"] = [20 * GB, 7 * GB]
    r = asyncio.run(placement.reading(s))
    assert r["percent"] == 35 and not placement.on_card(r)
    text = placement.describe(r, (19 * GB, 24 * GB))
    assert "Only 35%" in text and "19.0 GB of 24.0 GB of video memory was already in use" in text
    llm.loaded["fake-27b"] = [20 * GB, 0]
    assert "processor only" in placement.describe(asyncio.run(placement.reading(s))) 
    # a tagged name and its bare form are the same model
    llm.loaded = {"partyofone-dm:latest": [20 * GB, 20 * GB]}
    assert asyncio.run(placement.reading(s.model_copy(update={"model": "partyofone-dm"})))["percent"] == 100
    # a server that isn't Ollama is left alone
    placement._is_ollama.clear()
    assert asyncio.run(placement.reading(s.model_copy(update={"base_url": media.url}))) == {"known": False}


def test_each_side_really_lets_go_before_the_other_starts(world):
    llm, media, s = world
    llm.loaded["fake-27b"] = [20 * GB, 20 * GB]
    llm.unload_lag = 3                                       # Ollama takes a moment to give the memory back
    assert asyncio.run(placement.unload_dm(s))
    assert llm.unloads == [{"model": "fake-27b", "keep_alive": 0}] and "fake-27b" not in llm.loaded

    media.held = 12 * GB                                     # the painter has its model on the card
    assert asyncio.run(placement.release_painter(s)) == "freed" and media.held == 0 and media.frees == 1
    media.held, media.sticky = 12 * GB, True                 # a painter that won't let go, and isn't ours to stop
    assert asyncio.run(placement.release_painter(s, wait=1.2)) == "stuck"
    assert asyncio.run(placement.release_painter(s.model_copy(update={"comfy_url": "http://127.0.0.1:9"}))) == ""

    # ... but when the game started the painter itself, it stops it: that always frees the memory
    async def ours():
        proc = Managed("art-test", [sys.executable, "-c", "import time; time.sleep(60)"])
        proc.start()
        manager.procs["art"] = proc
        try:
            assert await placement.release_painter(s, wait=1.2) == "stopped"
            assert "art" not in manager.procs and not proc.alive()
        finally:
            proc.stop(1)
            manager.procs.pop("art", None)

    asyncio.run(ours())


def test_a_model_that_slipped_onto_the_processor_is_moved_back(world, monkeypatch):
    llm, media, s = world
    monkeypatch.setattr(system, "vram_usage", lambda: (int(1.5 * GB), 24 * GB))
    llm.gpu_fraction = lambda: 1.0 if not media.held else 0.3   # it only fits when the painter has let go
    media.held = 12 * GB
    llm.loaded["fake-27b"] = [20 * GB, 6 * GB]                # loaded while the painter still held the card
    said = []

    async def say(text):
        said.append(text)

    r = asyncio.run(placement.guard(s, say))
    assert r["ok"] and r["percent"] == 100 and "on the graphics card (100%)" in r["detail"]
    assert media.frees == 1 and len(llm.unloads) == 1 and llm.loads == [{"model": "fake-27b"}]
    assert said == ["Clearing the graphics card…", "Loading the Dungeon Master's model onto the graphics card…"]
    again = asyncio.run(placement.guard(s, say))               # all is well: nothing more is done
    assert again["ok"] and again["detail"] == "" and len(llm.loads) == 1


def test_when_it_cannot_be_fixed_it_says_why_and_stops_trying(world, monkeypatch):
    llm, media, s = world
    monkeypatch.setattr(system, "vram_usage", lambda: (int(0.8 * GB), 24 * GB))
    llm.gpu_fraction = lambda: 0.0                             # an Ollama that has lost the card
    llm.loaded["fake-27b"] = [20 * GB, 0]
    r = asyncio.run(placement.guard(s))
    assert not r["ok"] and r["percent"] == 0 and "restart Ollama" in r["detail"] and "ollama-rocm" in r["detail"]
    assert len(llm.loads) == 1
    r = asyncio.run(placement.guard(s))                        # the next turn doesn't reload it all over again
    assert not r["ok"] and len(llm.loads) == 1 and "processor only" in r["detail"]
    llm.gpu_fraction = lambda: 1.0                             # the player fixes Ollama and presses the button
    r = asyncio.run(placement.restore(s))
    assert r["ok"] and len(llm.loads) == 2 and s.model not in placement._gave_up


def test_the_table_reports_placement_after_every_turn(tmp_path, monkeypatch):
    from partyofone.server.app import app
    monkeypatch.setenv("PARTYOFONE_HOME", str(tmp_path))
    save_settings(Settings(backend="demo"))
    client = TestClient(app)
    spec = client.post("/api/builder/random", json={"cls": "fighter", "race": "human", "name": "Aldric Vance"}).json()
    lines = client.post("/api/campaigns", json={"surprise": True, "character": spec, "companions": 0}).text.splitlines()
    cid = next(e for e in map(json.loads, lines) if e["type"] == "created")["id"]
    evs = [json.loads(line) for line in client.post(f"/api/campaigns/{cid}/start").text.splitlines() if line.strip()]
    gpu = next(e for e in evs if e["type"] == "gpu")
    assert gpu["known"] is False and gpu["ok"] is True          # the demo narrator has nothing to place
    st = client.get("/api/status").json()
    assert "gpu" not in st or st["gpu"]["ok"]
    r = client.post("/api/dm/restore").json()
    assert r["ok"] is False and "doesn't report" in r["detail"]
