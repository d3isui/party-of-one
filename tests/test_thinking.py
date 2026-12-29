"""Reasoning ("thinking") models: their thinking counts against the reply, and servers hand it over in
different ways. These tests stand a model like that behind the test server and play against it."""
import asyncio
import json
import random

import pytest

from partyofone.config import Settings, make_client
from partyofone.game.create import NewCampaign, create_campaign, read_notes, why_unread
from partyofone.game.dm import Table
from partyofone.llm import client as llm
from partyofone.llm.client import LLMClient, StreamFilter, extract_json
from partyofone.rules import character as C

from fake_server import FakeLLM, text_chunks, thinking_model
from test_llm import CAMPAIGN_JSON, collect

ASK = [{"role": "user", "content": "Say something."}]


@pytest.fixture
def fake():
    server = FakeLLM()
    llm._thinkers.clear(); llm._plain.clear()
    yield server
    server.stop()
    llm._thinkers.clear(); llm._plain.clear()


def notes_in_pieces(n: int = 40) -> list[str]:
    step = max(1, len(CAMPAIGN_JSON) // n)
    return [CAMPAIGN_JSON[i:i + step] for i in range(0, len(CAMPAIGN_JSON), step)]


def test_the_report_from_the_table(fake):
    """What a player saw with Qwen 3.6 on Ollama: the world notes came back empty, twice. The model thought
    its whole allowance away, and the thinking arrives in a field of its own, so the reply held nothing."""
    fake.brain = thinking_model(think=9000, answer=notes_in_pieces(), style="reasoning")
    old_way = {"model": "q", "messages": ASK, "stream": True, "max_tokens": 4000, "response_format": {"type": "json_object"}}
    import httpx
    lines = [json.loads(l[5:]) for l in httpx.post(fake.url + "/chat/completions", json=old_way).text.splitlines()
             if l.startswith("data: {")]
    assert not any(c["choices"][0]["delta"].get("content") for c in lines)          # nothing to read: "no JSON object found"
    assert lines[-1]["choices"][0]["finish_reason"] == "length" and len(lines) == 4001

    # now: the world is written without thinking, and the notes arrive on the first try
    rng = random.Random(3)
    settings = Settings(backend="openai", base_url=fake.url, model="qwen-thinks")
    seen = []

    async def emit(ev):
        seen.append(ev)

    fake.requests.clear()
    spec = C.random_spec(rng, "fighter", "human", "Mara Quill")
    camp = asyncio.run(create_campaign(NewCampaign(prompt="A fen town with a dark beacon", character=spec, companions=1), settings, emit, rng))
    assert camp.title == "Ash Over Vellmoor" and not camp.bible.get("generation_error")
    assert len(fake.requests) == 1
    sent = fake.requests[0]
    assert sent["reasoning_effort"] == "none" and sent["chat_template_kwargs"] == {"enable_thinking": False}
    assert sent["max_tokens"] == 5000 and sent["response_format"] == {"type": "json_object"}


@pytest.mark.parametrize("style", ["reasoning", "reasoning_content", "tags"])
def test_a_model_that_thinks_whatever_it_is_told_gets_room(fake, style):
    fake.brain = thinking_model(think=500, answer=["I ", "hold ", "the ", "door."], style=style, obeys=False)
    c = LLMClient(fake.url, "stubborn")
    thought = []

    async def on_think(n):
        thought.append(n)

    # a companion's line has room for 220 tokens: all of it goes on thinking, so the game asks again with more
    text, final = collect(c, ASK, max_tokens=220, think=False, on_think=on_think)
    assert text.strip() == "I hold the door." and final.content == "I hold the door." and final.finish_reason == "stop"
    assert [r["max_tokens"] for r in fake.requests] == [220, 220 + 2 * llm.THINK_ROOM]
    assert final.thought.startswith("hm hm") and thought and thought[-1] >= 1500
    assert "<think>" not in text and "hm" not in text
    # and it is remembered: the next request leaves room from the start, and so does a Dungeon Master's turn
    assert c._key in llm._thinkers and c.think_room == llm.THINK_ROOM
    fake.requests.clear()
    assert collect(c, ASK, max_tokens=220, think=False)[1].content == "I hold the door."
    assert [r["max_tokens"] for r in fake.requests] == [220 + llm.THINK_ROOM]


def test_thinking_that_fits_is_never_asked_for_twice(fake):
    fake.brain = thinking_model(think=100, answer=["Fine."], obeys=False)
    text, final = collect(LLMClient(fake.url, "brief"), ASK, max_tokens=220, think=False)
    assert text == "Fine." and len(fake.requests) == 1 and final.thought


def test_a_model_that_thinks_without_end_fails_once_not_forever(fake):
    fake.brain = thinking_model(think=10 ** 6, answer=["never"], obeys=False)
    text, final = collect(LLMClient(fake.url, "lost"), ASK, max_tokens=100, think=False)
    assert text == "" and final.finish_reason == "length" and final.thought and len(fake.requests) == 2


def test_a_server_that_refuses_the_request_not_to_think(fake):
    def strict(body):
        if "reasoning_effort" in body or "chat_template_kwargs" in body:
            return (400, "Unrecognized request argument supplied: reasoning_effort")
        return text_chunks(["Plain ", "answer."])
    fake.brain = strict
    c = LLMClient(fake.url, "strict")
    assert collect(c, ASK, max_tokens=50, think=False)[0] == "Plain answer."
    assert ["reasoning_effort" in r for r in fake.requests] == [True, False]
    fake.requests.clear()
    assert collect(c, ASK, max_tokens=50, think=False)[0] == "Plain answer."            # remembered: asked plainly from then on
    assert ["reasoning_effort" in r for r in fake.requests] == [False]
    # any other refusal is still reported
    fake.brain = lambda body: (400, "model is overloaded")
    with pytest.raises(llm.LLMError, match="overloaded"):
        collect(LLMClient(fake.url, "other"), ASK, think=False)


def test_the_players_own_options_win(fake):
    fake.brain = thinking_model(think=50, answer=["Thought ", "through."])
    c = LLMClient(fake.url, "mine", extra={"reasoning_effort": "high"})
    text, final = collect(c, ASK, max_tokens=300, think=False)
    assert fake.requests[0]["reasoning_effort"] == "high" and "chat_template_kwargs" not in fake.requests[0]
    assert text == "Thought through." and final.thought


def test_thinking_left_in_the_text_with_only_its_closing_tag(fake):
    """Some templates open the thinking block out of sight, so only </think> arrives."""
    fake.brain = thinking_model(think=30, answer=["The gate ", "stands open."], style="bare", obeys=False)
    text, final = collect(LLMClient(fake.url, "bare"), ASK, max_tokens=500, think=False)
    assert final.recalled and final.content == "The gate stands open." and "hm" in final.thought
    assert text.endswith("The gate stands open.")                     # the stream showed the thinking first; the final text is right
    f = StreamFilter()
    out = "".join(f.feed(p) for p in ["Let me th", "ink.</th", "ink>Hello", " there"]) + f.flush()
    assert out.endswith("Hello there") and f.recalls == 1
    assert extract_json('thinking about {"a": 1} first</think>\n{"title": "T"}') == {"title": "T"}


def test_notes_found_in_the_thinking(fake):
    """Asked for JSON while thinking, a server can hand the whole answer over as thinking."""
    assert read_notes("", "I'll draft it. {not json} Then:\n" + CAMPAIGN_JSON)["title"] == "Ash Over Vellmoor"
    assert read_notes(CAMPAIGN_JSON.replace("Ash Over Vellmoor", "From the reply"), CAMPAIGN_JSON)["title"] == "From the reply"   # the reply comes first
    with pytest.raises(ValueError):
        read_notes("", "Just musing, {braces} and all.")
    fake.brain = thinking_model(think=200, answer=notes_in_pieces(), json_goes_astray=True, obeys=False)
    rng = random.Random(5)
    settings = Settings(backend="openai", base_url=fake.url, model="astray")
    spec = C.random_spec(rng, "fighter", "human", "Mara Quill")
    camp = asyncio.run(create_campaign(NewCampaign(prompt="A fen town", character=spec, companions=1), settings, None, rng))
    assert camp.title == "Ash Over Vellmoor" and not camp.bible.get("generation_error") and len(fake.requests) == 1


def test_when_the_notes_cant_be_had_the_reason_is_said(fake):
    fake.brain = thinking_model(think=10 ** 6, answer=["x"], obeys=False)
    rng = random.Random(6)
    settings = Settings(backend="openai", base_url=fake.url, model="lost")
    spec = C.random_spec(rng, "fighter", "human", "Mara Quill")
    stages = []

    async def emit(ev):
        stages.append(ev)

    camp = asyncio.run(create_campaign(NewCampaign(prompt="dragons", character=spec, companions=0), settings, emit, rng))
    assert camp.bible["generation_error"] == "the model spent its whole reply thinking and never wrote the notes (it ran out of room)"
    assert camp.scene.location and any(e.get("thinking") for e in stages)                    # the wait showed what was going on
    assert [r["max_tokens"] for r in fake.requests] == [5000, 5000 + 2 * llm.THINK_ROOM]      # asked twice, then no more waiting
    assert why_unread(ValueError("no JSON object found"), "", {}) == "the model's reply was empty"
    assert why_unread(ValueError("no JSON object found"), "Sure! Here is a campaign about dragons.", {}) == \
        "the reply wasn't in the form asked for (no JSON object found); it began: “Sure! Here is a campaign about dragons.”"


def test_the_dungeon_master_thinks_only_when_asked_to(fake):
    rng = random.Random(7)
    fake.brain = thinking_model(think=700, answer=["The ", "rain ", "eases."])
    spec = C.random_spec(rng, "fighter", "human", "Mara Quill")

    def turn(settings):
        events = []

        async def emit(ev):
            events.append(ev)

        async def go():
            from partyofone.config import Settings as S
            demo = S(backend="demo")
            camp = await create_campaign(NewCampaign(surprise=True, character=spec, companions=0), demo, None, random.Random(1))
            table = Table(camp, settings, emit, rng=random.Random(2))
            fake.requests.clear()
            spoke = await table.run_dm("Describe the weather in one line.")
            return spoke, camp
        spoke, camp = asyncio.run(go())
        return spoke, camp, events

    # off (the default): the turn asks for no thinking, and the answer starts at once
    quiet = Settings(backend="openai", base_url=fake.url, model="qwen")
    assert make_client(quiet, "dm").think is False
    spoke, camp, events = turn(quiet)
    assert spoke and camp.log[-1].text == "The rain eases."
    assert fake.requests[0]["reasoning_effort"] == "none" and fake.requests[0]["max_tokens"] == quiet.max_reply_tokens
    assert not any("thinking it through" in str(e.get("text", "")) for e in events)

    # on: nothing is asked of the model's thinking, it gets room for it, and the story it is shown shrinks to match
    deep = Settings(backend="openai", base_url=fake.url, model="qwen", thinking=True)
    assert make_client(deep, "dm").think and not make_client(deep, "companion").think
    spoke, camp, events = turn(deep)
    assert spoke and camp.log[-1].text == "The rain eases."
    assert "reasoning_effort" not in fake.requests[0] and "chat_template_kwargs" not in fake.requests[0]
    assert fake.requests[0]["max_tokens"] == deep.max_reply_tokens + llm.THINK_ROOM
    assert any("thinking it through" in json.dumps(e) for e in events)
    assert not any("hm hm" in json.dumps(e) for e in events)                                # the thinking itself is never shown


def test_a_turn_lost_to_thinking_says_so(fake):
    rng = random.Random(8)
    fake.brain = thinking_model(think=10 ** 6, answer=["x"], obeys=False)
    spec = C.random_spec(rng, "fighter", "human", "Mara Quill")

    async def go():
        camp = await create_campaign(NewCampaign(surprise=True, character=spec, companions=0), Settings(backend="demo"), None, random.Random(1))
        async def emit(ev):
            pass

        table = Table(camp, Settings(backend="openai", base_url=fake.url, model="lost"), emit, rng=random.Random(2))
        return await table.run_dm(""), camp

    spoke, camp = asyncio.run(go())
    assert not spoke and "thought the turn through and ran out of room" in camp.log[-1].text


def test_notes_cut_short_by_thinking_are_written_again_with_room(fake):
    """A model that thinks although asked not to: its thinking takes part of the room, so the notes stop
    half way. They are kept in case, and asked for once more with room for the thinking."""
    pieces = notes_in_pieces(400)
    fake.brain = thinking_model(think=4800, answer=pieces, obeys=False)
    rng = random.Random(9)
    settings = Settings(backend="openai", base_url=fake.url, model="half")
    spec = C.random_spec(rng, "fighter", "human", "Mara Quill")
    camp = asyncio.run(create_campaign(NewCampaign(prompt="A fen town", character=spec, companions=1), settings, None, rng))
    assert [r["max_tokens"] for r in fake.requests] == [5000, 6000 + llm.THINK_ROOM]
    assert camp.title == "Ash Over Vellmoor" and not camp.bible.get("generation_error")
    assert camp.bible["companions"] and camp.companions[0].persona.speech == "clipped"          # the end of the notes made it
    assert "response_format" in fake.requests[0] and "response_format" not in fake.requests[1]
