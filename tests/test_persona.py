"""Who a character is: gender, sex and pronouns from the builder, and personas rolled or written."""
import asyncio
import json
import random

import pytest
from fastapi.testclient import TestClient

from partyofone.config import Settings, load_settings, save_settings
from partyofone.game import art, persona, prompts, voicing
from partyofone.game.create import NewCampaign, create_campaign
from partyofone.media import speech
from partyofone.rules import character as C
from partyofone.rules.options import builder_options
from partyofone.server import app as server

from fake_server import FakeLLM, text_chunks

WRITTEN = {"appearance": "Tall and narrow, with river-grey eyes. Wears a ferryman's oilskin.", "personality": "Dry. Counts exits.",
           "backstory": "Grew up on a barge. Lost it in a flood. Wants it back.", "voice": "Low, level, a river drawl.",
           "speech": "Says 'steady' before bad news.", "ideal": "Pay what you owe.", "bond": "A brass bell.", "flaw": "Never asks for help."}


def test_gender_sex_and_pronouns_in_words():
    assert [C.presentation(g) for g in (None, 0, 12, 13, 37, 38, 50, 62, 63, 87, 88, 100)] == \
        ["", "very masculine", "very masculine", "masculine", "masculine", "androgynous", "androgynous", "androgynous",
         "feminine", "feminine", "very feminine", "very feminine"]
    assert list(C.SEXES.values()) == ["Male (♂)", "Female (♀)", "Male (♀)", "Female (♂)", "Intersex", "Transgender"]
    assert [o["label"] for o in builder_options()["sexes"]] == list(C.SEXES.values())
    p = C.Persona(gender=80, sex="female_m")
    assert C.identity(p) == "feminine in look and manner; sex: Female (♂); she/her/her"          # pronouns follow the slider…
    assert C.identity(p.model_copy(update={"pronouns": "they"})).endswith("they/them/their")      # …until the player says otherwise
    assert C.identity(C.Persona(gender=50)) == "androgynous in look and manner; they/them/their"
    assert C.identity(C.Persona(gender=10, pronouns="name")).endswith("no pronouns: use the name")
    assert C.identity(C.Persona()) == "" and C.identity(C.Persona(sex="intersex")) == "sex: Intersex"   # nothing set, nothing said
    # the voice engines hear it too: the quick one picks a man's or a woman's voice, or leaves it open
    hints = [speech.describe(C.voice_hint(C.Persona(gender=g)))["gender"] for g in (5, 30, 50, 70, 95)]
    assert hints == ["male", "male", "", "female", "female"] and C.voice_hint(C.Persona()) == ""
    # what the builder sends is tidied, not refused
    spec = C.random_spec(random.Random(1), "fighter", "human")
    spec.persona = C.Persona(gender=400, sex="dragon", pronouns="zir")
    tidy, problems = C.normalize_spec(spec)
    assert (tidy.persona.gender, tidy.persona.sex, tidy.persona.pronouns) == (100, "", "") and not problems
    old = C.Persona.model_validate({"personality": "from an old save"})                         # saves from before load as they were
    assert old.gender is None and old.sex == ""


def test_it_reaches_the_dungeon_master_the_companions_the_painter_and_the_voices():
    rng = random.Random(2)
    spec = C.random_spec(rng, "fighter", "human", "Mara Quill")
    spec.persona = C.Persona(gender=82, sex="female", appearance="A scar through one eyebrow.", voice="Low and dry.")
    camp = asyncio.run(create_campaign(NewCampaign(surprise=True, character=spec, companions=2), Settings(backend="demo"), None, rng))
    me, friend = camp.player, camp.companions[0]
    assert me.persona.gender == 82 and C.sheet(me)["identity"] == "feminine in look and manner; sex: Female (♀); she/her/her"
    assert "feminine in look and manner; sex: Female (♀); she/her/her" in prompts._char_line(me, "player")
    assert "she/her/her" in prompts.table_state(camp)
    # companions are rolled a gender of their own, and told the player's pronouns
    assert all(c.persona.gender is not None and c.persona.sex in C.SEXES and c.persona.appearance and c.persona.backstory for c in camp.companions)
    told = prompts.companion_system_prompt(camp, friend)
    assert f"About you: {C.identity(friend.persona)}." in told and "Mara: she/her/her." in told
    world = prompts.campaign_messages("a fen town", "", camp.party, rng)[1]["content"]
    assert "(feminine in look and manner; sex: Female (♀); she/her/her.)" in world and "Appearance: A scar through one eyebrow." in world
    assert C.identity(friend.persona) in world
    # the portrait and the voice
    director = art.ArtDirector(camp, Settings(backend="demo", art_enabled=True), None)
    job = director.job_for(f"char:{me.id}")
    assert "Portrait of Mara Quill, a feminine human fighter adventurer, A scar through one eyebrow" in job.prompt
    assert art._a("androgynous") == "an androgynous" and art._a("") == "a" and art._a("very masculine") == "a very masculine"
    said = voicing.describe(camp, Settings(), "Mara Quill")
    assert said.startswith("A woman's voice. Low and dry. This is the voice of Mara Quill, a human fighter")
    camp.voice_notes[voicing.slug("Mara Quill")] = "Gravel and smoke."                           # the player's own words come first, unqualified
    assert voicing.describe(camp, Settings(), "Mara Quill").startswith("Gravel and smoke. This is the voice of")


def test_a_rolled_character_is_a_whole_person():
    rng = random.Random(11)
    seen = set()
    for _ in range(60):
        spec = C.random_spec(rng)
        p = persona.roll(rng, spec)
        assert all(getattr(p, k) for k in persona.TEXT) and 0 <= p.gender <= 100 and p.sex in C.SEXES
        assert p.backstory.startswith(("Was a ", "Was an ")) and spec.background_name.lower() in p.backstory
        assert all(len(getattr(p, k)) <= persona.LIMITS[k] for k in persona.TEXT)
        seen.add((C.presentation(p.gender), p.sex))
    assert {"masculine", "feminine", "androgynous"} <= {s[0].replace("very ", "") for s in seen} and len({s[1] for s in seen}) >= 3
    # the player's own choices and words stand when only the rest is rolled
    spec.persona = C.Persona(gender=20, sex="male_f", pronouns="he", appearance="Mine.")
    kept = persona.roll(rng, spec, keep_identity=True, keep=("appearance",))
    assert (kept.gender, kept.sex, kept.pronouns, kept.appearance) == (20, "male_f", "he", "Mine.") and kept.backstory
    assert kept.voice in persona.VOICES["masculine"]
    unset = persona.roll(rng, spec.model_copy(update={"persona": C.Persona()}), keep_identity=True)
    assert unset.gender is None and unset.sex == "" and unset.voice in persona.VOICES["androgynous"]


def test_what_the_model_writes_is_checked_and_trimmed():
    base = C.Persona(gender=70, sex="female", appearance="Mine.")
    p = persona.clean({**WRITTEN, "gender": 3, "sex": "male", "backstory": "word " * 400, "extra": "ignored"}, base, keep=("appearance",))
    assert (p.gender, p.sex) == (70, "female") and p.appearance == "Mine." and p.voice == WRITTEN["voice"]
    assert len(p.backstory) <= persona.LIMITS["backstory"] + 1 and p.backstory.endswith("…")
    for bad in ("nope", {"appearance": "Only this."}, {"voice": "x", "speech": "y", "flaw": "z"}):
        with pytest.raises(ValueError):
            persona.clean(bad, C.Persona())
    spec = C.random_spec(random.Random(3), "bard", "tiefling", "Zevlor Morrow")
    spec.persona = base
    ask = persona.messages(spec, random.Random(3), ("appearance",))[1]["content"]
    assert "Zevlor Morrow: level 1 tiefling bard" in ask and "feminine in look and manner; sex: Female (♀); she/her/her" in ask
    assert "already written their appearance; keep it in mind and do not contradict it: Mine." in ask


@pytest.fixture
def table():
    before = load_settings()
    with TestClient(server.app) as client:
        yield client
    save_settings(before)


def test_the_builder_rolls_and_writes_characters(table):
    plain = table.post("/api/builder/random", json={"cls": "wizard", "race": "elf"}).json()
    assert plain["persona"]["appearance"] == "" and plain["persona"]["gender"] is None          # as before, unless asked
    rolled = table.post("/api/builder/random", json={"persona": True}).json()
    p = rolled["persona"]
    assert p["appearance"] and p["backstory"] and p["voice"] and p["gender"] is not None and p["sex"] in C.SEXES
    # with the demo narrator there is no model to ask: the tables answer at once, around what the player wrote
    s = load_settings(); s.backend = "demo"; save_settings(s)
    rolled["persona"].update(gender=90, sex="transgender", appearance="Mine, typed by hand.", backstory="")
    r = table.post("/api/builder/persona", json={"spec": rolled, "keep": ["appearance", "nonsense"]}).json()
    assert r["by"] == "tables" and r["persona"]["appearance"] == "Mine, typed by hand." and r["persona"]["backstory"]
    assert (r["persona"]["gender"], r["persona"]["sex"]) == (90, "transgender")
    # with a model: it writes the words, told the gender and sex and what to leave alone, and asked not to think
    llm = FakeLLM()
    try:
        s.backend, s.base_url, s.model = "openai", llm.url, "fake-27b"; save_settings(s)
        llm.script = [text_chunks(["```json\n", json.dumps(WRITTEN), "\n```"])]
        r = table.post("/api/builder/persona", json={"spec": rolled, "keep": ["appearance"]}).json()
        assert r["by"] == "model" and r["persona"]["backstory"] == WRITTEN["backstory"] and r["persona"]["appearance"] == "Mine, typed by hand."
        assert (r["persona"]["gender"], r["persona"]["sex"]) == (90, "transgender")
        sent = llm.requests[-1]
        assert sent["reasoning_effort"] == "none" and "very feminine in look and manner; sex: Transgender; she/her/her" in sent["messages"][1]["content"]
        # a model that answers nonsense: the tables step in
        llm.script = [text_chunks(["I'd rather not."])]
        r = table.post("/api/builder/persona", json={"spec": rolled}).json()
        assert r["by"] == "tables" and r["persona"]["backstory"]
        # and the character goes into the adventure as written
        rolled["persona"].update(r["persona"]); rolled["persona"]["pronouns"] = "they"
        s.backend = "demo"; save_settings(s)
        made = [json.loads(l) for l in table.post("/api/campaigns", json={"surprise": True, "character": rolled, "companions": 1}).text.splitlines() if l.strip()]
        cid = next(e["id"] for e in made if e["type"] == "created")
        me = table.get(f"/api/campaigns/{cid}").json()["state"]["party"][0]
        sheet = table.get(f"/api/campaigns/{cid}/sheet/{me['id']}").json() if False else None
        view = table.get(f"/api/campaigns/{cid}").json()
        assert "very feminine in look and manner; sex: Transgender; they/them/their" in json.dumps(view, ensure_ascii=False)
    finally:
        llm.stop()
