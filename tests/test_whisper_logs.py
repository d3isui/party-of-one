"""A whisper to the Dungeon Master, and the Logs page's view under the hood."""
import asyncio
import json
import random

import pytest
from fastapi.testclient import TestClient

from partyofone import oplog
from partyofone.config import Settings, save_settings
from partyofone.game import chronicle, prompts, recap
from partyofone.game.dm import Table
from partyofone.game.engine import Engine
from partyofone.game.state import Campaign, save_campaign
from partyofone.paths import logs_dir
from partyofone.server.app import app

from fake_server import FakeLLM, text_chunks, tool_chunks_ollama
from test_engine import party


def events(response):
    assert response.status_code == 200, response.text
    return [json.loads(line) for line in response.text.strip().split("\n")]


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("PARTYOFONE_HOME", str(tmp_path / "home"))
    oplog.clear()
    return tmp_path


@pytest.fixture
def demo(home):
    save_settings(Settings(backend="demo"))
    client = TestClient(app)
    spec = client.post("/api/builder/random", json={"cls": "fighter", "race": "human", "name": "Aldric Vance"}).json()
    evs = events(client.post("/api/campaigns", json={"surprise": True, "character": spec, "companions": 1}))
    cid = next(e for e in evs if e["type"] == "created")["id"]
    return client, cid


@pytest.fixture
def fake():
    server = FakeLLM()
    yield server
    server.stop()


# ------------------------------------------------------------------ whisper
def test_a_whisper_reaches_the_dungeon_master_and_nobody_else(home, fake):
    rng = random.Random(4)
    c = Campaign(party=party(rng), started=True, chattiness="quiet")
    Engine(c).set_scene("The Gilded Eel", "A low tavern on stilts.")
    save_campaign(c)
    settings = Settings(backend="openai", base_url=fake.url, model="fake-27b")
    seen = []

    async def emit(ev):
        seen.append(ev)

    table = Table(c, settings, emit, rng)
    before = len(c.log)
    fake.script = [tool_chunks_ollama([("start_combat", {"enemies": [{"monster": "goblin", "count": 1}]})]),
                   text_chunks(["Steel clears leather. ", "Roll for it."])]
    fake.brain = None
    asyncio.run(table.whisper("  Hey, have us roll initiative, they drew their weapons.  "))

    entry = c.log[before]
    assert (entry.role, entry.text, entry.name) == ("whisper", "Hey, have us roll initiative, they drew their weapons.", c.player.name)
    assert c.combat is not None                                   # the Dungeon Master did what was asked, with his tools
    first = fake.requests[0]
    system, last = first["messages"][0]["content"], first["messages"][-1]["content"]
    assert "WHISPERS." in system and "never have a character react" in system
    assert f"[Whisper to you, the Dungeon Master, from {c.player.name}'s player, out of character: Hey, have us roll initiative" in last
    assert "[TABLE STATE" in last and "just whispered to you" in last
    assert any(e["type"] == "entry" and e["entry"]["role"] == "whisper" for e in seen)
    # nobody in the story heard it: not the companions, not the summary, the recap or the chronicle
    companion = next(x for x in c.party if x.kind != "pc")
    assert "initiative, they drew" not in prompts.recent_transcript(c) + prompts.companion_situation(c, companion, "react")
    assert "initiative, they drew" not in json.dumps(prompts.summary_messages("", c.log))
    assert "initiative, they drew" not in recap.plain(c) + " ".join(recap.facts(c))
    assert "initiative, they drew" not in chronicle.build(c) and "Steel clears leather." in chronicle.build(c)
    # and it is in the game's log, as a whisper and as a request to the model
    kinds = [(e["kind"], e["text"]) for e in oplog.recent()]
    assert ("whisper", "Whispered to the Dungeon Master: Hey, have us roll initiative, they drew their weapons.") in kinds
    assert any(k == "rules" and t.startswith("start_combat(") for k, t in kinds)
    # it stays in what the Dungeon Master is shown on later turns, still marked as out of character
    later = prompts.dm_messages(c, 8000)
    assert sum("[Whisper to you" in (m.get("content") or "") for m in later) == 1

    # a whispered question is answered in brackets, to the player alone: the answer is in the story log for
    # the page to show, but not in what companions hear, what is summarised, or the chronicle
    fake.script = [text_chunks(["[The goblin has 7 hit points left.]\n\n", "The goblin bares its teeth."])]
    asyncio.run(table.whisper("How\nhurt is the goblin?"))
    assert c.log[-1].role == "dm" and c.log[-1].text.startswith("[The goblin has 7 hit points left.]")
    assert "out of character: How hurt is the goblin?]" in fake.requests[-1]["messages"][-1]["content"]      # one line, however it was typed
    assert prompts.in_story(c.log[-1].text) == "The goblin bares its teeth."
    for heard in (prompts.recent_transcript(c), json.dumps(prompts.summary_messages("", c.log)), chronicle.build(c)):
        assert "7 hit points left" not in heard and "The goblin bares its teeth." in heard


def test_whispering_over_http_with_the_demo_narrator(demo):
    client, cid = demo
    assert client.post(f"/api/campaigns/{cid}/whisper", json={"text": "roll initiative"}).status_code == 400     # not started
    events(client.post(f"/api/campaigns/{cid}/start"))
    assert client.post(f"/api/campaigns/{cid}/whisper", json={"text": ""}).status_code == 422

    # "have x say this to my character": the person named says the line
    evs = events(client.post(f"/api/campaigns/{cid}/turn", json={"text": "I greet the people here and ask for news."}))
    npc = client.get(f"/api/campaigns/{cid}").json()["state"]["npcs"][0]["name"]
    evs = events(client.post(f"/api/campaigns/{cid}/whisper", json={"text": f'Have {npc.split()[0]} say "the bell rang twice last night" to my character.'}))
    assert not any(e["type"] == "error" for e in evs)
    view = client.get(f"/api/campaigns/{cid}").json()
    whisper = next(e for e in reversed(view["log"]) if e["role"] == "whisper")
    assert "the bell rang twice" in whisper["text"]
    assert view["log"][-1]["role"] == "dm" and f'{npc}: "The bell rang twice last night"' in view["log"][-1]["text"]
    assert view["has_undo"]
    assert not any(e["role"] == "companion" and e["id"] > whisper["id"] for e in view["log"])      # no one answers a whisper

    # "have us roll for initiative": the fight starts, and stops on the player's turn
    evs = events(client.post(f"/api/campaigns/{cid}/whisper", json={"text": "Hey you should have us roll for initiative since they drew their weapons"}))
    state = client.get(f"/api/campaigns/{cid}").json()["state"]
    assert state["combat"] and state["combat"]["current"] == state["party"][0]["id"]
    assert any(e["type"] == "entry" and (e["entry"]["data"].get("card") or {}).get("kind") == "initiative" for e in evs)
    log = client.get(f"/api/campaigns/{cid}").json()["log"]
    assert sum(e["role"] == "player" for e in log) == 1 and sum(e["role"] == "whisper" for e in log) == 2   # a whisper is not one of the player's turns

    # taking it back takes back the fight too
    undone = client.post(f"/api/campaigns/{cid}/undo").json()
    assert undone["state"]["combat"] is None and undone["log"][-1]["role"] == "dm"


# ------------------------------------------------------------------ logs
def test_the_log_keeps_what_happened_and_the_detail_of_the_newest(home):
    a = oplog.record("card", "The  painter\ngave its memory back", 1.234)
    b = oplog.record("model", "asked", 2, {"messages": [{"role": "user", "content": "hello"}], "reply": "hi"})
    c = oplog.error("picture", "Painting failed: no card")
    rows = oplog.recent()
    assert [r["id"] for r in rows] == [a, b, c]
    assert rows[0]["text"] == "The painter gave its memory back" and rows[0]["secs"] == 1.23 and rows[0]["detail"] is False
    assert rows[1]["detail"] is True and oplog.detail(b)["reply"] == "hi" and oplog.detail(a) is None
    assert rows[2]["level"] == "error"
    assert [r["id"] for r in oplog.recent(after=b)] == [c]
    assert oplog.record("nonsense", "x") and oplog.recent()[-1]["kind"] == "game"
    # only the newest keep their detail, and only the newest entries are kept at all
    for i in range(oplog.DETAILS + 5):
        oplog.record("model", f"call {i}", detail={"n": i})
    assert oplog.detail(b) is None and oplog.detail(oplog.recent()[-1]["id"]) == {"n": oplog.DETAILS + 4}
    # what is going on right now
    with oplog.doing("picture", "Painting the place"):
        assert [d["text"] for d in oplog.now()] == ["Painting the place"]
    assert oplog.now() == []
    # and all of it is on disk, one line each, without the bulk
    lines = [json.loads(x) for x in (logs_dir() / "game.log").read_text(encoding="utf-8").splitlines()]
    assert lines[1]["text"] == "asked" and lines[1]["detail"] is True and "messages" not in lines[1] and lines[1]["at"][:2] == "20"


def test_the_logs_page_sees_a_turn_from_the_inside(demo):
    client, cid = demo
    events(client.post(f"/api/campaigns/{cid}/start"))
    oplog.clear()
    events(client.post(f"/api/campaigns/{cid}/turn", json={"text": "I search the room carefully."}))
    r = client.get("/api/logs").json()
    kinds = [e["kind"] for e in r["entries"]]
    assert "model" in kinds and "rules" in kinds and r["last"] == r["entries"][-1]["id"] and r["now"] == []
    rule = next(e for e in r["entries"] if e["kind"] == "rules")
    assert rule["text"].startswith("ability_check(") and "Investigation" in rule["text"] and "→" in rule["text"]
    call = next(e for e in r["entries"] if e["kind"] == "model")
    assert "The Dungeon Master's turn" in call["text"] and "demo narrator" in call["text"] and call["detail"]
    d = client.get(f"/api/logs/detail/{call['id']}").json()
    assert d["messages"][0]["role"] == "system" and "I search the room carefully." in d["messages"][-1]["content"]
    assert d["tool_calls"][0]["name"] == "ability_check" and "ability_check" in d["tools_offered"]
    assert client.get("/api/logs/detail/999999").status_code == 404
    assert client.get(f"/api/logs?after={r['last']}").json()["entries"] == []

    # what is running, in plain rows
    rows = {x["what"]: x for x in client.get("/api/logs/running").json()["rows"]}
    assert rows["The game"]["state"] == "running" and "Party of One" in rows["The game"]["detail"]
    assert rows["Dungeon Master"]["state"] == "demo narrator"
    assert rows["Painter, composer and sound recorder (ComfyUI)"]["state"] == "not running"
    assert "Graphics card" in rows

    # the files: only those in the logs folder, and only their end
    (logs_dir() / "comfyui.log").write_text("\n".join(f"line {i}" for i in range(1000)), encoding="utf-8")
    (logs_dir() / "notes.txt").write_text("not a log", encoding="utf-8")
    files = client.get("/api/logs/files").json()
    assert {f["name"] for f in files["files"]} == {"comfyui.log", "game.log"} and files["folder"] == str(logs_dir())
    tail = client.get("/api/logs/file", params={"name": "comfyui.log", "lines": 50}).json()
    assert tail["lines"] == 50 and tail["text"].endswith("line 999") and tail["text"].startswith("line 950")
    for bad in ("../settings.json", "/etc/passwd", "notes.txt", "nothing.log"):
        assert client.get("/api/logs/file", params={"name": bad}).status_code == 404

    # trouble is recorded too: a request that fails on the server's side shows up as an error
    assert client.get("/api/logs/detail/abc").status_code == 422


def test_a_request_to_a_real_model_is_logged_with_all_of_it_and_no_secrets(home, fake):
    from partyofone.llm.client import LLMClient
    fake.brain = None
    fake.script = [text_chunks(["Fog rolls in. ", "What do you do?"])]
    client = LLMClient(fake.url.replace("//", "//someone:hunter2@"), "fake-27b", api_key="sk-very-secret")

    async def go():
        return await client.complete([{"role": "system", "content": "You are the DM."}, {"role": "user", "content": "I look around."}], meta={"purpose": "dm"})

    assert asyncio.run(go()) == "Fog rolls in. What do you do?"
    row = oplog.recent()[-1]
    assert row["kind"] == "model" and "fake-27b answered in" in row["text"] and "The Dungeon Master's turn" in row["text"] and row["secs"] is not None
    d = oplog.detail(row["id"])
    assert d["reply"] == "Fog rolls in. What do you do?" and d["messages"][1]["content"] == "I look around." and d["requests"] == 1
    assert d["thinking"] == "asked for none" and d["server"] == fake.url and len(d["messages"]) == 2
    blob = json.dumps(d) + (logs_dir() / "game.log").read_text(encoding="utf-8")
    assert "sk-very-secret" not in blob and "hunter2" not in blob

    # a failure is an error in the log, with what was sent
    fake.script = [(500, "the model fell over")]
    with pytest.raises(Exception):
        asyncio.run(go())
    row = oplog.recent()[-1]
    assert row["level"] == "error" and "failed after" in row["text"] and "the model fell over" in row["text"]
