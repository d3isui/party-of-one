"""The model client against a scripted OpenAI-compatible server: streaming, tool calls, and a full DM turn."""
import asyncio
import random

import pytest

from fake_server import FakeLLM, text_chunks, tool_chunks_llamacpp, tool_chunks_ollama
from partyofone.config import Settings
from partyofone.game import prompts
from partyofone.game.create import NewCampaign, create_campaign
from partyofone.game.dm import Table
from partyofone.llm.client import LLMClient, LLMError, StreamFilter, extract_json, parse_arguments
from partyofone.rules import character as C


@pytest.fixture(scope="module")
def fake():
    server = FakeLLM()
    yield server
    server.stop()


def collect(client, messages, tools=None, **kw):
    async def run():
        text, final = "", None
        async for kind, val in client.stream_chat(messages, tools, **kw):
            if kind == "text":
                text += val
            else:
                final = val
        return text, final
    return asyncio.run(run())


def test_stream_filter_hides_thinking_across_chunk_boundaries():
    f = StreamFilter()
    out = "".join(f.feed(p) for p in ["Hel", "lo <th", "ink>secret pl", "an</thi", "nk> wor", "ld <b>ok</b> 3 < 4"]) + f.flush()
    assert out == "Hello  world <b>ok</b> 3 < 4"
    assert f.captured["think"] == ["secret plan"]
    g = StreamFilter()
    assert g.feed("<think>never closed") + g.flush() == ""


def test_argument_and_json_repair():
    assert parse_arguments('{"a": 1,}')[0] == {"a": 1}
    assert parse_arguments("{'a': 'b'}")[0] == {"a": "b"}
    assert parse_arguments("not json")[1]
    assert extract_json('Sure!\n```json\n{"title": "X", "n": [1, 2,]}\n```')["title"] == "X"
    assert extract_json('<think>hmm {"no": 1}</think>{"title": "A {brace} in text"}')["title"] == "A {brace} in text"
    assert extract_json('{"title": "Cut off", "acts": [{"title": "One"')["title"] == "Cut off"


def test_text_streaming_and_think_tags(fake):
    fake.script = [text_chunks(["<think>plan", "ning</think>The door ", "creaks open."])]
    client = LLMClient(fake.url, "fake-27b")
    text, final = collect(client, [{"role": "user", "content": "hi"}])
    assert text == "The door creaks open." and final.content == text and not final.tool_calls
    assert asyncio.run(client.list_models()) == ["fake-27b", "tiny-4b"]


def test_tool_calls_in_both_wire_styles(fake):
    client = LLMClient(fake.url, "fake-27b")
    fake.script = [tool_chunks_llamacpp("ability_check", {"character": "Aldric", "check": "Stealth", "dc": 12})]
    _, final = collect(client, [{"role": "user", "content": "x"}], [{"type": "function", "function": {"name": "ability_check"}}])
    assert [(t.name, t.arguments) for t in final.tool_calls] == [
        ("ability_check", {"character": "Aldric", "check": "Stealth", "dc": 12})]
    fake.script = [tool_chunks_ollama([("attack", {"attacker": "Goblin", "target": "Aldric"}), ("next_turn", {})])]
    _, final = collect(client, [{"role": "user", "content": "x"}], [])
    assert [t.name for t in final.tool_calls] == ["attack", "next_turn"]
    assert final.tool_calls[0].arguments == {"attacker": "Goblin", "target": "Aldric"}
    fake.script = [text_chunks(['You lunge. <tool_call>{"name": "attack", "arguments": {"attacker": "A", "target": "B"}}', "</tool_call>"])]
    text, final = collect(client, [{"role": "user", "content": "x"}], [])
    assert text.strip() == "You lunge." and final.tool_calls[0].name == "attack"


def test_errors_are_explained(fake):
    fake.script = [(400, "registry.ollama.ai/library/foo does not support tools")]
    with pytest.raises(LLMError, match="tool calling"):
        collect(LLMClient(fake.url, "foo"), [{"role": "user", "content": "x"}], [{}])
    with pytest.raises(LLMError, match="Can't reach"):
        collect(LLMClient("http://127.0.0.1:9/v1", "x"), [{"role": "user", "content": "x"}])
    with pytest.raises(LLMError, match="No model selected"):
        collect(LLMClient(fake.url, ""), [{"role": "user", "content": "x"}])


def test_probe_reports_tool_support(fake):
    client = LLMClient(fake.url, "fake-27b")
    fake.script = [tool_chunks_ollama([("roll_dice", {"expression": "1d20"})])]
    assert asyncio.run(client.probe())["tools"] is True
    fake.script = [text_chunks(["I rolled a 14!"])]
    out = asyncio.run(client.probe())
    assert out["ok"] and out["tools"] is False


CAMPAIGN_JSON = """{"title": "Ash Over Vellmoor", "pitch": "The beacon has gone dark.", "setting": "A fen town.",
 "tone": "eerie", "hook": "A debt.", "opening": {"location": "Vellmoor Gate", "description": "Fog and torches.",
 "situation": "The gate guard is missing."}, "truth": "The warden did it.",
 "villain": {"name": "Warden Hask", "what": "a warden", "wants": "silence", "methods": "fear", "weakness": "pride"},
 "acts": [{"title": "Fog", "goal": "Get in", "beats": ["a", "b"], "twist": "t"}],
 "locations": [{"name": "Vellmoor Gate", "description": "Wet stone", "danger": "none"}],
 "npcs": [{"name": "Edda Crane", "role": "gatekeeper", "description": "Tall", "personality": "dry",
           "voice": "low, slow", "attitude": "wary", "secret": "She has the key."}],
 "encounters": [{"where": "Gate", "monsters": "2 bandits", "note": "n"}], "rewards": ["30 gp"],
 "first_quest": {"title": "Find the guard", "text": "He was last seen at dusk."},
 "companions": [{"name": "Tamsin Reed", "personality": "wry", "speech": "clipped", "voice": "alto", "appearance": "scarred",
                 "backstory": "Ex-smuggler.", "bond": "Owes you.", "flaw": "greedy"}]}"""


def test_world_generation_and_a_full_dm_turn(fake):
    """Create a campaign from model JSON, then play a turn where the model calls a tool and narrates."""
    rng = random.Random(3)
    settings = Settings(backend="openai", base_url=fake.url, model="fake-27b")
    events = []

    async def emit(ev):
        events.append(ev)

    spec = C.random_spec(rng, "rogue", "halfling", "Pip Underbough")
    fake.requests.clear()
    fake.script = [text_chunks(["Here you go:\n```json\n", CAMPAIGN_JSON[:400], CAMPAIGN_JSON[400:], "\n```"])]
    camp = asyncio.run(create_campaign(NewCampaign(prompt="A fen town with a dark beacon", character=spec, companions=1),
                                       settings, emit, rng))
    assert camp.title == "Ash Over Vellmoor" and camp.scene.location == "Vellmoor Gate"
    assert camp.journal[0].title == "Find the guard"
    assert camp.companions[0].name == "Tamsin Reed" and camp.companions[0].persona.speech == "clipped"
    assert camp.npcs[0].secret == "She has the key." and not camp.npcs[0].met
    world_request = fake.requests[0]
    assert world_request["response_format"] == {"type": "json_object"}
    assert "Pip Underbough" in world_request["messages"][1]["content"]

    table = Table(camp, settings, emit, rng)
    fake.script = [text_chunks(["Fog rolls over Vellmoor Gate.\n\n", 'Edda Crane: "State your business."\n\nWhat do you do?'])]
    asyncio.run(table.start())
    assert camp.started and camp.log[-1].role == "dm"

    fake.requests.clear()
    fake.script = [
        tool_chunks_llamacpp("ability_check", {"character": "Pip", "check": "Stealth", "dc": 12, "reason": "slip past"}),
        tool_chunks_ollama([("introduce_npc", {"name": "Edda Crane", "role": "gatekeeper", "description": "Tall", "voice": "low"}),
                            ("bogus_tool", {"x": 1})]),
        text_chunks(["You melt into the fog. ", "Edda never turns her head."]),
        text_chunks(["..."]),   # companion banter, if the dice ask for it
    ]
    camp.chattiness = "quiet"
    asyncio.run(table.player_turn("I sneak past the gatekeeper."))
    roles = [(e.role, e.data.get("tool")) for e in camp.log[-5:]]
    assert roles == [("player", None), ("tool", "ability_check"), ("tool", "introduce_npc"), ("tool", "bogus_tool"), ("dm", None)]
    check = camp.log[-4]
    assert check.data["ok"] and "Stealth check" in check.data["result"]
    assert not camp.log[-2].data["ok"] and "Unknown tool" in camp.log[-2].data["result"]
    assert camp.npcs[0].met
    assert camp.log[-1].text == "You melt into the fog. Edda never turns her head."

    # what the model was sent: rules, secrets, table state, tool results fed back
    first, second, third = fake.requests[:3]
    system = first["messages"][0]["content"]
    assert "Dungeon Master" in system and "The warden did it." in system and "Tamsin Reed" in system
    assert "[TABLE STATE" in first["messages"][-1]["content"] and "I sneak past" in first["messages"][-1]["content"]
    assert {t["function"]["name"] for t in first["tools"]} >= {"ability_check", "attack", "start_combat", "cast_spell"}
    assert second["messages"][-1]["role"] == "tool" and "Stealth check" in second["messages"][-1]["content"]
    assert third["messages"][-1]["role"] == "tool" and "Unknown tool" in third["messages"][-1]["content"]

    # the next turn's history replays the tool exchange in the right order
    msgs = prompts.dm_messages(camp, 12000)
    kinds = [m["role"] for m in msgs]
    assert kinds[0] == "system" and kinds[1] == "user"
    for i, m in enumerate(msgs):
        if m["role"] == "tool":
            assert msgs[i - 1]["role"] in ("assistant", "tool")
        if m["role"] == "assistant" and m.get("tool_calls"):
            ids = [tc["id"] for tc in m["tool_calls"]]
            following = [x["tool_call_id"] for x in msgs[i + 1:i + 1 + len(ids)]]
            assert following == ids
    assert any(ev["type"] == "delta" for ev in events) and any(ev["type"] == "state" for ev in events)


def test_bad_world_json_falls_back(fake):
    rng = random.Random(4)
    settings = Settings(backend="openai", base_url=fake.url, model="fake-27b")
    fake.script = [text_chunks(["I'd love to help! Here is a campaign about dragons."]), text_chunks(["Still no JSON."])]
    spec = C.random_spec(rng, "fighter", "human", "Mara Vance")
    camp = asyncio.run(create_campaign(NewCampaign(prompt="dragons", character=spec, companions=0), settings, None, rng))
    assert camp.bible.get("generation_error") and camp.scene.location and camp.party[0].name == "Mara Vance"
