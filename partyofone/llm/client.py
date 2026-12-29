"""Client for any OpenAI-compatible chat endpoint (Ollama, llama.cpp, KoboldCpp, LM Studio, vLLM...).

Streams text as it is generated and collects tool calls. Hides ``<think>`` blocks
from reasoning models, and understands ``<tool_call>`` blocks from servers that
leave tool calls in the text instead of parsing them.
"""
from __future__ import annotations

import json
import time
import re
import uuid
from dataclasses import dataclass, field
from typing import Any, AsyncIterator

import httpx

from .. import oplog


class LLMError(Exception):
    status = 0          # the HTTP status, when the server answered with an error
    body = ""


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]
    raw: str = ""
    error: str = ""


@dataclass
class Final:
    content: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    finish_reason: str = ""
    thought: str = ""          # what a reasoning model worked through first: never shown, never kept in the story
    recalled: bool = False     # text sent as "text" earlier turned out to be thinking; ``content`` is what counts


# Reasoning ("thinking") models work an answer through before they give it. Servers hand that over in
# different ways: Ollama and vLLM in a ``reasoning`` field, llama.cpp and LM Studio in ``reasoning_content``,
# others inside <think> tags in the text. It all counts against ``max_tokens``, so a model can spend a whole
# reply thinking and say nothing. The game asks for no thinking where it doesn't help, gives room for it
# where it happens anyway, and asks once more with more room when a reply comes back as thought alone.
THINK_ROOM = 3000
NO_THINK = {"reasoning_effort": "none",                                   # Ollama, and OpenAI's own name for it
            "chat_template_kwargs": {"enable_thinking": False}}           # llama.cpp, vLLM (Qwen's template)
THOUGHT_FIELDS = ("reasoning", "reasoning_content", "thinking")
OWN_CHOICE = {"reasoning_effort", "reasoning", "think", "chat_template_kwargs", "enable_thinking"}   # in the player's extra options
_thinkers: set[tuple[str, str]] = set()      # models seen thinking although asked not to
_plain: set[tuple[str, str]] = set()         # servers that refused the fields above


HIDDEN_TAGS = ("think", "thinking", "tool_call")


class StreamFilter:
    """Removes <think>…</think> and <tool_call>…</tool_call> from a text stream.

    Text may arrive split anywhere, so a possible tag start is held back until
    it is clear whether it really is one.
    """

    def __init__(self):
        self.buf = ""
        self.inside: str | None = None
        self.captured: dict[str, list[str]] = {t: [] for t in HIDDEN_TAGS}
        self._cur = ""
        self.recalls = 0          # times a </think> arrived with no <think>: all text before it was thinking

    @property
    def hidden(self) -> int:
        """How much thinking has been held back so far, in characters."""
        return sum(len(x) for x in self.captured["think"] + self.captured["thinking"]) + \
            (len(self._cur) if self.inside in ("think", "thinking") else 0)

    def feed(self, text: str) -> str:
        self.buf += text
        out = []
        while self.buf:
            if self.inside:
                close = f"</{self.inside}>"
                i = self.buf.find(close)
                if i < 0:
                    keep = len(close) - 1
                    self._cur += self.buf[:-keep] if len(self.buf) > keep else ""
                    self.buf = self.buf[-keep:] if len(self.buf) > keep else self.buf
                    break
                self._cur += self.buf[:i]
                self.captured[self.inside].append(self._cur)
                self._cur = ""
                self.buf = self.buf[i + len(close):]
                self.inside = None
                continue
            i = self.buf.find("<")
            if i < 0:
                out.append(self.buf)
                self.buf = ""
                break
            out.append(self.buf[:i])
            self.buf = self.buf[i:]
            m = re.match(r"<(think|thinking|tool_call)>", self.buf)
            if m:
                self.inside = m.group(1)
                self.buf = self.buf[m.end():]
                continue
            m = re.match(r"</(think|thinking)>", self.buf)
            if m:   # the server's template opened the block out of sight: everything so far was thinking
                self.captured["think"].append("".join(out))
                out = []
                self.recalls += 1
                self.buf = self.buf[m.end():]
                continue
            if any(f"<{t}>".startswith(self.buf) for t in HIDDEN_TAGS) or any(f"</{t}>".startswith(self.buf) for t in ("think", "thinking")):
                break   # could still become a tag: wait for more text
            out.append("<")
            self.buf = self.buf[1:]
        return "".join(out)

    def flush(self) -> str:
        if self.inside:   # unterminated block: keep it hidden
            self.captured[self.inside].append(self._cur + self.buf)
            self.buf, self._cur, self.inside = "", "", None
            return ""
        rest, self.buf = self.buf, ""
        return rest


def parse_arguments(raw: Any) -> tuple[dict, str]:
    """Tool arguments as a dict, tolerating the sloppy JSON small models produce."""
    if isinstance(raw, dict):
        return raw, ""
    text = str(raw or "").strip()
    if not text:
        return {}, ""
    for candidate in (text, text.replace("'", '"'), re.sub(r",\s*([}\]])", r"\1", text)):
        try:
            val = json.loads(candidate)
            if isinstance(val, str):   # double-encoded
                val = json.loads(val)
            if isinstance(val, dict):
                return val, ""
        except ValueError:
            continue
    return {}, f"arguments were not valid JSON: {text[:200]}"


def extract_json(text: str) -> Any:
    """Find the first JSON object in a model reply (ignores code fences and chatter)."""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    text = text.rsplit("</think>", 1)[-1].strip()            # thinking whose opening tag never reached us
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, flags=re.S)
    if fenced:
        text = fenced.group(1).strip()
    start = text.find("{")
    if start < 0:
        raise ValueError("no JSON object found")
    depth, in_str, esc = 0, False, False
    for i in range(start, len(text)):
        ch = text[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                blob = text[start:i + 1]
                try:
                    return json.loads(blob)
                except ValueError:
                    return json.loads(re.sub(r",\s*([}\]])", r"\1", blob))
    # truncated output (the model hit its length limit): close whatever is still open
    return json.loads(_close_truncated(text[start:]))


def _close_truncated(blob: str) -> str:
    stack, in_str, esc = [], False, False
    for ch in blob:
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch in "{[":
            stack.append(ch)
        elif ch in "}]" and stack:
            stack.pop()
    out = blob + ('"' if in_str else "")
    out = re.sub(r",\s*$", "", out.rstrip())
    if re.search(r":\s*$", out):
        out += " null"
    dangling = re.search(r'([{,])\s*"(?:[^"\\]|\\.)*"\s*$', out)   # a key (or list item) with nothing after it
    if dangling and (dangling.group(1) == "," or stack and stack[-1] == "{"):
        out = out[:dangling.start(1) + (1 if dangling.group(1) == "{" else 0)]
    out += "".join("}" if c == "{" else "]" for c in reversed(stack))
    return re.sub(r",\s*([}\]])", r"\1", out)


PURPOSES = {"dm": "The Dungeon Master's turn", "campaign": "World notes", "summary": "Summary of the story so far", "recap": "Recap",
            "persona": "Who a character is", "probe": "Connection test"}


def purpose_of(meta: dict | None) -> str:
    meta = meta or {}
    if meta.get("purpose") == "companion" and meta.get("character") is not None:
        return f"{getattr(meta['character'], 'name', 'A companion')}'s line"
    return PURPOSES.get(meta.get("purpose", ""), meta.get("purpose") or "A request")


def _note_call(client, what: str, messages: list[dict], tools, began: float, first: float, final, failed: str, note: dict) -> None:
    """One line in the game's log for a request to the model, with everything sent and received behind it."""
    total = time.time() - began
    sent = sum(len(str(m.get("content") or "")) + len(json.dumps(m.get("tool_calls") or "")) for m in messages)
    names = [t.get("function", {}).get("name", "") for t in tools or []]
    calls = [{"name": c.name, "arguments": c.arguments} for c in (final.tool_calls if final else [])]
    detail = {"model": client.model, "server": re.sub(r"//[^/@]*@", "//", client.base_url), "purpose": what, "messages": list(messages), "tools_offered": names,
              "reply": final.content if final else "", "tool_calls": calls, "thought_characters": len(final.thought) if final else 0,
              "thought": (final.thought if final else "")[:30000],
              "finish": final.finish_reason if final else "", "seconds": round(total, 2),
              "first_words_after": round(first - began, 2) if first else None, **note}
    if failed:
        oplog.record("model", f"{what}: {client.model} failed after {total:.1f} s: {failed}", total, detail, "error")
        return
    bits = [f"{len(final.content):,} characters" if final and final.content else "no words"]
    if calls:
        bits.append(f"{len(calls)} tool call{'s' if len(calls) != 1 else ''} ({', '.join(c['name'] for c in calls)})")
    if final and final.thought:
        bits.append(f"thought for {len(final.thought):,} characters first")
    if note.get("requests", 1) > 1:
        bits.append(f"asked {note['requests']} times")
    oplog.record("model", f"{what}: {client.model} answered in {total:.1f} s"
                 + (f" (first words after {first - began:.1f} s)" if first else "") + f": {', '.join(bits)}; about {sent // 4:,} tokens sent",
                 total, detail)


class LLMClient:
    name = "openai-compatible"

    def __init__(self, base_url: str, model: str, api_key: str = "", temperature: float = 0.8,
                 extra: dict | None = None, timeout: float = 600.0, think: bool = False):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        self.temperature = temperature
        self.extra = extra or {}
        self.timeout = httpx.Timeout(timeout, connect=8.0)
        self.think = think          # let a reasoning model think before the Dungeon Master's turns

    @property
    def _key(self) -> tuple[str, str]:
        return (self.base_url, self.model)

    @property
    def think_room(self) -> int:
        """Tokens set aside for thinking in a Dungeon Master turn (taken off the prompt, added to the reply)."""
        return THINK_ROOM if self.think or self._key in _thinkers else 0

    def _headers(self) -> dict:
        h = {"Content-Type": "application/json"}
        if self.api_key:
            h["Authorization"] = f"Bearer {self.api_key}"
        return h

    async def list_models(self) -> list[str]:
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(8.0)) as http:
                r = await http.get(self.base_url + "/models", headers=self._headers())
                r.raise_for_status()
                data = r.json()
        except (httpx.HTTPError, ValueError) as e:
            raise LLMError(f"Can't reach a model server at {self.base_url} ({type(e).__name__}).") from e
        rows = data.get("data") if isinstance(data, dict) else data
        return sorted(str(m.get("id") or m.get("name")) for m in rows or [] if isinstance(m, dict))

    async def stream_chat(self, messages: list[dict], tools: list[dict] | None = None,
                          temperature: float | None = None, max_tokens: int | None = None,
                          json_mode: bool = False, meta: dict | None = None,
                          think: bool | None = None, on_think=None) -> AsyncIterator[tuple[str, Any]]:
        """Yields ("text", str) chunks, then exactly one ("final", Final). Every call is noted in the
        game's own log (see oplog), with what was sent and what came back."""
        began, first, final, failed, note = time.time(), 0.0, None, "", {"requests": 0}
        what = purpose_of(meta)
        try:
            with oplog.doing("model", f"{what}: waiting for {self.model}"):
                async for kind, val in self._stream(messages, tools, temperature, max_tokens, json_mode, meta, think, on_think, note):
                    if kind == "text":
                        first = first or time.time()
                    else:
                        final = val
                    yield kind, val
        except LLMError as e:
            failed = str(e)
            raise
        except BaseException:
            failed = "stopped before it finished"
            raise
        finally:
            _note_call(self, what, messages, tools, began, first, final, failed, note)

    async def _stream(self, messages: list[dict], tools: list[dict] | None, temperature: float | None, max_tokens: int | None,
                      json_mode: bool, meta: dict | None, think: bool | None, on_think, note: dict) -> AsyncIterator[tuple[str, Any]]:
        """``max_tokens`` is the room for the answer; room for thinking is added here when the model is
        expected to think. ``think`` False asks the server for no thinking (None: this client's setting).
        ``on_think`` is awaited with the number of characters thought so far."""
        if not self.model:
            raise LLMError("No model selected. Open Settings and choose one.")
        think = self.think if think is None else think
        key = self._key
        payload: dict[str, Any] = {
            "model": self.model, "messages": messages, "stream": True,
            "temperature": self.temperature if temperature is None else temperature,
        }
        room = THINK_ROOM if think or key in _thinkers else 0
        if max_tokens:
            payload["max_tokens"] = max_tokens + room
        if tools:
            payload["tools"] = tools
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        asked_quiet = not think and key not in _plain and not (OWN_CHOICE & set(self.extra))
        if asked_quiet:
            payload.update(json.loads(json.dumps(NO_THINK)))
        payload.update(self.extra)

        widened = False
        while True:
            said, final = False, Final()
            note.update(requests=note["requests"] + 1, max_tokens=payload.get("max_tokens"), thinking="left to the model" if think else "asked for none")
            try:
                async for kind, val in self._exchange(payload, bool(tools)):
                    if kind == "think":
                        if on_think:
                            await on_think(val)
                    elif kind == "text":
                        said = said or bool(val.strip())
                        yield kind, val
                    else:
                        final = val
            except LLMError as e:
                if (asked_quiet and not said and e.status in (400, 422)
                        and re.search(r"reasoning|think|template|effort|unknown|unrecogni[sz]ed|unexpected|extra|not permitted",
                                      f"{e} {e.body}", re.I)):
                    for k in NO_THINK:                 # this server won't take the request not to think: ask plainly
                        if k not in self.extra:
                            payload.pop(k, None)
                    _plain.add(key)
                    asked_quiet = False
                    continue
                raise
            if final.thought and not think:
                _thinkers.add(key)                     # it thinks whatever it is told: leave room for that from now on
            if (final.thought and not said and not final.tool_calls and not widened and payload.get("max_tokens")
                    and final.finish_reason in ("length", "")):
                payload["max_tokens"] += THINK_ROOM if room else THINK_ROOM * 2      # the whole reply went on thinking
                widened = True
                continue
            yield "final", final
            return

    async def _exchange(self, payload: dict, had_tools: bool) -> AsyncIterator[tuple[str, Any]]:
        """One request. Yields ("think", characters so far), ("text", str), then ("final", Final)."""
        filt = StreamFilter()
        content: list[str] = []
        thought: list[str] = []
        thought_len, recalls = 0, 0
        calls: dict[int, dict] = {}
        finish = ""
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as http:
                async with http.stream("POST", self.base_url + "/chat/completions", json=payload,
                                       headers=self._headers()) as resp:
                    if resp.status_code >= 400:
                        body = (await resp.aread()).decode("utf-8", "replace")
                        err = LLMError(_explain_http_error(resp.status_code, body, self.model, had_tools))
                        err.status, err.body = resp.status_code, body[:2000]
                        raise err
                    async for line in resp.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        data = line[5:].strip()
                        if not data or data == "[DONE]":
                            continue
                        try:
                            chunk = json.loads(data)
                        except ValueError:
                            continue
                        if chunk.get("error"):
                            err = chunk["error"]
                            raise LLMError(str(err.get("message") if isinstance(err, dict) else err))
                        for choice in chunk.get("choices") or []:
                            delta = choice.get("delta") or choice.get("message") or {}
                            for name in THOUGHT_FIELDS:              # thinking, handed over apart from the answer
                                apart = delta.get(name)
                                if isinstance(apart, str) and apart:
                                    if thought_len < 200_000:
                                        thought.append(apart)
                                    thought_len += len(apart)
                                    yield "think", thought_len + filt.hidden
                                    break
                            piece = delta.get("content")
                            if isinstance(piece, str) and piece:
                                before = filt.hidden
                                visible = filt.feed(piece)
                                if filt.recalls != recalls:          # what was shown so far was thinking
                                    recalls = filt.recalls
                                    filt.captured["think"].insert(0, "".join(content))
                                    content.clear()
                                if filt.hidden != before:
                                    yield "think", thought_len + filt.hidden
                                if visible:
                                    content.append(visible)
                                    yield "text", visible
                            for tc in delta.get("tool_calls") or []:
                                fn = tc.get("function") or {}
                                idx = tc.get("index")
                                if idx is None:
                                    idx = len(calls) if (tc.get("id") or fn.get("name")) else max(len(calls) - 1, 0)
                                elif idx in calls and tc.get("id") and calls[idx]["id"] and tc["id"] != calls[idx]["id"]:
                                    idx = max(calls) + 1   # server reused an index for a new call
                                slot = calls.setdefault(idx, {"id": "", "name": "", "args": "", "dict": None})
                                if tc.get("id"):
                                    slot["id"] = tc["id"]
                                if fn.get("name"):
                                    slot["name"] = fn["name"]
                                args = fn.get("arguments")
                                if isinstance(args, dict):
                                    slot["dict"] = args
                                elif args:
                                    slot["args"] += args
                            if choice.get("finish_reason"):
                                finish = choice["finish_reason"]
        except httpx.ConnectError as e:
            raise LLMError(f"Can't reach the model server at {self.base_url}. Is it running?") from e
        except httpx.TimeoutException as e:
            raise LLMError("The model server took too long to answer.") from e
        except httpx.HTTPError as e:
            raise LLMError(f"Connection to the model server failed ({type(e).__name__}).") from e

        tail = filt.flush()
        if tail:
            content.append(tail)
            yield "text", tail
        inline = [t for t in filt.captured["think"] + filt.captured["thinking"] if t.strip()]
        final = Final(content="".join(content).strip(), finish_reason=finish, recalled=bool(recalls),
                      thought="\n".join(["".join(thought)] + inline).strip())
        for idx in sorted(calls):
            slot = calls[idx]
            if not slot["name"]:
                continue
            args, err = (slot["dict"], "") if slot["dict"] is not None else parse_arguments(slot["args"])
            final.tool_calls.append(ToolCall(slot["id"] or f"call_{uuid.uuid4().hex[:10]}", slot["name"], args,
                                             slot["args"], err))
        for blob in filt.captured["tool_call"]:   # tool calls the server left in the text
            try:
                obj = extract_json(blob)
                name = obj.get("name") or (obj.get("function") or {}).get("name")
                args = obj.get("arguments") or obj.get("parameters") or {}
                args, err = parse_arguments(args)
                if name:
                    final.tool_calls.append(ToolCall(f"call_{uuid.uuid4().hex[:10]}", name, args, blob, err))
            except ValueError:
                continue
        yield "final", final

    async def complete(self, messages: list[dict], temperature: float | None = None,
                       max_tokens: int | None = None, json_mode: bool = False, meta: dict | None = None,
                       on_text=None, think: bool = False, on_think=None, info: dict | None = None) -> str:
        """Plain completion. ``on_text`` receives chunks as they arrive (for progress displays).
        ``info``, when given, is filled with what else came back: ``thought`` and ``finish``."""
        async def run(use_json: bool) -> str:
            text = ""
            async for kind, val in self.stream_chat(messages, None, temperature, max_tokens, use_json, meta, think, on_think):
                if kind == "text":
                    if on_text:
                        await on_text(val)
                else:
                    text = val.content
                    if info is not None:
                        info.update(thought=val.thought, finish=val.finish_reason)
            return text
        try:
            return await run(json_mode)
        except LLMError as e:
            if json_mode and "response_format" in str(e).lower():
                return await run(False)   # server without JSON mode: the prompt still asks for JSON
            raise

    async def probe(self) -> dict:
        """Check the connection and whether the model can call tools."""
        out: dict[str, Any] = {"ok": False, "model": self.model, "tools": False, "detail": ""}
        tool = {"type": "function", "function": {
            "name": "roll_dice", "description": "Roll dice.",
            "parameters": {"type": "object", "properties": {"expression": {"type": "string"}},
                           "required": ["expression"]}}}
        try:
            final = None
            async for kind, val in self.stream_chat(
                    [{"role": "system", "content": "You are a game referee. Use the roll_dice tool to roll."},
                     {"role": "user", "content": "Roll 1d20 for me."}], [tool], temperature=0, max_tokens=200, think=False):
                if kind == "final":
                    final = val
            out["ok"] = True
            out["tools"] = bool(final and any(tc.name == "roll_dice" for tc in final.tool_calls))
            out["detail"] = ("Connected. Tool calling works." if out["tools"] else
                             "Connected, but the model answered in text instead of calling the tool. "
                             "Pick a model with tool-calling support (see GUIDE.md).")
        except LLMError as e:
            out["detail"] = str(e)
        return out


def _explain_http_error(status: int, body: str, model: str, had_tools: bool) -> str:
    msg = body
    try:
        err = json.loads(body).get("error")
        msg = err.get("message") if isinstance(err, dict) else str(err or body)
    except (ValueError, AttributeError):
        pass
    msg = (msg or "").strip()[:400]
    low = msg.lower()
    if "does not support tools" in low or ("tool" in low and "support" in low):
        return (f"The model '{model}' doesn't support tool calling, which the Dungeon Master needs. "
                "Choose a tool-capable model in Settings.")
    if status == 404 and "model" in low:
        return f"The model server doesn't have a model called '{model}'. Pull it first or pick another in Settings."
    return f"Model server error {status}: {msg or 'no details'}"
