"""Record what is playing on this computer, for a voice sample.

The sound system's own recorder does the listening: `parec` (PulseAudio, and PipeWire through its
PulseAudio side) pointed at the default output's monitor, or `pw-record` told to capture the output.
Either writes 24 kHz mono 16-bit samples to a private file. The file is read as it grows, so the
page can show a level and the dead air before and after the sound can be cut, and it is deleted as
soon as the recording has been handed over or dropped.
"""
from __future__ import annotations

import array
import asyncio
import io
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

from ..services.core import _die_with_parent, clean_env

RATE = 24000
KEEP_SECONDS = 30          # the most that is handed over, counted from the first sound
LISTEN_SECONDS = 90        # the longest one recording may run, silence included
HOLD_SECONDS = 120         # a finished recording nobody collected is dropped after this
QUIET = 250                # of 32768: a 20 ms slice no louder than this counts as silence
SLICE = RATE // 50 * 2     # bytes in 20 ms
PAD = RATE // 5 * 2        # bytes kept either side of the sound (0.2 s)

NO_RECORDER = ("Recording what's playing needs the sound system's own recorder, parec or pw-record, and neither is "
               "installed. On CachyOS or Arch: sudo pacman -S libpulse. On Ubuntu or Debian: sudo apt install pulseaudio-utils.")
SILENT = ("Only silence was recorded. Play the voice through this computer's usual sound output "
          "(the one its sound settings show as the default) and try again.")


class CaptureError(Exception):
    pass


def recorder(folder: Path) -> tuple[str, list[str], Path] | None:
    """The recorder to use: its name, its command line, and the file it writes."""
    if shutil.which("parec"):
        path = folder / "sample.raw"
        return "parec", ["parec", "--device=@DEFAULT_MONITOR@", "--raw", "--format=s16le", f"--rate={RATE}", "--channels=1",
                         "--latency-msec=100", "--client-name=Party of One", "--stream-name=Narrator voice sample", str(path)], path
    if shutil.which("pw-record"):
        path = folder / "sample.wav"
        return "pw-record", ["pw-record", "-P", "{ stream.capture.sink = true }", "--rate", str(RATE), "--channels", "1",
                             "--format", "s16", str(path)], path
    return None


class Recording:
    def __init__(self, tool: str, proc: subprocess.Popen, folder: Path, path: Path):
        self.tool, self.proc, self.folder, self.path = tool, proc, folder, path
        self.began = time.monotonic()
        self.start: int | None = 0 if path.suffix == ".raw" else None   # where the samples start in the file
        self.read = 0                        # bytes of samples looked at so far
        self.first: int | None = None        # where the first sound starts
        self.last = 0                        # where the latest sound ends
        self.peaks: list[tuple[float, int]] = []   # (when, loudest sample) for the last few looks
        self.done = False
        self.why = ""                        # why it ended, when the player didn't end it
        self.lock = asyncio.Lock()
        self.watcher: asyncio.Task | None = None

    # ---- reading the file as it grows
    def scan(self, final: bool = False) -> None:
        try:
            with self.path.open("rb") as f:
                if self.start is None:                     # a WAV file: the samples follow its "data" header
                    head = f.read(4096)
                    at = head.find(b"data")
                    if at < 0 or len(head) < at + 8:
                        return
                    self.start = at + 8
                f.seek(self.start + self.read)
                data = f.read()
        except OSError:
            return
        usable = len(data) - len(data) % (2 if final else SLICE)
        peak = 0
        for i in range(0, usable, SLICE):
            piece = array.array("h", data[i:min(i + SLICE, usable)])
            if sys.byteorder == "big":
                piece.byteswap()
            loud = max(max(piece), -min(piece))
            if loud > QUIET:
                if self.first is None:
                    self.first = self.read + i
                self.last = self.read + i + len(piece) * 2
            peak = max(peak, loud)
        self.read += usable
        now = time.monotonic()
        if usable:
            self.peaks.append((now, peak))
        self.peaks = [p for p in self.peaks if now - p[0] < 0.7]

    @property
    def level(self) -> float:
        """How loud the last half second or so was, 0 to 1."""
        return min(1.0, max((p[1] for p in self.peaks), default=0) / 20000)

    @property
    def heard(self) -> float:
        """Seconds recorded since the first sound."""
        return 0.0 if self.first is None else (self.read - self.first) / 2 / RATE

    @property
    def sounded(self) -> float:
        """Seconds from the first sound to the latest one: what would be handed over now."""
        return 0.0 if self.first is None else (self.last - self.first) / 2 / RATE

    def complaint(self) -> str:
        try:
            lines = [ln.strip() for ln in (self.folder / "recorder.log").read_text(errors="replace").splitlines() if ln.strip()]
        except OSError:
            lines = []
        return lines[-1][:200] if lines else "it gave no reason"

    # ---- ending it
    async def halt(self, why: str = "") -> None:
        async with self.lock:
            if self.done:
                return
            if self.proc.poll() is None:
                self.proc.send_signal(signal.SIGINT)       # the recorder finishes its file and leaves
                for _ in range(30):
                    if self.proc.poll() is not None:
                        break
                    await asyncio.sleep(0.1)
                else:
                    self.kill()
            self.scan(final=True)
            self.done, self.why = True, why

    async def watch(self) -> None:
        """Keep the level fresh and stop the recording when it has enough, or has run too long."""
        while not self.done:
            await asyncio.sleep(0.2)
            self.scan()
            if self.proc.poll() is not None:
                await self.halt(f"The recorder stopped by itself ({self.complaint()}).")
            elif self.heard >= KEEP_SECONDS:
                await self.halt(f"That's {KEEP_SECONDS} seconds, which is as much as a sample can use.")
            elif time.monotonic() - self.began >= LISTEN_SECONDS:
                await self.halt(f"Recording stops after {LISTEN_SECONDS} seconds.")
        await asyncio.sleep(HOLD_SECONDS)                  # nobody came for it
        if _current is self:
            await discard()

    def wav(self) -> bytes:
        if self.first is None:
            raise CaptureError(SILENT if self.read else
                               "Nothing reached the recorder. Check that sound is playing on this computer, then try again.")
        a = max(0, self.first - PAD)
        b = min(self.read, self.last + PAD, a + KEEP_SECONDS * RATE * 2)
        with self.path.open("rb") as f:
            f.seek((self.start or 0) + a)
            pcm = f.read(b - a)
        out = io.BytesIO()
        with wave.open(out, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE)
            w.writeframes(pcm)
        return out.getvalue()

    def kill(self) -> None:
        """Stop the recorder for certain. It runs in a group of its own (the `timeout` guard and the
        recorder under it), and the whole group goes: killing only the guard would leave the recorder listening."""
        try:
            os.killpg(self.proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
        self.proc.wait()

    def remove(self) -> None:
        self.kill()
        shutil.rmtree(self.folder, ignore_errors=True)


_current: Recording | None = None


def status() -> dict:
    rec = _current
    if rec is None:
        return {"recording": False, "finished": False, "seconds": 0, "level": 0, "heard": False}
    if not rec.done:
        rec.scan()
    return {"recording": not rec.done, "finished": rec.done, "seconds": round(min(rec.sounded, KEEP_SECONDS), 1),
            "level": 0 if rec.done else round(rec.level, 3), "heard": rec.first is not None,
            "elapsed": round(time.monotonic() - rec.began, 1), "why": rec.why, "tool": rec.tool}


async def start() -> dict:
    """Begin recording the default output. Must run on the server's own thread, so that the
    recorder is tied to the game's life and stops if the game is killed."""
    global _current
    await discard()
    folder = Path(tempfile.mkdtemp(prefix="partyofone-listen-"))      # readable by this user only
    found = recorder(folder)
    if not found:
        shutil.rmtree(folder, ignore_errors=True)
        raise CaptureError(NO_RECORDER)
    tool, argv, path = found
    if shutil.which("timeout"):                                       # a second guard: the recorder can't outlive its limit
        argv = ["timeout", "--signal=INT", str(LISTEN_SECONDS + 15), *argv]
    with open(folder / "recorder.log", "wb") as log:
        proc = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=log,
                                env=clean_env(), start_new_session=True, preexec_fn=_die_with_parent)
    rec = Recording(tool, proc, folder, path)
    for _ in range(8):                       # a recorder that can't reach the sound system gives up at once
        await asyncio.sleep(0.1)
        if proc.poll() is not None:
            why = rec.complaint()
            rec.remove()
            raise CaptureError(f"The sound system didn't let the recorder in ({tool}: {why}). "
                               "Is PipeWire or PulseAudio running for the user who started the game?")
    rec.watcher = asyncio.create_task(rec.watch())
    _current = rec
    return status()


async def stop() -> bytes:
    """End the recording and hand it over as a WAV file, with the silence at both ends cut."""
    rec = _current
    if rec is None:
        raise CaptureError("There is no recording to stop. Press Record what's playing first.")
    await rec.halt()
    try:
        return rec.wav()
    finally:
        await discard()


async def discard() -> None:
    global _current
    rec, _current = _current, None
    if rec is None:
        return
    if rec.watcher and rec.watcher is not asyncio.current_task():
        rec.watcher.cancel()
    rec.remove()


def discard_now() -> None:
    """For when the game is closing: no waiting, just stop and delete."""
    global _current
    rec, _current = _current, None
    if rec is not None:
        if rec.watcher:
            rec.watcher.cancel()
        rec.remove()
