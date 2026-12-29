"""The HTTP API end to end, driven by the built-in demo narrator."""
import json

import pytest
from fastapi.testclient import TestClient

from partyofone.config import Settings, save_settings
from partyofone.server.app import app


@pytest.fixture(scope="module")
def client():
    save_settings(Settings(backend="demo"))
    return TestClient(app)


def events(response):
    assert response.status_code == 200, response.text
    return [json.loads(line) for line in response.text.strip().split("\n")]


def test_builder_endpoints(client):
    opt = client.get("/api/builder").json()
    assert len(opt["races"]) == 9 and len(opt["classes"]) == 12
    spec = client.post("/api/builder/random", json={"cls": "cleric", "race": "dwarf", "name": "Hildi"}).json()
    pv = client.post("/api/builder/preview", json={"spec": spec}).json()
    assert pv["problems"] == [] and pv["sheet"]["class_name"] == "Cleric" and pv["sheet"]["ac"] >= 12
    blank = client.post("/api/builder/preview", json={"spec": {"name": "", "race": "elf", "cls": "wizard"}}).json()
    assert blank["problems"] == ["Your character needs a name."]
    assert len(blank["filled"]["cantrips"]) == 3
    assert client.post("/api/campaigns", json={"character": {"name": "", "race": "elf", "cls": "wizard"}}).status_code == 422


def test_full_session_over_http(client):
    spec = client.post("/api/builder/random", json={"cls": "fighter", "race": "human", "name": "Aldric Vance"}).json()
    evs = events(client.post("/api/campaigns", json={"surprise": True, "character": spec, "companions": 2}))
    cid = next(e for e in evs if e["type"] == "created")["id"]
    assert evs[-1]["type"] == "done"
    assert client.post(f"/api/campaigns/{cid}/turn", json={"text": "hello"}).status_code == 400   # not started

    evs = events(client.post(f"/api/campaigns/{cid}/start"))
    assert any(e["type"] == "delta" for e in evs) and not any(e["type"] == "error" for e in evs)
    view = client.get(f"/api/campaigns/{cid}").json()
    assert view["state"]["started"] and len(view["state"]["party"]) == 3 and view["log"][-1]["role"] == "dm"

    evs = events(client.post(f"/api/campaigns/{cid}/turn", json={"text": "I search the room carefully."}))
    cards = [e["entry"]["data"]["card"]["kind"] for e in evs if e["type"] == "entry" and e["entry"]["role"] == "tool"]
    assert "check" in cards

    events(client.post(f"/api/campaigns/{cid}/turn", json={"text": "I draw my sword and attack!"}))
    view = client.get(f"/api/campaigns/{cid}").json()
    assert view["has_undo"]
    pc = view["state"]["party"][0]["id"]
    for _ in range(15):
        state = client.get(f"/api/campaigns/{cid}").json()["state"]
        if not state["combat"]:
            break
        assert state["combat"]["current"] == pc or state["party"][0]["hp"] == 0   # the table always stops on the player
        path = "turn" if state["party"][0]["hp"] > 0 else "end-turn"
        events(client.post(f"/api/campaigns/{cid}/{path}", json={"text": "I attack the goblin."}))
    state = client.get(f"/api/campaigns/{cid}").json()["state"]
    assert state["combat"] is None

    before = len(client.get(f"/api/campaigns/{cid}").json()["log"])
    undone = client.post(f"/api/campaigns/{cid}/undo").json()
    assert len(undone["log"]) < before and not undone["has_undo"]


def test_hands_on_controls(client):
    spec = client.post("/api/builder/random", json={"cls": "wizard", "race": "elf", "name": "Sariel"}).json()
    cid = next(e for e in events(client.post("/api/campaigns", json={"surprise": True, "character": spec, "companions": 0}))
               if e["type"] == "created")["id"]
    base = f"/api/campaigns/{cid}"
    pc = client.get(base).json()["state"]["party"][0]
    r = client.post(f"{base}/roll", json={"expression": "2d6+1", "label": "luck"}).json()
    assert r["log"][-1]["data"]["card"]["kind"] == "roll"
    assert client.post(f"{base}/roll", json={"expression": "banana"}).status_code == 400
    r = client.post(f"{base}/check", json={"character": pc["id"], "check": "arcana"}).json()
    assert "Arcana check" in r["log"][-1]["text"]
    r = client.patch(f"{base}/characters/{pc['id']}", json={"hp": 2, "conditions": ["poisoned"], "slots_used": {"1": 1}}).json()
    me = r["state"]["party"][0]
    assert me["hp"] == 2 and me["conditions"] == ["poisoned"] and me["spellcasting"]["slots"][0]["used"] == 1
    r = client.post(f"{base}/rest", json={"kind": "long"}).json()
    assert r["state"]["party"][0]["hp"] == pc["max_hp"] and r["state"]["party"][0]["spellcasting"]["slots"][0]["used"] == 0
    assert client.post(f"{base}/characters/{pc['id']}/level-up", json={}).status_code == 400
    opts = client.get(f"{base}/characters/{pc['id']}/spell-options").json()
    assert opts["mode"] == "spellbook" and opts["limits"]["prepared"] >= 1
    too_many = client.post(f"{base}/characters/{pc['id']}/spells", json={"prepared": [o["key"] for o in opts["options"] if o["level"] == 1]})
    assert too_many.status_code == 422
    swap = opts["spells"][-opts["limits"]["prepared"]:]
    ok = client.post(f"{base}/characters/{pc['id']}/spells", json={"prepared": swap})
    assert ok.status_code == 200
    assert client.get("/api/srd/search", params={"q": "goblin"}).json()[0]["name"] == "Goblin"
    assert "Fireball" in client.get("/api/srd/spells/fireball").json()["text"]
    assert client.get("/api/campaigns/doesnotexist").status_code == 404
    assert client.delete(base).json() == {"ok": True}
    assert client.get(base).status_code == 404


def test_static_ui_is_served(client):
    assert "Party of One" in client.get("/").text
    for path in ("/js/app.js", "/js/play.js", "/css/app.css", "/fonts/alegreya-latin-wght-normal.woff2"):
        assert client.get(path).status_code == 200
