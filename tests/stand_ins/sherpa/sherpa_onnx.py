"""A stand-in for sherpa-onnx in tests: it 'hears' how much audio it was given, and says so."""
import json
import os


class _Result:
    text = ""


class _Stream:
    def __init__(self):
        self.result = _Result()
        self.rate, self.count = 0, 0

    def accept_waveform(self, rate, samples):
        self.rate, self.count = rate, len(samples)


class OfflineRecognizer:
    @classmethod
    def from_whisper(cls, encoder, decoder, tokens, language="", task="transcribe", num_threads=1, **more):
        self = cls()
        self.made = {"encoder": os.path.basename(encoder), "decoder": os.path.basename(decoder), "tokens": os.path.basename(tokens),
                     "language": language, "task": task, "threads": num_threads}
        log = os.environ.get("FAKE_SHERPA_LOG")
        if log:
            with open(log, "a") as f:
                f.write(json.dumps(self.made) + "\n")
        return self

    def create_stream(self):
        return _Stream()

    def decode_stream(self, s):
        s.result.text = f" {s.count / s.rate:.1f} seconds at {s.rate} "
