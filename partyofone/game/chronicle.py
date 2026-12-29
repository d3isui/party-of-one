"""The chronicle: an adventure set out as an illustrated book, in one web page.

Chapters follow the places the party went. Each opens with the place's painting; the story is the
Dungeon Master's narration with what the player and companions said and did; paintings of the party
sit where they were made. The dice are left out. At the back: the company, the people met and what
they remember, and the journal. The page prints cleanly, so the browser's Print makes a PDF of it.
"""
from __future__ import annotations

import base64
import html
import re
import time
from pathlib import Path

from ..paths import media_dir
from .prompts import in_story
from .state import Campaign

FONTS = Path(__file__).resolve().parent.parent / "web" / "fonts"
esc = html.escape

CSS = """
@page { margin: 22mm 20mm; }
* { box-sizing: border-box; }
body { margin: 0; background: #efe9dc; color: #221d16; font: 1.12rem/1.6 Alegreya, Georgia, 'Times New Roman', serif; }
main { max-width: 42rem; margin: 0 auto; padding: 3rem 1.4rem 5rem; }
.cover { min-height: 88vh; display: grid; align-content: center; text-align: center; gap: 1rem; page-break-after: always; }
.cover h1 { font-size: clamp(2.4rem, 8vw, 4.2rem); line-height: 1.05; font-style: italic; margin: 0; }
.cover p { margin: 0 auto; max-width: 32rem; } .cover .who { font-variant: small-caps; letter-spacing: 0.04em; } .cover .when { color: #6d6252; }
.faces { display: flex; justify-content: center; gap: 0.8rem; flex-wrap: wrap; margin-top: 1rem; }
.faces img { width: 6.5rem; height: 6.5rem; object-fit: cover; border-radius: 50%; border: 2px solid #8b6f3a; }
h2 { font-size: 2rem; font-style: italic; line-height: 1.15; margin: 3.5rem 0 0.3rem; page-break-before: always; text-align: center; }
h2 small { display: block; font-size: 0.95rem; font-style: normal; font-variant: small-caps; letter-spacing: 0.06em; color: #8b6f3a; }
h3 { font-size: 1.25rem; margin: 2rem 0 0.3rem; }
figure { margin: 1.4rem 0; text-align: center; page-break-inside: avoid; }
figure img { max-width: 100%; max-height: 80vh; border: 1px solid #b9ad94; box-shadow: 0 2px 10px #0002; }
figcaption { font-size: 0.95rem; font-style: italic; color: #6d6252; margin-top: 0.3rem; }
p { margin: 0 0 0.9rem; text-align: justify; hyphens: auto; }
.setting { font-style: italic; color: #4c4336; text-align: center; }
.said { margin-left: 1.4rem; } .said b { font-weight: 700; }
.you { margin-left: 1.4rem; color: #2f4a3c; } .you b { font-variant: small-caps; letter-spacing: 0.03em; }
.aside { text-align: center; font-style: italic; color: #8b6f3a; }
.rule { text-align: center; color: #8b6f3a; margin: 1.6rem 0; }
dl { margin: 0.4rem 0 1.2rem; } dt { font-weight: 700; margin-top: 0.7rem; } dd { margin: 0 0 0 1.2rem; color: #3c342a; }
.sheet { display: grid; grid-template-columns: 5.5rem 1fr; gap: 0.9rem; align-items: start; margin: 0.9rem 0; page-break-inside: avoid; }
.sheet img { width: 5.5rem; height: 5.5rem; object-fit: cover; border: 1px solid #b9ad94; }
footer { margin-top: 4rem; text-align: center; font-size: 0.9rem; color: #6d6252; }
@media print { body { background: none; } main { padding: 0; max-width: none; } figure img { box-shadow: none; } }
"""
ORDINALS = ["One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen",
            "Sixteen", "Seventeen", "Eighteen", "Nineteen", "Twenty"]
_SPEECH = re.compile(r"""^\**([A-Z][\w'’. -]{0,38}?)\**\s*(?:\([^)]{0,40}\))?\s*:\**\s*(["“].+)$""")
_ASK = re.compile(r"^(what|how|where|who) (do|does|will|would|shall) (you|\w+) (do|say|answer|go)\b.*\?$", re.I)


def _fonts() -> str:
    """The book's typeface, carried inside the page so it looks the same anywhere."""
    out = []
    for style, name in (("normal", "alegreya-latin-wght-normal.woff2"), ("italic", "alegreya-latin-wght-italic.woff2")):
        f = FONTS / name
        if f.is_file():
            out.append(f"@font-face {{ font-family: Alegreya; font-style: {style}; font-weight: 400 900; "
                       f"src: url(data:font/woff2;base64,{base64.b64encode(f.read_bytes()).decode()}) format('woff2'); }}")
    return "\n".join(out)


def build(c: Campaign, embed: bool = False) -> str:
    """The whole book. With ``embed`` the pictures are carried inside the page, so the one file is the book."""
    folder = media_dir(c.id)

    def src(name: str) -> str:
        if not name or not (folder / name).is_file():
            return ""
        if not embed:
            return c.media_url(name)
        kind = "jpeg" if name.lower().endswith((".jpg", ".jpeg")) else "webp" if name.lower().endswith(".webp") else "png"
        return f"data:image/{kind};base64,{base64.b64encode((folder / name).read_bytes()).decode()}"

    def picture(name: str, caption: str = "") -> str:
        url = src(name)
        return f'<figure><img src="{url}" alt="{esc(caption)}">' + (f"<figcaption>{esc(caption)}</figcaption>" if caption else "") + "</figure>" if url else ""

    def prose(text: str) -> list[str]:
        rows = []
        for block in re.split(r"\n\s*\n", text.strip()):
            line = " ".join(block.split())
            if not line or _ASK.match(line):                         # "What do you do?" belongs to the table, not the book
                continue
            m = _SPEECH.match(line)
            line = re.sub(r"\*\*(.+?)\*\*|\*(.+?)\*", lambda x: f"<em>{esc(x.group(1) or x.group(2))}</em>", esc(line)) if not m else ""
            rows.append(f'<p class="said"><b>{esc(m.group(1).strip())}.</b> {esc(m.group(2))}</p>' if m else f"<p>{line}</p>")
        return rows

    places = {p.name: p for p in c.places}
    hero = c.player.name if c.player else ""
    chapters: list[dict] = []
    cur = {"title": "", "rows": []}
    seen: set[str] = set()

    def open_chapter(title: str) -> None:
        nonlocal cur
        if cur["rows"] or cur["title"]:
            chapters.append(cur)
        cur = {"title": title, "rows": []}
        p = places.get(title)
        if p and p.name not in seen:                                 # the first visit opens with the place's painting
            seen.add(p.name)
            cur["rows"].append(picture(p.image, p.name))
            if p.description:
                cur["rows"].append(f'<p class="setting">{esc(p.description)}</p>')

    if c.places:                                                     # an adventure begins somewhere, whether or not the story says so
        open_chapter(c.places[0].name)
    for e in c.log:
        card = (e.data or {}).get("card") or {}
        if card.get("kind") == "scene" and card.get("title"):
            if card["title"] != cur["title"]:
                open_chapter(card["title"])
            continue
        if e.role == "dm":
            cur["rows"] += prose(in_story(e.text))       # the story, without his asides to the player
        elif e.role == "player":
            cur["rows"].append(f'<p class="you"><b>{esc(e.name or hero)}.</b> {esc(" ".join(e.text.split()))}</p>')
        elif e.role == "companion":
            cur["rows"].append(f'<p class="said"><b>{esc(e.name)}.</b> {esc(" ".join(e.text.split()))}</p>')
        elif e.role == "table" and (e.data or {}).get("picture"):
            cur["rows"].append(picture(e.data["picture"], e.data.get("caption", "")))
        elif card.get("kind") == "memory":
            cur["rows"].append(f'<p class="aside">{esc(card.get("title", ""))}.</p>')
        elif card.get("kind") == "initiative" and "Roll" in card.get("title", ""):
            cur["rows"].append('<p class="rule">⚔</p>')
        elif card.get("kind") == "info" and str(card.get("title", "")).startswith("Combat over"):
            cur["rows"].append(f'<p class="aside">{esc(card["title"].replace("Combat over — ", "The fight ends: ").replace("_", " "))}.</p>')
    if cur["rows"] or cur["title"]:
        chapters.append(cur)

    out = ["<main>", '<section class="cover">', f"<h1>{esc(c.title or 'An Adventure')}</h1>"]
    if c.bible.get("pitch"):
        out.append(f"<p>{esc(c.bible['pitch'])}</p>")
    out.append(f'<p class="who">{esc(", ".join(ch.name for ch in c.party))}</p>')
    faces = "".join(f'<img src="{src(ch.portrait)}" alt="{esc(ch.name)}">' for ch in c.party if src(ch.portrait))
    if faces:
        out.append(f'<div class="faces">{faces}</div>')
    if c.log:
        day = lambda ts: time.strftime("%-d %B %Y", time.localtime(ts))
        a, b = day(c.log[0].ts), day(c.log[-1].ts)
        out.append(f'<p class="when">As it was played, {a}{"" if a == b else " to " + b}</p>')
    out.append("</section>")
    n = 0
    for ch in chapters:
        if not any(ch["rows"]):
            continue
        label = f"Chapter {ORDINALS[n] if n < len(ORDINALS) else n + 1}" if ch["title"] else "Before the beginning"
        n += 1 if ch["title"] else 0
        out.append(f"<h2><small>{label}</small>{esc(ch['title'] or c.title or 'Prologue')}</h2>")
        out += [r for r in ch["rows"] if r]
    # ---- at the back
    out.append("<h2><small>At the back</small>The company</h2>")
    for ch in c.party:
        look = ch.persona.appearance or ch.persona.personality
        img = f'<img src="{src(ch.portrait)}" alt="">' if src(ch.portrait) else "<span></span>"
        out.append(f'<div class="sheet">{img}<div><b>{esc(ch.name)}</b>, {esc(ch.race_label.split(" (")[0])} {esc(ch.class_name)}, level {ch.level}'
                   + (" (the player)" if ch.kind == "pc" else "") + (f"<br>{esc(look)}" if look else "") + "</div></div>")
    met = [x for x in c.npcs if x.met]
    if met:
        out.append("<h3>People met</h3><dl>")
        for x in met:
            out.append(f"<dt>{esc(x.name)}" + (f", {esc(x.role)}" if x.role else "") + "</dt>")
            if x.description:
                out.append(f"<dd>{esc(x.description)}</dd>")
            for m in x.memories:
                out.append(f"<dd><em>{esc(m.text)}</em>" + (f" ({m.outcome})" if m.outcome else " (still open)" if m.open else "") + "</dd>")
        out.append("</dl>")
    for kind, title in (("quest", "Quests"), ("clue", "Clues"), ("note", "Notes")):
        rows = [j for j in c.journal if j.kind == kind]
        if rows:
            out.append(f"<h3>{title}</h3><dl>" + "".join(
                f"<dt>{esc(j.title)}" + (f" ({esc(j.status)})" if j.status != "active" else "") + "</dt>" + (f"<dd>{esc(j.text)}</dd>" if j.text else "") for j in rows) + "</dl>")
    out.append("<footer>Told at the table with Party of One. Rules from the System Reference Document 5.1 (CC BY 4.0).</footer></main>")
    return ("<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
            f"<title>{esc(c.title or 'An Adventure')}: the chronicle</title><style>{_fonts()}{CSS}</style></head><body>" + "\n".join(out) + "</body></html>")
