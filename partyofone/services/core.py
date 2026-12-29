"""Plumbing for setup: running installers, resumable downloads, and child processes
that live and die with the game."""
from __future__ import annotations

import asyncio
import os
import signal
import subprocess
import time
from collections import deque
from pathlib import Path
from typing import Callable

import httpx

from .. import oplog
from ..paths import logs_dir


CHUNK = 1 << 18      # write downloads to disk in quarter-megabyte pieces, so little is lost when a connection drops


class SetupError(Exception):
    """Something setup can explain to the player in a sentence."""


def _die_with_parent() -> None:   # runs in the child, just before exec (Linux)
    try:
        import ctypes
        ctypes.CDLL("libc.so.6", use_errno=True).prctl(1, signal.SIGTERM)   # PR_SET_PDEATHSIG
    except Exception:
        pass


def clean_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    """The environment for helper programs: ours, minus the game's own virtualenv."""
    env = dict(os.environ)
    venv = env.pop("VIRTUAL_ENV", None)
    env.pop("PYTHONHOME", None)
    env.pop("PYTHONPATH", None)
    if venv:
        env["PATH"] = os.pathsep.join(p for p in env.get("PATH", "").split(os.pathsep)
                                      if not p.startswith(venv))
    env.setdefault("UV_HTTP_TIMEOUT", "300")     # multi-gigabyte wheels on a slow line need patience
    env.update(extra or {})
    return env


class Reporter:
    """Where one part of setup reports what it is doing. The Setup screen reads this."""

    def __init__(self, part: str):
        self.part = part
        self.state = "idle"            # idle | working | done | failed
        self.step = ""
        self.done = 0
        self.total = 0
        self.error = ""
        self.warning = ""
        self.lines: deque[str] = deque(maxlen=40)
        self.started = 0.0

    def begin(self) -> None:
        self.state, self.step, self.error, self.warning = "working", "Starting…", "", ""
        self.done = self.total = 0
        self.lines.clear()
        self.started = time.time()

    def say(self, step: str) -> None:
        self.step, self.done, self.total = step, 0, 0
        self.lines.append("== " + step)
        oplog.record("setup", f"{self.part}: {step}")

    def progress(self, done: int, total: int) -> None:
        self.done, self.total = done, total

    def log(self, line: str) -> None:
        line = line.rstrip()
        if line:
            self.lines.append(line[:300])

    def warn(self, text: str) -> None:
        self.warning = f"{self.warning} {text}".strip()

    def snapshot(self) -> dict:
        return {"state": self.state, "step": self.step, "done": self.done, "total": self.total,
                "error": self.error, "warning": self.warning, "log": list(self.lines)[-12:]}


async def run_cmd(argv: list[str], rep: Reporter, cwd: Path | None = None,
                  env: dict[str, str] | None = None) -> None:
    """Run an installer command, passing its output to the reporter. Raises SetupError if it fails."""
    rep.log("$ " + " ".join(str(a) for a in argv))
    try:
        proc = await asyncio.create_subprocess_exec(
            *[str(a) for a in argv], cwd=str(cwd) if cwd else None, env=env or clean_env(),
            stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT, preexec_fn=_die_with_parent)
    except FileNotFoundError:
        raise SetupError(f"'{argv[0]}' isn't installed.") from None
    tail: deque[str] = deque(maxlen=6)
    buf = b""
    try:
        while True:
            chunk = await proc.stdout.read(4096)
            if not chunk:
                break
            buf += chunk
            *lines, buf = buf.replace(b"\r", b"\n").split(b"\n")
            for raw in lines:
                text = raw.decode("utf-8", "replace").strip()
                if text:
                    tail.append(text)
                    rep.log(text)
        code = await proc.wait()
    except asyncio.CancelledError:
        proc.kill()
        raise
    if buf.strip():
        tail.append(buf.decode("utf-8", "replace").strip())
    if code != 0:
        raise SetupError(f"'{Path(str(argv[0])).name} {argv[1] if len(argv) > 1 else ''}' failed: "
                         + (" / ".join(tail)[-400:] or f"exit code {code}"))


async def download(url: str, dest: Path, rep: Reporter, attempts: int = 6) -> None:
    """Fetch a large file, resuming a partial download instead of starting over."""
    if dest.is_file() and dest.stat().st_size > 0:
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    last = ""
    for attempt in range(attempts):
        have = part.stat().st_size if part.is_file() else 0
        try:
            async with httpx.AsyncClient(follow_redirects=True, timeout=httpx.Timeout(60, connect=20)) as http:
                async with http.stream("GET", url, headers={"Range": f"bytes={have}-"} if have else {}) as r:
                    if r.status_code == 416:            # our partial file is no use to the server
                        part.unlink(missing_ok=True)
                        continue
                    if r.status_code not in (200, 206):
                        raise SetupError(f"The download server answered {r.status_code} for {url}")
                    if r.status_code == 200:            # no resume: start again
                        have = 0
                    total = have + int(r.headers.get("content-length") or 0)
                    seen, stamp = have, 0.0
                    with open(part, "ab" if have else "wb") as f:
                        async for chunk in r.aiter_bytes(CHUNK):
                            f.write(chunk)
                            seen += len(chunk)
                            if time.time() - stamp > 0.3:
                                stamp = time.time()
                                rep.progress(seen, total)
                    rep.progress(seen, total)
            if total and part.stat().st_size != total:
                raise httpx.ReadError("the connection closed early")
            part.replace(dest)
            return
        except httpx.HTTPError as e:
            last = f"{type(e).__name__}: {e}"
            rep.log(f"Download interrupted ({last}). Trying again…")
            await asyncio.sleep(min(2 ** attempt, 20))
    raise SetupError(f"Couldn't download {dest.name} from {httpx.URL(url).host}: {last}. "
                     "Press Install again to pick up where it stopped.")


class Managed:
    """A helper program the game started and will stop when it closes."""

    def __init__(self, name: str, argv: list[str], cwd: Path | None = None, env: dict[str, str] | None = None):
        self.name = name
        self.argv = [str(a) for a in argv]
        self.cwd = cwd
        self.env = env
        self.log_path = logs_dir() / f"{name}.log"
        self.proc: subprocess.Popen | None = None

    def start(self) -> None:
        # Must be called from the main thread: the die-with-parent flag follows the
        # thread that forks, and a worker thread ending would take the child with it.
        log = open(self.log_path, "ab")
        log.write(f"\n--- started {time.strftime('%Y-%m-%d %H:%M:%S')}: {' '.join(self.argv)}\n".encode())
        log.flush()
        try:
            self.proc = subprocess.Popen(self.argv, cwd=str(self.cwd) if self.cwd else None,
                                         env=self.env or clean_env(), stdin=subprocess.DEVNULL,
                                         stdout=log, stderr=subprocess.STDOUT,
                                         start_new_session=True, preexec_fn=_die_with_parent)
            oplog.record("helper", f"Started {self.name} (process {self.proc.pid}); its own log is {self.log_path.name}",
                         detail={"command": self.argv, "folder": str(self.cwd or ""), "log": str(self.log_path)})
        except OSError as e:
            oplog.error("helper", f"{self.name} couldn't be started: {e}")
            raise
        finally:
            log.close()

    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def stop(self, grace: float = 8.0) -> None:
        proc, self.proc = self.proc, None
        if proc is None or proc.poll() is not None:
            if proc is not None:
                oplog.record("helper", f"{self.name} had already stopped by itself (exit status {proc.returncode})", level="warn")
            return
        oplog.record("helper", f"Stopping {self.name} (process {proc.pid})")
        for sig, wait in ((signal.SIGTERM, grace), (signal.SIGKILL, 3.0)):
            try:
                os.killpg(proc.pid, sig)
            except (ProcessLookupError, PermissionError):
                return
            try:
                proc.wait(wait)
                return
            except subprocess.TimeoutExpired:
                continue

    def tail(self, lines: int = 12) -> str:
        try:
            data = self.log_path.read_bytes()[-6000:]
        except OSError:
            return ""
        return "\n".join(data.decode("utf-8", "replace").splitlines()[-lines:])


async def wait_until(check: Callable[[], "asyncio.Future | object"], seconds: float,
                     alive: Callable[[], bool] | None = None, every: float = 0.5) -> bool:
    """Poll an async check until it is true, the time runs out, or the program has died."""
    end = time.time() + seconds
    while time.time() < end:
        if await check():
            return True
        if alive and not alive():
            return False
        await asyncio.sleep(every)
    return False
