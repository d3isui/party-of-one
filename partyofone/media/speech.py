"""Voices through any OpenAI-compatible speech server (Kokoro-FastAPI by default),
plus casting: choosing a fitting, stable voice for each speaker."""
from __future__ import annotations

import hashlib
import re

import httpx


class VoiceError(Exception):
    pass


class SpeechClient:
    def __init__(self, url: str, model: str = "kokoro"):
        self.url = url.rstrip("/")
        self.model = model

    async def voices(self) -> list[str]:
        try:
            async with httpx.AsyncClient(timeout=8) as http:
                r = await http.get(self.url + "/audio/voices")
                r.raise_for_status()
                data = r.json()
        except (httpx.HTTPError, ValueError) as e:
            raise VoiceError(f"The voice engine isn't answering at {self.url}. Open Setup to install or start it.") from e
        rows = data.get("voices") if isinstance(data, dict) else data
        out = []
        for v in rows or []:
            vid = v if isinstance(v, str) else (v.get("id") or v.get("voice_id") or v.get("name"))
            if vid:
                out.append(str(vid))
        return out

    async def speak(self, text: str, voice: str, speed: float = 1.0, fmt: str = "mp3") -> bytes:
        payload = {"model": self.model, "input": text, "voice": voice, "response_format": fmt, "speed": speed}
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(120, connect=6)) as http:
                r = await http.post(self.url + "/audio/speech", json=payload)
                if r.status_code >= 400:
                    raise VoiceError(f"The speech server refused the request ({r.status_code}): {r.text[:200]}")
                return r.content
        except httpx.ConnectError as e:
            raise VoiceError(f"The voice engine isn't answering at {self.url}. Open Setup to install or start it.") from e
        except httpx.HTTPError as e:
            raise VoiceError(f"Speech request failed ({type(e).__name__}).") from e


# --------------------------------------------------------------------------- casting
FEMALE = r"\b(woman|women|female|feminine|she|her|girl|lady|matron|crone|grandmother|mother|sister|aunt|queen|priestess|witch|soprano|alto|maid|widow|duchess|baroness|mistress|madam|daughter)\b"
MALE = r"\b(man|men|male|masculine|he|his|him|boy|lord|grandfather|father|brother|uncle|king|priest|baritone|bass|tenor|gruff|bearded|widower|duke|baron|master|sir|son|gentleman)\b"
BRITISH = r"\b(british|english|posh|clipped|refined|aristocratic|noble|cockney|scottish|irish|welsh|highland|formal|courtly|city accent|educated)\b"
SLOW = r"\b(slow|slowly|measured|drawl|deliberate|ponderous|weary|languid|unhurried)\b"
FAST = r"\b(quick|fast|rapid|breathless|hurried|chatter|excitable|nervous|clipped)\b"
NARRATORS = ["bm_george", "bm_lewis", "am_michael", "bf_emma", "af_heart", "onyx", "alloy"]


def classify(voice_id: str) -> tuple[str, str]:
    """Kokoro voice ids look like af_bella: a = American, b = British; f = female, m = male."""
    m = re.match(r"^([a-z])([fm])_", voice_id)
    if not m:
        return "", ""
    return {"a": "american", "b": "british"}.get(m.group(1), "other"), {"f": "female", "m": "male"}[m.group(2)]


def describe(text: str) -> dict:
    low = (text or "").lower()
    fem, mas = len(re.findall(FEMALE, low)), len(re.findall(MALE, low))
    return {
        "gender": "female" if fem > mas else "male" if mas > fem else "",
        "accent": "british" if re.search(BRITISH, low) else "",
        "speed": 0.9 if re.search(SLOW, low) else 1.08 if re.search(FAST, low) else 1.0,
    }


def pick_narrator(available: list[str], preferred: str = "") -> str:
    if preferred and preferred in available:
        return preferred
    for v in NARRATORS:
        if v in available:
            return v
    return available[0] if available else ""


def cast_voice(name: str, description: str, available: list[str], taken: set[str]) -> tuple[str, float]:
    """Choose a voice for a speaker from what the server offers.

    Matches gender and accent hints in the description (the Dungeon Master writes
    one for every NPC), prefers voices nobody else in the campaign is using, and
    is deterministic so a character keeps their voice.
    """
    if not available:
        return "", 1.0
    want = describe(f"{description} {name}")
    english = [v for v in available if classify(v)[0] in ("american", "british")] or list(available)
    pool = english
    if want["gender"]:
        same = [v for v in pool if classify(v)[1] == want["gender"]]
        pool = same or pool
    accent = want["accent"] or "american"
    same = [v for v in pool if classify(v)[0] == accent]
    pool = same or pool
    fresh = [v for v in pool if v not in taken] or pool
    digest = int(hashlib.sha1(name.lower().encode("utf-8")).hexdigest(), 16)
    return sorted(fresh)[digest % len(fresh)], want["speed"]


SPEECH_LINE = re.compile(r"^\**([A-Z][\w'’. -]{0,38}?)\**\s*(?:\([^)]{0,40}\))?\s*:\**\s*([\"“].+)$")


def split_speech(text: str) -> list[dict]:
    """Narration into speakable segments: [{speaker: '' or name, text}]."""
    out: list[dict] = []
    buf: list[str] = []

    def flush():
        if buf:
            out.append({"speaker": "", "text": " ".join(buf)})
            buf.clear()

    for line in text.replace("\r", "").split("\n"):
        line = line.strip()
        if not line:
            continue
        m = SPEECH_LINE.match(line)
        if m and m.group(1).lower() not in ("dm", "narrator", "note", "scene"):
            flush()
            out.append({"speaker": m.group(1).strip(), "text": m.group(2).strip().strip('"“”')})
        else:
            buf.append(re.sub(r"[*_#]+", "", line))
    flush()
    return [s for s in out if s["text"].strip()]
