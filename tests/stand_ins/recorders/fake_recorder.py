"""A stand-in for the sound system's recorder, for tests: writes 24 kHz mono 16-bit samples to the
file named last on its command line, at the pace a real recorder would, until it is told to stop.

FAKE_RECORDER chooses what it "hears": tone (1.5 s of quiet, then a steady tone; the default),
silence, or refuse (it can't reach the sound system and gives up at once).
Called as pw-record it writes a WAV file, as the real one does; as parec, bare samples."""
import math
import os
import signal
import struct
import sys
import time

RATE = 24000


def main(name: str, argv: list[str]) -> int:
    hears = os.environ.get("FAKE_RECORDER", "tone")
    if hears == "refuse":
        print("Connection failure: Connection refused", file=sys.stderr)
        print("pa_context_connect() failed: Connection refused", file=sys.stderr)
        return 1
    stop = []
    signal.signal(signal.SIGINT, lambda *_: stop.append(1))
    signal.signal(signal.SIGTERM, lambda *_: stop.append(1))
    with open(argv[-1], "wb", buffering=0) as f:
        if name == "pw-record":                               # sizes are filled in when a real recorder closes the file
            f.write(b"RIFF" + struct.pack("<I", 0) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, RATE, RATE * 2, 2, 16)
                    + b"data" + struct.pack("<I", 0))
        n, began = 0, time.monotonic()
        while not stop:
            due = int((time.monotonic() - began) * RATE)      # samples a real recorder would have by now
            block = bytearray()
            for i in range(n, due):
                loud = hears == "tone" and i >= RATE * 1.5
                block += struct.pack("<h", int(9000 * math.sin(2 * math.pi * 330 * i / RATE)) if loud else 0)
            f.write(block)
            n = due
            time.sleep(0.05)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2:]))
